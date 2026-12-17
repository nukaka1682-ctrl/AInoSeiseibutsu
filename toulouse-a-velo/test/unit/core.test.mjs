import test from 'node:test';
import assert from 'node:assert/strict';
import {
  LocalProjection, bboxAround, clipRingToRect, clipPolylineToRect, pointInRing, signedArea, simplifyRing,
} from '../../src/geo.js';
import { assembleRings, interiorPoint, parseOsm, parseLength } from '../../src/world/parse.js';
import { RoadNetwork } from '../../src/game/roadnet.js';
import { CollisionWorld } from '../../src/game/collision.js';
import { fetchBdTopo } from '../../src/data/bdtopo.js';
import { buildOverpassQuery, compactOsm } from '../../src/data/overpass.js';
import { makeFixture } from '../fixture.mjs';

test('投影の往復と bbox', () => {
  const p = new LocalProjection(43.6, 1.44);
  const [x, z] = p.project(43.61, 1.45);
  assert.ok(x > 790 && x < 820, `x=${x}`); // 経度 0.01° ≈ 806 m
  assert.ok(z < -1100 && z > -1120, `z=${z}`); // 北は -z
  const [lat, lon] = p.unproject(x, z);
  assert.ok(Math.abs(lat - 43.61) < 1e-9 && Math.abs(lon - 1.45) < 1e-9);
  const b = bboxAround(43.6, 1.44, 1000);
  const [x0] = p.project(43.6, b.w);
  const [, z0] = p.project(b.n, 1.44);
  assert.ok(Math.abs(x0 + 1000) < 1 && Math.abs(z0 + 1000) < 1);
});

test('ポリゴンの単純化・内部点・クリップ', () => {
  const ring = [[0, 0], [5, 0.05], [10, 0], [10, 10], [5, 10], [0, 10]];
  assert.equal(simplifyRing(ring).length, 4);
  const L = [[0, 0], [10, 0], [10, 2], [2, 2], [2, 10], [0, 10]];
  const ip = interiorPoint(L);
  assert.ok(pointInRing(ip[0], ip[1], L));
  const clipped = clipRingToRect([[-5, -5], [5, -5], [5, 5], [-5, 5]], 0, 0, 10, 10);
  assert.equal(Math.round(Math.abs(signedArea(clipped))), 25);
  const parts = clipPolylineToRect([[-5, 5], [5, 5], [15, 5]], 0, 0, 10, 10);
  assert.deepEqual(parts, [[[0, 5], [5, 5], [10, 5]]]);
  assert.equal(parseLength('12,5 m'), 12.5);
  assert.ok(Math.abs(parseLength("30'") - 9.144) < 1e-9);
});

test('マルチポリゴンのリング組み立て', () => {
  const rings = assembleRings([[1, 2, 3], [5, 6, 1], [3, 4, 5]]);
  assert.equal(rings.length, 1);
  assert.equal(rings[0].length, 6);
  assert.equal(assembleRings([[1, 2, 3]]).length, 0); // 閉じないものは捨てる
});

test('Overpass クエリとタグの圧縮', () => {
  const q = buildOverpassQuery({ s: 1, w: 2, n: 3, e: 4 });
  assert.match(q, /way\["building"\]\(1,2,3,4\)/);
  const c = compactOsm({ elements: [{ type: 'way', id: 1, nodes: [1, 2], tags: { building: 'yes', 'addr:street': 'x', source: 'cadastre' } }] });
  assert.deepEqual(c.elements[0].tags, { building: 'yes' });
});

test('BD TOPO: [lat,lon] 順の GeoJSON を [lon,lat] にそろえる', async () => {
  const fx = makeFixture('light');
  const orig = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async (url) => {
    calls++;
    assert.match(String(url), /TYPENAMES=BDTOPO_V3%3Abatiment/);
    return { ok: true, json: async () => fx.bdtopo };
  };
  try {
    const out = await fetchBdTopo(fx.bbox);
    assert.equal(calls, 1);
    assert.equal(out.length, fx.bdtopo.features.length);
    const [lon, lat] = out[0].ring[0];
    assert.ok(lon > 1 && lon < 2 && lat > 43 && lat < 44, `${lon},${lat}`);
    assert.ok(out[0].h > 0);
  } finally {
    globalThis.fetch = orig;
  }
});

function parsedFixture() {
  const fx = makeFixture('light');
  const proj = new LocalProjection((fx.bbox.s + fx.bbox.n) / 2, (fx.bbox.w + fx.bbox.e) / 2);
  const rect = {
    minX: proj.project(proj.lat0, fx.bbox.w)[0], maxX: proj.project(proj.lat0, fx.bbox.e)[0],
    minZ: proj.project(fx.bbox.n, proj.lon0)[1], maxZ: proj.project(fx.bbox.s, proj.lon0)[1],
  };
  const bd = fx.bdtopo.features.map((f) => ({ ring: f.geometry.coordinates[0].map(([lat, lon]) => [lon, lat]), h: f.properties.hauteur, levels: f.properties.nombre_d_etages }));
  return { fx, proj, rect, parsed: parseOsm(fx.osm, proj, rect, bd) };
}

test('OSM の解析: 建物・川・橋・名前', () => {
  const { parsed, rect } = parsedFixture();
  assert.ok(parsed.buildings.length > 500, `buildings=${parsed.buildings.length}`);
  // 単純化で一直線上の頂点が消えて四角形になる
  const simple = parsed.buildings.find((b) => b.tags.building === 'yes' && !b.tags.name);
  assert.equal(simple.outer.length, 4);
  // 高さの出典
  const src = {};
  for (const b of parsed.buildings) src[b.info.heightSource] = (src[b.info.heightSource] || 0) + 1;
  assert.ok(src.IGN > 50, JSON.stringify(src));
  assert.ok(src.OSM > 50);
  // OSM の height タグは IGN より優先
  const tagged = parsed.buildings.find((b) => b.tags.height && b.bdHeight);
  assert.equal(tagged.info.heightSource, 'OSM');
  // サン・セルナンはパーツで描く
  const sernin = parsed.buildings.find((b) => b.tags.name === 'Basilique Saint-Sernin');
  assert.ok(sernin.hasParts);
  const tower = parsed.parts.find((p) => p.tags.height === '64');
  assert.equal(tower.info.height, 52); // 64 m から屋根 12 m を引いた壁の高さ
  // 川: 2 本の way が 1 つのリングになり、島が穴になり、エリアでクリップされる
  const river = parsed.areas.find((a) => a.type === 'water' && a.name === 'La Garonne');
  assert.ok(river);
  assert.equal(river.holes.length, 1);
  assert.equal(river.depth, 10); // 広い川は岸壁の高さ（約 10 m）だけ低い
  assert.ok(river.bounds.minZ >= rect.minZ - 1e-6 && river.bounds.maxZ <= rect.maxZ + 1e-6);
  // 橋
  const bridge = parsed.roads.find((r) => r.name === 'Pont Neuf');
  assert.ok(bridge.bridge);
  assert.ok(parsed.named.some((n) => n.name === 'Place du Capitole' && n.polygon));
  assert.ok(parsed.trees.length > 20);
});

test('道路ネットワーク: 通りの名前とルート探索', () => {
  const { parsed } = parsedFixture();
  const net = new RoadNetwork(parsed.roads);
  assert.equal(net.streetNameAt(0, 450.5)?.name, 'Rue de Metz');
  // 左岸から橋を渡って右岸の東端まで
  const r = net.route(-640, 300, 560, -600);
  assert.ok(r && r.length > 5);
  const crossesBridge = r.some(([x, z]) => x < -450 && Math.abs(z - 450) < 1);
  assert.ok(crossesBridge, '橋を通るはず');
  assert.ok(net.onRoad(-500, 450)); // 橋の上
  assert.ok(!net.onRoad(-500, 300)); // 川の上
});

test('当たり判定: 壁から押し出される・レイが壁で止まる', () => {
  const cw = new CollisionWorld({ minX: -100, minZ: -100, maxX: 100, maxZ: 100 });
  cw.addRing([[0, 0], [10, 0], [10, 10], [0, 10]]);
  const r = cw.resolve(5, -0.2, 0.5);
  assert.ok(r.hit);
  assert.ok(Math.abs(r.z + 0.5) < 1e-6, `z=${r.z}`);
  assert.ok(Math.abs(r.nz + 1) < 1e-6);
  const t = cw.raycast(5, -10, 5, 5);
  assert.ok(Math.abs(t - 10 / 15) < 1e-6);
  assert.ok(cw.outOfBounds(95, 0));
});

// ---- IGN BD TOPO → OSM 形式の変換 ----
import { ignToOsm, prettifyName } from '../../src/data/ign.js';
import { fillWaterUnderBridges } from '../../src/world/parse.js';

test('IGN: 略記の道路名を読みやすくする', () => {
  assert.equal(prettifyName('R DES PENITENTS GRIS'), 'Rue des Penitents Gris');
  assert.equal(prettifyName("PL DE L'EUROPE"), "Place de l'Europe");
  assert.equal(prettifyName('Rue des Pénitents Gris'), 'Rue des Pénitents Gris');
});

test('IGN: 建物・道路・水域・広場を OSM 形式に変換する', () => {
  const bbox = { s: 43.59, w: 1.43, n: 43.61, e: 1.46 };
  const sq = (lon, lat, d) => [[lon, lat, 150], [lon + d, lat, 150], [lon + d, lat + d, 150], [lon, lat + d, 150], [lon, lat, 150]];
  const layers = {
    batiment: [
      { geometry: { type: 'MultiPolygon', coordinates: [[sq(1.44, 43.60, 0.0002), sq(1.44005, 43.60005, 0.00005)]] },
        properties: { hauteur: 12.3, nombre_d_etages: 4, nature: 'Indifférenciée', usage_1: 'Résidentiel', materiaux_des_murs: '40', materiaux_de_la_toiture: '10', altitude_minimale_toit: 160, altitude_maximale_toit: 162, date_d_apparition: '1872-01-01Z' } },
      { geometry: { type: 'MultiPolygon', coordinates: [[sq(1.45, 43.60, 0.0002)]] },
        properties: { hauteur: 20, nature: 'Eglise', materiaux_de_la_toiture: '40', altitude_minimale_toit: 170, altitude_maximale_toit: 175 } },
    ],
    troncon_de_route: [
      { geometry: { type: 'LineString', coordinates: [[1.44, 43.601, 150], [1.441, 43.601, 150]] },
        properties: { nature: 'Route à 1 chaussée', importance: '5', acces_vehicule_leger: 'Physiquement impossible', nom_voie_ban_gauche: "Rue d'Alsace-Lorraine", largeur_de_chaussee: 7, position_par_rapport_au_sol: '0' } },
      { geometry: { type: 'LineString', coordinates: [[1.441, 43.601, 150], [1.442, 43.601, 150]] },
        properties: { nature: 'Route à 2 chaussées', importance: '3', acces_vehicule_leger: 'Libre', nom_voie_ban_gauche: 'Pont Neuf', largeur_de_chaussee: 9, position_par_rapport_au_sol: '1', sens_de_circulation: 'Sens direct' } },
    ],
    surface_hydrographique: [{ geometry: { type: 'MultiPolygon', coordinates: [[sq(1.435, 43.595, 0.003)]] }, properties: { nature: 'Ecoulement naturel' } }],
    troncon_de_voie_ferree: [
      { geometry: { type: 'LineString', coordinates: [[1.45, 43.595, 150], [1.452, 43.595, 150]] }, properties: { nature: 'Voie ferrée principale', nombre_de_voies: 2, position_par_rapport_au_sol: '0' } },
      { geometry: { type: 'LineString', coordinates: [[1.45, 43.596, 150], [1.452, 43.596, 150]] }, properties: { nature: 'Voie de service', nombre_de_voies: 1, position_par_rapport_au_sol: '0' } },
    ],
    zone_d_activite_ou_d_interet: [
      { geometry: { type: 'MultiPolygon', coordinates: [[sq(1.443, 43.604, 0.0005)]] }, properties: { nature: 'Espace public', nature_detaillee: 'Esplanade', toponyme: 'Place du Capitole' } },
      { geometry: { type: 'MultiPolygon', coordinates: [[sq(1.442, 43.608, 0.0005)]] }, properties: { nature: 'Culte chrétien', toponyme: 'Basilique Saint-Sernin' } },
    ],
  };
  const { elements } = ignToOsm(layers, bbox);
  const ways = elements.filter((e) => e.type === 'way' && e.tags);
  const rel = elements.find((e) => e.type === 'relation');
  // 中庭のある建物はマルチポリゴン、壁はレンガ、屋根の高さ 2 m を足した全体の高さ
  assert.equal(rel.tags.building, 'yes');
  assert.equal(rel.tags['building:material'], 'brick');
  assert.equal(rel.tags.height, '14.3');
  assert.equal(rel.tags['roof:height'], '2');
  assert.equal(rel.members.filter((m) => m.role === 'inner').length, 1);
  assert.equal(rel.tags.start_date, '1872', '建てられた年');
  // コンクリート屋根の教会は陸屋根
  const church = ways.find((w) => w.tags.building === 'church');
  assert.equal(church.tags['roof:shape'], 'flat');
  assert.equal(church.tags.height, '20');
  assert.equal(church.tags.start_date, undefined);
  // 歩行者専用の通りと橋
  assert.equal(ways.find((w) => w.tags.name === "Rue d'Alsace-Lorraine").tags.highway, 'pedestrian');
  const bridge = ways.find((w) => w.tags.name === 'Pont Neuf');
  assert.equal(bridge.tags.bridge, 'yes');
  assert.equal(bridge.tags.oneway, 'yes');
  // 2 本の道路は同じ点でつながる
  const a = ways.find((w) => w.tags.name === "Rue d'Alsace-Lorraine"), b = bridge;
  assert.equal(a.nodes.at(-1), b.nodes[0]);
  assert.equal(ways.find((w) => w.tags.natural === 'water').tags.water, 'river');
  assert.equal(ways.find((w) => w.tags.name === 'Place du Capitole').tags.highway, 'pedestrian');
  assert.ok(elements.some((e) => e.type === 'node' && e.tags?.name === 'Basilique Saint-Sernin'));
  // 解析まで通る
  const proj = new LocalProjection(43.6, 1.445);
  const parsed = parseOsm({ elements }, proj, { minX: -1500, minZ: -1500, maxX: 1500, maxZ: 1500 }, []);
  const court = parsed.buildings.find((x) => x.holes.length === 1);
  assert.equal(court.info.heightSource, 'IGN');
  assert.ok(Math.abs(court.info.height - 12.3) < 1e-6, `wall height ${court.info.height}`); // 壁は軒の高さまで
  assert.equal(court.info.roofHeight, 2);
  // 複線の本線は 2 本の線、側線は印（data/cover.js の railBanks: 脇を芝にしない）
  assert.equal(parsed.rails.filter((r) => !r.siding).length, 2);
  assert.equal(parsed.rails.filter((r) => r.siding).length, 1);
});

test('写真で直す道: 線を横にずらし、両端（交差点）は動かさない', () => {
  // Rue Laganne（Prairie des Filtres の西の区間）: 北向きの一方通行を 2 m 西（進む向きの左）へ、端から 12 m かけてずらす
  const proj = new LocalProjection(43.5953, 1.4359);
  const node = (id, x, z) => {
    const [lat, lon] = proj.unproject(x, z);
    return { type: 'node', id, lat, lon };
  };
  const elements = [node(1, 0, 0), node(2, 10, -90), node(3, 20, -180),
    { type: 'way', id: 1000, nodes: [1, 2, 3], tags: { highway: 'residential', oneway: 'yes', name: 'Rue Laganne' } }];
  const parsed = parseOsm({ elements }, proj, { minX: -500, minZ: -500, maxX: 500, maxZ: 500 }, []);
  const road = parsed.roads[0];
  assert.equal(road.width, 5.5);
  assert.equal(road.parkSide, 'right');
  assert.equal(road.pts.length, 5); // 端から 12 m の所に頂点を足す
  assert.equal(road.nodeIds.length, road.pts.length);
  assert.equal(road.nodeIds[0], 1);
  assert.equal(road.nodeIds.at(-1), 3);
  const near = (p, x, z) => Math.hypot(p[0] - x, p[1] - z) < 0.05;
  assert.ok(near(road.pts[0], 0, 0) && near(road.pts.at(-1), 20, -180), '両端はそのまま');
  // 真ん中の頂点は進む向き (0.11, -0.99) の左（西）へ 2 m
  const ux = 10 / Math.hypot(10, 90), uz = -90 / Math.hypot(10, 90);
  assert.ok(near(road.pts[2], 10 + uz * 2, -90 - ux * 2), JSON.stringify(road.pts[2]));
});

test('橋の下で切り抜かれた水面を埋める', () => {
  // 川（x: -50〜50）を、橋の幅（z: -10〜10）だけ岸から岸まで切り抜いて 2 つに分けた形
  const river = (z0, z1) => ({ type: 'water', outer: [[-50, z0], [50, z0], [50, z1], [-50, z1]], holes: [], depth: 6, kind: 'river', bounds: { minX: -50, maxX: 50, minZ: Math.min(z0, z1), maxZ: Math.max(z0, z1) } });
  const areas = [river(-200, -10), river(10, 200)];
  const roads = [{ bridge: true, tunnel: false, width: 8, pts: [[-80, 0], [80, 0]] }];
  fillWaterUnderBridges(areas, roads);
  const patch = areas.find((a) => a.patch);
  assert.ok(patch, 'パッチができる');
  assert.ok(pointInRing(0, 0, patch.outer) && pointInRing(-45, 9, patch.outer));
  assert.ok(!pointInRing(-75, 0, patch.outer), '岸の上までは広げない');
  assert.equal(patch.depth, 6);
});

// ---- LiDAR（表面・地形モデル）----
import { HeightGrid, fillNoData } from '../../src/data/lidar.js';
import { detectTrees } from '../../src/world/lidartrees.js';

// 100 m × 100 m、1 m 格子の合成データ: 平らな地面 140 m、切妻屋根の建物（軒 10 m・棟 13 m）、木 1 本（高さ 12 m）
function syntheticLidar() {
  const rect = { minX: -50, maxX: 50, minZ: -50, maxZ: 50 };
  const cols = 100, rows = 100;
  const dtm = new Float32Array(cols * rows).fill(140);
  const dsm = new Float32Array(cols * rows).fill(140);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const x = -50 + c + 0.5, z = -50 + r + 0.5;
      if (x > -20 && x < 0 && z > -10 && z < 10) dsm[r * cols + c] = 150 + 3 * (1 - Math.abs(z) / 10); // 棟は z = 0（東西方向）
      const d = Math.hypot(x - 25, z - 25);
      if (d < 4) dsm[r * cols + c] = 140 + 12 - d * 1.2;
    }
  }
  return { rect, dsm: { data: dsm, cols, rows }, dtm: { data: dtm, cols, rows } };
}

test('LiDAR: 格子の補間・欠測の穴埋め', () => {
  const g = new HeightGrid({ data: new Float32Array([0, 10, 20, 30]), cols: 2, rows: 2 }, { minX: 0, maxX: 2, minZ: 0, maxZ: 2 }, 5);
  assert.equal(g.sample(1, 0.5), 0); // セルの中心同士の真ん中: (0 + 10) / 2 - 5
  assert.equal(g.sample(1, 1), 10);
  const d = new Float32Array([1, -99999, 3, 4, 5, 6, 7, 8, 9]);
  fillNoData(d, 3, 3);
  assert.ok(Math.abs(d[1] - (1 + 3 + 5) / 3) < 1e-6);
});

test('LiDAR: 樹冠から木を見つける（建物の上は除く）', () => {
  const L = syntheticLidar();
  const dsm = new HeightGrid(L.dsm, L.rect, 140), dtm = new HeightGrid(L.dtm, L.rect, 140);
  const building = { outer: [[-20, -10], [0, -10], [0, 10], [-20, 10]], bounds: { minX: -20, maxX: 0, minZ: -10, maxZ: 10 } };
  const trees = detectTrees({ dsm, dtm, buildings: [building] });
  assert.equal(trees.length, 1);
  assert.ok(Math.hypot(trees[0].x - 25, trees[0].z - 25) < 1.5);
  assert.ok(trees[0].h > 10 && trees[0].h < 12.5, `高さ ${trees[0].h}`);
  assert.ok(trees[0].r > 2 && trees[0].r < 6, `半径 ${trees[0].r}`);
});

// ---- 広いエリアのタイル ----
import { boundsToBbox, featureTile, splitTileFeatures, tileAt, tileBounds, tileLayout } from '../../src/data/tiles.js';
import { areaFrame } from '../../src/world/assemble.js';

test('タイル: 並び・位置・緯度経度・建物の割り当て', () => {
  const bbox = bboxAround(43.5994, 1.4395, 5000);
  const { proj, rect } = areaFrame(bbox);
  const L = tileLayout(rect);
  assert.ok(L.cols >= 20 && L.cols <= 21 && L.rows >= 20 && L.rows <= 21, `${L.cols}×${L.rows}`);
  const [i, j] = tileAt(L, 0, 0);
  const b = tileBounds(L, i, j);
  assert.ok(b.minX <= 0 && b.maxX > 0 && b.minZ <= 0 && b.maxZ > 0);
  assert.equal(tileAt(L, rect.maxX + 1, 0), null);
  // タイルの範囲 → 緯度経度 → ローカル座標に戻る
  const bb = boundsToBbox(bbox, rect, b);
  const [x0, z0] = proj.project(bb.n, bb.w);
  assert.ok(Math.abs(x0 - b.minX) < 0.5 && Math.abs(z0 - b.minZ) < 0.5);
  // 建物（GeoJSON、[lon, lat] でも [lat, lon] でも）を最初の点のタイルに割り当てる
  const [lat, lon] = proj.unproject(10, 10);
  const lonLat = { geometry: { type: 'Polygon', coordinates: [[[lon, lat], [lon + 1e-4, lat], [lon, lat + 1e-4]]] } };
  const latLon = { geometry: { type: 'Polygon', coordinates: [[[lat, lon], [lat, lon + 1e-4], [lat + 1e-4, lon]]] } };
  assert.deepEqual(featureTile(lonLat, L, bbox), tileAt(L, 10, 10));
  assert.deepEqual(featureTile(latLon, L, bbox), tileAt(L, 10, 10));
});

test('タイル: 隣のタイルの境近くの建物を ctx に分ける', () => {
  const bbox = bboxAround(43.5994, 1.4395, 5000);
  const { proj, rect } = areaFrame(bbox);
  const L = tileLayout(rect);
  const [i, j] = tileAt(L, 0, 0);
  const b = tileBounds(L, i, j);
  const sq = (x, z) => {
    const ring = [[x, z], [x + 5, z], [x + 5, z + 5], [x, z + 5], [x, z]].map(([px, pz]) => proj.unproject(px, pz).reverse());
    return { geometry: { type: 'Polygon', coordinates: [ring] } };
  };
  const own = sq(b.minX + 50, b.minZ + 50), close = sq(b.maxX + 10, b.minZ + 50), far = sq(b.maxX + 100, b.minZ + 50);
  const out = splitTileFeatures([own, close, far], L, bbox, i, j);
  assert.deepEqual(out.own, [own]);
  assert.deepEqual(out.ctx, [close]);
});

// ---- 塀・隣と接する壁 ----
import { detectWalls } from '../../src/data/walls.js';
import { makePartyIndex } from '../../src/world/buildings.js';

test('塀: 敷地の境界に沿った細い盛り上がりだけを塀にする', () => {
  // 40 m 四方・0.5 m 格子。x = 20 m に高さ 2.5 m・幅 0.5 m の塀（z = 5〜30 m）、x = 10 m の境界には何もない、
  // x = 30 m の境界には幅 6 m の高い木の塊（塀ではない）
  const bbox = { s: 43.6, n: 43.6 + 40 / 110574, w: 1.44, e: 1.44 + 40 / (111320 * Math.cos((43.6 * Math.PI) / 180)) };
  const cols = 80, rows = 80;
  const dsm = new Float32Array(cols * rows).fill(140), dtm = new Float32Array(cols * rows).fill(140);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const x = (c + 0.5) * 0.5, z = (r + 0.5) * 0.5;
      if (Math.abs(x - 20) < 0.3 && z > 5 && z < 30) dsm[r * cols + c] = 142.5;
      if (Math.abs(x - 30) < 3 && z > 5 && z < 30) dsm[r * cols + c] = 148;
    }
  }
  const lon = (x) => bbox.w + (x / 40) * (bbox.e - bbox.w), lat = (z) => bbox.n - (z / 40) * (bbox.n - bbox.s);
  const parcel = (x0, x1) => [[[lon(x0), lat(0)], [lon(x1), lat(0)], [lon(x1), lat(40)], [lon(x0), lat(40)], [lon(x0), lat(0)]]];
  const walls = detectWalls({
    bbox, parcels: [parcel(0, 10), parcel(10, 20), parcel(20, 30), parcel(30, 40)], buildings: [],
    dsm: { data: dsm, cols, rows }, dtm: { data: dtm, cols, rows },
  });
  assert.equal(walls.length, 1, JSON.stringify(walls));
  const [lon1, lat1, lon2, lat2, h] = walls[0];
  const x = ((lon1 - bbox.w) / (bbox.e - bbox.w)) * 40;
  const len = (Math.abs(lat2 - lat1) / (bbox.n - bbox.s)) * 40;
  assert.ok(Math.abs(x - 20) < 0.6, `x=${x}`);
  assert.ok(len > 23 && len < 27, `長さ ${len}`);
  assert.ok(Math.abs(h - 2.5) < 0.2, `高さ ${h}`);
});

test('隣と接する壁: 同じ線上にある別の建物の辺と高さ', () => {
  const mk = (id, outer, height) => ({ id, outer, holes: [], info: { height, minHeight: 0, kind: 'yes' } });
  const a = mk(1, [[0, 0], [10, 0], [10, 10], [0, 10]], 15);
  const b = mk(2, [[10.3, 2], [20, 2], [20, 8], [10.3, 8]], 9);
  const party = makePartyIndex([a, b]);
  const cover = party(a, [10, 0], [10, 10]); // a の東の壁
  assert.equal(cover.length, 1);
  const [t0, t1, h] = cover[0];
  assert.ok(Math.abs(t0 - 2) < 0.01 && Math.abs(t1 - 8) < 0.01 && h === 9);
  assert.deepEqual(party(a, [0, 0], [10, 0]), []); // 南の壁は通りに面している
});

test('写真で決めた道の補正: 通りの名前・場所・データの値・向きが合う道だけ（道の番号は使わない）', async () => {
  const { roadFix } = await import('../../src/world/parse.js');
  const lag = { highway: 'residential', name: 'Rue Laganne', oneway: 'yes' };
  assert.deepEqual(roadFix(lag, [43.5953, 1.4357], [43.59683, 1.43634]), { width: '5.5', shift: -2, parkSide: 'right' });
  assert.equal(roadFix(lag, [43.59317, 1.43479], [43.5942, 1.43523]), null, '同じ通りの離れた区間');
  assert.equal(roadFix({ ...lag, name: 'Cours Dillon' }, [43.5953, 1.4357], [43.59683, 1.43634]), null);
  const gb = { highway: 'secondary', name: 'Avenue de Grande Bretagne', oneway: 'yes', lanes: '5', width: '15' };
  assert.deepEqual(roadFix(gb, [43.60447, 1.40507], [43.60458, 1.40481]), { lanes: '1', width: '4' });
  assert.equal(roadFix({ ...gb, lanes: '1', width: '3' }, [43.60431, 1.40505], [43.60403, 1.40577]), null, 'すでに 1 車線の道');
  const gb3 = { ...gb, lanes: '3', width: '8' };
  assert.equal(roadFix(gb3, [43.60543, 1.40292], [43.60597, 1.40185]).shift, 2, 'A620 の西の西行き');
  assert.equal(roadFix(gb3, [43.60597, 1.40185], [43.60543, 1.40292]), null, '東行きは直さない');
  // Pont Saint-Pierre: サン・シプリアンから都心へ（北東へ）の一方通行。南西へ向く way は oneway=-1
  const psp = { highway: 'tertiary', name: 'Rue du Pont Saint Pierre', lanes: '2', width: '6' };
  assert.equal(roadFix(psp, [43.6001334, 1.4333271], [43.6007063, 1.4337362]).oneway, 'yes');
  assert.equal(roadFix(psp, [43.6009418, 1.4339044], [43.6007063, 1.4337362]).oneway, '-1');
  assert.equal(roadFix({ ...psp, name: 'Pont Saint-Pierre', bridge: 'yes' }, [43.6012428, 1.4341203], [43.6031534, 1.4354973]).lanes, '1');
  assert.equal(roadFix({ ...psp, name: 'Place Saint-Pierre' }, [43.6012428, 1.4341203], [43.6031534, 1.4354973]), null);
  // Boulevard Richard Wagner: 川（北）の側には止めない。way の向きによらず南の側
  const wag = { highway: 'tertiary', name: 'Boulevard Richard Wagner', width: '7', lanes: '2' };
  assert.equal(roadFix(wag, [43.60373, 1.421082], [43.603357, 1.423113]).parkSide, 'right', '東向きの way の右が南');
  assert.equal(roadFix(wag, [43.603357, 1.423113], [43.60373, 1.421082]).parkSide, 'left', '西向きの way の左が南');
  assert.equal(roadFix(wag, [43.603011, 1.424438], [43.60255, 1.425094]).parkSide, 'right', '南東へ曲がる区間: 進む向きの右が南西');
  assert.equal(roadFix(wag, [43.6066, 1.4141], [43.6068, 1.4139]), null, 'Amidonniers の側の区間は直さない');
  // Boulevard de l'Embouchure（Compans の運河の北西の車道。北東へ進む）: 建物の側（北西＝進む向きの左）だけに止める
  const emb = { highway: 'secondary', name: "Boulevard de l'Embouchure", width: '7', lanes: '2', oneway: '-1' };
  assert.equal(roadFix(emb, [43.61424, 1.432104], [43.61491, 1.433073]).parkSide, 'left', '北東へ進む車道の左が北西');
  assert.equal(roadFix(emb, [43.61251, 1.42652], [43.61299, 1.42881]).parkSide, 'left', '写真帖 I08-005〜046: Ponts-Jumeaux の東も建物の側');
  assert.equal(roadFix(emb, [43.61228, 1.42504], [43.61221, 1.42448]), null, 'Ponts-Jumeaux の西の区間は直さない');
  const side = { highway: 'residential', name: "Boulevard de l'Embouchure", width: '3', lanes: '1', oneway: 'yes' };
  assert.deepEqual(roadFix(side, [43.61251, 1.42652], [43.61281, 1.42766]), { width: '5', lanes: '1', parkSide: 'left' }, '建物の側の脇の道');
  // Avenue des Minimes: 両方向 9 m の区間は 4 車線と両側の駐車の帯
  const min = { highway: 'secondary', name: 'Avenue des Minimes', width: '9', lanes: '3' };
  assert.deepEqual(roadFix(min, [43.623379, 1.434394], [43.624446, 1.434176]), { width: '15', lanes: '4', parkLane: 2.1 });
  assert.equal(roadFix({ ...min, oneway: '-1' }, [43.625157, 1.434094], [43.625555, 1.433995]), null, 'Barrière de Paris の一方通行は直さない');
  assert.equal(roadFix({ ...min, width: '5', lanes: '2', oneway: 'yes' }, [43.617261, 1.436823], [43.61694, 1.43693]), null);
  // Rue du Faubourg Bonnefoy の北の区間: 西に駐車の帯、東（北行きの側）に緑の自転車レーン。way は南へ向かう（右が西）
  const bon = { highway: 'secondary', name: 'Rue du Faubourg Bonnefoy', width: '6', lanes: '2' };
  assert.deepEqual(roadFix(bon, [43.621282, 1.457907], [43.620962, 1.457742]), { width: '10', lanes: '2', parkLane: 2.1, parkSide: 'right', bikeSide: 'left' });
  assert.equal(roadFix(bon, [43.620962, 1.457742], [43.621282, 1.457907]).bikeSide, 'right', '北へ向かう way の右が東');
  assert.equal(roadFix(bon, [43.6165, 1.4537], [43.6168, 1.4540]), null, '南の区間は直さない');
  // Boulevard de Suisse の中ほど: 片側 1 車線と真ん中の導流帯、両側の駐車の帯
  const sui = { highway: 'secondary', name: 'Boulevard de Suisse', width: '10.5', lanes: '3' };
  assert.deepEqual(roadFix(sui, [43.61598, 1.42143], [43.61690, 1.42206]), { width: '12.5', lanes: '2', parkLane: 2, median: '2' });
  // Boulevard Armand Duportal: IGN の南行きの一方通行 4 m は、両方向の 2 車線と両側の駐車の帯（写真帖 J09-063〜102）
  const dup = { highway: 'tertiary', name: 'Boulevard Armand Duportal', width: '4', lanes: '1', oneway: 'yes' };
  assert.deepEqual(roadFix(dup, [43.60855, 1.43483], [43.60583, 1.43466]), { width: '10', lanes: '2', oneway: 'no', parkLane: 2 });
  assert.equal(roadFix(sui, [43.6200, 1.4239], [43.6210, 1.4245]), null, '北の区間は直さない');
  // Rue Matabiau: IGN の 4 m の 2 車線は 8.5 m で、南東の縁石沿いに駐車（写真帖 I11-293〜311。南西へ進む向きの左）
  const mat = { highway: 'secondary', name: 'Rue Matabiau', width: '4', lanes: '2', oneway: '-1' };
  assert.deepEqual(roadFix(mat, [43.61104, 1.44749], [43.60984, 1.44660]), { width: '8.5', lanes: '2', parkSide: 'left' });
  assert.deepEqual(roadFix(mat, [43.60984, 1.44660], [43.61104, 1.44749]), { width: '8.5', lanes: '2', parkSide: 'right' }, '北東へ進むなら右');
  assert.equal(roadFix({ ...mat, width: '9' }, [43.61305, 1.44933], [43.61291, 1.44905]), null, '駅前の広い区間は直さない');
  // 高架の上から Place Lange へ下りる、そこには無い道（IGN）だけを捨てる
  const { dropRoad } = await import('../../src/world/parse.js');
  assert.equal(dropRoad({ highway: 'residential' }, [43.600942, 1.433904], [43.600887, 1.434023]), true);
  assert.equal(dropRoad({ highway: 'residential', name: 'Place Lange' }, [43.600942, 1.433904], [43.600887, 1.434023]), false);
  assert.equal(dropRoad({ highway: 'service' }, [43.60088, 1.434073], [43.600918, 1.433971]), false);
  assert.equal(dropRoad({ highway: 'residential' }, [43.600942, 1.433904], [43.6012, 1.4342]), false);
  // Quai de Tounis の川寄りの、名前のない幅 3 m の道（2026 年の写真では並木の歩道）。本線は 2 車線の幅に
  assert.equal(dropRoad({ highway: 'residential' }, [43.59458, 1.44058], [43.59874, 1.44036]), true);
  assert.equal(dropRoad({ highway: 'residential', name: 'Quai de Tounis' }, [43.59752, 1.44023], [43.5951, 1.44054]), false);
  // 名前で落とす項目: Tounis の川側の歩道の上の Promenade Henri Martin の坂（下の段の遊歩道 footway は残す）
  assert.equal(dropRoad({ highway: 'residential', name: 'Promenade Henri Martin' }, [43.594597, 1.440546], [43.596023, 1.4403]), true);
  assert.equal(dropRoad({ highway: 'footway', name: 'Promenade Henri Martin' }, [43.594597, 1.440546], [43.596023, 1.4403]), false);
  assert.equal(dropRoad({ highway: 'residential', name: 'Promenade Henri Martin' }, [43.6015, 1.4380], [43.6025, 1.4375]), false, 'Daurade の下の段');
  assert.deepEqual(roadFix({ highway: 'residential', name: 'Quai de Tounis', oneway: 'yes' }, [43.59752, 1.44023], [43.5951, 1.44054]), { width: '6.5', lanes: '2', shift: 1.25 });
});

test('ポン・ヌフの橋の端のまわりの名前のない細い車道は作らない（名前のある道・離れた道・広い道は残す）', async () => {
  const { dropPontNeufLanes } = await import('../../src/world/parse.js');
  const r = (id, name, pts, extra = {}) => ({ id, name, type: 'residential', width: 3, pts, ...extra });
  const bridge = r(1, 'Pont Neuf', [[0, 0], [100, 0]], { type: 'secondary', width: 9, bridge: true });
  const lane = r(2, '', [[102, 0], [103, -20]]);
  const laneBridge = r(3, '', [[95, 6], [103, 6]], { bridge: true });
  const quai = r(4, 'Quai de Tounis', [[114, 2], [110, 20]]);
  const far = r(5, '', [[102, 0], [103, -60]]);
  const wide = r(6, '', [[102, 0], [103, -20]], { width: 6 });
  const path = r(7, '', [[102, 0], [103, -20]], { type: 'footway' });
  assert.deepEqual(dropPontNeufLanes([bridge, lane, laneBridge, quai, far, wide, path]).map((x) => x.id), [1, 4, 5, 6, 7]);
  assert.equal(dropPontNeufLanes([lane, quai]).length, 2, 'ポン・ヌフのないエリアでは何もしない');
  const long = { ...r(8, '', [[104, 95], [107, 31], [109, 14], [107, 8], [104, 5]]), nodeIds: [1, 2, 3, 4, 5] };
  dropPontNeufLanes([bridge, long]);
  assert.deepEqual(long.pts, [[104, 95], [107, 31], [109, 14]], '遠くから来る細い道は橋の端の歩道の手前で止める');
  assert.deepEqual(long.nodeIds, [1, 2, 3]);
});

test('建物の一部を別の建物に分ける（splitByBox）: 箱の中と外に切り、面積の合計は変わらない', async () => {
  const { splitByBox } = await import('../../src/world/parse.js');
  const { signedArea } = await import('../../src/geo.js');
  // L 字の建物（20 × 20 から右上の 10 × 10 を除いた形）を、x ≥ 10 の箱で切る
  const b = { outer: [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]], holes: [] };
  const { inside, outside } = splitByBox(b, [10, -5, 30, 30]);
  const area = (list) => list.reduce((s, p) => s + Math.abs(signedArea(p.outer)), 0);
  assert.equal(inside.length, 1);
  assert.equal(outside.length, 1);
  assert.ok(Math.abs(area(inside) - 100) < 1e-6 && Math.abs(area(outside) - 200) < 1e-6, `${area(inside)} ${area(outside)}`);
  assert.ok(inside[0].outer.every(([x]) => x >= 10 - 1e-9));
  // 閉じない輪（最後の点は最初の点と違う）
  const o = outside[0].outer;
  assert.notDeepEqual(o[0], o[o.length - 1]);
});

test('公園の中の高さのない建物は 1 階建て（高さ・階数のある建物、公園の外、Square の外の建物はそのまま）', async () => {
  const { parkPavilions, buildingInfo } = await import('../../src/world/parse.js');
  const sq = (x, z, s) => [[x, z], [x + s, z], [x + s, z + s], [x, z + s]];
  const bld = (x, z, s, tags) => {
    const b = { id: x * 100 + z, tags: { building: 'yes', ...tags }, outer: sq(x, z, s), holes: [], inside: [x + s / 2, z + s / 2] };
    b.info = buildingInfo(b);
    return b;
  };
  const park = { type: 'grass', tags: { leisure: 'park' }, name: 'Prairie des Filtres', outer: sq(0, 0, 100), holes: [], bounds: { minX: 0, minZ: 0, maxX: 100, maxZ: 100 } };
  const shed = bld(10, 10, 15, {}), tall = bld(40, 40, 15, { height: '12' }), outside = bld(150, 10, 15, {});
  assert.equal(parkPavilions([shed, tall, outside], [park]), 1);
  assert.equal(shed.info.levels, 1); // 解析のときに決めた高さも決め直す
  assert.ok(shed.info.height < 4.5);
  assert.equal(tall.tags['building:levels'], undefined);
  assert.equal(outside.tags['building:levels'], undefined);
});

test('屋根だけの上屋にする所（アレーヌのバスターミナル）: 円の中の低い陸屋根の建物だけ building=roof に', async () => {
  const { canopyTags, buildingInfo } = await import('../../src/world/parse.js');
  const t = { building: 'yes', height: '4.1', 'roof:shape': 'flat' };
  const c = canopyTags(t, 43.593668, 1.418429);
  assert.equal(c.building, 'roof');
  const sq = [[0, 0], [10, 0], [10, 10], [0, 10]];
  const info = buildingInfo({ id: 1, tags: c, outer: sq, holes: [] });
  assert.equal(info.collide, false); // 自転車はくぐれる
  assert.ok(info.minHeight >= 2.6);
  assert.equal(canopyTags({ ...t, 'roof:shape': undefined }, 43.593668, 1.418429), null, '陸屋根でない売店');
  assert.equal(canopyTags({ ...t, height: '9' }, 43.593668, 1.418429), null, '高い建物');
  assert.equal(canopyTags(t, 43.6, 1.44), null, '円の外');
});

test('ジャン・ジョレス通りの車道の際の古い並木（LiDAR の木）: 動かした車道とその縁石から 1.6 m 以内は植えない', async () => {
  const { onRamblasCarriageway } = await import('../../src/world/ramblas.js');
  const roads = [
    { name: 'Allées Jean Jaurès', width: 7, pts: [[0, 0], [100, 0]] },
    { name: 'Allées Jean Jaurès', width: 7, bridge: true, pts: [[0, 50], [100, 50]] },
    { name: 'Rue Riquet', width: 7, pts: [[0, -40], [100, -40]] },
  ];
  const on = onRamblasCarriageway(roads);
  assert.ok(on(50, 4.9), '縁石の際（中心線から 4.9 m）');
  assert.ok(!on(50, 5.3), '植え込みの中（中心線から 5.3 m）');
  assert.ok(!on(50, 50), '橋の上の同じ名前の道は見ない');
  assert.ok(!on(50, -40), 'ほかの通り');
});

test('駐車の帯: 旧市街の中心の外の狭い一方通行の住宅街の通りに 2 m を足して片側に駐車（中心・両方向・広い道・橋は今まで）', async () => {
  const { addParkingLanes } = await import('../../src/world/parse.js');
  const { LocalProjection } = await import('../../src/geo.js');
  const proj = new LocalProjection(43.5994, 1.4395);
  const at = (lat, lon) => proj.project(lat, lon);
  const line = (lat, lon) => { const [x, z] = at(lat, lon); return [[x, z], [x + 40, z]]; };
  const out = { id: 1, type: 'residential', width: 4, oneway: true, pts: line(43.6106, 1.4535) }; // Chalets（中心の外）
  const core = { id: 2, type: 'residential', width: 4, oneway: true, pts: line(43.6008, 1.4430) }; // 旧市街
  const two = { id: 3, type: 'residential', width: 4, oneway: false, pts: line(43.6106, 1.4535) };
  const wide = { id: 4, type: 'tertiary', width: 7, oneway: true, pts: line(43.6106, 1.4535) };
  const bridge = { id: 5, type: 'residential', width: 4, oneway: true, bridge: true, pts: line(43.6106, 1.4535) };
  assert.equal(addParkingLanes([out, core, two, wide, bridge], proj), 1);
  assert.equal(out.width, 6);
  assert.ok(out.parkSide === 'right' || out.parkSide === 'left');
  assert.equal(core.width, 4);
  assert.equal(two.width, 4);
  // 駐車する側は通りの名前で決まる（同じ通りの区間はどれも同じ側。名前が違えば両側とも出る）
  const named = (id, name, lon) => ({ id, name, type: 'tertiary', width: 3, oneway: true, pts: line(43.6106, lon) });
  const pieces = [named(11, 'Rue de la Colombette', 1.4535), named(12, 'Rue de la Colombette', 1.4545), named(13, 'Rue de la Colombette', 1.4555)];
  addParkingLanes(pieces, proj);
  assert.deepEqual(pieces.map((r) => r.parkSide), ['left', 'left', 'left'], '写真帖 J12-333・J12-345: 東行きの左');
  assert.ok(pieces.every((r) => r.parkAuto));
  const sides = new Set();
  for (let i = 0; i < 12; i++) {
    const r = named(20 + i, `Rue ${i}`, 1.4535);
    addParkingLanes([r], proj);
    sides.add(r.parkSide);
  }
  assert.equal(sides.size, 2);
  // Rue Raymond IV（写真帖 I11-336）: 右に駐車、左に逆向きの緑の自転車レーン（車道はその分広い）
  const ray = named(40, 'Rue Raymond IV', 1.4535);
  addParkingLanes([ray], proj);
  assert.equal(ray.parkSide, 'right');
  assert.equal(ray.bikeSide, 'left');
  assert.ok(Math.abs(ray.width - 6.8) < 1e-9);
  const { laneLayout } = await import('../../src/world/markings.js');
  const lay = laneLayout(ray);
  assert.ok(lay.left && !lay.right && lay.lines.some((l) => l.kind === 'fill' && l.off < 0), '左の縁石沿いに緑の帯');
  // Rue Vincent Scotto（写真帖 L06-137）も駐車の反対側に逆向きの緑のレーン
  const vs = named(41, 'Rue Vincent Scotto', 1.4185);
  addParkingLanes([vs], proj);
  assert.equal(vs.parkSide, 'right');
  assert.equal(vs.bikeSide, 'left');
});

test('複数車線の一方通行: 片側に 2 m の駐車の帯（狭い道は足す。広げられない道は車線を減らす。写真で駐車のない通りは止めない）', async () => {
  const { addMultiLaneParking, markNoParking } = await import('../../src/world/parse.js');
  const { laneLayout } = await import('../../src/world/markings.js');
  const { parkMode } = await import('../../src/world/furniture.js');
  const { LocalProjection } = await import('../../src/geo.js');
  const proj = new LocalProjection(43.5994, 1.4395);
  const line = (lat, lon) => { const [x, z] = proj.project(lat, lon); return [[x, z], [x + 40, z]]; };
  const road = (id, name, width, lanes, extra = {}) => ({ id, name, type: 'secondary', width, lanes, oneway: true, pts: line(43.6106, 1.4535), ...extra });
  const narrow = road(1, 'Boulevard de Bonrepos', 5, 2, { pts: line(43.6125, 1.4505) }); // 写真帖 I12-021: 2 車線の左に駐車
  const station = road(11, 'Boulevard de Bonrepos', 5, 2, { pts: line(43.6100, 1.4525) }); // 写真帖 I12-045〜033: 車止めの列
  const fits = road(2, 'Boulingrin', 7.5, 2);
  const wide3 = road(3, 'Boulevard Lascrosses', 9, 3);
  const two = road(4, 'Rue A', 6, 2, { oneway: false });
  const tight = road(5, 'Rue du Taur', 4, 2, { type: 'residential' }); // 車線の数が幅に合わない
  const core = road(6, 'Rue B', 5, 2, { pts: line(43.6008, 1.4430) });
  const chirac = road(7, 'Avenue Jacques Chirac', 5, 2, { pts: line(43.6093, 1.4708) });
  const all = [narrow, fits, wide3, two, tight, core, chirac];
  markNoParking(all.concat(station), proj);
  assert.ok(chirac.noParking, '写真帖 H14-044〜K16-029: 駐車なし');
  assert.ok(station.noParking && !narrow.noParking, 'Bonrepos は駅に近い南半分だけ駐車なし');
  assert.equal(addMultiLaneParking(all, proj), 4);
  assert.equal(narrow.width, 7);
  assert.equal(narrow.parkLane, 2);
  assert.ok(narrow.parkSide === 'right' || narrow.parkSide === 'left');
  assert.equal(fits.width, 7.5, '帯の残る道は広げない');
  assert.equal(fits.parkLane, 2);
  assert.ok(!wide3.noParking && wide3.width === 9 && wide3.parkLane === 2, '広い道は広げずに帯を取る');
  const lay3 = laneLayout(wide3);
  assert.equal(lay3.lines.filter((l) => l.kind === 't1').length, 1, '残りの 7 m に 2 車線');
  // 上下線の分かれた通り: 平行な同じ名前の車道が近いと広げない
  const [ax, az] = proj.project(43.6106, 1.4535);
  const up = road(8, 'Avenue Yves Brunaud', 5, 2, { pts: [[ax, az], [ax + 40, az]] });
  const down = road(9, 'Avenue Yves Brunaud', 5, 2, { pts: [[ax + 40, az + 7], [ax, az + 7]] });
  addMultiLaneParking([up, down], proj);
  assert.ok(up.width === 5 && up.parkLane === 2 && down.width === 5, '7 m 離れた上下線は広げない（分離帯が残らない）');
  assert.equal(laneLayout(up).lines.filter((l) => l.kind === 't1').length, 0, '1 車線と駐車の帯');
  // Avenue Léon Blum（写真帖 H13-006）: 右に緑の自転車レーン、車道に駐車なし
  const blum = road(10, 'Avenue Léon Blum', 8, 2, { pts: line(43.6140, 1.4610) });
  markNoParking([blum], proj);
  addMultiLaneParking([blum], proj);
  assert.ok(blum.noParking && !blum.parkLane);
  const lb = laneLayout(blum);
  assert.ok(lb.right && lb.lines.some((l) => l.kind === 'fill' && l.off > 0 && l.color[1] > l.color[0]), '右の縁石沿いに緑の帯');
  assert.ok(parkMode(up, 3));
  assert.ok(!core.noParking && core.width === 5 && core.parkLane === 2, '旧市街の中心は広げずに帯を取る');
  assert.equal(chirac.width, 5);
  assert.ok(!two.parkLane && !two.noParking && two.width === 6);
  assert.ok(!tight.parkLane && !tight.noParking && tight.width === 4);
  // 標示: 駐車の側の縁から 2 m に路側線、残りの 5 m に 2 車線（真ん中に車線の破線）
  const lay = laneLayout(narrow);
  const sgn = narrow.parkSide === 'right' ? 1 : -1;
  assert.ok(lay.lines.some((l) => l.kind === 't3' && Math.abs(l.off - sgn * 1.5) < 1e-9), '駐車の帯の内側の縁');
  assert.ok(lay.lines.some((l) => l.kind === 't1' && Math.abs(l.off + sgn * 1) < 1e-9), '2 車線の境');
});

test('運河を覆う広場: 水域から覆われた区間を切り取り、両側の水面だけ残す（Matabiau 駅前）', async () => {
  const { cutCoveredWater } = await import('../../src/world/parse.js');
  // 南北に長い 10 m 幅の水路と、真ん中の 40 m を横切る覆い
  const canal = { outer: [[0, -100], [10, -100], [10, 100], [0, 100]], holes: [], bounds: { minX: 0, minZ: -100, maxX: 10, maxZ: 100 } };
  const pieces = cutCoveredWater(canal, [[[-20, -20], [30, -20], [30, 20], [-20, 20]]]);
  assert.equal(pieces.length, 2);
  const zs = pieces.map((p) => p.outer.map(([, z]) => z));
  assert.ok(zs.some((z) => Math.max(...z) === -20 && Math.min(...z) === -100));
  assert.ok(zs.some((z) => Math.min(...z) === 20 && Math.max(...z) === 100));
  // 重ならない覆いではそのまま
  assert.deepEqual(cutCoveredWater(canal, [[[50, 0], [60, 0], [60, 10]]]), [canal]);
});

test('線路: 複線（tracks=2）は 3.6 m 離れた 2 本の線に、トラムは 3.1 m', async () => {
  const { offsetLine } = await import('../../src/world/parse.js');
  const pts = [[0, 0], [100, 0], [200, 100]];
  const l = offsetLine(pts, 1.8), r = offsetLine(pts, -1.8);
  assert.ok(Math.abs(l[0][1] - r[0][1]) - 3.6 < 1e-9 && Math.abs(Math.abs(l[0][1] - r[0][1]) - 3.6) < 1e-9);
  // 角でも線の間の距離は保たれる（法線の平均と伸び）
  const dist = (p, a, b) => Math.abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / Math.hypot(b[0] - a[0], b[1] - a[1]);
  assert.ok(Math.abs(dist(l[1], pts[0], pts[1]) - 1.8) < 1e-6 && Math.abs(dist(l[1], pts[1], pts[2]) - 1.8) < 1e-6);
});

test('岸壁の下の段: Port de la Daurade・Port Saint-Pierre は石の板、右岸の細い遊歩道（Gauzy・Henri Martin の南）は覆いのまま', async () => {
  const { pavedQuayTest } = await import('../../src/config.js');
  const proj = new LocalProjection(43.6, 1.44);
  const t = pavedQuayTest(proj);
  const at = (lat, lon) => t(...proj.project(lat, lon));
  assert.equal(at(43.6012, 1.4387), 'slab', 'Port de la Daurade');
  assert.equal(at(43.60311, 1.43564), 'slab', 'Port Saint-Pierre');
  assert.equal(at(43.59846, 1.44021), 'plain', 'Promenade François Gauzy（L10-125）');
  assert.equal(at(43.60032, 1.43967), 'plain', 'Promenade Henri Martin（K10-057）');
  assert.equal(at(43.6150, 1.4200), false, '旧市街の河岸の外');
});

test('岸壁の下の段の地面: 灰色の板・壁からの距離つきの遊歩道と芝・小舗石の岸壁と低い段は除く', async () => {
  const { quayGroundTest } = await import('../../src/world/cover.js');
  const q = { d: 6, drop: 5, setts: false };
  const terrain = { quayBelow: (x) => (x < 0 ? null : x === 1 ? { ...q, setts: true } : x === 2 ? { ...q, drop: 1 } : q) };
  const kind = (x) => (x === 4 ? 'plain' : x === 5 ? 'slab' : false);
  const t = quayGroundTest(terrain, (x) => x === -2, kind, (x) => x === 6);
  assert.equal(t(-2, 0), 'slab', '灰色の広場');
  assert.equal(t(-1, 0), false, '岸壁の下でない');
  assert.equal(t(1, 0), false, '小舗石の岸壁');
  assert.equal(t(2, 0), false, '段差 2 m 以下');
  assert.deepEqual(t(4, 0), { wall: 6 }, '右岸の細い下の段は壁からの距離');
  assert.equal(t(5, 0), 'slab');
  assert.equal(t(6, 0), false, '写真で決める庭');
});

test('片側だけの駐車: 同じ名前の通りは区間の向きをそろえて同じ物理的な側（区間の継ぎ目で左右が入れ替わらない）', async () => {
  const { alignParkSides } = await import('../../src/world/parse.js');
  const seg = (id, name, pts, extra = {}) => ({ id, name, pts, ...extra });
  const a = seg(1, 'Rue Test', [[0, 0], [40, 5], [80, 8]]);
  const b = seg(2, 'Rue Test', [[80, 8], [130, 10]]);
  const c = seg(3, 'Rue Test', [[200, 12], [130, 10]]); // 線の向きが逆
  const d = seg(4, 'Rue Autre', [[0, 50], [0, 90]]);
  const fixed = seg(5, 'Rue Test', [[0, 0], [10, 0]], { parkSide: 'left' });
  const anon = seg(6, '', [[0, 0], [10, 0]]);
  assert.equal(alignParkSides([a, b, c, d, fixed, anon]), 4);
  assert.ok(a.parkPrefer === 'right' || a.parkPrefer === 'left');
  assert.equal(b.parkPrefer, a.parkPrefer);
  assert.notEqual(c.parkPrefer, a.parkPrefer, '逆向きの区間は左右を入れ替えて同じ側');
  assert.ok(d.parkPrefer);
  assert.ok(!fixed.parkPrefer && !anon.parkPrefer, '写真で決めた側の道・名前のない道はそのまま');
});

test('南の Garonne の右岸の堤防の上の遊歩道は白っぽいコンクリート（写真帖 O10-051・P10-021 など）。ほかの名前のない歩道はそのまま', async () => {
  const { markConcretePaths } = await import('../../src/world/parse.js');
  const { roadStyle } = await import('../../src/world/ground.js');
  const { LocalProjection } = await import('../../src/geo.js');
  const proj = new LocalProjection(43.5994, 1.4395);
  const P = (la, lo) => proj.project(la, lo);
  const path = (id, pts, extra = {}) => ({ id, type: 'footway', name: '', width: 2.5, surface: '', pts, ...extra });
  const dike = path(1, [P(43.58219, 1.43861), P(43.58151, 1.43814), P(43.58119, 1.43799)]);
  const west = path(2, [P(43.58211, 1.43688), P(43.58268, 1.43729)]); // 60 m 西の道
  const named = path(3, [P(43.58219, 1.43861), P(43.58119, 1.43799)], { name: 'Allée X' });
  const bike = path(4, [P(43.5869, 1.4390), P(43.5853, 1.4393)], { type: 'cycleway' });
  assert.equal(markConcretePaths([dike, west, named, bike], proj), 2);
  assert.ok(dike.surface === 'concrete' && dike.width === 3);
  assert.ok(!west.surface && !named.surface);
  assert.equal(bike.type, 'footway', '赤茶色の自転車道にしない');
  const st = roadStyle(dike);
  assert.ok(st.color[0] > 1.5, '白っぽい');
});
