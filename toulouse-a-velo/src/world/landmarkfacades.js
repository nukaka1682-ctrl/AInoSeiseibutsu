// 名所の建物の正面に、専用のテクスチャ（facades.js）を貼る場所を決める。
// いまはキャピトル（市庁舎）: キャピトル広場に面した、いちばん長い建物の壁を正面とする。
// あわせて、旧市街の建物・レンガ造りの歴史的な建物群・キャピトル広場を囲む建物に印を付ける（ファサードの様式を選ぶため）。
import { Grid, closestOnSegment, hash01, pointInPolygon, pointInRing, signedArea } from '../geo.js';
import { oldTownTest, saintCyprienTest, westQuarterTest } from '../config.js';
import { CAPITOLE_HEIGHT, STYLE } from './facades.js';

/**
 * @returns {{ building, origin:number[], dir:number[], normal:number[], t0:number, t1:number, height:number } | null}
 *   dir: 正面に沿った単位ベクトル、normal: 外向き、t0〜t1: 正面の範囲（origin からの距離）
 */
export function findCapitoleFacade(parsed) {
  const square = parsed.areas.find((a) => /^Place du Capitole$/i.test(a.name || ''));
  if (!square) return null;
  const sb = square.bounds;
  const cx = (sb.minX + sb.maxX) / 2, cz = (sb.minZ + sb.maxZ) / 2;
  const nearSquare = (x, z) => {
    let best = Infinity;
    const r = square.outer;
    for (let i = 0; i < r.length; i++) {
      const a = r[i], b = r[(i + 1) % r.length];
      best = Math.min(best, closestOnSegment(x, z, a[0], a[1], b[0], b[1]).d2);
    }
    return Math.sqrt(best);
  };
  let best = null;
  for (const b of parsed.buildings) {
    const bb = b.bounds;
    if (bb.maxX < sb.minX - 20 || bb.minX > sb.maxX + 20 || bb.maxZ < sb.minZ - 20 || bb.minZ > sb.maxZ + 20) continue;
    const s = signedArea(b.outer) > 0 ? 1 : -1;
    const edges = [];
    let total = 0;
    for (let i = 0; i < b.outer.length; i++) {
      const a = b.outer[i], c = b.outer[(i + 1) % b.outer.length];
      const L = Math.hypot(c[0] - a[0], c[1] - a[1]);
      if (L < 3) continue;
      const nx = ((c[1] - a[1]) / L) * s, nz = (-(c[0] - a[0]) / L) * s;
      const mx = (a[0] + c[0]) / 2, mz = (a[1] + c[1]) / 2;
      const tl = Math.hypot(cx - mx, cz - mz) || 1;
      if ((nx * (cx - mx) + nz * (cz - mz)) / tl < 0.6 || nearSquare(mx, mz) > 15) continue;
      edges.push({ a, c, L, nx, nz });
      total += L;
    }
    if (total > 50 && (!best || total > best.total)) best = { b, edges, total };
  }
  if (!best) return null;
  // 正面の向き: 辺の法線の長さ重み付き平均
  let nx = 0, nz = 0;
  for (const e of best.edges) {
    nx += e.nx * e.L;
    nz += e.nz * e.L;
  }
  const nl = Math.hypot(nx, nz);
  nx /= nl;
  nz /= nl;
  const dir = [nz, -nx]; // 広場から見て左から右へ（テクスチャが裏返らないように）
  const origin = best.edges[0].a;
  let t0 = Infinity, t1 = -Infinity;
  for (const e of best.edges) {
    for (const p of [e.a, e.c]) {
      const t = (p[0] - origin[0]) * dir[0] + (p[1] - origin[1]) * dir[1];
      t0 = Math.min(t0, t);
      t1 = Math.max(t1, t);
    }
  }
  return { building: best.b, origin, dir, normal: [nx, nz], t0, t1, height: CAPITOLE_HEIGHT, edges: best.edges };
}

// 壁の一部（a→c、外向きの法線 n）が正面に含まれるなら、テクスチャの横の範囲 [u0, u1] を返す。
// other: 正面の建物ではない建物の壁。正面の線から 1.5 m 以内で、正面の範囲（t0〜t1）の中なら正面に含める
// （利用者の写真: キャピトルの正面は一続き。地図では真ん中の右の一部が別の建物の外形になっている）
export function facadeSpan(f, a, c, n, other = false) {
  if (!f || n[0] * f.normal[0] + n[2] * f.normal[1] < 0.7) return null;
  const t = (p) => (p[0] - f.origin[0]) * f.dir[0] + (p[1] - f.origin[1]) * f.dir[1];
  const off = (p) => Math.abs((p[0] - f.origin[0]) * f.normal[0] + (p[1] - f.origin[1]) * f.normal[1]);
  const onFacade = other
    ? (p) => off(p) < 1.5 && t(p) > f.t0 - 0.5 && t(p) < f.t1 + 0.5
    : (p) => f.edges.some((e) => closestOnSegment(p[0], p[1], e.a[0], e.a[1], e.c[0], e.c[1]).d2 < 2.5 * 2.5);
  if (!onFacade(a) || !onFacade(c)) return null;
  const u = (p) => (t(p) - f.t0) / (f.t1 - f.t0);
  return [u(a), u(c)];
}

// レンガ造りの歴史的な建物群（IGN のデータに壁の材料がないことが多い）。中心から半径 r m の大きな建物は
// ばら色のレンガに白い石の窓枠の様式にする
const BRICK_SITES = [
  // 利用者の写真（NCM_0107・0136・0137・211104）: 背の高い 3 階（1 階 約 5 m）と屋根裏、低い勾配の寄棟屋根。
  // 逆光の写真では屋根が暗く見えるが、IGN の航空写真と写真帖 L09-240（川から見た正面）では日に焼けたオレンジの丸瓦
  { name: 'Hôtel-Dieu Saint-Jacques', lat: 43.59935, lon: 1.43655, r: 85, floor: 5.2, roof: { material: 'tile', colour: '#c07a5e' } },
  // ラ・グラーヴの病棟の屋根も、航空写真ではオレンジの丸瓦（ドームだけが緑青の銅）
  { name: 'Hôpital de La Grave', lat: 43.60095, lon: 1.43405, r: 110, roof: { material: 'tile', colour: '#c4805f' } },
];
// 石の内陣の教会（利用者の写真 NCM_0095: サン・テティエンヌ大聖堂の東の内陣はレンガではなく、風雨にさらされた灰色がかった
// ベージュの石灰岩）。建物の中心から east の向きに split m より先の壁を石の色にする（buildings.js の教会の壁）
const STONE_CHOIRS = [{ name: 'Cathédrale Saint-Étienne', lat: 43.59988, lon: 1.45046, r: 30, east: [43.59996, 1.4515], split: 1 }];
// 写真で様式が決まる建物（[緯度, 経度] の点を含む建物）。利用者の写真・ストリートビュー:
// 225056 Rue du Docteur Louis Delherm の Auchan の角の白い漆喰の集合住宅、225323 Avenue de Grande-Bretagne の白い高い集合住宅と
// 赤レンガの現代の集合住宅、210635 A620 の脇のコンクリートの格子にレンガの板の事務所、212318 Jean-Jaurès の奥の青いガラスの塔、
// NCM_0095 サン・テティエンヌの北の赤レンガの建物
const PHOTO_STYLES = [
  // アレーヌの半円の事務所（Wikimedia Commons「Tramway arènes 2018」: 銀色の金属の格子とガラスの正面）。IGN では 2 つの外形に
  // 分かれていて、東の端だけレンガの様式と瓦屋根になっていた
  // 利用者の写真 PXL_20201129（Rue de la République の窓からシャトー・ドーを見た写真）: Place Laganne の角の 3 階建ての家は、
  // クリーム色〜淡い黄色の漆喰に青灰色の板の鎧戸、1 階はレンガ（アーチの窓の店 Galerie Café）。瓦屋根はそのまま（keepRoof）
  { at: [43.598767, 1.436351], style: 'faubourg', keepRoof: true },
  { at: [43.592261, 1.418397], style: 'glass' },
  { at: [43.592243, 1.418745], style: 'glass' },
  // アレーヌのバスターミナルの南の曲がった 9 階建て（写真 Commons「Gare routière des Arènes 1・2」: 白い壁に黄色の斜めの帯）。
  // 外形が 53 点の曲線と切り欠きで、5.5 m の寄棟屋根が刃のような面になって北へ突き出していた。陸屋根に
  { at: [43.593275, 1.418515], style: 'whiteModern' },
  { at: [43.594344, 1.434192], style: 'whiteModern' },
  { at: [43.598925, 1.417837], style: 'whiteModern' },
  { at: [43.598673, 1.417451], style: 'brickGrid' },
  { at: [43.603912, 1.404937], style: 'brickGrid' },
  { at: [43.604125, 1.405007], style: 'brickGrid' },
  { at: [43.60405, 1.405277], style: 'brickGrid' },
  { at: [43.606767, 1.450911], style: 'glass' },
  { at: [43.600288, 1.451383], style: 'brickStone' },
  // Compans-Caffarelli の Boulevard de l'Embouchure の北の大きな街区（航空写真: 白い陸屋根と真ん中の駐車場の屋上。
  // 写真帖 H09-166・169: サーモン色の現代のレンガの壁に円い張り出し）。IGN の屋根の高低差 2.3 m で瓦の寄棟になっていた
  // Compans-Caffarelli の事務所街（写真帖 H08-003〜011・101・103・112・120・141・144: 青いガラスのカーテンウォールに、1 階は
  // コンクリートの柱。航空写真で白い陸屋根）。IGN の「商業・サービス」の 8 棟で、サーモン色の集合住宅の様式になっていた
  { at: [43.614753, 1.429765], style: 'glass' },
  { at: [43.613646, 1.429837], style: 'glass' },
  { at: [43.614115, 1.431020], style: 'glass' },
  { at: [43.613990, 1.430151], style: 'glass' },
  { at: [43.614060, 1.430685], style: 'glass' },
  { at: [43.614115, 1.430463], style: 'glass' },
  { at: [43.614366, 1.429903], style: 'glass' },
  { at: [43.614483, 1.429528], style: 'glass' },
  // Pont des Catalans の左岸の台の脇の、2000 年の集合住宅（写真帖 K08-302・314・315: 赤いレンガ色の壁と白い窓。八角の棟は灰色の平らな屋根）
  { at: [43.6018, 1.42891], style: 'brickModern', keepRoof: true },
  { at: [43.60144, 1.42879], style: 'brickModern', keepRoof: true },
  { at: [43.6154, 1.43332], style: 'brickGrid' },
  { at: [43.61581, 1.43294], style: 'brickGrid' },
  { at: [43.61617, 1.43345], style: 'brickGrid' },
  // Matabiau 駅（写真帖 I12-133・149・178・180）: 駅舎はクリーム色の切り石の第二帝政様式で、両端と真ん中の棟にスレートの
  // ドーム屋根、奥の深い屋根は平らに近い灰色の亜鉛と天窓（航空写真。寄棟にすると広場から大きな斜面が見えた）。ホームの上屋は淡い灰色の金属と真ん中のガラスの帯。
  // IGN の「商業・サービス」の建物で、レンガの壁と瓦屋根になっていた
  { at: [43.6118, 1.4534], style: 'haussmann', flatColour: '#8a8f94' },
  { at: [43.611476, 1.454145], style: 'modern', roof: { material: 'metal', colour: '#b5b9bc' } },
];
// 屋根の材料がデータにない名所の屋根
const SLATE_ROOFS = [{ name: 'Donjon du Capitole', lat: 43.60442, lon: 1.44478, r: 10, colour: '#5f5f61' }];
// areas: 広場など（キャピトル広場に面した建物を見つけるのに使う）
export function markBrickSites(proj, buildings, areas = []) {
  // 旧市街の中の建物（ファサードの様式の割合を変える。buildings.js の facadeStyle）
  // 左岸のサン・シプリアン（config.js の SAINT_CYPRIEN。旧市街の範囲の川沿いと、その西の Place du Ravelin のあたりまで）は
  // leftBank も立てる。ガロンヌ川より西と右岸の Amidonniers の建物は westQuarter（config.js の westQuarterTest。Patte d'Oie・
  // Arènes・Rue Saint-Bruno の家並みも漆喰が多い）
  const inOld = oldTownTest(proj), scy = saintCyprienTest(proj), west = westQuarterTest(proj);
  for (const b of buildings) {
    b.oldTown = inOld(b.inside[0], b.inside[1]);
    b.leftBank = scy(b.inside[0], b.inside[1]);
    b.westQuarter = west(b.inside[0], b.inside[1]);
  }
  for (const s of BRICK_SITES) {
    const [x, z] = proj.project(s.lat, s.lon);
    for (const b of buildings) {
      if (b.info.area > 150 && !b.fixed && Math.hypot(b.inside[0] - x, b.inside[1] - z) < s.r) {
        b.tags['building:material'] = 'brick';
        b.style = STYLE.brickStone;
        b.plainGround = true; // 1 階に店・馬車門を並べない（利用者の写真 211104: オテル・デューの 1 階は窓の並び）
        if (s.floor) b.info.floorHeight = s.floor;
        if (s.roof) {
          b.tags['roof:material'] = s.roof.material;
          b.tags['roof:colour'] = s.roof.colour;
          if (b.info.roofShape === 'flat') b.info.roofShape = 'auto';
          b.info.roofHeight = Math.max(b.info.roofHeight || 0, 3.5);
        }
      }
    }
  }
  for (const c of STONE_CHOIRS) {
    const [x, z] = proj.project(c.lat, c.lon), [ex, ez] = proj.project(...c.east);
    const l = Math.hypot(ex - x, ez - z) || 1, e = [(ex - x) / l, (ez - z) / l];
    for (const b of buildings) {
      if (b.info.isChurch && Math.hypot(b.inside[0] - x, b.inside[1] - z) < c.r) b.stoneFrom = { e, s0: x * e[0] + z * e[1] + c.split };
    }
  }
  for (const ps of PHOTO_STYLES) {
    const [x, z] = proj.project(...ps.at);
    for (const b of buildings) {
      const bb = b.bounds;
      if (bb && (x < bb.minX || x > bb.maxX || z < bb.minZ || z > bb.maxZ)) continue;
      if (!pointInRing(x, z, b.outer)) continue;
      b.style = STYLE[ps.style];
      if (ps.floor) b.info.floorHeight = ps.floor;
      if (ps.plain) b.plainGround = true;
      if (ps.roof) {
        b.tags['roof:material'] = ps.roof.material;
        b.tags['roof:colour'] = ps.roof.colour;
        if (b.info.roofShape === 'flat') b.info.roofShape = 'auto';
        b.info.roofHeight = Math.max(b.info.roofHeight || 0, 3.5);
      } else if (ps.style !== 'brickStone' && !ps.keepRoof) b.info.roofShape = 'flat'; // 現代の建物は陸屋根
      if (ps.flatColour) b.tags['roof:colour'] = ps.flatColour; // 陸屋根の色（駅舎の亜鉛の灰色など）
    }
  }
  // キャピトルの主塔（donjon）は急なスレートの屋根
  for (const s of SLATE_ROOFS) {
    const [x, z] = proj.project(s.lat, s.lon);
    for (const b of buildings) {
      if (Math.hypot(b.inside[0] - x, b.inside[1] - z) < s.r) {
        b.tags['roof:material'] = 'slate';
        b.tags['roof:colour'] = s.colour;
      }
    }
  }
  // キャピトル広場を囲む建物は、そろいのレンガ造り（1 階はアーケード）
  // 利用者の写真: 1 階がアーケードなのは西側の一続きの建物（Galerie des Arcades）だけ。北と南は 1 階が店のレンガ造り
  const square = areas.find((a) => /^Place du Capitole$/i.test(a.name || ''));
  if (square) {
    for (const b of facingSquare(square, buildings)) {
      b.tags['building:material'] = 'brick';
      b.style = b.inside[0] < square.bounds.minX + 6 ? STYLE.arcade : STYLE.brickStone;
    }
  }
}

// 広場の方を向いた 6 m 以上の壁がある建物。広場の地図の範囲は、まわりの通りを除いた石畳だけのことが多いので、
// 壁の前 4〜22 m のどこかが広場の中なら、広場に面しているとする
export function facingSquare(square, buildings) {
  const sb = square.bounds;
  const out = [];
  for (const b of buildings) {
    const bb = b.bounds;
    if (bb.maxX < sb.minX - 20 || bb.minX > sb.maxX + 20 || bb.maxZ < sb.minZ - 20 || bb.minZ > sb.maxZ + 20) continue;
    const s = signedArea(b.outer) > 0 ? 1 : -1;
    let facing = 0;
    for (let i = 0; i < b.outer.length; i++) {
      const a = b.outer[i], c = b.outer[(i + 1) % b.outer.length];
      const L = Math.hypot(c[0] - a[0], c[1] - a[1]);
      if (L < 1) continue;
      const nx = ((c[1] - a[1]) / L) * s, nz = (-(c[0] - a[0]) / L) * s;
      const mx = (a[0] + c[0]) / 2, mz = (a[1] + c[1]) / 2;
      if ([4, 10, 16, 22].some((d) => pointInPolygon(mx + nx * d, mz + nz * d, square))) facing += L;
    }
    if (facing >= 6) out.push(b);
  }
  return out;
}

// 通りの名前で決まる様式。通りの中心線から 道幅の半分 + STREET_REACH m 以内に、通りに沿った（向きの差 35° 以内）
// 長さ 4 m 以上の壁が通りの方を向いている建物（高さ 10 m 以上）に、styles から建物ごとに選んだ様式を付ける
// - 19 世紀末に切り開かれた通り（利用者の写真: Rue d'Alsace-Lorraine・Rue de Metz・Esquirol）: 砂色の切り石の
//   建物（STYLE.haussmann）と灰色の亜鉛の屋根。Alsace-Lorraine の建物は IGN でレンガとされていても写真では石
// - Rue de la République（サン・シプリアン。利用者の Street View 210954）: 8 割はクリーム色・黄土色・サーモン色の漆喰に
//   レンガの窓枠（半分ほどは灰色の板の鎧戸と 1 階の店の faubourg）、2 割はレンガの鎧戸の家
const STREET_STYLES = [
  { name: /^(Rue d'Alsace[- ]Lorraine|Rue du Languedoc)$/i, styles: [[STYLE.haussmann, 1]], slate: true },
  // Rue de Metz・Esquirol はレンガの建物も混じる（利用者の写真: Esquirol のブラッスリー、Rue Bertrand de l'Isle の角）。
  // IGN の壁の材料がレンガの建物はそのまま
  { name: /^(Rue de Metz|Place [EÉ]tienne[- ]Esquirol)$/i, styles: [[STYLE.haussmann, 1]], slate: true, keepBrick: true },
  // 利用者の写真 NCM_0096: Place Jeanne d'Arc の角の建物は黄土色の切り石のオスマン様式（通しの鉄のバルコニー・灰色のマンサード）
  { name: /^Place Jeanne[- ]d'Arc$/i, styles: [[STYLE.haussmann, 1]], slate: true },
  // Place Intérieure Saint-Cyprien と Allées Charles de Fitte（利用者の Street View 210226: 広場のまわりは白い窓枠の赤いレンガの建物。
  // 漆喰の建物はほとんどない）
  { name: /^(Place Int[ée]rieure Saint[- ]Cyprien|All[ée]es Charles de Fitte)$/i, styles: [[STYLE.brickStone, 0.6], [STYLE.brickShutters, 0.3], [STYLE.salmon, 0.1]] },
  { name: /^Rue de la R[ée]publique$/i, styles: [[STYLE.faubourg, 0.45], [STYLE.salmon, 0.2], [STYLE.ochre, 0.15], [STYLE.brickShutters, 0.2]] },
];
const STREET_REACH = 10;
const STREET_MAX_AREA = 2500; // これより大きい建物（美術館・大きな施設）は通りの様式にしない
export function markStreetStyles(buildings, roads) {
  for (const rule of STREET_STYLES) {
    const segs = [];
    for (const r of roads) {
      if (r.tunnel || r.bridge || !rule.name.test(r.name || '')) continue;
      for (let i = 0; i + 1 < r.pts.length; i++) segs.push([r.pts[i], r.pts[i + 1], r.width / 2 + STREET_REACH]);
    }
    if (!segs.length) continue;
    for (const b of buildings) {
      // 戦後の高い集合住宅（コンクリート、8 階以上で 25 m 以上）は通りの古い様式にしない（航空写真: Allées Charles de Fitte の
      // 11 階のコンクリートの集合住宅が、レンガの古い家の様式と瓦屋根で描かれていた）
      if (b.tags['building:material'] === 'concrete' || ((b.info.levels || 0) >= 8 && b.info.height >= 25)) continue;
      if (b.style === STYLE.arcade || b.info.height < 10 || b.info.isChurch || b.info.area > STREET_MAX_AREA || (rule.keepBrick && b.tags['building:material'] === 'brick') || !facesStreet(b, segs)) continue;
      let r = hash01(b.id, 24);
      b.style = rule.styles.find(([, p]) => (r -= p) < 0)?.[0] ?? rule.styles[0][0];
      if (rule.slate) {
        b.tags['roof:material'] = 'slate';
        b.tags['roof:colour'] ||= '#6c6e72';
      }
    }
  }
}

function facesStreet(b, segs) {
  const bb = b.bounds;
  const s = signedArea(b.outer) > 0 ? 1 : -1;
  for (const [p, q, reach] of segs) {
    if (Math.max(p[0], q[0]) + reach < bb.minX || Math.min(p[0], q[0]) - reach > bb.maxX || Math.max(p[1], q[1]) + reach < bb.minZ || Math.min(p[1], q[1]) - reach > bb.maxZ) continue;
    const sl = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, ux = (q[0] - p[0]) / sl, uz = (q[1] - p[1]) / sl;
    for (let i = 0; i < b.outer.length; i++) {
      const a = b.outer[i], c = b.outer[(i + 1) % b.outer.length];
      const L = Math.hypot(c[0] - a[0], c[1] - a[1]);
      if (L < 4 || Math.abs(((c[0] - a[0]) * ux + (c[1] - a[1]) * uz) / L) < 0.82) continue;
      const mx = (a[0] + c[0]) / 2, mz = (a[1] + c[1]) / 2;
      const h = closestOnSegment(mx, mz, p[0], p[1], q[0], q[1]);
      if (h.d2 > reach * reach) continue;
      const nx = ((c[1] - a[1]) / L) * s, nz = (-(c[0] - a[0]) / L) * s;
      if (nx * (h.x - mx) + nz * (h.z - mz) > 0) return true;
    }
  }
  return false;
}

// 年の分からない小さな棟（IGN が大きな建物の階段室・バルコニーの塔・張り出し・翼を別の棟に分けたもの）は、接する（壁が
// INHERIT_GAP m 以内）年の分かる建物のうち一番大きいものの年と壁の材料を引き継ぐ: 面積 INHERIT_AREA m² 未満で高さが INHERIT_H 倍
// 以上の棟と、面積 WING_AREA m² 未満で本体の 1/WING_RATIO 以下・高さが WING_H 倍以上の翼（写真帖 J08-185 Allée du Niger:
// 1998 年の 9 階建ての集合住宅のまわりの 20 ほどの棟が、年がないので 19 世紀のレンガの家並みのアーチ窓で描かれていた）。
// 様式も本体と同じにする。低い小屋・車庫や、高い建物の脇の古い小さな家はそのまま
const INHERIT_AREA = 40, INHERIT_GAP = 0.6, INHERIT_H = 0.65, WING_AREA = 250, WING_RATIO = 3, WING_H = 0.75;
export function inheritYear(buildings) {
  const dated = buildings.filter((b) => /^\d{4}/.test(String(b.tags?.start_date || '')));
  if (!dated.length) return 0;
  const near = (b, o) => {
    const ob = o.bounds, bb = b.bounds;
    if (bb.minX > ob.maxX + INHERIT_GAP || bb.maxX < ob.minX - INHERIT_GAP || bb.minZ > ob.maxZ + INHERIT_GAP || bb.maxZ < ob.minZ - INHERIT_GAP) return false;
    for (const [x, z] of b.outer) {
      for (let i = 0; i < o.outer.length; i++) {
        const a = o.outer[i], c = o.outer[(i + 1) % o.outer.length];
        if (closestOnSegment(x, z, a[0], a[1], c[0], c[1]).d2 < INHERIT_GAP * INHERIT_GAP) return true;
      }
    }
    return false;
  };
  const grid = new Grid(40);
  dated.forEach((o, i) => o.bounds && grid.insertBounds(o.bounds.minX, o.bounds.minZ, o.bounds.maxX, o.bounds.maxZ, i));
  let n = 0;
  for (const b of buildings) {
    const area = b.info?.area ?? Infinity;
    if (b.tags?.start_date || !b.bounds || !(area < WING_AREA)) continue;
    let best = null;
    const bb = b.bounds, g = INHERIT_GAP;
    grid.query(bb.minX - g, bb.minZ - g, bb.maxX + g, bb.maxZ + g, (i) => {
      const o = dated[i];
      if (o !== b && (!best || o.info.area > best.info.area) && near(b, o)) best = o;
    });
    if (!best) continue;
    const h = b.info?.height || 0, bh = best.info?.height || 0;
    if (!(area < INHERIT_AREA ? h >= INHERIT_H * bh : h >= WING_H * bh && best.info.area >= WING_RATIO * area)) continue;
    b.tags.start_date = best.tags.start_date;
    b.styleOf = best; // 様式（窓・壁の色）も本体と同じに（buildings.js の facadeStyle）
    if (best.tags['building:material'] && !b.tags['building:material']) b.tags['building:material'] = best.tags['building:material'];
    n++;
  }
  return n;
}
