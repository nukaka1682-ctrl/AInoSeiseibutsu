// 橋面のつぎ目（計画は bridges.js の setupDecks、描くのは buildBridges から）。
//
// - 橋の端: 橋面は道に直角に切れているので、斜めの岸壁とのあいだに 5 m 落ちる三角の穴が残っていた（Pont Montaudran・
//   Pont Mendès-France・Avenue Jacques Chirac）。実物は橋面が岸壁まで続く（航空写真）。横の位置ごとに、岸壁の上の地面かほかの橋面に
//   届くまで橋面を延ばす（endReach）
// - 橋どうしが重なる所（高架の橋から島へ下りる坂の付く Pont Pierre de Coubertin の両端、Port Saint-Sauveur など）: way ごとの橋面を
//   重ねると、歩道と縁石が相手の車道を横切る。車道どうしを 1 つにまとめ、残りを歩道にし、角を弧にした 1 枚の橋面にする（zone）
// - 航空写真から輪郭をなぞった橋（deckshapes.js。運河・線路を越える橋の丸く広がった角、高架の交差点）: 橋面・歩道・縁石・欄干を
//   なぞった線どおりの 1 枚の面にする（planShapes）。上の 2 つは、なぞっていない橋だけ
// どれも terrain.js の deck（自転車の走る面・橋の縁の当たり判定）が同じ形を使う。
import * as THREE from 'three';
import polygonClipping from 'polygon-clipping';
import { closestOnSegment } from '../geo.js';
import { roadStyle } from './ground.js';
import { CELL, RED_LANE, cellUV, writePicture } from './markings.js';
import { CURB_FACE, CURB_TOP, KERB, ROAD_Y, edgeLook, paveColor, paintStrips, writeEdgeRailing } from './decks.js';

const REACH = 14; // 橋の端から延ばす長さの上限（m）
const COL = 0.5; // 橋の端を調べる横の間隔（m）
const HOLE = 0.8; // 橋の端のすぐ先の地面がこれより低い列だけ延ばす（m。それより浅い段は道の縁のなだらかな斜面）
const LEVEL = 0.45; // 地面が橋面のこれだけ下までなら、着いたとみなす（m）
const LAP = 0.3; // 着いた地面の上に重ねる長さ（m）
const SAME = 0.9; // 同じ高さの橋面とみなす差（m）
const MOUTH = 2; // なぞった橋の岸の側の辺から、岸壁の手すり壁をなくす範囲（m）
const UP = [0, 1, 0], DOWN = [0, -1, 0], FLAT_UV = [0.5, 0.5];

// ---------------------------------------------------------------- 多角形
// polygon-clipping は、ほとんど重なる辺で失敗することがある: 座標を格子に丸めてやり直す（metro/osmplan.js と同じ）
const snap = (g, q) => (typeof g[0] === 'number' ? [Math.round(g[0] / q) * q, Math.round(g[1] / q) * q] : g.map((x) => snap(x, q)));
function clip(op, a, ...rest) {
  for (const q of [0.001, 0.01, 0.05, 0.1]) {
    try {
      return polygonClipping[op](snap(a, q), ...rest.map((r) => snap(r, q)));
    } catch {
      /* 次の格子で */
    }
  }
  return op === 'intersection' ? [] : a;
}
const union = (list) => (list.length ? clip('union', ...list) : []);
const minus = (a, b) => (a.length && b.length ? clip('difference', a, b) : a);
const both = (a, b) => (a.length && b.length ? clip('intersection', a, b) : []);
const closed = (pts) => [...pts, pts[0]];
export function ringArea(r) {
  let s = 0;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) s += r[j][0] * r[i][1] - r[i][0] * r[j][1];
  return s / 2;
}
const inRing = (r, x, z) => {
  let c = false;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const [xi, zi] = r[i], [xj, zj] = r[j];
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) c = !c;
  }
  return c;
};
export const inMulti = (mp, x, z) => mp.some((p) => inRing(p[0], x, z) && !p.slice(1).some((h) => inRing(h, x, z)));
export const multiArea = (mp) => mp.reduce((s, p) => s + p.reduce((t, r, i) => t + (i ? -1 : 1) * Math.abs(ringArea(r)), 0), 0);
// 輪を開いた点の並びにし（閉じる点・ほぼ同じ点・まっすぐな所の点を除く）、向きをそろえる（面が進む向きの左: 外の輪は面積が正、穴は負）
function tidy(ring, hole, tol = 0.03) {
  let r = ring.slice(0, ring.length - 1);
  if (ringArea(r) > 0 === hole) r.reverse();
  for (let again = true; again && r.length > 3;) {
    again = false;
    for (let i = 0; i < r.length && r.length > 3; i++) {
      const a = r[(i + r.length - 1) % r.length], b = r[i], c = r[(i + 1) % r.length];
      if (Math.hypot(b[0] - c[0], b[1] - c[1]) > 0.02 && closestOnSegment(...b, ...a, ...c).d2 > tol * tol) continue;
      r.splice(i--, 1);
      again = true;
    }
  }
  return r;
}

// 面のへこんだ角（橋どうしの内側の角）を半径 R の弧に。角の両側に弧の長さだけ平らな辺がなければ、その分だけ小さい弧にする
export function fillet(mp, R) {
  const SHARP = 0.26; // これより小さい折れ（rad）は橋の曲がり
  const one = (ring, hole) => {
    const r = tidy(ring, hole), n = r.length;
    const len = r.map((p, i) => Math.hypot(r[(i + 1) % n][0] - p[0], r[(i + 1) % n][1] - p[1])), L = len.reduce((s, v) => s + v, 0), cum = [0];
    for (let i = 0; i < n; i++) cum.push(cum[i] + len[i]);
    const dir = r.map((p, i) => [(r[(i + 1) % n][0] - p[0]) / (len[i] || 1), (r[(i + 1) % n][1] - p[1]) / (len[i] || 1)]);
    const turn = r.map((_, i) => {
      const a = dir[(i + n - 1) % n], b = dir[i];
      return Math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]);
    });
    const sharp = turn.map((t, i) => [t, cum[i]]).filter(([t]) => Math.abs(t) > SHARP);
    const at = (s) => {
      const v = ((s % L) + L) % L;
      let i = 0;
      while (i + 1 < n && cum[i + 1] <= v) i++;
      return { p: [r[i][0] + dir[i][0] * (v - cum[i]), r[i][1] + dir[i][1] * (v - cum[i])], d: dir[i], i };
    };
    const out = [], cuts = [];
    for (let i = 0; i < n; i++) {
      if (!(turn[i] < -SHARP)) continue;
      const a = -turn[i];
      let T = R * Math.tan(Math.min(a, 2.6) / 2);
      for (const [t, s] of sharp) {
        const ds = Math.min((s - cum[i] + L) % L, (cum[i] - s + L) % L);
        if (ds > 1e-6) T = Math.min(T, ds * (t < 0 ? 0.48 : 0.92));
      }
      if (T / Math.tan(a / 2) < 0.8) continue;
      cuts.push({ s: cum[i], T, a });
    }
    if (!cuts.length) return closed(r);
    // 切り取らない点と、弧の点を、輪に沿った順に
    for (let i = 0; i < n; i++) if (!cuts.some((c) => Math.min((cum[i] - c.s + L) % L, (c.s - cum[i] + L) % L) <= c.T + 1e-6)) out.push([cum[i], r[i]]);
    for (const c of cuts) {
      const A = at(c.s - c.T + 1e-6), B = at(c.s + c.T - 1e-6), h = (4 / 3) * Math.tan(c.a / 4) * (c.T / Math.tan(c.a / 2)), m = Math.max(3, Math.ceil(c.a / 0.16));
      const P = [A.p, [A.p[0] + A.d[0] * h, A.p[1] + A.d[1] * h], [B.p[0] - B.d[0] * h, B.p[1] - B.d[1] * h], B.p];
      for (let j = 0; j <= m; j++) {
        const t = j / m, u = 1 - t, w = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
        out.push([c.s - c.T + (2 * c.T * j) / m, [0, 1].map((k) => w.reduce((s, v, q) => s + v * P[q][k], 0))]);
      }
    }
    return closed(out.map(([s, p]) => [((s % L) + L) % L, p]).sort((a, b) => a[0] - b[0]).map(([, p]) => p));
  };
  return mp.map((poly) => poly.map((ring, i) => one(ring, i > 0)));
}

// 輪を外（面と反対の側）へ d m 広げる（穴は縮む。消える穴は除く）
function grow(mp, d) {
  return mp.map((poly) => poly.map((ring, i) => {
    const r = tidy(ring, i > 0), n = r.length;
    const N = r.map((p, k) => {
      const q = r[(k + 1) % n], l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
      return [(q[1] - p[1]) / l, -(q[0] - p[0]) / l]; // 右 = 面の外
    });
    const o = r.map((p, k) => {
      const a = N[(k + n - 1) % n], b = N[k], mx = a[0] + b[0], mz = a[1] + b[1], l = Math.hypot(mx, mz) || 1, f = d / Math.max(0.45, (mx * a[0] + mz * a[1]) / l);
      return [p[0] + (mx / l) * f, p[1] + (mz / l) * f];
    });
    return i && !(ringArea(o) < -0.02) ? null : closed(o);
  }).filter(Boolean));
}

// 面を三角形にする
function triangles(mp) {
  const out = [];
  for (const poly of mp) {
    const V = poly.map((r) => r.slice(0, r.length - 1).map(([x, z]) => new THREE.Vector2(x, z)));
    if (V[0].length < 3) continue;
    const all = V.flat();
    for (const f of THREE.ShapeUtils.triangulateShape(V[0], V.slice(1))) out.push(f.map((i) => [all[i].x, all[i].y]));
  }
  return out;
}
const worldUV = (p) => [p[0] / 4, -p[1] / 4];
function fill(w, mp, y, color, { down = false, uv = worldUV } = {}) {
  for (const [a, b, c] of triangles(mp)) w.tri([a[0], y, a[1]], [b[0], y, b[1]], [c[0], y, c[1]], down ? DOWN : UP, uv(a), uv(b), uv(c), color);
}

// ---------------------------------------------------------------- 橋の端
// 橋 deck（terrain.decks の 1 つ）の端 e（0・1）の枠: P 端の点、u 外へ向く向き、n 左（橋の線の向きで見た左）、y 端の高さ
export function endFrame(T, deck, e) {
  const n = deck.pts.length - 1, P = e ? deck.pts[n] : deck.pts[0], Q = e ? deck.pts[n - 1] : deck.pts[1];
  const l = Math.hypot(P[0] - Q[0], P[1] - Q[1]) || 1, u = [(P[0] - Q[0]) / l, (P[1] - Q[1]) / l], sg = e ? 1 : -1;
  return { P, u, n: [-u[1] * sg, u[0] * sg], y: T.deckY(deck, e ? deck.length : 0) };
}

// 線（点 P から向き n へ、横の位置 lo〜hi）の外（向き u）に落ち込んだ所があれば、横の位置 t の列ごとに、地面かほかの橋面に届くまでの
// 長さ r と、着いた所の高さ y を調べる。yAt(t): 線の上の橋面の高さ、own(d): 数えない橋、marks: 必ず調べる位置（帯の境）、
// hole: 線のすぐ先の地面がこれより低い列だけ延ばす（m）。
// 返り値: [[{ t, r, y, side }…]…]（延ばす列の続き。r = 0 は線のまま。side: 'open' ならその横は橋の縁〔手すり〕）
export function reachRuns(T, { P, u, n }, lo, hi, { yAt, own = () => false, marks = [], hole = HOLE, cols: list = null }) {
  const level = (t, k, tol, y0) => {
    const x = P[0] + n[0] * t + u[0] * k, z = P[1] + n[1] * t + u[1] * k;
    let y = null;
    T.eachDeck(x, z, (d, s) => {
      const h = T.deckY(d, s);
      if (!own(d) && Math.abs(h - y0) < SAME && (y == null || h > y)) y = h;
    });
    T.patchGrid?.queryPoint(x, z, 0, (i) => {
      const h = own(T.patches[i].d) ? null : T.patches[i].y(x, z);
      if (h != null && Math.abs(h - y0) < SAME && (y == null || h > y)) y = h;
    });
    if (y != null) return y;
    const g = T.top(x, z);
    return g > y0 - tol && g < y0 + 2 ? g : null;
  };
  const N = Math.max(2, Math.ceil((hi - lo) / COL)), ts = Array.from({ length: N + 1 }, (_, i) => lo + ((hi - lo) * i) / N);
  for (const m of marks) if (m > lo && m < hi && !ts.some((t) => Math.abs(t - m) < 0.02)) ts.push(m);
  ts.sort((a, b) => a - b);
  const cols = ts.map((t) => {
    const q = Math.min(hi - 0.05, Math.max(lo + 0.05, t)), y0 = yAt(t); // 縁の上では、隣の橋の縁に触れる
    const g = level(q, 0.3, hole, y0);
    if (g != null) return { t, r: 0, y: y0, g };
    for (let k = 0.6; k <= REACH; k += 0.3) {
      if (level(q, k, LEVEL, y0) == null) continue;
      let a = k - 0.3, b = k; // 着いた所を細かく
      for (let i = 0; i < 4; i++) level(q, (a + b) / 2, LEVEL, y0) == null ? (a = (a + b) / 2) : (b = (a + b) / 2);
      const y = Math.min(y0 + 0.3, Math.max(y0 - LEVEL, level(q, b + LAP, LEVEL, y0) ?? level(q, b, LEVEL, y0)));
      return { t, r: b + LAP, y, g: y };
    }
    return { t, r: null };
  });
  if (list) list.push(...cols);
  const runs = [];
  for (let i = 0; i < cols.length; i++) {
    if (!(cols[i].r > 0)) continue;
    let j = i;
    while (j + 1 < cols.length && cols[j + 1].r > 0) j++;
    const run = cols.slice(i, j + 1);
    // 両隣: 地面に着いている列（r = 0）なら、そこまで斜めに。届かない列・橋の縁なら、そこで切って手すり
    if (i > 0 && cols[i - 1].r === 0) run.unshift({ ...cols[i - 1] });
    else run[0].side = 'open';
    if (j + 1 < cols.length && cols[j + 1].r === 0) run.push({ ...cols[j + 1] });
    else run[run.length - 1].side = 'open';
    if (run[run.length - 1].t - run[0].t > 0.8 && Math.max(...run.map((c) => c.r)) > 0.6) runs.push(thin(run));
    i = j;
  }
  return runs;
}
// 橋の端 e の先。extL・extR: 橋面の左右の幅。返り値: { …endFrame, runs, e, reach（いちばん長い所） } か null
export function endReach(T, deck, e, { extL, extR, marks = [] }) {
  const f = endFrame(T, deck, e), runs = reachRuns(T, f, -extR, extL, { yAt: () => f.y, own: (d) => d === deck, marks });
  return runs.length ? { ...f, runs, e, reach: Math.max(...runs.flat().map((c) => c.r)) } : null;
}
// 列の線のほぼまっすぐな所の点を減らす
function thin(run, tol = 0.12) {
  if (run.length < 3) return run;
  const a = run[0], b = run[run.length - 1];
  let k = 0, d = tol;
  for (let i = 1; i + 1 < run.length; i++) {
    const v = Math.abs(run[i].r - (a.r + ((b.r - a.r) * (run[i].t - a.t)) / (b.t - a.t || 1)));
    if (v > d) [k, d] = [i, v];
  }
  return k ? [...thin(run.slice(0, k + 1), tol).slice(0, -1), ...thin(run.slice(k), tol)] : [a, b];
}
const extAt = (x, k, t) => [x.P[0] + x.u[0] * k + x.n[0] * t, x.P[1] + x.u[1] * k + x.n[1] * t];
// 横の位置 t での長さと着いた高さ（延ばさない所は null）
export function reachAt(x, t) {
  for (const run of x.runs) {
    if (t < run[0].t - 1e-6 || t > run[run.length - 1].t + 1e-6) continue;
    let i = 0;
    while (i + 2 < run.length && t > run[i + 1].t) i++;
    const a = run[i], b = run[i + 1], g = Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t || 1)));
    return { r: a.r + (b.r - a.r) * g, y: a.y + (b.y - a.y) * g };
  }
  return null;
}
// 横の範囲 [p, q] の、延ばした橋面の輪郭
function extRings(x, p, q) {
  const out = [];
  for (const run of x.runs) {
    const a = Math.max(p, run[0].t), b = Math.min(q, run[run.length - 1].t);
    if (b - a < 0.02) continue;
    const far = [a, ...run.map((c) => c.t).filter((t) => t > a + 1e-6 && t < b - 1e-6), b].map((t) => [t, reachAt(x, t).r]);
    const r = [[a, 0], ...far.filter(([, k]) => k > 1e-3), [b, 0]].map(([t, k]) => extAt(x, k, t));
    if (r.length > 2) out.push([closed(r)]);
  }
  return out;
}

// ---------------------------------------------------------------- 計画
// groups: 近代の橋のまとまり [{ root, plan（deckPlan）, deck（terrain.decks）, rank（道の格）, corner（角の弧の半径） }…]。
// shapes: なぞった輪郭の橋（planShapes の返り値。ここで縁の高さを決め直す）
// 返り値: { ext: Map(root → [端 0, 端 1]〔重なりのない端〕), zones: [重なる所・なぞった橋…], skip: Map(root → 1 枚の面で描く横断面の
// あいだの番号の Set) }。terrain の橋（deck.shut: 先に橋面が続く端、deck.hide: なぞった面が代わりになる区間）と、面の高さの読み出し
// （terrain.setPatches）に書き込む
export function planDeckPatches(T, groups, shapes = []) {
  const ext = new Map(), skip = new Map(), zones = [], list = [];
  for (const q of shapes) {
    settleShape(T, q);
    q.id = zones.length;
    zones.push(q);
    for (const p of q.parts) (p.g.deck.hide ||= []).push([p.g.plan.S[p.k0], p.g.plan.S[p.k1 + 1]]);
  }
  const patchOf = (z) => ({ d: z.parts.find((p) => p.g.root === z.owner).g.deck, box: z.box, decks: new Set(z.parts.map((p) => p.g.deck)), y: (x, y) => (z.inside(x, y) ? z.H(x, y) : null), up: z.liftAt });
  T.setPatches(zones.map(patchOf));
  for (const g of groups) {
    const { plan, deck } = g, S = plan.S;
    g.half = Math.max(plan.extL, plan.extR);
    g.ends = [0, 1].map((e) => endReach(T, deck, e, {
      extL: plan.extL, extR: plan.extR,
      marks: plan.pairs[e ? plan.pairs.length - 1 : 0].flatMap((q) => (e ? [q.a1, q.b1] : [q.a0, q.b0])),
    }));
    const c = S.slice(0, -1).map((s, k) => plan.at((s + S[k + 1]) / 2, 0));
    g.box = [0, 1].map((i) => [Math.min(...c.map((p) => p[i]), deck.pts[0][i], deck.pts[deck.pts.length - 1][i]) - g.half - REACH, Math.max(...c.map((p) => p[i]), deck.pts[0][i], deck.pts[deck.pts.length - 1][i]) + g.half + REACH]);
  }
  const byDeck = new Map(groups.map((g) => [g.deck, g]));
  // 重なる所の点: どちらかが歩道で、どちらかが車道
  const seeds = [];
  for (const g of groups) {
    if (!groups.some((o) => o !== g && [0, 1].every((i) => o.box[i][0] < g.box[i][1] && g.box[i][0] < o.box[i][1]))) continue;
    const { plan } = g;
    for (let s = 0.4; s < plan.length; s += 1) for (let t = -plan.extR + 0.4; t < plan.extL; t += 1) {
      const [x, z] = plan.at(s, t), y = T.deckY(g.deck, s), walk = plan.liftAt(s, t) > 0;
      if (shapes.some((q) => q.inside(x, z))) continue;
      T.eachDeck(x, z, (d, hs, ht) => {
        const o = byDeck.get(d);
        if (o && o !== g && Math.abs(T.deckY(d, hs) - y) < SAME) seeds.push({ x, z, a: g, b: o, bad: walk !== o.plan.liftAt(hs, ht) > 0 });
      });
    }
  }
  for (const c of clusters(seeds, 6)) {
    if (c.filter((q) => q.bad).length < 6) continue; // 並びの続く橋どうしの継ぎ目（歩道が車道にかからない）
    const zone = planZone(T, c, [...new Set(c.flatMap((q) => [q.a, q.b]))], zones.length);
    if (zone) zones.push(zone);
  }
  for (const z of zones) for (const p of z.parts) {
    const k = skip.get(p.g.root) || new Set();
    for (let i = p.k0; i <= p.k1; i++) k.add(i);
    skip.set(p.g.root, k);
    // 重なる所にある端は、道へ出る端ではない
    for (const e of [0, 1]) if (e ? p.k1 === p.g.plan.pairs.length - 1 : p.k0 === 0) (p.g.deck.shut ||= [false, false])[e] = true;
  }
  for (const g of groups) {
    const own = g.ends.map((x, e) => (x && !g.deck.shut?.[e] ? x : null));
    if (!own.some(Boolean)) continue;
    ext.set(g.root, own);
    own.forEach((x, e) => {
      if (!x) return;
      (g.deck.shut ||= [false, false])[e] = true;
      const all = extRings(x, -g.plan.extR, g.plan.extL).flat(2), in2 = (px, pz) => [(px - x.P[0]) * x.u[0] + (pz - x.P[1]) * x.u[1], (px - x.P[0]) * x.n[0] + (pz - x.P[1]) * x.n[1]];
      list.push({
        d: g.deck, box: boxOf(all), decks: null,
        y: (px, pz) => {
          const [k, t] = in2(px, pz), q = k > -0.02 && reachAt(x, t);
          return q && k <= q.r ? extHeight(x, k, t) : null;
        },
        up: (px, pz) => g.plan.liftAt(e ? g.plan.length : 0, in2(px, pz)[1]),
      });
    });
  }
  T.setPatches(list.concat(zones.map(patchOf)));
  return { ext, zones, skip };
}
// つぎ目の面の輪郭（街の歩道・広場を止める面。streets.js の makeSoftObstacles）: [{ outer, holes, bounds }…]
export function patchAreas({ ext, zones }) {
  const list = zones.flatMap((z) => z.D).concat([...ext.values()].flat().filter(Boolean).flatMap((x) => extRings(x, -Infinity, Infinity)));
  return list.map((p) => {
    const [outer, ...holes] = p.map((r) => r.slice(0, r.length - 1)), b = boxOf(outer);
    return { outer, holes, bounds: { minX: b[0], minZ: b[1], maxX: b[2], maxZ: b[3] } };
  }).concat(zones.flatMap((z) => z.shape?.aprons || []).map((outer) => {
    // 橋のたもとの岸の車道の面（deckshapes.js の aprons）: 歩道はここにも作らない。車道の舗装は ground.js
    const b = boxOf(outer);
    return { outer, holes: [], apron: true, bounds: { minX: b[0], minZ: b[1], maxX: b[2], maxZ: b[3] } };
  }));
}
// 点 (x, z) が、高さ y のつぎ目の面の上か
export function inPatch(T, x, z, y, tol = 1) {
  let hit = false;
  T.patchGrid?.queryPoint(x, z, 0, (i) => {
    const h = hit ? null : T.patches[i].y(x, z);
    if (h != null && Math.abs(h - y) < tol) hit = true;
  });
  return hit;
}
// 橋 root の線の始点から s m の所が重なる所の中なら、その 1 枚の面の高さ（側面・桁・標示もこの高さに合わせる）。外なら null
export const zoneHeight = (zones, root) => (x, z, s) => {
  for (const q of zones) for (const { g, k0, k1 } of q.parts) if (g.root === root && s >= g.plan.S[k0] - 1e-6 && s <= g.plan.S[k1 + 1] + 1e-6) return q.H(x, z);
  return null;
};
// 橋 root の道 road の標示を消す区間（ほかの橋の車道と重なる所。格の低い橋の道は、相手の歩道の上でも）[[s0, s1]…]
export function zoneCuts(zones, root, road, pad = 1.5) {
  const out = [];
  for (const q of zones) {
    const rest = !q.main.some((p) => p.g.root === root), others = q.parts.filter((p) => p.g.root !== root);
    // なぞった橋: 車道の外と、格の高い道の車道の上（格の高い道どうしは重なる所）。脇の道は、格の高い道の線を切らない
    const hit = q.shape?.bare ? (x, z) => q.inside(x, z) : q.shape
      ? (x, z) => (q.inside(x, z) && !inMulti(q.L, x, z)) || others.some((p) => q.main.includes(p) && p.lanes.some((r) => inRing(r[0], x, z)))
      : (x, z) => others.some((p) => (rest && q.main.includes(p) ? p.foot : p.lanes).some((r) => inRing(r[0], x, z)));
    let s = 0, run = null;
    for (let i = 0; i + 1 < road.pts.length; i++) {
      const [ax, az] = road.pts[i], [bx, bz] = road.pts[i + 1], l = Math.hypot(bx - ax, bz - az), n = Math.max(1, Math.ceil(l / 0.5));
      for (let k = 0; k <= n; k++) {
        const x = ax + ((bx - ax) * k) / n, z = az + ((bz - az) * k) / n, v = s + (l * k) / n;
        if (x < q.box[0] || x > q.box[2] || z < q.box[1] || z > q.box[3] || !hit(x, z)) continue;
        if (run && v - pad <= run[1]) run[1] = v + pad;
        else out.push((run = [v - pad, v + pad]));
      }
      s += l;
    }
  }
  return out;
}
const boxOf = (pts) => [0, 1].map((i) => Math.min(...pts.map((p) => p[i]))).concat([0, 1].map((i) => Math.max(...pts.map((p) => p[i]))));

// 近い点（d m 以内）どうしの集まり
function clusters(list, d) {
  const cell = new Map(), key = (i, j) => `${i},${j}`, seen = new Set(), out = [];
  list.forEach((q) => {
    const k = key(Math.floor(q.x / d), Math.floor(q.z / d));
    (cell.get(k) || cell.set(k, []).get(k)).push(q);
  });
  for (const q of list) {
    if (seen.has(q)) continue;
    const c = [q];
    seen.add(q);
    for (let i = 0; i < c.length; i++) {
      const a = Math.floor(c[i].x / d), b = Math.floor(c[i].z / d);
      for (let da = -1; da <= 1; da++) for (let db = -1; db <= 1; db++) for (const o of cell.get(key(a + da, b + db)) || []) {
        if (seen.has(o) || Math.hypot(o.x - c[i].x, o.z - c[i].z) > d) continue;
        seen.add(o);
        c.push(o);
      }
    }
    out.push(c);
  }
  return out;
}

// 重なる所 1 つ。pts: 重なりの点、gs: 橋のまとまり
function planZone(T, pts, gs, id) {
  const corner = Math.max(...gs.map((g) => g.corner || 0)) || 4, R1 = corner + 3, pad = R1 + 2, blend = pad - 1;
  // 橋ごとに、重なりの点から pad m 以内の横断面のあいだ
  const parts = gs.map((g) => {
    const { plan } = g, { S, pairs, extL, extR } = plan;
    let k0 = Infinity, k1 = -1;
    pairs.forEach((_, k) => {
      const near = [S[k], (S[k] + S[k + 1]) / 2, S[k + 1]].some((s) => [-extR, (extL - extR) / 2, extL].some((t) => {
        const [x, z] = plan.at(s, t);
        return pts.some((q) => (q.x - x) ** 2 + (q.z - z) ** 2 < pad * pad);
      }));
      if (near) [k0, k1] = [Math.min(k0, k), Math.max(k1, k)];
    });
    return { g, k0, k1 };
  }).filter((p) => p.k1 >= p.k0);
  if (parts.length < 2) return null;
  const rings = { D: [], L: [] };
  for (const p of parts) {
    const { plan, ends } = p.g, { S, pairs, extL, extR, at } = plan;
    const right = [], left = [];
    for (let k = p.k0; k <= p.k1 + 1; k++) {
      right.push(at(S[k], -extR));
      left.push(at(S[k], extL));
    }
    p.foot = [[closed([...right, ...left.reverse()])]]; // 橋面の輪郭
    p.lanes = []; // 車道
    for (let k = p.k0; k <= p.k1; k++) for (const q of pairs[k]) if (q.type === 'lane') p.lanes.push([closed([at(S[k], q.a0), at(S[k + 1], q.a1), at(S[k + 1], q.b1), at(S[k], q.b0)])]);
    // 端の続き
    for (const e of [0, 1]) {
      const x = ends[e];
      if (!x || (e ? p.k1 !== pairs.length - 1 : p.k0 !== 0)) continue;
      (p.ends ||= [null, null])[e] = x;
      p.foot.push(...extRings(x, -extR, extL));
      for (const q of pairs[e ? pairs.length - 1 : 0]) if (q.type === 'lane') p.lanes.push(...extRings(x, e ? q.a1 : q.a0, e ? q.b1 : q.b0));
    }
    rings.D.push(...p.foot);
    rings.L.push(...p.lanes);
  }
  const D0 = union(rings.D), D = fillet(D0, corner);
  let L = both(fillet(union(rings.L), R1), D);
  // 車道のあいだに残る細い切れ端は車道に
  const scraps = minus(D, L).filter((p) => {
    const a = multiArea([p]), len = p[0].reduce((s, q, i) => s + (i ? Math.hypot(q[0] - p[0][i - 1][0], q[1] - p[0][i - 1][1]) : 0), 0);
    return a < 1.5 || a / len < 0.3;
  });
  if (scraps.length) L = union([L, ...scraps.map((p) => [p])]);
  // 高さ: いちばん格の高い橋（main）の面はそのまま。ほかの橋は、main の縁から blend m かけて自分の縦断面へ
  const top = Math.max(...gs.map((g) => g.rank)), main = parts.filter((p) => p.g.rank === top), rest = parts.filter((p) => p.g.rank < top);
  const H = (x, z) => {
    const m = surfaceOf(T, main, x, z);
    if (!rest.length || m.out <= 0) return m.y;
    const f = Math.min(1, m.out / blend), w = f * f * (3 - 2 * f), r = surfaceOf(T, rest, x, z);
    return m.y + (r.y - m.y) * w;
  };
  const owner = main.reduce((a, b) => (b.g.plan.length > a.g.plan.length ? b : a)).g, lift = owner.plan.lift.walk;
  return {
    id, parts, main, D, L, D0, H, owner: owner.root, corner,
    box: boxOf(D.flat(2)),
    inside: (x, z) => inMulti(D, x, z),
    liftAt: (x, z) => (inMulti(L, x, z) ? 0 : lift),
    lift,
  };
}

// 点 (x, z) から見た橋 part: いちばん近い線分での始点からの距離 s・横の位置 t（左が正）・橋面の高さ y・橋の帯からの距離 out（中なら 0）・
// 縁からの深さ in（平均の重み）
function partAt(T, { g, ends }, x, z) {
  const { deck, plan } = g, n = deck.pts.length - 1;
  let s0 = 0, b = null;
  for (let i = 0; i < n; i++) {
    const [ax, az] = deck.pts[i], [bx, bz] = deck.pts[i + 1], len = Math.hypot(bx - ax, bz - az) || 1, c = closestOnSegment(x, z, ax, az, bx, bz);
    if (!b || c.d2 < b.d2) b = { d2: c.d2, i, u: c.t, s: s0 + c.t * len, t: (-(x - ax) * (bz - az) + (z - az) * (bx - ax)) / len, k: ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / len, len };
    s0 += len;
  }
  let y = T.deckY(deck, b.s), over = b.i === 0 && b.u <= 0 ? -b.k : b.i === n - 1 && b.u >= 1 ? b.k - b.len : 0;
  const x1 = over > 0 && ends?.[b.u >= 1 ? 1 : 0], q = x1 && reachAt(x1, Math.min(plan.extL, Math.max(-plan.extR, b.t)));
  if (q && q.r > 0) {
    y += (q.y - y) * Math.min(1, over / q.r);
    over = Math.max(0, over - q.r);
  }
  const side = Math.max(0, b.t - plan.extL, -plan.extR - b.t);
  return { ...b, y, out: Math.hypot(side, over), in: Math.min(3, plan.extL - b.t, b.t + plan.extR, q ? 3 : Math.max(b.i === 0 && b.u <= 0 ? 0 : b.s, 0) + 0.01, q ? 3 : deck.length - b.s + 0.01) + 1e-6 };
}
// 点 (x, z) での、橋の集まり parts の面の高さ y と、いちばん近い橋の面からの距離 out（中なら 0）。何枚かに重なる所は、縁からの深さの
// 重みの平均（縁を越えても段ができない）
function surfaceOf(T, parts, x, z) {
  let sy = 0, sw = 0, best = null;
  for (const p of parts) {
    const b = partAt(T, p, x, z);
    if (b.out <= 1e-9) {
      sy += b.y * b.in;
      sw += b.in;
    } else if (!best || b.out < best.out) best = b;
  }
  return sw > 0 ? { y: sy / sw, out: 0 } : best;
}

// ---------------------------------------------------------------- なぞった輪郭の橋（deckshapes.js）
const TAIL = 12; // 輪郭の外へはみ出した道の線の続きを、車道だけ足す長さの上限（m）
const BLEND = 9; // 岸の側の辺から、地面の高さを橋面の縦断面になじませる長さ（m）
const REFINE = 15; // 縁石の線を岸の上へ延ばす長さ（m）
const last = (l) => l[l.length - 1];
const mix2 = (a, b, f) => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
const smooth = (f) => (f <= 0 ? 0 : f >= 1 ? 1 : f * f * (3 - 2 * f));

// 折れ線 line の端 e（0 始め・1 終わり）を、橋の続く横断面 seam の線で切り、角 corners(seam) の近い方へ寄せる（なぞった線と橋の幅の
// 違いの 4 倍、5〜12 m かけて）。横断面を横切らない線はそのまま
export function joinSeam(line, e, seams, corners) {
  const l = e ? line : [...line].reverse();
  for (const m of seams) {
    const f = (p) => (p[0] - m.P[0]) * m.o[0] + (p[1] - m.P[1]) * m.o[1];
    let i = 0;
    while (i + 1 < l.length && !(f(l[i]) <= 0 && f(l[i + 1]) > 0)) i++;
    if (i + 1 >= l.length && !(f(last(l)) > -6 && f(last(l)) <= 0)) continue;
    const x = i + 1 < l.length ? mix2(l[i], l[i + 1], f(l[i]) / (f(l[i]) - f(l[i + 1]))) : last(l);
    const c = corners(m).reduce((a, b) => (Math.hypot(b[0] - x[0], b[1] - x[1]) < Math.hypot(a[0] - x[0], a[1] - x[1]) ? b : a)), off = Math.hypot(c[0] - x[0], c[1] - x[1]);
    if (off > 6) continue;
    const cut = [...l.slice(0, i + 1), ...(i + 1 < l.length ? [x] : [])];
    for (let left = Math.min(12, Math.max(5, off * 4)); cut.length > 1;) {
      const a = cut[cut.length - 2], b = cut.pop(), d = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (d > left) {
        cut.push(mix2(b, a, left / d));
        break;
      }
      left -= d;
    }
    cut.push(c);
    return e ? cut : cut.reverse();
  }
  return line;
}

// なぞった輪郭 shapes（deckshapes.js の projectShapes）ごとに、かかる橋（parts）・橋面 D・車道 L・高さ H を決める。
// 高さと、岸に届くまで延ばす長さは、地面を下げたあとに settleShape で決め直す（ここでは仮の値）
export function planShapes(T, groups, shapes) {
  const out = [];
  for (const s of shapes) {
    const D0 = s.rims.flat(), box = boxOf(D0);
    if (!(ringArea(D0) > 20) || s.kerbs.length !== s.rims.length) continue;
    const parts = [];
    for (const g of groups) {
      const { plan, deck } = g, b = boxOf(deck.pts);
      if (b[0] > box[2] || b[2] < box[0] || b[1] > box[3] || b[3] < box[1]) continue;
      const inn = plan.pairs.map((_, k) => inRing(D0, ...plan.at((plan.S[k] + plan.S[k + 1]) / 2, 0))), k0 = inn.indexOf(true), k1 = inn.lastIndexOf(true);
      if (k0 >= 0 && plan.S[k1 + 1] - plan.S[k0] > 1) parts.push({ g, k0, k1, y: T.deckY(deck, (plan.S[k0] + plan.S[k1 + 1]) / 2) });
    }
    const ys = parts.map((p) => p.y).sort((a, b) => a - b), mid = ys[ys.length >> 1], use = parts.filter((p) => Math.abs(p.y - mid) < 2.5);
    if (use.length) out.push(planShape(T, s, use));
  }
  return out;
}
function planShape(T, s, parts) {
  const c = [0, 1].map((i) => s.rims.flat().reduce((v, p) => v + p[i], 0) / s.rims.flat().length);
  // 橋がまだ先へ続く所: いちばん近い横断面で切る
  const seams = (s.cuts || []).map((q) => {
    let best = null;
    for (const p of parts) p.g.plan.S.forEach((v, k) => {
      const { at, extL, extR } = p.g.plan, m = at(v, (extL - extR) / 2), d = Math.hypot(m[0] - q[0], m[1] - q[1]);
      if (!best || d < best.d) best = { d, p, k };
    });
    const { p, k } = best, { S, at, extL, extR, pairs } = p.g.plan, P = at(S[k], -extR), Q = at(S[k], extL), l = Math.hypot(Q[0] - P[0], Q[1] - P[1]) || 1;
    let o = [(Q[1] - P[1]) / l, -(Q[0] - P[0]) / l]; // 進む向き（左が Q）
    const fwd = (P[0] - c[0]) * o[0] + (P[1] - c[1]) * o[1] > 0;
    if (!fwd) o = [-o[0], -o[1]];
    if (fwd) p.k1 = k - 1;
    else p.k0 = k;
    (p.cut ||= [false, false])[fwd ? 1 : 0] = true;
    const strips = (pairs[fwd ? k : k - 1] || pairs[fwd ? k - 1 : k]).filter((t) => t.type === 'lane'), hi = fwd ? k < pairs.length : k === 0;
    const ab = strips.flatMap((t) => (hi ? [t.a0, t.b0] : [t.a1, t.b1]));
    return { P, Q, o, a: at(S[k], Math.min(...ab)), b: at(S[k], Math.max(...ab)) };
  });
  const fit = (list, corners) => list.map((l) => joinSeam(joinSeam(l, 0, seams, corners), 1, seams, corners));
  const rims = fit(s.rims, (m) => [m.P, m.Q]), kerbs = fit(s.kerbs, (m) => [m.a, m.b]);
  const atSeam = (p) => seams.some((m) => [m.P, m.Q, m.a, m.b].some((q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 0.05));
  // 岸の側の辺（欄干の線の終わりから次の線の始まり）
  const edges = [];
  rims.forEach((l, i) => {
    const a = last(l), b = rims[(i + 1) % rims.length][0], L = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (L < 0.5 || (atSeam(a) && atSeam(b))) return;
    const v = [(b[0] - a[0]) / L, (b[1] - a[1]) / L];
    edges.push({ P: a, n: v, u: [v[1], -v[0]], L });
  });
  // 輪郭の外へはみ出した道の線の続き（車道だけ）
  const tails = [];
  for (const p of parts) {
    const { S, pairs, at } = p.g.plan, n = pairs.length;
    const add = (k) => pairs[k].filter((q) => q.type === 'lane').forEach((q) => tails.push([closed([at(S[k], q.a0), at(S[k + 1], q.a1), at(S[k + 1], q.b1), at(S[k], q.b0)])]));
    if (!p.cut?.[0] && S[p.k0] <= TAIL) for (; p.k0 > 0;) add(--p.k0);
    if (!p.cut?.[1] && S[n] - S[p.k1 + 1] <= TAIL) for (; p.k1 < n - 1;) add(++p.k1);
    for (const k of [p.k0, p.k1]) add(k); // 端の横断面は輪郭の線と斜めに交わる
    p.full = p.k0 === 0 && p.k1 === n - 1;
    p.foot = [];
    p.lanes = [];
    for (let k = p.k0; k <= p.k1; k++) for (const q of pairs[k]) if (q.type === 'lane') p.lanes.push([closed([at(S[k], q.a0), at(S[k + 1], q.a1), at(S[k + 1], q.b1), at(S[k], q.b0)])]);
  }
  const top = Math.max(...parts.map((p) => p.g.rank)), main = parts.filter((p) => p.g.rank === top), owner = main.reduce((a, b) => (b.g.plan.length > a.g.plan.length ? b : a)).g;
  const q = { shape: s, parts, main, owner: owner.root, lift: owner.plan.lift.walk, corner: 0, seams, rims, kerbs, edges, tails: tails.length ? union(tails) : [] };
  // 縦断面の高さ: 橋の帯からの距離の重みの平均
  q.H0 = (x, z) => {
    let sy = 0, sw = 0;
    for (const p of parts) {
      const b = partAt(T, p, x, z), w = 1 / (b.out * b.out + 4) ** 2;
      sy += b.y * w;
      sw += w;
    }
    return sy / sw;
  };
  settleShape(T, q);
  return q;
}
// なぞった橋の、岸の側の辺を地面に着くまで延ばし、面（D・L）と高さ H を決める
function settleShape(T, q) {
  const own = new Set(q.parts.map((p) => p.g.deck)), tongues = [];
  for (const e of q.edges) {
    const cols = [], yAt = (t) => q.H0(e.P[0] + e.n[0] * t, e.P[1] + e.n[1] * t), runs = reachRuns(T, e, 0, e.L, { yAt, own: (d) => own.has(d), hole: 1.3, cols });
    for (const run of runs) {
      const far = run.filter((c) => c.r > 1e-3).map((c) => extAt(e, c.r, c.t)), near = [extAt(e, -0.05, last(run).t), extAt(e, -0.05, run[0].t)];
      if (far.length > 1) tongues.push([closed([...near, ...far])]);
    }
    // 着いた所の線と、そこでの地面と縦断面の差（前後 1.5 m でならす。届かない所は近くの値）
    const c = cols.map((v) => (v.r == null ? null : Math.max(-1.5, Math.min(1.5, v.g - yAt(v.t))))), known = c.map((v, i) => i).filter((i) => c[i] != null);
    e.line = cols.map((v) => extAt(e, v.r || 0, v.t));
    e.dy = known.length ? c.map((_, i) => {
      const near = known.filter((k) => Math.abs(k - i) <= 3), use = near.length ? near : [known.reduce((a, b) => (Math.abs(b - i) < Math.abs(a - i) ? b : a))];
      return use.reduce((s, k) => s + c[k], 0) / use.length;
    }) : null;
  }
  q.D1 = union([[closed(q.rims.flat())]]);
  const D = union([q.D1, ...tongues, ...(q.tails.length ? [q.tails] : [])]);
  q.D = D.map((p) => p.filter((r, i) => !i || Math.abs(ringArea(r)) > 0.5)).filter((p) => Math.abs(ringArea(p[0])) > 0.5);
  // 歩道: 縁石の線と欄干の線のあいだ。岸の側では、縁石の線はその向きへ、欄干の線は岸の側の辺に直角に延ばす（延ばした所も歩道に）。
  // 橋の続く横断面では、そのすぐ先まで
  const far = (l, e) => {
    const a = e ? last(l) : l[0], b = e ? l[l.length - 2] : l[1], d = Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, m = q.seams.find((v) => [v.a, v.b].some((p) => Math.hypot(p[0] - a[0], p[1] - a[1]) < 0.05));
    return m ? [a[0] + m.o[0] * 0.5, a[1] + m.o[1] * 0.5] : [a[0] + ((a[0] - b[0]) / d) * REFINE, a[1] + ((a[1] - b[1]) / d) * REFINE];
  };
  const walks = q.rims.map((r, i) => {
    const o = shift(r, 0.6), end = (p, w) => {
      const m = q.seams.find((v) => [v.P, v.Q].some((c) => Math.hypot(p[0] - c[0], p[1] - c[1]) < 0.05));
      if (m) return [w[0] + m.o[0] * 0.5, w[1] + m.o[1] * 0.5];
      const e = q.edges.find((v) => [v.P, extAt(v, 0, v.L)].some((c) => Math.hypot(p[0] - c[0], p[1] - c[1]) < 0.05));
      return e ? [w[0] + e.u[0] * REFINE, w[1] + e.u[1] * REFINE] : w;
    };
    return [closed([far(q.kerbs[i], 0), ...q.kerbs[i], far(q.kerbs[i], 1), end(last(r), last(o)), ...o.reverse(), end(r[0], last(o))])];
  });
  q.isles = (q.shape.islands || []).map((v) => ({ pave: v.pave, area: both([[closed(v.ring)]], q.D) }));
  let L = minus(q.D, union(walks));
  for (const v of q.isles) L = minus(L, v.area);
  const scraps = minus(q.D, L).filter((p) => multiArea([p]) < 0.6);
  q.L = scraps.length ? union([L, ...scraps.map((p) => [p])]) : L;
  const span = Math.min(BLEND, 0.4 * Math.max(...q.parts.map((p) => p.g.plan.length), 12));
  q.H = (x, z) => {
    let sum = 0, sw = 0;
    for (const e of q.edges) {
      if (!e.dy) continue;
      let d2 = span * span, v = null;
      for (let i = 0; i + 1 < e.line.length; i++) {
        const c = closestOnSegment(x, z, ...e.line[i], ...e.line[i + 1]);
        if (c.d2 < d2) [d2, v] = [c.d2, e.dy[i] + (e.dy[i + 1] - e.dy[i]) * c.t];
      }
      if (v == null) continue;
      const w = smooth(1 - Math.sqrt(d2) / span);
      sum += v * w;
      sw += w;
    }
    return q.H0(x, z) + sum / Math.max(1, sw);
  };
  q.box = boxOf(q.D.flat(2));
  q.inside = (x, z) => x >= q.box[0] && x <= q.box[2] && z >= q.box[1] && z <= q.box[3] && inMulti(q.D, x, z);
  q.liftAt = (x, z) => (inMulti(q.L, x, z) ? 0 : q.lift);
}
// なぞった橋の下の地面の上限（橋面から下へのすき間。岸の側の辺から 1.5 m までは下げない）。面の外は null
export function shapeFloor(q, x, z) {
  if (x < q.box[0] || x > q.box[2] || z < q.box[1] || z > q.box[3] || !inMulti(q.D1, x, z)) return null;
  const e = Math.min(...q.edges.map((v) => Math.sqrt(closestOnSegment(x, z, ...v.P, v.P[0] + v.n[0] * v.L, v.P[1] + v.n[1] * v.L).d2)));
  return e < 1.5 ? null : q.H(x, z) - (0.25 + 0.65 * Math.min(1, (e - 1.5) / 6));
}

// ---------------------------------------------------------------- 描く
// 輪に沿った辺を 1 m 以下の短い線に: { a, b, n: 面の外へ向く向き }
function pieces(mp, step = 1) {
  return mp.map((poly) => poly.map((ring, h) => {
    const r = tidy(ring, h > 0), out = [];
    r.forEach((p, i) => {
      const q = r[(i + 1) % r.length], l = Math.hypot(q[0] - p[0], q[1] - p[1]), n = Math.max(1, Math.ceil(l / step)), nn = [(q[1] - p[1]) / (l || 1), -(q[0] - p[0]) / (l || 1)];
      for (let k = 0; k < n; k++) out.push({ a: [p[0] + ((q[0] - p[0]) * k) / n, p[1] + ((q[1] - p[1]) * k) / n], b: [p[0] + ((q[0] - p[0]) * (k + 1)) / n, p[1] + ((q[1] - p[1]) * (k + 1)) / n], n: nn });
    });
    return out;
  })).flat();
}
// 続く線（輪）のうち、key の値が同じ（null は除く）所をつなげた折れ線 [{ key, pts: [[x, z]…], loop }…]
function runsOf(ring, key) {
  const K = ring.map(key), n = ring.length, out = [];
  let start = K.findIndex((k, i) => k !== K[(i + n - 1) % n]);
  const loop = start < 0;
  if (loop) {
    if (K[0] == null) return out;
    start = 0;
  }
  for (let i = 0; i < n;) {
    const k = K[(start + i) % n], pts = [ring[(start + i) % n].a];
    let j = i;
    while (j < n && K[(start + j) % n] === k) pts.push(ring[(start + j++) % n].b);
    if (k != null) out.push({ key: k, pts, loop });
    i = j;
  }
  return out;
}
// 折れ線を右（面の外）へ d m ずらす
function shift(pts, d, loop = false) {
  const n = pts.length, N = [];
  for (let i = 0; i + 1 < n; i++) {
    const l = Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) || 1;
    N.push([(pts[i + 1][1] - pts[i][1]) / l, -(pts[i + 1][0] - pts[i][0]) / l]);
  }
  return pts.map((p, i) => {
    const a = N[i - 1] || (loop ? N[N.length - 1] : N[0]), b = N[i] || (loop ? N[0] : N[N.length - 1]), mx = a[0] + b[0], mz = a[1] + b[1], l = Math.hypot(mx, mz) || 1, f = d / Math.max(0.45, (mx * a[0] + mz * a[1]) / l);
    return [p[0] + (mx / l) * f, p[1] + (mz / l) * f];
  });
}
// 折れ線に沿った縦の面（面の外を向く。sg = −1 なら内を向く）
function wallAlong(w, pts, y0, y1, sg, color, flat) {
  let s = 0;
  for (let i = 0; i + 1 < pts.length; i++) {
    const a = pts[i], b = pts[i + 1], l = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (l < 1e-4) continue;
    const n = [((b[1] - a[1]) / l) * sg, 0, (-(b[0] - a[0]) / l) * sg], uv = (v, y) => (flat ? FLAT_UV : [v / 4, y / 4]);
    w.quad([a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y1, b[1]], [a[0], y1, a[1]], n, uv(s, y0), uv(s + l, y0), uv(s + l, y1), uv(s, y1), color);
    s += l;
  }
}
// 橋の縁（側面・低い縁・手すり）。pts: 縁の線（面の外が右）
export function writeRim(body, pts, look, { cornice, top, loop = false, bottom = null }) {
  const E = edgeLook(look), hi = top + E.lip, i32 = shift(pts, -0.32, loop);
  wallAlong(body, pts, bottom ?? cornice, hi, 1, E.edge, E.flat);
  wallAlong(body, i32, top, hi, -1, E.edge, E.flat);
  for (let i = 0; i + 1 < pts.length; i++) body.quad([pts[i][0], hi, pts[i][1]], [pts[i + 1][0], hi, pts[i + 1][1]], [i32[i + 1][0], hi, i32[i + 1][1]], [i32[i][0], hi, i32[i][1]], UP, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, E.cap);
  if (pts.reduce((s, p, i) => s + (i ? Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) : 0), 0) > 0.8) writeEdgeRailing(body, shift(pts, -0.16, loop).map(([x, z]) => [x, z, hi]), look.rail);
}

// 橋の端から岸壁まで延ばした橋面。x: endReach、plan: 橋面の割り付け、w: { deck, pave, body }（高さの写し方 map は呼ぶ側で extMap に）
export function writeDeckExt({ deck, pave, body }, plan, x, look, { cornice = -0.9, bottom = cornice, soffit } = {}) {
  const strips = plan.pairs[x.e ? plan.pairs.length - 1 : 0].map((q) => {
    const a = x.e ? q.a1 : q.a0, b = x.e ? q.b1 : q.b0;
    return { ...q, a0: a, a1: a, b0: b, b1: b, ...(q.rails && { rails: q.rails.map((r) => [r[x.e], r[x.e]]) }) };
  });
  paintStrips(strips, plan.lift, look, { deck, pave }, {
    quad: (w, p, q, _p1, _q1, y, color) => fill(w, extRings(x, p, q), y, color),
    face: (w, t, _t1, y0, y1, sg, color) => {
      const r = reachAt(x, t)?.r;
      if (!(r > 0.05)) return;
      const a = extAt(x, 0, t), b = extAt(x, r, t), n = [x.n[0] * sg, 0, x.n[1] * sg];
      w.quad([a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y1, b[1]], [a[0], y1, a[1]], n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
    },
  });
  if (soffit) fill(body, extRings(x, -plan.extR, plan.extL), bottom, soffit, { down: true, uv: () => FLAT_UV });
  // 横の縁（橋の縁の続き・届かなかった列との境）に側面と手すり
  for (const run of x.runs) {
    for (const [c, sg] of [[run[0], -1], [run[run.length - 1], 1]]) {
      if (c.side !== 'open' || !(c.r > 0.3)) continue;
      const a = extAt(x, 0, c.t), b = extAt(x, Math.max(0.3, c.r - LAP), c.t), left = sg > 0 === (x.e === 1); // 外へ向かって右が縁の外か
      writeRim(body, left ? [b, a] : [a, b], look, { cornice, top: ROAD_Y + plan.lift.walk, bottom });
    }
  }
}
// 延ばした橋面の高さの写し方（y: 橋面からの高さ → 世界の高さ）
export const extMap = (x) => (px, y, pz) => {
  const dx = px - x.P[0], dz = pz - x.P[1], k = dx * x.u[0] + dz * x.u[1], t = dx * x.n[0] + dz * x.n[1];
  return extHeight(x, k, t) + y;
};
// 端から k m 外、横 t の、延ばした橋面の高さ
export function extHeight(x, k, t) {
  const lo = x.runs[0][0].t, hi = x.runs[x.runs.length - 1], q = reachAt(x, Math.min(hi[hi.length - 1].t, Math.max(lo, t)));
  return q && q.r > 0.05 ? x.y + (q.y - x.y) * Math.min(1, Math.max(0, k / q.r)) : x.y;
}

// 重なる所・なぞった橋 zone の 1 枚の橋面。lookOf(root): 橋の見え方（deckLook）、open(x, z, y): その先に道か橋面が続くか、
// bottom: 側面と下面の深さ（なぞった橋）
export function writeDeckZone({ deck, pave, body }, zone, lookOf, { cornice = -0.9, bottom = cornice, open = () => false, soffit } = {}) {
  const { D, L, D0, parts, owner, lift, shape } = zone, base = lookOf(owner), walkY = ROAD_Y + lift;
  const look = shape ? { ...base, ...(shape.pave && { pave: shape.pave }), ...(shape.rail && { rail: shape.rail }) } : base;
  const own = parts.find((p) => p.g.root === owner).g, lane = own.plan.pairs.flat().find((q) => q.type === 'lane');
  fill(deck, L, ROAD_Y, lane ? roadStyle(lane.m).color : [1, 1, 1]);
  const L1 = grow(L, KERB), walk = minus(D, L1);
  fill(pave, minus(both(L1, D), L), walkY, CURB_TOP);
  // 歩道の色は、いちばん近い橋の見え方（車道の中の島は、島ごとの色）
  for (const p of walk) {
    const isle = (zone.isles || []).find((v) => v.area.length && inMulti(v.area, ...inPoint(p)));
    fill(pave, [p], walkY, paveColor(isle ? { pave: isle.pave } : look));
  }
  for (const ring of pieces(L)) {
    for (const r of runsOf(ring, ({ a, b, n }) => (inMulti(D, (a[0] + b[0]) / 2 + n[0] * 0.1, (a[1] + b[1]) / 2 + n[1] * 0.1) ? 1 : null))) wallAlong(pave, r.pts, ROAD_Y - 0.02, walkY, -1, CURB_FACE, true);
  }
  if (shape) {
    // 縁: なぞった欄干の線と、面の縁のうち岸に届かなかった所
    for (const l of zone.rims) writeRim(body, l, look, { cornice, top: walkY, bottom });
    const onRim = (x, z) => zone.rims.some((l) => l.some((p, i) => i && closestOnSegment(x, z, ...l[i - 1], ...p).d2 < 0.04));
    for (const ring of pieces(D)) {
      const key = ({ a, b, n }) => {
        const x = (a[0] + b[0]) / 2, z = (a[1] + b[1]) / 2;
        return onRim(x, z) || open(x + n[0] * 0.5, z + n[1] * 0.5, zone.H(x, z)) ? null : 1;
      };
      for (const r of runsOf(ring, key)) writeRim(body, r.pts, look, { cornice, top: walkY, bottom, loop: r.loop });
    }
    if (soffit) fill(body, D, bottom, soffit, { down: true, uv: () => FLAT_UV });
    return;
  }
  // 縁: 橋の縁の上ならその橋の、角の弧は格の高い橋の手すり
  const looks = parts.map((p) => lookOf(p.g.root)), edgeOf = (x, z) => {
    for (let i = 0; i < parts.length; i++) {
      const { plan, deck: d } = parts[i].g;
      for (let j = 0; j + 1 < d.pts.length; j++) {
        const c = closestOnSegment(x, z, ...d.pts[j], ...d.pts[j + 1]);
        if (c.t <= 0 || c.t >= 1) continue;
        const [ax, az] = d.pts[j], [bx, bz] = d.pts[j + 1], t = (-(x - ax) * (bz - az) + (z - az) * (bx - ax)) / (Math.hypot(bx - ax, bz - az) || 1);
        if (Math.abs(t - plan.extL) < 0.2 || Math.abs(t + plan.extR) < 0.2) return i;
      }
    }
    return parts.findIndex((p) => p.g.root === owner);
  };
  for (const ring of pieces(D)) {
    const key = ({ a, b, n }) => {
      const x = (a[0] + b[0]) / 2, z = (a[1] + b[1]) / 2;
      return open(x + n[0] * 0.5, z + n[1] * 0.5, zone.H(x, z)) ? null : looks[edgeOf(x, z)].rail;
    };
    for (const r of runsOf(ring, key)) writeRim(body, r.pts, looks.find((l) => l.rail === r.key) || look, { cornice, top: walkY, loop: r.loop });
  }
  // 角の弧の下面（橋の本体は way ごとの桁が作る）
  if (soffit) fill(body, minus(D, D0), cornice, soffit, { down: true, uv: () => FLAT_UV });
}
// なぞった橋の路面の絵: 塗った自転車レーン・待機ボックス（green・褪せていない mint・red）、白い線と面（white）、橋面の継ぎ目の金物（joint）、
// 白い縁の中の斜めの縞（hatch）、横断歩道（zebras: { a, b 歩く線の両端, len 縞の長さ, dir 縞の向き〔なければ歩く線に直角〕 }）。
// 返り値: [{ color, mp }…]
const PAINT = { green: [0.12, 0.3, 0.2], mint: [0.35, 0.6, 0.43], red: RED_LANE, white: [0.87, 0.87, 0.84], joint: [0.42, 0.44, 0.42] };
const BAR = 0.5, GAP = 0.6; // 縞の幅とすき間（m。streets.js の横断歩道と同じ）
export function sitePaint(shape) {
  const out = [], ribbon = (pts, w) => {
    const l = shift(pts, w / 2), r = shift(pts, -w / 2);
    return [[closed([...l, ...r.reverse()])]];
  };
  const add = (color, mp) => mp.length && out.push({ color, mp });
  // 破線: on m の線と gap m のすき間のくり返し（線の始点から）
  const dashes = (pts, w, on, gap) => {
    const mp = [];
    let s = 0;
    pts.forEach((p, i) => {
      const q = pts[i + 1];
      if (!q) return;
      const L = Math.hypot(q[0] - p[0], q[1] - p[1]), at = (d) => [p[0] + ((q[0] - p[0]) * d) / L, p[1] + ((q[1] - p[1]) * d) / L], T = on + gap;
      for (let k = Math.floor(s / T); k * T < s + L; k++) {
        const u = Math.max(0, k * T - s), v = Math.min(L, k * T + on - s);
        if (v - u > 0.05) mp.push(...ribbon([at(u), at(v)], w));
      }
      s += L;
    });
    return mp;
  };
  for (const v of shape.paint || []) {
    if (v.at) continue; // 絵（矢印・自転車・BUS）は writeSitePaint で
    if (v.c === 'dash') add(PAINT.white, dashes(v.line, v.w ?? 0.15, 3, v.gap ?? 1.5));
    else if (v.c === 'yield') add(PAINT.white, dashes(v.line, v.w ?? 0.3, 0.5, 0.5));
    else if (v.c !== 'hatch') {
      add(PAINT[v.c], v.ring ? [[closed(v.ring)]] : ribbon(v.line, v.w));
      if (v.edge) for (const k of v.edge === 'both' ? [1, -1] : [1]) add(PAINT.white, dashes(shift(v.line, (k * v.w) / 2), 0.14, 3, 1.5));
    } else {
      const l = shift(v.line, v.w / 2), r = shift(v.line, -v.w / 2), band = ribbon(v.line, v.w), bars = [];
      v.line.forEach((p, i) => {
        const q = v.line[i + 1];
        if (!q) return;
        const L = Math.hypot(q[0] - p[0], q[1] - p[1]), u = [(q[0] - p[0]) / L, (q[1] - p[1]) / L], n = [u[1], -u[0]], h = v.w;
        for (let k = 1; k < L; k += 2.6) {
          const m = [p[0] + u[0] * k, p[1] + u[1] * k], c = (a, b) => [m[0] + u[0] * a + n[0] * b, m[1] + u[1] * a + n[1] * b];
          bars.push([closed([c(-h - 0.35, -h), c(-h + 0.35, -h), c(h + 0.35, h), c(h - 0.35, h)])]);
        }
      });
      add(PAINT.white, ribbon(l, 0.15));
      add(PAINT.white, ribbon(r, 0.15));
      add(PAINT.white, both(bars, band));
    }
  }
  for (const { a, b, len, dir } of shape.zebras || []) {
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]), u = [(b[0] - a[0]) / L, (b[1] - a[1]) / L], n = Math.max(1, Math.floor((L + GAP) / (BAR + GAP)));
    let d = dir || [u[1], -u[0]];
    const dl = Math.hypot(...d);
    d = [(d[0] / dl) * (len / 2), (d[1] / dl) * (len / 2)];
    const mp = [];
    for (let k = 0; k < n; k++) {
      const s = L / 2 + (k - (n - 1) / 2) * (BAR + GAP), c = (o, e) => [a[0] + u[0] * (s + o) + d[0] * e, a[1] + u[1] * (s + o) + d[1] * e];
      mp.push([closed([c(-BAR / 2, -1), c(BAR / 2, -1), c(BAR / 2, 1), c(-BAR / 2, 1)])]);
    }
    add(PAINT.white, mp);
  }
  return out;
}
// 絵を書く。land: 橋面の外（岸の車道の上。w の高さの写し方は呼ぶ側で landMap に）、そうでなければ橋面の車道の上
export function writeSitePaint(w, zone, land = false) {
  const uv = cellUV(CELL.solid, 0.5, 0.5);
  let y = ROAD_Y + 0.012;
  for (const { color, mp } of (zone.paint ||= sitePaint(zone.shape))) {
    for (const p of land ? minus(mp, zone.D) : both(mp, zone.L)) fill(w, [p], y, color, { uv: () => uv });
    y += 0.0004; // 塗った帯の上の白い線がちらつかないように、後のものほど上に
  }
  for (const v of zone.shape.paint || []) {
    if (!v.at) continue;
    const l = Math.hypot(...v.to);
    for (const [x, z] of v.at) if (inMulti(land ? zone.D : zone.L, x, z) !== land) writePicture(w, x, z, v.to[0] / l, v.to[1] / l, v.c, y);
  }
}
// 車道の中の島の、橋面の外（岸の上）の部分
export function writeLandIsles(w, zone) {
  const y = ROAD_Y + zone.lift;
  for (const { ring, pave } of zone.shape.islands || []) {
    const r = closed(tidy(closed(ring), false)), mp = minus([[r]], zone.D);
    if (!mp.length) continue;
    const inner = [[shift(r, -KERB, true)]];
    fill(w, both(mp, inner), y, paveColor({ pave }));
    fill(w, minus(mp, inner), y, CURB_TOP);
    for (const g of pieces(mp)) for (const q of runsOf(g, ({ a, b, n }) => (inMulti(zone.D, (a[0] + b[0]) / 2 + n[0] * 0.1, (a[1] + b[1]) / 2 + n[1] * 0.1) ? null : 1))) wallAlong(w, q.pts, ROAD_Y - 0.15, y, 1, CURB_FACE, true);
  }
}
// 岸の側の高さの写し方: 地面（岸壁の線のすぐ手前で下の段に落ちる所では、橋面の高さの続き）
export const landMap = (T, zone) => (x, y, z) => {
  const g = T.top(x, z), h = zone.H(x, z);
  return (g < h - 0.5 ? h : g) + y;
};

// 多角形の中の 1 点（いちばん大きい三角形の重心）
function inPoint(poly) {
  let best = null, area = -1;
  for (const t of triangles([poly])) {
    const a = Math.abs(ringArea(t));
    if (a > area) [area, best] = [a, t];
  }
  return best ? [0, 1].map((i) => (best[0][i] + best[1][i] + best[2][i]) / 3) : poly[0][0];
}

// ---------------------------------------------------------------- 橋の下の岸壁
// 岸壁（terrain.quayWalls）のうち、橋面（延ばした所も）の下に隠れる所: 手すり壁をなくし、上端を橋面の下に（橋の上の歩道・車道を
// 横切る手すり壁になっていた）。橋の下に入る所と出る所で壁を切り分ける
export function wallsUnderDecks(T, step = 1.5) {
  const trench = T.rail?.walls || []; // 掘割り・切り通しの擁壁（railbridges.js。上の縁の柵もこの線から決める）
  if (!T.decks.length || !(T.quayWalls.length || trench.length)) return 0;
  // なぞった橋の岸の側の辺（道がそのまま続く所）の前後: 橋面の縁と岸壁の線の数十 cm のずれで、手すり壁が車道を横切らないように
  const mouths = (T.deckPatches?.zones || []).flatMap((q) => (q.edges || []).map((e) => ({ e, y: q.H })));
  const cover = (x, z, top) => {
    let y = null;
    const see = (h) => {
      if (top > h - 1.3 && top < h + 1 && (y == null || h < y)) y = h;
    };
    T.eachDeck(x, z, (d, s) => see(T.deckY(d, s)));
    T.patchGrid?.queryPoint(x, z, 0, (i) => {
      const h = T.patches[i].y(x, z);
      if (h != null) see(h);
    });
    for (const { e, y: at } of mouths) {
      const dx = x - e.P[0], dz = z - e.P[1], t = dx * e.n[0] + dz * e.n[1], o = dx * e.u[0] + dz * e.u[1];
      if (o > -MOUTH && o < MOUTH && t > 0 && t < e.L) see(at(x, z));
    }
    return y;
  };
  let n = 0;
  // 壁の線分を、橋面の下に入る区間と入らない区間に分ける。hide(p): 入る区間の書き方
  const split = (walls, hide) => {
    const out = [];
    for (const q of walls) {
      const L = Math.hypot(q.bx - q.ax, q.bz - q.az), m = Math.max(1, Math.ceil(L / step)), mix = (a, b, f) => a + (b - a) * f;
      const under = q.gap != null || q.deck ? [] : Array.from({ length: m }, (_, k) => cover(mix(q.ax, q.bx, (k + 0.5) / m), mix(q.az, q.bz, (k + 0.5) / m), mix(q.at, q.bt, (k + 0.5) / m)));
      if (!under.some((y) => y != null)) {
        out.push(q);
        continue;
      }
      for (let i = 0; i < m;) {
        let j = i;
        while (j < m && (under[j] != null) === (under[i] != null)) j++;
        const p = { ...q }, a = i / m, b = j / m;
        for (const [k, f] of [['a', a], ['b', b]]) for (const c of ['x', 'z', 't', 'b']) p[k + c] = mix(q[`a${c}`], q[`b${c}`], f);
        if (q.rail) p.rail = { ...q.rail, s: q.rail.s + L * a, first: q.rail.first && !i, last: q.rail.last && j === m };
        if (under[i] != null) {
          const lim = Math.min(...under.slice(i, j));
          n++;
          Object.assign(p, { at: Math.min(p.at, lim), bt: Math.min(p.bt, lim) });
          hide(p);
        }
        out.push(p);
        i = j;
      }
    }
    return out;
  };
  if (T.quayWalls.length) T.setQuayWalls(split(T.quayWalls, (p) => Object.assign(p, { noParapet: true, deck: true, railing: undefined, coping: undefined })));
  if (trench.length) T.rail.walls = split(trench, (p) => Object.assign(p, { under: true }));
  return n;
}
