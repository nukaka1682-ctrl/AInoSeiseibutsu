// IGN BD TOPO だけで街全体を組み立てる（Overpass API が使えないときの代替データ）。
// WFS で取得した各レイヤーを、OSM（Overpass JSON）と同じ形の nodes / ways / relations に変換するので、
// それ以降の処理（world/parse.js など）は OSM のときと共通。
//
// BD TOPO の建物は「軒の高さ（hauteur）」「屋根の最高点・最低点」「壁と屋根の材料」まで持っているため、
// 高さと屋根の再現度は OSM より高い。一方、街路樹や細かな歩道は含まれない。
import { fetchWfsLayer, normalizeCoords, polygonsOf } from './bdtopo.js';

export const IGN_LAYERS = {
  batiment: ['geometrie', 'hauteur', 'nombre_d_etages', 'nature', 'usage_1', 'materiaux_des_murs', 'materiaux_de_la_toiture', 'altitude_minimale_toit', 'altitude_maximale_toit', 'date_d_apparition'],
  troncon_de_route: ['geometrie', 'nature', 'importance', 'largeur_de_chaussee', 'nombre_de_voies', 'position_par_rapport_au_sol', 'sens_de_circulation', 'acces_vehicule_leger', 'nom_voie_ban_gauche', 'nom_voie_ban_droite', 'nom_collaboratif_gauche', 'fictif'],
  surface_hydrographique: ['geometrie', 'nature', 'position_par_rapport_au_sol'],
  troncon_hydrographique: ['geometrie', 'nature', 'cpx_toponyme_de_cours_d_eau', 'position_par_rapport_au_sol'],
  zone_d_activite_ou_d_interet: ['geometrie', 'categorie', 'nature', 'nature_detaillee', 'toponyme'],
  equipement_de_transport: ['geometrie', 'nature', 'nature_detaillee', 'toponyme'],
  zone_de_vegetation: ['geometrie', 'nature'],
  troncon_de_voie_ferree: ['geometrie', 'nature', 'position_par_rapport_au_sol', 'nombre_de_voies'],
  terrain_de_sport: ['geometrie', 'nature', 'nature_detaillee'],
  cimetiere: ['geometrie', 'toponyme'],
};

// 道路名の略語（BAN の名前がない区間で使う IGN 独自の名前は大文字の略記）
const ABBR = {
  R: 'Rue', AV: 'Avenue', BD: 'Boulevard', PL: 'Place', PLE: 'Placette', CHE: 'Chemin', ALL: 'Allée', ALLS: 'Allées',
  IMP: 'Impasse', PASS: 'Passage', QU: 'Quai', QUAI: 'Quai', JARD: 'Jardin', SQ: 'Square', CRS: 'Cours', RTE: 'Route',
  ESP: 'Esplanade', PRV: 'Parvis', PROM: 'Promenade', PONT: 'Pont', PORT: 'Port', RPT: 'Rond-Point', VOIE: 'Voie',
};
const PARTICLES = new Set(['de', 'des', 'du', 'la', 'le', 'les', 'et', 'aux', 'au', 'sur', 'en']);

export function prettifyName(raw) {
  if (!raw) return '';
  const s = String(raw).trim();
  if (s !== s.toUpperCase()) return s; // すでに大文字小文字が整っている
  return s.split(/\s+/).map((w, i) => {
    if (i === 0 && ABBR[w]) return ABBR[w];
    const lw = w.toLowerCase();
    if (i > 0 && PARTICLES.has(lw)) return lw;
    if (/^[ld]'/.test(lw)) return `${lw.slice(0, 2)}${lw.charAt(2).toUpperCase()}${lw.slice(3)}`;
    return lw.charAt(0).toUpperCase() + lw.slice(1);
  }).join(' ');
}

// 壁・屋根の材料コード（ファイル・フォンシエ由来の 2 桁: 1 桁目が主な材料）
const WALL_MATERIAL = { 1: 'stone', 2: 'stone', 3: 'concrete', 4: 'brick', 5: 'concrete', 6: 'wood' };
const firstDigit = (code) => {
  const m = String(code || '').match(/[1-9]/);
  return m ? Number(m[0]) : 0;
};

function buildingTags(p) {
  const tags = { building: 'yes' };
  const nature = p.nature || '';
  if (nature === 'Eglise') tags.building = 'church';
  else if (nature === 'Chapelle') tags.building = 'chapel';
  else if (nature === 'Tour, donjon') tags.building = 'tower';
  else if (nature === 'Industriel, agricole ou commercial') tags.building = 'commercial';
  else if (nature === 'Serre') tags.building = 'greenhouse';
  else if (nature === 'Tribune') {
    // 競技場の観客席（スタジアム・ド・トゥールーズの南の観客席など。航空写真と写真帖 O09-S003: 白い膜の屋根と白い外壁）。
    // 瓦屋根の家になっていた
    tags.building = 'grandstand';
    tags['roof:shape'] = 'flat';
    tags['roof:colour'] = '#e3e4e1';
  }
  else if (p.usage_1 === 'Religieux') tags.building = 'religious';
  else if (p.usage_1 === 'Annexe') tags.building = 'shed';
  else if (p.usage_1 === 'Commercial et services') tags.building = 'commercial';

  const wall = WALL_MATERIAL[firstDigit(p.materiaux_des_murs)];
  if (wall) tags['building:material'] = wall;
  const roof = firstDigit(p.materiaux_de_la_toiture);
  const h = Number(p.hauteur);
  const t0 = Number(p.altitude_minimale_toit), t1 = Number(p.altitude_maximale_toit);
  const known = Number.isFinite(t0) && Number.isFinite(t1) && t1 > 0; // 屋根の最高点・最低点が測られている
  let roofH = known ? Math.max(0, t1 - t0) : 0;
  if (roof === 4) roofH = 0; // コンクリートの屋根 = 陸屋根
  if (Number.isFinite(t1) && t1 > 0) tags['roof:max_ele'] = String(t1); // 屋根の最高点の標高（LiDAR に写った木を除くのに使う）
  const roofMaterial = { 1: 'roof_tiles', 2: 'slate', 3: 'metal', 4: 'concrete' }[roof];
  if (roofMaterial) tags['roof:material'] = roofMaterial;
  if (roof === 2) tags['roof:colour'] = '#5f646b'; // スレート
  if (roof === 3) tags['roof:colour'] = '#8d949b'; // 亜鉛・アルミ
  if (Number.isFinite(h) && h > 0) {
    tags['height:source'] = 'IGN';
    if (roofH > 0.5 && roofH < Math.max(12, h)) {
      tags['roof:height'] = String(Math.round(roofH * 10) / 10);
      tags.height = String(Math.round((h + roofH) * 10) / 10);
    } else {
      // 高低差が小さい（またはコンクリート）なら陸屋根。測られていない・尖塔まで含む外れ値なら形は決めない（建物の種類で選ぶ）
      if (roof === 4 || (known && roofH <= 0.5)) tags['roof:shape'] = 'flat';
      tags.height = String(Math.round(h * 10) / 10);
    }
  }
  const levels = Number(p.nombre_d_etages);
  if (levels > 0) tags['building:levels'] = String(levels);
  // 建てられた年（ファイル・フォンシエ由来。小さな付属の建物などは空）: 19 世紀の家と戦後の建物の様式を分けるのに使う
  const year = parseInt(String(p.date_d_apparition || '').slice(0, 4), 10);
  if (year > 1000 && year < 2100) tags.start_date = String(year);
  if (tags.building === 'grandstand') delete tags['roof:material']; // 瓦の材料だと低い瓦屋根になる（roofPlan）
  return tags;
}

function roadTags(p) {
  const nature = p.nature || '';
  let highway;
  if (nature === 'Sentier') highway = 'footway';
  else if (nature === 'Escalier') highway = 'steps';
  else if (nature === 'Piste cyclable') highway = 'cycleway';
  else if (nature === 'Chemin' || nature === 'Route empierrée') highway = 'track';
  else if (nature === 'Type autoroutier') highway = 'motorway';
  else if (nature === 'Quasi-autoroute') highway = 'trunk';
  else if (nature === 'Bretelle') highway = 'primary_link';
  else if (/^Bac/.test(nature)) return null;
  else if (p.acces_vehicule_leger === 'Physiquement impossible') highway = 'pedestrian'; // 歩行者専用の通り
  else if (p.acces_vehicule_leger === 'Restreint aux ayants droit') highway = 'living_street';
  else highway = { 1: 'trunk', 2: 'primary', 3: 'secondary', 4: 'tertiary', 5: 'residential', 6: 'service' }[p.importance] || 'residential';
  const tags = { highway };
  const name = p.nom_voie_ban_gauche || p.nom_voie_ban_droite || prettifyName(p.nom_collaboratif_gauche);
  if (name) tags.name = name.trim();
  const w = Number(p.largeur_de_chaussee);
  if (w > 0) tags.width = String(w);
  const lanes = Number(p.nombre_de_voies);
  if (lanes > 0 && highway !== 'pedestrian') tags.lanes = String(lanes);
  const pos = Number(p.position_par_rapport_au_sol) || 0;
  if (pos > 0) {
    tags.bridge = 'yes';
    tags.layer = String(pos);
  } else if (pos < 0) {
    tags.tunnel = 'yes';
    tags.layer = String(pos);
  }
  // 一方通行。'Sens inverse' は頂点の順と逆に進む（OSM の oneway=-1。parse.js が頂点の順を逆にする）
  if (p.sens_de_circulation === 'Sens direct') tags.oneway = 'yes';
  else if (p.sens_de_circulation === 'Sens inverse') tags.oneway = '-1';
  return tags;
}

const WATER = { Canal: 'canal', 'Ecoulement naturel': 'river', Retenue: 'reservoir', 'Réservoir-bassin': 'basin' };

function poiAreaTags(p) {
  const name = (p.toponyme || '').trim();
  const det = p.nature_detaillee || '';
  if (p.nature === 'Espace public') {
    if (/^(Place|Esplanade|Parvis)$/.test(det)) return { highway: 'pedestrian', area: 'yes', name };
    if (/^(Square|Parc|Jardin|Promenade)/.test(det) || /^(Jardin|Square|Prairie|Parc)/.test(name)) return { leisure: 'park', name };
  }
  return null;
}

// GeoJSON 地物の配列 → OSM 風の要素
class OsmBuilder {
  constructor(bbox) {
    this.bbox = bbox;
    this.elements = [];
    this.nodeIds = new Map();
    this.next = 1;
  }

  node([lon, lat], tags) {
    if (tags) {
      const id = this.next++;
      this.elements.push({ type: 'node', id, lat, lon, tags });
      return id;
    }
    const key = `${lon},${lat}`;
    let id = this.nodeIds.get(key);
    if (id === undefined) {
      id = this.next++;
      this.nodeIds.set(key, id);
      this.elements.push({ type: 'node', id, lat, lon });
    }
    return id;
  }

  way(coords, tags) {
    const nodes = normalizeCoords(coords, this.bbox).map((c) => this.node(c));
    const clean = nodes.filter((n, i) => i === 0 || n !== nodes[i - 1]);
    if (clean.length < 2) return null;
    const id = this.next++;
    this.elements.push({ type: 'way', id, nodes: clean, ...(tags ? { tags } : {}) });
    return id;
  }

  polygon(rings, tags) {
    if (!rings[0] || rings[0].length < 4) return;
    if (rings.length === 1) {
      this.way(rings[0], tags);
      return;
    }
    const members = rings.map((r, i) => ({ type: 'way', ref: this.way(r), role: i === 0 ? 'outer' : 'inner' })).filter((m) => m.ref);
    this.elements.push({ type: 'relation', id: this.next++, members, tags: { type: 'multipolygon', ...tags } });
  }

  // 面の地物の名前だけを点として登録する（名所の位置合わせ用）
  namedPoint(geometry, tags) {
    const polys = polygonsOf(geometry);
    const ring = polys[0]?.[0];
    if (!ring) return;
    const c = normalizeCoords(ring, this.bbox);
    let sx = 0, sy = 0;
    for (const [x, y] of c) {
      sx += x;
      sy += y;
    }
    this.node([Math.round((sx / c.length) * 1e7) / 1e7, Math.round((sy / c.length) * 1e7) / 1e7], tags);
  }
}

const linesOf = (g) => (!g ? [] : g.type === 'MultiLineString' ? g.coordinates : g.type === 'LineString' ? [g.coordinates] : []);

// 体育館（usage_1 が Sportif の建物で、屋根の材料が測られていないもの）の屋根。航空写真（キャピトル広場から 3 km 以内の
// 57 棟）では、半分余りが白・淡い灰色の金属のゆるい屋根で、淡い緑と茶色の金属の屋根が 1〜2 割ずつ、瓦は 2 割足らず。
// それまではどれも街の家と同じ瓦の寄棟で、Saint-Michel の学校の白い屋根の体育館が瓦屋根の家になっていた。
// 測った建物は航空写真の屋根の色（[緯度, 経度（建物の中の点）, 色]。'tile' は瓦のまま）、ほかの 400 m² 以上の体育館は
// いちばん多い淡い灰色の金属。ゆるい屋根は陸屋根で描く
const SPORTS_ROOFS = [
  [43.628140, 1.460459, '#c9d0ce'],
  [43.581917, 1.427003, '#9b827e'],
  [43.584479, 1.424154, 'tile'],
  [43.616479, 1.470627, '#bec3c0'],
  [43.598838, 1.460149, '#90a2a8'],
  [43.587502, 1.452402, '#d9dddd'],
  [43.616452, 1.476632, '#9aa9a8'],
  [43.598763, 1.413848, '#c1cfd0'],
  [43.594190, 1.431219, '#675557'],
  [43.605720, 1.424605, '#565651'],
  [43.605543, 1.423005, '#9ea6a0'],
  [43.602298, 1.439474, 'tile'],
  [43.589434, 1.471997, '#968476'],
  [43.607939, 1.440361, 'tile'],
  [43.621886, 1.461409, '#d2d8d8'],
  [43.611145, 1.442250, '#4d4b51'],
  [43.611175, 1.473467, '#736862'],
  [43.612916, 1.435061, '#c9d0ca'],
  [43.617303, 1.435008, '#81827f'],
  [43.598015, 1.441843, 'tile'],
  [43.618130, 1.467546, '#e2e2e1'],
  [43.607405, 1.478928, '#c9d3d0'],
  [43.594502, 1.477253, '#d5dbda'],
  [43.612240, 1.435362, '#584d4c'],
  [43.587261, 1.443363, '#e6e8e7'],
  [43.586819, 1.442364, '#52464b'],
  [43.629974, 1.440016, '#bcced1'],
  [43.627195, 1.440289, '#dce1df'],
  [43.627591, 1.440336, '#867475'],
  [43.613206, 1.416066, '#c2c7c9'],
  [43.590046, 1.437733, '#e8eaea'],
  [43.590010, 1.436037, '#e9eaea'],
  [43.611930, 1.479104, '#798f80'],
  [43.611761, 1.478910, '#a1bea5'],
  [43.618578, 1.457497, 'tile'],
  [43.595762, 1.433750, '#6a5a5d'],
  [43.620393, 1.433513, '#8f948f'],
  [43.581374, 1.432491, '#c0c5c0'],
  [43.607301, 1.457354, 'tile'],
  [43.607162, 1.457404, 'tile'],
  [43.607379, 1.454834, 'tile'],
  [43.618295, 1.458302, '#7b7f7c'],
  [43.585022, 1.434826, '#6e6c6e'],
  [43.585236, 1.435180, '#aaafae'],
  [43.586389, 1.434534, '#caccc9'],
  [43.584750, 1.462039, 'tile'],
  [43.603981, 1.439821, 'tile'],
  [43.584938, 1.432781, '#7b6e6d'],
  [43.596077, 1.476394, '#6a6c6d'],
  [43.624542, 1.436318, '#cad3d3'],
  [43.625583, 1.435645, '#93a3a2'],
  [43.623926, 1.421459, '#94b099'],
  [43.623645, 1.421463, '#a6b3b0'],
  [43.624419, 1.422041, '#9cb3a3'],
  [43.621588, 1.443703, '#b7bab6'],
  [43.596066, 1.425316, '#96b098'],
  [43.588023, 1.449239, '#abaaa7'],
];
const SPORTS_DEFAULT = '#dcdfdc';
const ringAreaM2 = (ring) => {
  const k = Math.cos(((ring[0]?.[1] || 43.6) * Math.PI) / 180) * 111320;
  let a = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) a += ring[j][0] * k * ring[i][1] * 111320 - ring[i][0] * k * ring[j][1] * 111320;
  return Math.abs(a) / 2;
};
const inLonLatRing = (lon, lat, ring) => {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
};
// ring: 外周（[経度, 緯度]）
export function sportsHallTags(tags, p, ring) {
  if (p.usage_1 !== 'Sportif' || tags.building !== 'yes' || tags['roof:material'] || !ring || ring.length < 3) return tags;
  let lo0 = Infinity, lo1 = -Infinity, la0 = Infinity, la1 = -Infinity;
  for (const [x, y] of ring) {
    if (x < lo0) lo0 = x;
    if (x > lo1) lo1 = x;
    if (y < la0) la0 = y;
    if (y > la1) la1 = y;
  }
  const hit = SPORTS_ROOFS.find(([la, lo]) => la > la0 && la < la1 && lo > lo0 && lo < lo1 && inLonLatRing(lo, la, ring));
  const colour = hit ? hit[2] : ringAreaM2(ring) >= 400 ? SPORTS_DEFAULT : null;
  if (!colour || colour === 'tile') return tags;
  return { ...tags, 'roof:shape': 'flat', 'roof:material': 'metal', 'roof:colour': colour };
}

export function ignToOsm(layers, bbox) {
  const b = new OsmBuilder(bbox);
  for (const f of layers.batiment || []) {
    const p = f.properties || {};
    const tags = buildingTags(p);
    for (const poly of polygonsOf(f.geometry)) b.polygon(poly, sportsHallTags(tags, p, poly[0]));
  }
  for (const f of layers.troncon_de_route || []) {
    const p = f.properties || {};
    if (p.fictif === true || p.fictif === 'true') continue;
    const tags = roadTags(p);
    if (!tags) continue;
    for (const line of linesOf(f.geometry)) b.way(line, tags);
  }
  for (const f of layers.surface_hydrographique || []) {
    const p = f.properties || {};
    if (Number(p.position_par_rapport_au_sol) < 0) continue;
    const tags = { natural: 'water', water: WATER[p.nature] || 'pond' };
    for (const poly of polygonsOf(f.geometry)) b.polygon(poly, tags);
  }
  for (const f of layers.troncon_hydrographique || []) {
    const p = f.properties || {};
    const name = prettifyName(p.cpx_toponyme_de_cours_d_eau || '').replace(/^la /, 'La ');
    if (!name || Number(p.position_par_rapport_au_sol) < 0) continue;
    for (const line of linesOf(f.geometry)) b.way(line, { waterway: p.nature === 'Canal' ? 'canal' : 'river', name });
  }
  for (const f of layers.zone_d_activite_ou_d_interet || []) {
    const p = f.properties || {};
    const area = poiAreaTags(p);
    if (area) {
      for (const poly of polygonsOf(f.geometry)) b.polygon(poly, area);
    } else if (p.toponyme) {
      b.namedPoint(f.geometry, { name: p.toponyme.trim(), tourism: 'attraction' });
    }
  }
  for (const f of layers.equipement_de_transport || []) {
    const p = f.properties || {};
    if (p.nature === 'Parking' && !/souterrain/i.test(p.nature_detaillee || '')) {
      for (const poly of polygonsOf(f.geometry)) b.polygon(poly, { amenity: 'parking' });
    } else if (p.toponyme && !/Parking|métro|Station|Arrêt/i.test(`${p.nature} ${p.nature_detaillee || ''}`)) {
      b.namedPoint(f.geometry, { name: p.toponyme.trim(), tourism: 'attraction' });
    }
  }
  for (const f of layers.zone_de_vegetation || []) {
    const n = f.properties?.nature || '';
    if (n === 'Haie') continue; // 生け垣は細すぎるので描かない
    const tags = /Bois|Forêt|Peupleraie/.test(n) ? { natural: 'wood' } : { landuse: 'grass' };
    for (const poly of polygonsOf(f.geometry)) b.polygon(poly, tags);
  }
  for (const f of layers.troncon_de_voie_ferree || []) {
    const p = f.properties || {};
    const pos = Number(p.position_par_rapport_au_sol) || 0;
    if (pos < 0 || /Métro/.test(p.nature || '')) continue;
    const tags = { railway: p.nature === 'Tramway' ? 'tram' : 'rail' };
    if (pos > 0) tags.bridge = 'yes';
    // 線路の本数（BD TOPO は複線を 1 本の中心線で表す。parse.js が平行な線に分ける）
    const n = Number(p.nombre_de_voies);
    if (n > 1) tags.tracks = String(Math.min(4, n));
    // 側線（操車場・構内。航空写真: 一面の砕石なので、脇を草の法面にしない。data/cover.js の railBanks）
    if (p.nature === 'Voie de service') tags.service = 'siding';
    for (const line of linesOf(f.geometry)) b.way(line, tags);
  }
  for (const f of layers.terrain_de_sport || []) for (const poly of polygonsOf(f.geometry)) b.polygon(poly, pitchTags(f.properties || {}));
  for (const f of layers.cimetiere || []) for (const poly of polygonsOf(f.geometry)) b.polygon(poly, { landuse: 'cemetery' });
  return { elements: b.elements };
}

// 競技場の種類（BD TOPO の nature・nature_detaillee）を OSM の形（leisure・sport・surface）に。面の色と白線は
// world/pitches.js。航空写真（キャピトル広場から 3 km 以内の 112 面）で確かめた: テニスはたいてい灰緑の樹脂、
// 陸上競技場は赤茶のトラック、プールは水色、小さな多目的コート（City-stade・バスケット・ハンドボール）は灰色の舗装、
// バレーボールは砂（ビーチバレー）。それまではどれも緑の芝だった
const PITCH_SPORT = {
  'Terrain de football': 'soccer', 'Terrain de rugby': 'rugby', 'Terrain de basket-ball': 'basketball', 'Terrain de handball': 'handball',
  'Terrain de volley-ball': 'volleyball', 'Terrain de pelote basque': 'pelota', 'City-stade': 'multi',
};
export function pitchTags(p) {
  const n = p.nature || '', d = p.nature_detaillee || '';
  if (n === 'Bassin de natation') return { leisure: 'swimming_pool' };
  if (d === "Stade d'athlétisme") return { leisure: 'track', sport: 'athletics' };
  if (d === "Piste d'hippodrome") return { leisure: 'track', sport: 'horse_racing', surface: 'grass' };
  if (n === 'Carrière équestre') return { leisure: 'pitch', sport: 'equestrian', surface: 'sand' };
  if (n === 'Terrain de tennis') return { leisure: 'pitch', sport: 'tennis' };
  const tags = { leisure: 'pitch' };
  const sport = PITCH_SPORT[d] || (n === 'Petit terrain multi-sports' ? 'multi' : null);
  if (sport) tags.sport = sport;
  if (n === 'Petit terrain multi-sports') tags.surface = sport === 'volleyball' ? 'sand' : sport === 'pelota' ? 'concrete' : 'asphalt';
  return tags;
}

// layers: 取得するレイヤー（省略時はすべて）
export async function fetchIgnArea(bbox, { onStatus, layers: only = null } = {}) {
  const names = only || Object.keys(IGN_LAYERS);
  const counts = {};
  const report = () => onStatus?.({ count: Object.values(counts).reduce((a, n) => a + n, 0) });
  const layers = {};
  // 同時に 3 レイヤーずつ取得
  const queue = names.slice();
  const worker = async () => {
    while (queue.length) {
      const name = queue.shift();
      layers[name] = await fetchWfsLayer(name, bbox, {
        propertyNames: IGN_LAYERS[name],
        onPage: (n) => {
          counts[name] = n;
          report();
        },
      });
    }
  };
  await Promise.all([worker(), worker(), worker()]);
  if (!layers.batiment?.length && !layers.troncon_de_route?.length) throw new Error('IGN BD TOPO: この範囲にデータがありません');
  return ignToOsm(layers, bbox);
}
