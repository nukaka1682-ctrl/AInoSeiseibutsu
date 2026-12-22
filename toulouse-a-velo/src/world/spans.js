// 測った橋の本体（桁・トラス・アーチ・橋脚・塔）。寸法と橋脚の位置は spandata.js、橋面と手すりは decks.js、
// ほかの橋の本体は bridges.js の writeStructure。
//
// 橋の軸の座標で組み立てる: s = 親の線の始点からの距離、t = 橋面の真ん中からの横の位置（左が正）、y = 世界の高さ。
// 高さは、桁・トラスの上の部分は橋面の縦断面から、橋脚の下の部分は水面から決める（橋面と水面の差は場所で違う）
import * as THREE from 'three';
import { polyFrame } from './bridges.js';
import { offsets } from './ground.js';
import { triangulate } from './meshwriter.js';
import { ASHLAR } from './textures.js';

// 白っぽいレンガ模様のテクスチャ（plain、平均の明るさ約 0.85）に掛ける色
const T = (hex, k = 1) => {
  const c = new THREE.Color(hex);
  return [c.r * 1.16 * k, c.g * 1.16 * k, c.b * 1.16 * k];
};
const FLAT_UV = [0.5, 0.5]; // 模様のない面
const ASHLAR_K = 1.32; // 切石のテクスチャの明るさ（線形で平均 0.75 ほど）の分
const COL = {
  // Pont Saint-Michel: 風雨で灰色になった打ち放し（Commons の写真）
  concrete: T('#8f8c81', 0.86), web: T('#75736b', 0.86), foot: T('#7a7870', 0.86), soffit: T('#575a59', 0.86),
  // Pont Saint-Pierre: 淡い青灰の鋼（利用者の写真 NCM_0105・Commons）、茶色がかった灰色の塔、赤いレンガの台
  steel: T('#b4bcbb'), steelDark: T('#7d8686'), slab: T('#b9b4a8'), tower: T('#a89b8c'), towerPanel: T('#978a7c'), shaft: T('#9c8b7d'),
  brick: T('#8f6a5a'), plinth: T('#aaa79f'), quoin: T('#cbc6b8'), cap: T('#7f827a'),
  lamp: T('#8f9f9f'), lantern: T('#30383a'), glass: T('#b9b7aa'),
  // Pont des Catalans: 淡い石の迫石と橋脚、レンガの混じった灰色のスパンドレル、暗い持ち送り（Commons の写真）
  stone: T('#c9c3b5', 0.86), stoneB: T('#bcb6a8', 0.86), joint: T('#8d877b', 0.86), spandrel: T('#a8917f', 1.36), vault: T('#a39a8b', 0.86), bracket: T('#5b5955', 0.86), iron: T('#33433c'),
  fascia: T('#cfd0cd'), girder: T('#c6c4bd'), pier: T('#aaa79f'),
};

// 橋の軸の座標 (s, t) → 世界 [x, z]。橋面は root の線から左 extL・右 extR
export function spanFrame(road, { extL, extR }) {
  const pts = road.pts, fr = polyFrame(pts), O = offsets(pts, 1).L, c = (extL - extR) / 2;
  const at = (s, t) => {
    const [i, f] = fr.locate(s), g = 1 - f, v = t + c, p = pts[i], q = pts[i + 1];
    return [(p[0] + (O[i][0] - p[0]) * v) * g + (q[0] + (O[i + 1][0] - q[0]) * v) * f, (p[1] + (O[i][1] - p[1]) * v) * g + (q[1] + (O[i + 1][1] - q[1]) * v) * f];
  };
  return { at, U: (s) => fr.tangent(fr.locate(s)[0]), half: (extL + extR) / 2, length: fr.length };
}

// 下を向く面は、法線を上向きに替えて空の明るさ（灰色）で照らす（下向きの面は地面の照り返しの茶色だけになる）
function face(w, V, n, uv, color) {
  const k = w.nor.length;
  if (V.length === 3) w.tri(...V, n, ...uv, color);
  else w.quad(...V, n, ...uv, color);
  if (n[1] < -0.35) for (let j = k; j < w.nor.length; j += 3) w.nor[j + 1] = Math.abs(w.nor[j + 1]);
}
const flat4 = [FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV];

// (s, y) の多角形 poly を、横 t0〜t1 に押し出した立体。colors: 1 色か、辺ごとの色。ends: 両側の面も作る。
// under: 下を向く面の色。uv: 模様の大きさ [s, y]（なければ模様なし）
export function extrude(w, F, poly, t0, t1, color, { ends = true, under = null, uv = null } = {}) {
  let A = 0;
  poly.forEach((p, i) => {
    const q = poly[(i + 1) % poly.length];
    A += p[0] * q[1] - q[0] * p[1];
  });
  const sg = A >= 0 ? 1 : -1, V = (p, t) => {
    const [x, z] = F.at(p[0], t);
    return [x, p[1], z];
  };
  poly.forEach((p, i) => {
    const q = poly[(i + 1) % poly.length], ds = q[0] - p[0], dy = q[1] - p[1], l = Math.hypot(ds, dy);
    if (l < 1e-4) return;
    const [ux, uz] = F.U((p[0] + q[0]) / 2), ns = (dy * sg) / l, ny = (-ds * sg) / l;
    const m = uv ? [[t0 / uv[0], 0], [t0 / uv[0], l / uv[1]], [t1 / uv[0], l / uv[1]], [t1 / uv[0], 0]] : flat4;
    face(w, [V(p, t0), V(q, t0), V(q, t1), V(p, t1)], [ux * ns, ny, uz * ns], m, ny < -0.35 && under ? under : color);
  });
  if (!ends) return;
  const { points, indices } = triangulate(poly);
  for (const [t, k] of [[t0, -1], [t1, 1]]) {
    for (let i = 0; i < indices.length; i += 3) {
      const tri = [0, 1, 2].map((j) => points[indices[i + j]]), [ux, uz] = F.U(tri[0][0]);
      face(w, tri.map((p) => V(p, t)), [-uz * k, 0, ux * k], uv ? tri.map((p) => [(p[0] * k) / uv[0], p[1] / uv[1]]) : flat4.slice(1), color);
    }
  }
}

// 平面の形が (s, t) の多角形 A（高さ ya）から B（高さ yb）へ変わる立体の側面と上の面。A・B は同じ数の点、周回順は問わない
export function loft(w, F, A, ya, B, yb, color, { top = true, uv = null, topColor = color } = {}) {
  const V = (p, y) => {
    const [x, z] = F.at(p[0], p[1]);
    return [x, y, z];
  };
  const mean = (R) => R.reduce((m, p) => [m[0] + p[0] / R.length, m[1] + p[1] / R.length], [0, 0]), c = V(mean(A), 0);
  A.forEach((p, i) => {
    const j = (i + 1) % A.length, a = V(p, ya), b = V(A[j], ya), d = V(B[i], yb), e = V(B[j], yb), l = Math.hypot(b[0] - a[0], b[2] - a[2]);
    if (l < 1e-3) return;
    // 面の外向きの法線（下の辺 × 上への向き）
    const h = [(d[0] + e[0] - a[0] - b[0]) / 2, yb - ya, (d[2] + e[2] - a[2] - b[2]) / 2], g = [b[0] - a[0], 0, b[2] - a[2]];
    let n = [g[1] * h[2] - g[2] * h[1], g[2] * h[0] - g[0] * h[2], g[0] * h[1] - g[1] * h[0]];
    const nl = Math.hypot(...n) || 1;
    if (((a[0] + b[0]) / 2 - c[0]) * n[0] + ((a[2] + b[2]) / 2 - c[2]) * n[2] < 0) n = n.map((v) => -v);
    n = n.map((v) => v / nl);
    const m = uv ? [[0, ya / uv[1]], [l / uv[0], ya / uv[1]], [l / uv[0], yb / uv[1]], [0, yb / uv[1]]] : flat4;
    if (Math.hypot(e[0] - d[0], e[2] - d[2]) < 1e-3) face(w, [a, b, e], n, m.slice(0, 3), color);
    else face(w, [a, b, e, d], n, m, color);
  });
  if (!top) return;
  const { points, indices } = triangulate(B);
  for (let i = 0; i < indices.length; i += 3) face(w, [0, 1, 2].map((j) => V(points[indices[i + j]], yb)), [0, 1, 0], flat4.slice(1), topColor);
}
const rect = (s, t, hs, ht) => [[s - hs, t - ht], [s + hs, t - ht], [s + hs, t + ht], [s - hs, t + ht]];
const box = (w, F, s, t, hs, ht, y0, y1, color, opt) => loft(w, F, rect(s, t, hs, ht), y0, rect(s, t, hs, ht), y1, color, opt);

// 切石積みの立体。w.ashlar（切石のテクスチャの面。bridges.js）があればそこへ、なければ loft と同じ形を高さ約 h m の段に分け、
// 段ごとに色を少し変えて、段のあいだに 5 cm の暗い目地を通す（レンガ模様のテクスチャを引き延ばすと、白い太い目地の
// 丸太小屋のようになる）
function coursed(w, F, A, ya, B, yb, h, color, { top = true } = {}) {
  if (w.ashlar) return loft(w.ashlar, F, A, ya, B, yb, color.map((c) => c * ASHLAR_K), { top, uv: [ASHLAR.u, ASHLAR.v] });
  const n = Math.max(1, Math.round((yb - ya) / h)), at = (f) => [A.map((p, i) => [p[0] + (B[i][0] - p[0]) * f, p[1] + (B[i][1] - p[1]) * f]), ya + (yb - ya) * f], g = 0.05 / (yb - ya);
  for (let i = 0; i < n; i++) {
    const f = i / n + (i ? g : 0), k = 0.94 + ((i * 7 + 3) % 5) * 0.03;
    if (i) loft(w, F, ...at(i / n), ...at(f), COL.joint, { top: false });
    loft(w, F, ...at(f), ...at((i + 1) / n), color.map((c) => c * k), { top: top && i === n - 1 });
  }
}

// (s, y) の面の中の 2 点を結ぶ部材（四角い断面。h: 面の中の太さの半分、t0〜t1: 横の範囲）
function member(w, F, p, q, h, t0, t1, color, under = color) {
  const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, ns = (-(q[1] - p[1]) / l) * h, ny = ((q[0] - p[0]) / l) * h;
  extrude(w, F, [[p[0] - ns, p[1] - ny], [q[0] - ns, q[1] - ny], [q[0] + ns, q[1] + ny], [p[0] + ns, p[1] + ny]], t0, t1, color, { ends: true, under });
}

// 橋の本体。span: measureSpans の値、ext: { extL, extR }（橋面の幅）、ctx: { deck(s): 橋面の縦断面の高さ, level(s): 水面（橋脚の足元）,
// ground(s, t): 地面 }。返り値: 街灯の灯具を覚える先は w.lampHeads
export function writeSpan(w, road, ext, span, ctx) {
  const F = spanFrame(road, ext), form = span.spec.form;
  if (form === 'vlegs') writeVLegs(w, F, span, ctx);
  else if (form === 'warren') writeWarren(w, F, span, ctx);
  else if (form === 'twin') writeTwinArches(w, F, span, ctx);
  else if (form === 'girder') writeGirder(w, F, span, ctx);
}

// 位置の並び: lo〜hi を step m くらいごとに、marks は必ず通る
function stations(lo, hi, step, marks = []) {
  const n = Math.max(1, Math.round((hi - lo) / step)), all = [...Array.from({ length: n + 1 }, (_, i) => lo + ((hi - lo) * i) / n), ...marks.filter((s) => s > lo && s < hi)].sort((a, b) => a - b);
  return all.filter((s, i) => !i || s - all[i - 1] > 0.02);
}

// ---- Pont Saint-Michel: V 字の脚（béquilles）と 5 本の桁 ----
// 支点からの距離 d での、橋面から桁の下端までの深さ（橋脚の真上は浅く、脚の付け根で 2.65 m、径間の真ん中で 1.8 m）
export const vLegDepth = (d) => (d < 9.5 ? 1.54 + 0.91 * (d / 9.5) ** 2 : d < 12.7 ? 2.45 + (0.2 * (d - 9.5)) / 3.2 : 1.8 + 0.85 * Math.max(0, (32.6 - d) / 20.1) ** 2);
const RIB = 1.45, RIBS = [-10.9, -5.45, 0, 5.45, 10.9], SLAB = 0.55;
function writeVLegs(w, F, span, { deck, level, ground }) {
  const { piers, ends } = span, sup = [...ends, ...piers].sort((a, b) => a - b), a0 = Math.max(0, sup[0]), a1 = Math.min(F.length, sup[sup.length - 1]);
  const dist = (s) => Math.min(...sup.map((p) => Math.abs(s - p))), low = (s) => deck(s) - vLegDepth(dist(s));
  // 桁（リブ）と床版の下面。橋脚の間も脚の上も同じ 5 本
  const S = stations(a0, a1, 3.3, sup.flatMap((p) => [p, p - 9.5, p + 9.5, p - 12.7, p + 12.7]));
  for (let i = 0; i + 1 < S.length; i++) {
    const [p, q] = [S[i], S[i + 1]], y0 = deck(p) - SLAB, y1 = deck(q) - SLAB;
    for (const t of RIBS) extrude(w, F, [[p, low(p)], [q, low(q)], [q, y1], [p, y0]], t - RIB, t + RIB, COL.concrete, { under: COL.soffit, ends: true });
    extrude(w, F, [[p, y0], [q, y1], [q, y1 + 0.02], [p, y0 + 0.02]], -F.half + 0.02, F.half - 0.02, COL.concrete, { under: COL.soffit, ends: false });
  }
  const across = 12.35;
  const leg = (s0, sg, W) => {
    const D = deck(s0), sx = (d) => s0 + sg * d, joint = W + 3.8;
    const cut = (a, b) => [a[0] + ((b[0] - a[0]) * (joint - a[1])) / (b[1] - a[1]), joint]; // 縁の線が、すき間の下端の高さを通る点
    const I = [[sx(3.7), W + 2.95], [sx(9.5), D - 2.4]], O = [[sx(3.95), W + 2.55], [sx(11.5), D - 3]], i = cut(...I), o = cut(...O);
    // 足元は全幅の壁、上は桁ごとの脚（あいだはすき間）
    extrude(w, F, [I[0], i, o, O[0]], -across, across, COL.web, { under: COL.web });
    for (const t of RIBS) extrude(w, F, [i, I[1], [sx(12.75), D - 2.6], O[1], o], t - RIB, t + RIB, COL.concrete, { under: COL.web });
  };
  for (const s0 of piers) {
    if (s0 < -15 || s0 > F.length + 15) continue;
    const W = level(s0);
    leg(s0, 1, W);
    leg(s0, -1, W);
    // 足元: 脚のあいだがすり鉢の低い台と、水面すれすれの広い底
    const bowl = [[3.7, 2.95], [2.6, 2.2], [1.4, 1.75], [0, 1.6], [-1.4, 1.75], [-2.6, 2.2], [-3.7, 2.95]];
    extrude(w, F, [[-3.95, 2.55], [-3.7, 0.65], [3.7, 0.65], [3.95, 2.55], ...bowl].map(([d, y]) => [s0 + d, W + y]), -across, across, COL.web);
    box(w, F, s0, 0, 4.1, across + 0.4, W - 3, W + 0.65, COL.foot);
  }
  // 橋台: 川の側へ脚が 1 本、その後ろは全幅の壁。橋台の後ろの取り付けは両側が壁の盛り土
  for (const [s0, sg] of [[sup[0], 1], [sup[sup.length - 1], -1]]) {
    if (s0 < -3 || s0 > F.length + 3) continue;
    const W = level(s0), D = deck(s0);
    leg(s0, sg, W);
    extrude(w, F, [[s0, W - 2], [s0 + sg * 3.95, W - 2], [s0 + sg * 3.95, W + 2.55], [s0 + sg * 3.7, W + 2.95], [s0 + sg * 0.6, W + 3.4], [s0 + sg * 0.6, D - SLAB], [s0, D - SLAB]], -across, across, COL.web);
    approach(w, F, sg > 0 ? 0 : s0, sg > 0 ? s0 : F.length, deck, ground, COL.web);
  }
}
// 橋台の後ろ（s0〜s1）の両側の壁。下端は外側の地面の下まで
function approach(w, F, s0, s1, deck, ground, color, y = -SLAB) {
  if (s1 - s0 < 0.3) return;
  const S = stations(s0, s1, 4), t = F.half - 0.35;
  for (let i = 0; i + 1 < S.length; i++) {
    const [p, q] = [S[i], S[i + 1]];
    for (const sg of [1, -1]) {
      const g = Math.min(ground(p, sg * (t + 1.5)), ground(q, sg * (t + 1.5)), deck(p) - 1) - 0.8;
      extrude(w, F, [[p, g], [q, g], [q, deck(q) + y], [p, deck(p) + y]], sg * t - 0.02, sg * t + 0.02, color, { ends: true });
    }
  }
}

// ---- Pont Saint-Pierre: 下弦が弧の鋼のワーレントラスと、橋面の両脇の塔 ----
const TRUSS_T = 5.95, PANEL = 4.58; // トラスの面の横の位置、格間
// 橋脚からの距離 d での、橋面（車道）から下弦までの深さ
export const trussDepth = (d) => 0.9 + 2.55 * (1 - Math.min(1, d / 27.5)) ** 1.8;
const WALK = 0.78; // 歩道の面の、車道からの高さ（spandata.js の lift）
function writeWarren(w, F, span, { deck, level, ground }) {
  const { piers, ends } = span, a0 = ends[0] ?? 0, a1 = ends[ends.length - 1] ?? F.length, sup = [a0, ...piers, a1];
  const dist = (s) => Math.min(...piers.map((p) => Math.abs(s - p))), low = (s) => deck(s) - trussDepth(dist(s)), top = (s) => deck(s) + 0.22;
  for (let k = 0; k + 1 < sup.length; k++) {
    const p0 = sup[k] + (k ? 1.4 : 0.4), p1 = sup[k + 1] - (k + 2 < sup.length ? 1.4 : 0.4), n = Math.max(1, Math.round((p1 - p0) / PANEL)), at = (i) => p0 + ((p1 - p0) * i) / n;
    for (let i = 0; i < n; i++) {
      const s0 = at(i), s1 = at(i + 1), m = (s0 + s1) / 2;
      for (const sd of [1, -1]) {
        const t = sd * TRUSS_T, bar = (p, q, h, d, c = COL.steel) => member(w, F, p, q, h, t - d, t + d, c, COL.steelDark);
        bar([s0, low(s0)], [m, low(m)], 0.24, 0.24); // 太い下弦（弧）
        bar([m, low(m)], [s1, low(s1)], 0.24, 0.24);
        bar([s0, top(s0)], [s1, top(s1)], 0.17, 0.2); // 上弦（歩道の床の下）
        const d0 = low(s0) + 0.2, d1 = low(s1) + 0.2, tm = top(m) - 0.12;
        if (tm - d0 > 0.7) bar([s0 + 0.12, d0], [m - 0.1, tm], 0.1, 0.11);
        if (tm - d1 > 0.7) bar([m + 0.1, tm], [s1 - 0.12, d1], 0.1, 0.11);
        if (i && top(s0) - low(s0) > 0.6) bar([s0, low(s0)], [s0, top(s0)], 0.11, 0.12);
      }
      // 車道の床版を受ける横桁（格間の境と真ん中）
      for (const s of [s0, m]) box(w, F, s, 0, 0.13, TRUSS_T, deck(s) - 0.85, deck(s) - 0.3, COL.steelDark, { top: false });
    }
  }
  // 床版: 車道の下面と、張り出した歩道の下面（淡いコンクリート）
  const S = stations(a0, a1, 4.6), quad = (p, q, t0, t1, y) => extrude(w, F, [[p, deck(p) + y], [q, deck(q) + y], [q, deck(q) + y + 0.01], [p, deck(p) + y + 0.01]], t0, t1, COL.slab, { under: COL.soffit, ends: false });
  for (let i = 0; i + 1 < S.length; i++) {
    quad(S[i], S[i + 1], -5.4, 5.4, -0.3);
    for (const sd of [1, -1]) {
      quad(S[i], S[i + 1], sd > 0 ? 5.4 : -F.half + 0.02, sd > 0 ? F.half - 0.02 : -5.4, WALK - 0.38);
      const [p, q] = [S[i], S[i + 1]];
      extrude(w, F, [[p, deck(p) - 0.3], [q, deck(q) - 0.3], [q, deck(q) + WALK - 0.38], [p, deck(p) + WALK - 0.38]], sd * 5.4 - 0.01, sd * 5.4 + 0.01, COL.slab);
    }
  }
  // 橋脚: 低いレンガの台（上流は長く尖る）、両脇の太い胴、橋面の脇に立つ塔
  const east = F.at(piers[0] ?? 0, 1)[0] > F.at(piers[0] ?? 0, 0)[0] ? 1 : -1; // 上流（東）が左か
  const brick = { uv: [4, 4] };
  for (const s0 of piers) {
    const W = level(s0), D = deck(s0), B = W + 3, waist = D - 3.35;
    const plan = (g, up, down) => [[s0 - 2.1 - g, -8.9 * east], [s0, -(8.9 + down) * east], [s0 + 2.1 + g, -8.9 * east], [s0 + 2.1 + g, 8.9 * east], [s0, (8.9 + up) * east], [s0 - 2.1 - g, 8.9 * east]];
    loft(w, F, plan(0.25, 4.6, 2.3), W - 3, plan(0.25, 4.6, 2.3), W + 0.35, COL.plinth);
    loft(w, F, plan(0, 4.4, 2.1), W + 0.35, plan(0, 4.4, 2.1), B, COL.brick, { ...brick, topColor: COL.cap });
    // 塔のあいだの低い壁（上は石の笠が斜め）
    extrude(w, F, [[s0 - 1.1, B], [s0 + 1.1, B], [s0 + 1.1, B + 0.95], [s0, B + 1.6], [s0 - 1.1, B + 0.95]], -6, 6, COL.shaft, brick);
    for (const sd of [1, -1]) {
      const t = sd * 7.25, up = sd === east ? 4.4 : 2.1;
      // 台の尖りの上の、ピラミッド形の笠
      loft(w, F, [[s0 - 2, sd * 8.6], [s0, sd * (8.9 + up - 0.3)], [s0 + 2, sd * 8.6]], B, [[s0 - 0.3, sd * 8.55], [s0, sd * 8.75], [s0 + 0.3, sd * 8.55]], B + 1.9, COL.shaft);
      loft(w, F, rect(s0, t, 2.2, 1.6), B, rect(s0, t, 1.9, 1.3), B + 0.9, COL.shaft, { top: false });
      box(w, F, s0, t, 1.9, 1.3, B + 0.9, waist, COL.shaft, { uv: [4, 4] });
      loft(w, F, rect(s0, t, 1.9, 1.3), waist, rect(s0, sd * 7.45, 1.2, 0.82), waist + 0.25, COL.shaft, { top: false });
      tower(w, F, s0, sd * 7.45, 1.2, 0.82, waist + 0.25, D + 2.65);
    }
  }
  // 両端の橋台の上の低い柱
  for (const s0 of [a0, a1]) for (const sd of [1, -1]) if (s0 > -4 && s0 < F.length + 4) tower(w, F, s0, sd * 7.25, 0.95, 0.75, ground(s0, sd * 7.3) - 1, deck(s0) + 2.2);
  // 街灯: 橋脚から 6.5 m・20.5 m の、トラスの縦材の上（手すりの外の箱の台）
  const at = piers.flatMap((p) => [-20.5, -6.5, 6.5, 20.5].map((d) => p + d)).filter((s) => s > a0 + 3 && s < a1 - 3);
  for (const s of at) {
    for (const sd of [1, -1]) {
      const D = deck(s), t = sd * (F.half + 0.12);
      loft(w, F, rect(s, sd * 6.1, 0.12, 0.12), D - 0.55, rect(s, t, 0.34, 0.3), D + WALK - 0.45, COL.steel, { top: false }); // 持ち送り
      box(w, F, s, t, 0.34, 0.34, D + WALK - 0.45, D + WALK + 1.12, COL.steel);
      box(w, F, s, t, 0.42, 0.42, D + WALK + 1.12, D + WALK + 1.22, COL.steel);
      crownLamp(w, F, s, t, D + WALK + 1.22, D + 5.4, { color: COL.lamp, reach: 0.42, size: 0.17 });
    }
  }
  for (const s0 of [a0, a1]) for (const sd of [1, -1]) if (s0 > -4 && s0 < F.length + 4) crownLamp(w, F, s0, sd * 7.25, deck(s0) + 2.2, deck(s0) + 5.4, { color: COL.lamp, reach: 0.42, size: 0.17 });
}
// 四面に浅いくぼみ（少し暗い板）のある四角い塔
function tower(w, F, s, t, hs, ht, y0, y1, k = 0.24) {
  const V = (a, b, y) => {
    const [x, z] = F.at(s + a, t + b);
    return [x, y, z];
  };
  const [ux, uz] = F.U(s), cap = y1 - 0.22;
  for (const [a, b, n, hw] of [[1, 0, [ux, 0, uz], ht], [-1, 0, [-ux, 0, -uz], ht], [0, 1, [-uz, 0, ux], hs], [0, -1, [uz, 0, -ux], hs]]) {
    const p = (v, y) => (a ? V(a * hs, v, y) : V(v, b * ht, y)), q = (u0, u1, v0, v1, c) => face(w, [p(u0, v0), p(u1, v0), p(u1, v1), p(u0, v1)], n, [[u0 / 4, v0 / 4], [u1 / 4, v0 / 4], [u1 / 4, v1 / 4], [u0 / 4, v1 / 4]], c);
    q(-hw, -hw + k, y0, y1, COL.tower);
    q(hw - k, hw, y0, y1, COL.tower);
    q(-hw + k, hw - k, y0, y0 + 0.3, COL.tower);
    q(-hw + k, hw - k, y0 + 0.3, cap - 0.25, COL.towerPanel);
    q(-hw + k, hw - k, cap - 0.25, y1, COL.tower);
  }
  face(w, [V(-hs, -ht, y1), V(hs, -ht, y1), V(hs, ht, y1), V(-hs, ht, y1)], [0, 1, 0], flat4, COL.tower);
}

// 冠の形の街灯: 細い柱の上に、真ん中と四方の腕の先に四角い灯籠。y0: 柱の足元、y1: 真ん中の灯籠の中心
export function crownLamp(w, F, s, t, y0, y1, { color, reach = 0.7, size = 0.16, base = 0.14, arms = 4 }) {
  const slim = 0.045, neck = y1 - 0.55;
  loft(w, F, rect(s, t, base, base), y0, rect(s, t, base * 0.8, base * 0.8), y0 + 0.5, color);
  loft(w, F, rect(s, t, base * 0.55, base * 0.55), y0 + 0.5, rect(s, t, slim, slim), neck, color, { top: false });
  box(w, F, s, t, 0.09, 0.09, neck - 0.35, neck - 0.27, color);
  const lantern = (a, b, y) => {
    loft(w, F, rect(s + a, t + b, size * 0.6, size * 0.6), y - 0.2, rect(s + a, t + b, size, size), y + 0.14, COL.glass, { top: false });
    loft(w, F, rect(s + a, t + b, size * 1.15, size * 1.15), y + 0.14, rect(s + a, t + b, 0.03, 0.03), y + 0.36, COL.lantern);
  };
  box(w, F, s, t, slim, slim, neck, y1 - 0.2, color);
  lantern(0, 0, y1);
  for (let i = 0; i < arms; i++) {
    const th = (Math.PI * 2 * (i + 0.5)) / arms, a = Math.cos(th) * reach, b = Math.sin(th) * reach, y = y1 - 0.42;
    // 腕: 首から外へ斜めに上がる細い棒
    loft(w, F, rect(s + a * 0.05, t + b * 0.05, 0.03, 0.03), neck - 0.3, rect(s + a, t + b, 0.03, 0.03), y - 0.2, color, { top: false });
    lantern(a, b, y);
  }
  const [x, z] = F.at(s, t);
  (w.lampHeads ||= []).push({ x, z, y: y0, head: y1 - 0.3 });
}

// ---- Pont des Catalans: 10 m 離れた 2 列の細い石のアーチと、両側へ張り出した床版 ----
const RING = [5, 8.25]; // アーチの列の横の範囲
export function twinArchSpans(sup, deck, level) {
  // 支点（橋台・橋脚）のあいだのアーチ: 起拱線は水面の 4.8 m 上、要石の下は橋面の 2.9 m 下
  return sup.slice(1).map((s1, k) => {
    const lo = sup[k] + (k ? 3.3 : 0.5), hi = s1 - (k + 2 < sup.length ? 3.3 : 0.5), c = (lo + hi) / 2, spring = level(k ? sup[k] : s1) + 4.8;
    return { c, a: (hi - lo) / 2, spring, rise: Math.max(1, deck(c) - 2.9 - spring) };
  });
}
function writeTwinArches(w, F, span, { deck, level, ground }) {
  const sup = [span.ends[0] ?? 0, ...span.piers, span.ends[span.ends.length - 1] ?? F.length], arches = twinArchSpans(sup, deck, level);
  const ring = 1.05, wall = 1.45, tones = [0.97, 1.03, 0.94, 1.01, 0.98].map((k) => COL.stone.map((c) => c * k));
  // アーチの曲線（楕円）: th 0〜π、grow: 輪の外側
  const pt = (q, th, g = 0) => [q.c - Math.cos(th) * (q.a + g), q.spring + Math.sin(th) * (q.rise + g * 0.95)];
  const outer = (s) => {
    let y = -Infinity;
    for (const q of arches) {
      const x = Math.abs(s - q.c) / (q.a + ring);
      if (x < 1) y = Math.max(y, q.spring + (q.rise + ring * 0.95) * Math.sqrt(1 - x * x));
    }
    return y;
  };
  // 橋脚の上の小さなアーチの窓（ouïe）。R: 縁取りの外まで
  const eyes = span.piers.map((s) => ({ s, y: deck(s) - 5.95, sill: deck(s) - 7.4, r: 1.7, R: 2.15 }));
  const S = stations(sup[0], sup[sup.length - 1], 1.6, [
    ...arches.flatMap((q) => Array.from({ length: 25 }, (_, i) => pt(q, (Math.PI * i) / 24, ring)[0])),
    ...eyes.flatMap((e) => Array.from({ length: 9 }, (_, i) => e.s - Math.cos((Math.PI * i) / 8) * e.R)),
  ]);
  for (const sd of [1, -1]) {
    const t0 = sd > 0 ? RING[0] : -RING[1], t1 = sd > 0 ? RING[1] : -RING[0];
    // 壁の面 t の上の四角。uv: 模様の大きさ（なければ模様なし）、out: 壁から前へ出る量
    const quad = (t, V, color, uv, out = 0) => {
      const [ux, uz] = F.U(V[0][0]), k = t === t1 ? 1 : -1;
      if (Math.abs((V[1][0] - V[0][0]) * (V[2][1] - V[0][1]) - (V[1][1] - V[0][1]) * (V[2][0] - V[0][0])) + Math.abs((V[2][0] - V[0][0]) * (V[3][1] - V[0][1]) - (V[2][1] - V[0][1]) * (V[3][0] - V[0][0])) < 1e-4) return;
      face(w, V.map(([s, y]) => {
        const [x, z] = F.at(s, t + out * k);
        return [x, y, z];
      }), [-uz * k, 0, ux * k], uv ? V.map(([s, y]) => [(s * k) / uv[0], y / uv[1]]) : flat4, color);
    };
    // スパンドレル（レンガの混じった灰色）: 輪の外側から持ち送りの下まで。窓の所は上下に分ける
    for (let i = 0; i + 1 < S.length; i++) {
      const [p, q] = [S[i], S[i + 1]], m = (p + q) / 2, base = Math.min(...arches.map((a) => a.spring));
      const l0 = Math.max(outer(p), base), l1 = Math.max(outer(q), base), h0 = deck(p) - wall, h1 = deck(q) - wall;
      const e = eyes.find((v) => Math.abs(m - v.s) < v.R);
      const arc = (s) => e.y + Math.sqrt(Math.max(0, e.R ** 2 - (s - e.s) ** 2));
      for (const t of [t0, t1]) {
        const strip = (a, b, c, d) => {
          if (Math.max(c - b, d - a) > 0.01) quad(t, [[p, a], [q, b], [q, Math.max(b, c)], [p, Math.max(a, d)]], COL.spandrel, [4, 4]);
        };
        if (!e) strip(l0, l1, h1, h0);
        else {
          strip(l0, l1, Math.max(l1, e.sill), Math.max(l0, e.sill));
          strip(Math.max(l0, arc(p)), Math.max(l1, arc(q)), h1, h0);
        }
      }
    }
    for (const q of arches) {
      const K = 41;
      for (let j = 0; j < K; j++) {
        const a = (Math.PI * j) / K, b = (Math.PI * (j + 1)) / K, m = (a + b) / 2;
        for (const t of [t0, t1]) {
          quad(t, [pt(q, a), pt(q, b), pt(q, b, ring), pt(q, a, ring)], tones[(j * 3) % 5]);
          quad(t, [pt(q, a, ring - 0.27), pt(q, b, ring - 0.27), pt(q, b, ring - 0.2), pt(q, a, ring - 0.2)], COL.joint, null, 0.02);
          quad(t, [pt(q, a, ring - 0.2), pt(q, b, ring - 0.2), pt(q, b, ring + 0.04), pt(q, a, ring + 0.04)], COL.stone, null, 0.1); // 外側の縁の繰形
        }
        // アーチの下面
        const A = pt(q, a), B = pt(q, b), [ux, uz] = F.U(q.c), ns = Math.cos(m) / q.a, ny = -Math.sin(m) / q.rise, l = Math.hypot(ns, ny) || 1;
        const V = ([s, y], t) => {
          const [x, z] = F.at(s, t);
          return [x, y, z];
        };
        face(w, [V(A, t0), V(A, t1), V(B, t1), V(B, t0)], [(ux * ns) / l, ny / l, (uz * ns) / l], [[0, A[1] / 4], [0.8, A[1] / 4], [0.8, B[1] / 4], [0, B[1] / 4]], COL.vault);
      }
    }
    // 窓: 淡い石の縁取りと、壁を抜ける筒
    for (const e of eyes) {
      const N = 10, P = (r, i) => (i < 0 ? [e.s - r, e.sill] : i > N ? [e.s + r, e.sill] : [e.s - Math.cos((Math.PI * i) / N) * r, e.y + Math.sin((Math.PI * i) / N) * r]);
      const tube = [];
      for (let i = -1; i <= N; i++) {
        const a = P(e.r, i), b = P(e.r, i + 1), c = P(e.R, i + 1), d = P(e.R, i);
        for (const t of [t0, t1]) quad(t, [a, b, c, d], tones[(i + 6) % 5], null, 0.05);
        tube.push(a);
      }
      tube.push(P(e.r, N + 1));
      const [ux, uz] = F.U(e.s);
      tube.forEach((a, i) => {
        const b = tube[(i + 1) % tube.length], ds = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(ds, dy) || 1, n = [dy / l, -ds / l];
        const c = [e.s - (a[0] + b[0]) / 2, e.y - (a[1] + b[1]) / 2], k = n[0] * c[0] + n[1] * c[1] < 0 ? -1 : 1;
        const V = ([s, y], t) => {
          const [x, z] = F.at(s, t);
          return [x, y, z];
        };
        face(w, [V(a, t0), V(b, t0), V(b, t1), V(a, t1)], [ux * n[0] * k, n[1] * k, uz * n[0] * k], flat4, COL.vault);
      });
    }
    // 橋脚: 段々の淡い石。水面へ向かって広がる
    const tc = (t0 + t1) / 2, ht = (t1 - t0) / 2;
    for (const s0 of span.piers) {
      const W = level(s0), top = W + 4.8;
      coursed(w, F, rect(s0, tc, 3.95, ht + 0.75), W + 0.5, rect(s0, tc, 3.36, ht + 0.06), top - 0.28, 0.5, COL.stone, { top: false });
      box(w, F, s0, tc, 3.44, ht + 0.14, top - 0.28, top, COL.stoneB);
      loft(w, F, rect(s0, tc, 4.7, ht + 1.3), W - 2.5, rect(s0, tc, 4.15, ht + 0.95), W + 0.5, COL.stoneB);
    }
  }
  // 橋台（両端。Commons の写真）: 切石の壁と、両脇の角の柱。柱の上は橋面の高さの蛇腹と、欄干が止まる石の塊
  // （その先は岸壁の石の手すり壁。quays.js の cat-rd・cat-rg）
  for (const [s0, sg] of [[sup[0], -1], [sup[sup.length - 1], 1]]) {
    const D = deck(s0), g = Math.min(ground(s0, 0), level(s0) + 4) - 2, c = s0 + sg * 0.6;
    coursed(w, F, rect(c, 0, 1.15, F.half - 0.4), g, rect(c, 0, 1.15, F.half - 0.4), D - 0.42, 0.5, COL.stoneB);
    for (const sd of [1, -1]) {
      const t = sd * (F.half + 0.1);
      coursed(w, F, rect(c + sg * 0.3, t, 1.6, 0.55), g, rect(c + sg * 0.3, t, 1.6, 0.55), D - 0.5, 0.42, COL.stone, { top: false });
      loft(w, F, rect(c + sg * 0.3, t, 1.6, 0.55), D - 0.5, rect(c + sg * 0.3, t, 1.85, 0.8), D - 0.15, COL.stoneB);
      box(w, F, c + sg * 0.3, t, 1.6, 0.34, D - 0.15, D + 1.12, COL.stoneB);
    }
  }
  // 床版を受ける暗い持ち送り（外へ 3 m）と、2 列のあいだの横桁、床版の下面
  const n = Math.round((sup[sup.length - 1] - sup[0]) / 2.3);
  for (let i = 0; i <= n; i++) {
    const s = sup[0] + ((sup[sup.length - 1] - sup[0]) * i) / n, D = deck(s);
    for (const sd of [1, -1]) {
      const wallT = sd * RING[1], tip = sd * (F.half - 0.12);
      // 腕木: 壁の所で深さ 1 m、先で 0.35 m（(t, y) の台形を s 方向へ押し出す）
      const V = (a, t, y) => {
        const [x, z] = F.at(s + a, t);
        return [x, y, z];
      };
      const [ux, uz] = F.U(s), h = 0.17, y0 = D - wall, y1 = D - 0.8, yt = D - 0.42;
      for (const k of [1, -1]) face(w, [V(k * h, wallT, y0), V(k * h, tip, y1), V(k * h, tip, yt), V(k * h, wallT, yt)], [ux * k, 0, uz * k], flat4, COL.bracket);
      face(w, [V(-h, wallT, y0), V(h, wallT, y0), V(h, tip, y1), V(-h, tip, y1)], [0, -1, 0], flat4, COL.bracket);
      face(w, [V(-h, tip, y1), V(h, tip, y1), V(h, tip, yt), V(-h, tip, yt)], [-uz * sd, 0, ux * sd], flat4, COL.bracket);
    }
    if (i % 2 === 0) box(w, F, s, 0, 0.2, RING[0], D - 1.3, D - 0.42, COL.bracket, { top: false });
  }
  const K = stations(sup[0], sup[sup.length - 1], 4.6);
  for (let i = 0; i + 1 < K.length; i++) {
    const [p, q] = [K[i], K[i + 1]], y = -0.42;
    extrude(w, F, [[p, deck(p) + y], [q, deck(q) + y], [q, deck(q) + y + 0.01], [p, deck(p) + y + 0.01]], -F.half + 0.02, F.half - 0.02, COL.bracket, { ends: false });
    // 持ち送りのあいだの奥の壁
    for (const sd of [1, -1]) for (const t of RING) extrude(w, F, [[p, deck(p) - wall], [q, deck(q) - wall], [q, deck(q) + y], [p, deck(p) + y]], sd * t - 0.01, sd * t + 0.01, COL.bracket);
  }
  // 街灯: 黒に近い緑の鋳鉄の柱と冠の灯籠（歩道の縁石の上。点群の 10 対）
  const mid = (sup[0] + sup[sup.length - 1]) / 2, off = F.half - (span.spec.cycle ?? 2) - 0.15;
  for (const d of [12.5, 39, 61.5, 85.5, 104]) {
    for (const k of [1, -1]) {
      const s = mid + d * k;
      if (s < 1 || s > F.length - 1) continue;
      for (const sd of [1, -1]) crownLamp(w, F, s, sd * off, deck(s) + 0.28, deck(s) + 6.9, { color: COL.iron, reach: 0.72, size: 0.15, base: 0.2 });
    }
  }
}

// ---- 深さの一定な平らな桁（Pont Garigliano・Pont de la Croix de Pierre） ----
function writeGirder(w, F, span, { deck, level }) {
  const depth = span.spec.depth, S = stations(0, F.length, 5, [...span.piers, ...span.ends]), t = F.half - 0.12;
  for (let i = 0; i + 1 < S.length; i++) {
    const [p, q] = [S[i], S[i + 1]];
    extrude(w, F, [[p, deck(p) - depth], [q, deck(q) - depth], [q, deck(q) - 0.45], [p, deck(p) - 0.45]], -t, t, COL.girder, { under: COL.soffit });
  }
  for (const s0 of span.piers) {
    if (s0 < 1 || s0 > F.length - 1) continue;
    const W = level(s0), y = deck(s0) - depth, h = F.half - 1, plan = (g) => [[s0 - 1 - g, -h], [s0, -h - 1.7 - g], [s0 + 1 + g, -h], [s0 + 1 + g, h], [s0, h + 1.7 + g], [s0 - 1 - g, h]];
    loft(w, F, plan(0), W - 3, plan(0), y - 0.25, COL.pier);
    loft(w, F, plan(0.15), y - 0.25, plan(0.15), y, COL.pier);
  }
}
