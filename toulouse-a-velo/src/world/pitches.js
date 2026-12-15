// 競技場（テニス・サッカー・ラグビー・陸上競技場・プール・多目的コート）の面の色と白線。
// 種類は OSM の leisure（pitch・track・swimming_pool）と sport・surface。IGN BD TOPO の terrain_de_sport は
// data/ign.js の pitchTags で同じ形にそろえる。
//
// 航空写真（キャピトル広場から 3 km 以内の 112 面の平均の色と見た目）で確かめた:
//   テニス: たいてい灰緑の樹脂（ハードコート）。赤土（terre battue）と青のコートは場所で決める（PHOTO_PITCHES）
//   陸上競技場: 赤茶の樹脂のトラック（Saint-Michel・Pech-David の下など）。Stadium の南の練習場は青、
//     灰色がかった土のトラックもある
//   サッカー・ラグビー: 芝（天然・人工）に白線
//   City-stade・バスケット・ハンドボール: 灰色の舗装に白線
//   バレーボール: 砂（Île du Ramier のビーチバレー）。バスク・ペロタ: 明るいコンクリート
//   プール: 明るい水色に、白っぽい石の縁
// それまではどれも同じ緑の芝で、Saint-Michel の学校の赤いトラックと灰色のコートが芝の四角になっていた
import polygonClipping from 'polygon-clipping';
import { pointInRing } from '../geo.js';

// 写真で決める面（IGN には面の材料がない）。点を含む競技場（外周の中。穴は見ない）の面をこれにする
export const PHOTO_PITCHES = [
  // 赤土のテニスコート
  { at: [43.591046, 1.437194], surface: 'clay' }, // Île du Ramier の北
  { at: [43.590204, 1.435783], surface: 'clay' },
  { at: [43.590138, 1.436205], surface: 'clay' },
  { at: [43.616098, 1.470788], surface: 'clay' },
  { at: [43.624082, 1.422941], surface: 'clay' },
  // 青い樹脂のテニスコート・ペロタのコート
  { at: [43.612584, 1.415891], surface: 'blue' },
  { at: [43.616289, 1.47113], surface: 'blue' },
  { at: [43.580923, 1.430143], surface: 'blue' },
  { at: [43.611957, 1.479582], surface: 'blue' },
  // 陸上競技場: Stadium の南の青いトラック、灰色がかった土のトラック
  { at: [43.580732, 1.432067], surface: 'blue' },
  { at: [43.587426, 1.428357], surface: 'cinder' },
  { at: [43.62892, 1.442286], surface: 'cinder' },
];

// 面の種類: grass（芝）・hard（灰緑の樹脂）・clay（赤土）・blue（青い樹脂）・tartan（赤茶のトラック）・cinder（土のトラック）・
// asphalt（灰色の舗装）・concrete（明るいコンクリート）・sand（砂）・water（プールの水）
const SURFACE_OF = {
  clay: 'clay', tartan: 'tartan', asphalt: 'asphalt', concrete: 'concrete', acrylic: 'hard', hard: 'hard', paved: 'asphalt',
  sand: 'sand', grass: 'grass', artificial_turf: 'grass', artificial_grass: 'grass', dirt: 'cinder', compacted: 'cinder', fine_gravel: 'cinder',
};

// 線の種類: tennis・soccer・rugby・court（小さなコート: 外枠・中央線・センターサークル）・null
export function pitchKind(tags = {}, photo = null) {
  const sport = String(tags.sport || '').split(';')[0];
  let surface;
  if (tags.leisure === 'swimming_pool' || sport === 'swimming') surface = 'water';
  else if (photo) surface = photo;
  else if (SURFACE_OF[tags.surface]) surface = SURFACE_OF[tags.surface];
  else if (sport === 'athletics' || sport === 'running') surface = 'tartan';
  else if (sport === 'tennis') surface = 'hard';
  else if (/^(basketball|handball|multi|volleyball|futsal)$/.test(sport)) surface = 'asphalt';
  else if (sport === 'pelota') surface = 'concrete';
  else if (sport === 'equestrian') surface = 'sand';
  else surface = 'grass';
  let lines = null;
  const infield = sport === 'athletics' && (surface === 'tartan' || surface === 'blue' || surface === 'cinder');
  if (surface !== 'water' && surface !== 'sand' && sport !== 'athletics' && tags.leisure !== 'track') {
    if (sport === 'tennis') lines = 'tennis';
    else if (sport === 'soccer') lines = 'soccer';
    else if (sport === 'rugby') lines = 'rugby';
    else if (/^(basketball|handball|multi|futsal)$/.test(sport)) lines = 'court';
  }
  return infield ? { surface, lines, infield } : { surface, lines };
}

// 外周（ローカル座標）と、緯度経度 → ローカル座標の関数から、写真で決めた面を探す
export function photoSurfaceFor(outer, project) {
  for (const p of PHOTO_PITCHES) {
    const [x, z] = project(p.at[0], p.at[1]);
    if (pointInRing(x, z, outer)) return p.surface;
  }
  return null;
}

// ---- 向きのある外接長方形（凸包の辺ごとに試して面積が最小のもの）----
function convexHull(pts) {
  const p = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lo = [], up = [];
  for (const q of p) {
    while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], q) <= 0) lo.pop();
    lo.push(q);
  }
  for (let i = p.length - 1; i >= 0; i--) {
    const q = p[i];
    while (up.length >= 2 && cross(up[up.length - 2], up[up.length - 1], q) <= 0) up.pop();
    up.push(q);
  }
  return lo.slice(0, -1).concat(up.slice(0, -1));
}

// { c: [x, z]（中心）, u: [ux, uz]（長い辺の向き）, L（長い辺）, W（短い辺）, fill（多角形の面積 / 長方形の面積） }
export function orientedRect(ring) {
  const h = convexHull(ring);
  if (h.length < 3) return null;
  let best = null;
  for (let i = 0; i < h.length; i++) {
    const a = h[i], b = h[(i + 1) % h.length];
    const l = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (l < 1e-6) continue;
    const ux = (b[0] - a[0]) / l, uz = (b[1] - a[1]) / l;
    let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
    for (const p of h) {
      const u = p[0] * ux + p[1] * uz, v = -p[0] * uz + p[1] * ux;
      if (u < u0) u0 = u;
      if (u > u1) u1 = u;
      if (v < v0) v0 = v;
      if (v > v1) v1 = v;
    }
    const area = (u1 - u0) * (v1 - v0);
    if (!best || area < best.area) best = { area, ux, uz, u0, u1, v0, v1 };
  }
  const { ux, uz, u0, u1, v0, v1 } = best;
  const cu = (u0 + u1) / 2, cv = (v0 + v1) / 2;
  const c = [cu * ux - cv * uz, cu * uz + cv * ux];
  let ringArea = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) ringArea += ring[j][0] * ring[i][1] - ring[i][0] * ring[j][1];
  ringArea = Math.abs(ringArea) / 2;
  const du = u1 - u0, dv = v1 - v0;
  return du >= dv
    ? { c, u: [ux, uz], L: du, W: dv, fill: ringArea / best.area }
    : { c, u: [-uz, ux], L: dv, W: du, fill: ringArea / best.area };
}

// ---- 白線（ローカル座標の折れ線の一覧。閉じた線は最初の点を最後にもう一度）----
const circle = (cu, cv, r, a0 = 0, a1 = Math.PI * 2, n = 32) => {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const a = a0 + ((a1 - a0) * i) / n;
    pts.push([cu + Math.cos(a) * r, cv + Math.sin(a) * r]);
  }
  return pts;
};
const rect = (u0, v0, u1, v1) => [[u0, v0], [u1, v0], [u1, v1], [u0, v1], [u0, v0]];

// テニスコート 1 面（ダブルスの枠 23.77 × 10.97 m、シングルスの横の線、サービスライン、センターサービスライン）
function tennisCourt(cv) {
  const hu = 11.885, hv = 5.485, sv = 4.115, su = 6.4;
  return [
    rect(-hu, cv - hv, hu, cv + hv),
    [[-hu, cv - sv], [hu, cv - sv]], [[-hu, cv + sv], [hu, cv + sv]],
    [[-su, cv - sv], [-su, cv + sv]], [[su, cv - sv], [su, cv + sv]],
    [[-su, cv], [su, cv]],
  ];
}

// 長方形の中の線を u（長い辺の向き）・v の座標で作る
function linesLocal(kind, L, W) {
  if (kind === 'tennis') {
    // 1 面の囲いは約 36 × 18 m。横に並んだ何面かを 1 つの多角形にしていることが多い
    if (L < 26 || L > 44) return [];
    const n = Math.max(1, Math.round(W / 17.5));
    const step = W / n;
    if (step < 13 || step > 22) return [];
    const out = [];
    for (let k = 0; k < n; k++) out.push(...tennisCourt(-W / 2 + step * (k + 0.5)));
    return out;
  }
  if (kind === 'soccer' || kind === 'rugby') {
    if (L < 30 || W < 18) return [];
    const m = Math.min(3, L * 0.03); // 線の外の余白
    const hu = L / 2 - m, hv = W / 2 - m;
    const out = [rect(-hu, -hv, hu, hv), [[0, -hv], [0, hv]]];
    if (kind === 'soccer') {
      const s = Math.min(1, (2 * hu) / 100); // 小さな（7 人制など）グラウンドは縮める
      out.push(circle(0, 0, 9.15 * s));
      const pa = 16.5 * s, pw = Math.min(40.3 * s, 2 * hv - 2) / 2, ga = 5.5 * s, gw = Math.min(18.3 * s, 2 * hv - 4) / 2;
      for (const sg of [-1, 1]) {
        out.push([[sg * hu, -pw], [sg * (hu - pa), -pw], [sg * (hu - pa), pw], [sg * hu, pw]]);
        out.push([[sg * hu, -gw], [sg * (hu - ga), -gw], [sg * (hu - ga), gw], [sg * hu, gw]]);
        // ペナルティアーク（ペナルティマークから 9.15 m のうちエリアの外）
        const pm = hu - 11 * s, r = 9.15 * s, c = (pa - 11 * s) / r;
        if (c < 1) {
          const t = Math.acos(c);
          out.push(sg > 0 ? circle(sg * pm, 0, r, Math.PI - t, Math.PI + t, 12) : circle(sg * pm, 0, r, -t, t, 12));
        }
      }
    } else {
      // ゴールラインから 22 m の線（短いグラウンドは比例）
      const d = Math.min(22, hu * 0.44);
      out.push([[-hu + d, -hv], [-hu + d, hv]], [[hu - d, -hv], [hu - d, hv]]);
    }
    return out;
  }
  if (kind === 'court') {
    if (L < 12 || W < 7 || L > 50) return [];
    const m = Math.min(1.5, W * 0.08);
    const hu = L / 2 - m, hv = W / 2 - m;
    return [rect(-hu, -hv, hu, hv), [[0, -hv], [0, hv]], circle(0, 0, Math.min(1.8, hv * 0.4), 0, Math.PI * 2, 20)];
  }
  return [];
}

// 面の外周（ローカル座標）→ 白線の折れ線（ローカル座標）。長方形に近くない形（fill < 0.8）には引かない
export function pitchLines(kind, outer) {
  if (!kind) return [];
  const r = orientedRect(outer);
  if (!r || r.fill < 0.8) return [];
  const [ux, uz] = r.u, [cx, cz] = r.c;
  return linesLocal(kind, r.L, r.W).map((pl) => pl.map(([u, v]) => [cx + u * ux - v * uz, cz + u * uz + v * ux]));
}

// 陸上競技場のトラックの帯と内側の芝（航空写真: トラックは幅 6〜8 レーンの帯で、内側はサッカー場とその両端の芝の半円）。
// IGN の多角形はトラックの外周で、穴は中のコートだけのことが多いので、外接長方形から内側の競技場の形（直線と半円）を作り、
// 外周からそれを除いた帯をトラック、内側から穴（中のコート）を除いた所を芝にする。
// 戻り値: { band: [{ outer, holes }], infield: [{ outer, holes }], lanes: [折れ線] }（ローカル座標）。形が合わなければ null
export function trackParts(outer, holes = [], lane = 7.5) {
  const r = orientedRect(outer);
  if (!r || r.fill < 0.6 || r.L < 60 || r.W < 30) return null; // 外周は半円の端と角の欠けで長方形の 6〜9 割
  const L = r.L - 2 * lane, W = r.W - 2 * lane, R = W / 2, hs = Math.max(0, L / 2 - R);
  if (W < 15) return null;
  const [ux, uz] = r.u, [cx, cz] = r.c;
  const stadium = (rad) => {
    const pts = [];
    for (const [sx, a0] of [[hs, -Math.PI / 2], [-hs, Math.PI / 2]]) {
      for (let i = 0; i <= 16; i++) {
        const a = a0 + (Math.PI * i) / 16, u = sx + Math.cos(a) * rad, v = Math.sin(a) * rad;
        pts.push([cx + u * ux - v * uz, cz + u * uz + v * ux]);
      }
    }
    return pts;
  };
  const ring = stadium(R);
  const close = (g) => [...g, g[0]];
  // レーンの白線（1.22 m ごと。帯の幅に入るだけ）
  const lanes = [];
  for (let k = 0; (k + 0.5) * 1.22 < lane - 0.3; k++) lanes.push(close(stadium(R + k * 1.22)));
  const polys = (res) => res.map((poly) => ({ outer: poly[0].slice(0, -1), holes: poly.slice(1).map((h) => h.slice(0, -1)) }));
  try {
    const track = [close(outer), ...holes.map(close)];
    const band = polygonClipping.difference(track, [close(ring)]);
    const infield = holes.length ? polygonClipping.difference([close(ring)], ...holes.map((h) => [close(h)])) : [[close(ring)]];
    return { band: polys(band), infield: polys(infield), lanes };
  } catch {
    return null;
  }
}
