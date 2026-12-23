// 大通りの高い台の下をくぐる車道のトンネル（Pont des Catalans の両岸）を描く: 車道と歩道、コンクリートの壁と天井、2 つの口の
// 淡い石の縁取り、台の脇の外階段。寸法は underpassdata.js、台のレンガの壁は quays.js（ground.js の buildQuayWalls が描く）。
//
// 写真帖で確かめた形:
// - 右岸（J08-219〜221・307）: 車道 2 車線と南の側の歩道（縁に車止めと X の柵）。灰色のコンクリートの壁、上の 2 つの角を斜めに落とした暗い天井。
//   口は淡い石で縁取られ、まぐさの真ん中が高くなって、中央に四角い石の板が付く
// - 左岸（K08-094・095・313〜315）: 一方通行の 1 車線。南の壁は淡い板の縦溝、北の側は 2 m 高い歩行者の通路（コンクリートの壁の上に、
//   平たい縦の棒の淡い手すり）。天井は南の角だけ斜めに落ちる
// - 台の脇の階段（J08-425）: レンガの壁に沿って上る細い階段と、外の縁の灰緑の手すり
import * as THREE from 'three';
import { MeshWriter, triangulate } from './meshwriter.js';
import { PLATFORM_BRICK, roadStyle } from './ground.js';
import { writeEdgeRailing } from './decks.js';
import { CELL, CELLS } from './markings.js';
import { PASSAGE_STAIRS, passagePoint } from './underpassdata.js';
import { DATUM } from './terrain.js';

const c3 = (hex, k = 1) => {
  const c = new THREE.Color(hex);
  return [c.r * k, c.g * k, c.b * k];
};
const lerp = (a, b, t) => a + (b - a) * t;
const mul = (c, k) => c.map((v) => v * k);
const UP = [0, 1, 0], DOWN = [0, -1, 0], FLAT = [0.5, 0.5];
const ROAD_LIFT = 0.05; // 外の車道の面（地面 + DRAPE_LIFT）とそろえる
const KERB = 0.2, STEP = 2.5;
const COL = {
  wall: c3('#aaa69c', 1.2), joint: c3('#5d5a54'), ceil: c3('#8d877b', 1.1), rib: c3('#d3cbbd', 1.2), ribBack: c3('#8f887b', 1.1), beam: c3('#b9b1a3', 1.2),
  stone: c3('#dcc6b4', 1.35), stoneJoint: c3('#a08c7b', 1.1), plaque: c3('#e2d2c2', 1.35), guard: c3('#2f3a36'), curbTop: [1.7, 1.63, 1.5], curbFace: [1.05, 1.0, 0.93],
  walk: c3('#c9c4bb'), path: c3('#c9c1b5'), step: c3('#c2bbae', 1.2), riser: c3('#a29b8f', 1.2), lamp: [2.4, 2.35, 2.1],
};
// 口の縁取りと天井の角。chamfer: [横, 縦]（南・北の角。なければ null）、jamb: 縦の石の幅 [南, 北]
const PORTAL = {
  sejourne: { chamfer: [[1.3, 1.0], [1.3, 1.0]], jamb: [0.9, 0.9], band: 0.55, rise: 0.7, plaque: true },
  fitte: { chamfer: [[1.1, 0.9], null], jamb: [1.0, 0.6], band: 0.55, rise: 0.45, plaque: true },
};
const DEFAULT_PORTAL = { chamfer: [[1, 0.8], [1, 0.8]], jamb: [0.8, 0.8], band: 0.6, rise: 0, plaque: false };

// 日の当たらない所の暗さ（口からの距離 d m）
export const passageShade = (d) => 0.17 + 0.83 * Math.exp(-Math.max(0, d) / 4);

// a から b への細い棒（角の太さ 2r）
function bar(w, a, b, r, color) {
  const d = [0, 1, 2].map((k) => b[k] - a[k]), l = Math.hypot(...d) || 1, u = d.map((v) => v / l), up = Math.abs(u[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0];
  const cross = (p, q) => [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]], e = cross(u, up), el = Math.hypot(...e), s = e.map((v) => v / el), t = cross(s, u);
  const V = (p, i, j) => p.map((v, k) => v + (s[k] * i + t[k] * j) * r), C = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
  C.forEach(([i, j], k) => {
    const [m, n] = C[(k + 1) % 4], no = s.map((v, q) => (v * (i + m) + t[q] * (j + n)) / 2);
    w.quad(V(a, i, j), V(b, i, j), V(b, m, n), V(a, m, n), no, FLAT, FLAT, FLAT, FLAT, color);
  });
  w.quad(...C.map(([i, j]) => V(b, i, j)), u, FLAT, FLAT, FLAT, FLAT, color);
}

// U: projectUnderpasses の要素。書く先 w: { deck（アスファルト）, pave（歩道）, con（コンクリート）, post（色だけ）, marks（路面の線） }
export function writePassage(w, U) {
  const n = Math.max(2, Math.ceil(U.len / STEP)), cfg = PORTAL[U.id] || DEFAULT_PORTAL;
  const width = (p) => {
    const a = passagePoint(U, p, 0), b = passagePoint(U, p, 1);
    return Math.hypot(b[0] - a[0], b[1] - a[1]);
  };
  const at = (p, m, y) => { // 南の壁から北へ m メートルの点
    const [x, z] = passagePoint(U, p, m / width(p));
    return [x, y, z];
  };
  const floor = (p) => lerp(U.floor[0], U.floor[1], p), ceil = (p) => lerp(U.ceil[0], U.ceil[1], p);
  const shade = (p) => passageShade(Math.min(p, 1 - p) * U.len);
  // 壁の内側を向く水平の向き（南の壁なら北へ）
  const inward = (() => {
    const s = passagePoint(U, 0.5, 0), q = passagePoint(U, 0.5, 1), ux = U.u[0], uz = U.u[1], d = (q[0] - s[0]) * -uz + (q[1] - s[1]) * ux;
    return d > 0 ? [-uz, 0, ux] : [uz, 0, -ux];
  })();
  const outward = inward.map((v) => -v);
  const uvS = (v) => [(v[0] * U.u[0] + v[2] * U.u[1]) / 4, v[1] / 4], uvF = (v) => [v[0] / 4, -v[2] / 4];
  // 区間 p0〜p1 の四角形。a・b は (p) => 点（壁に沿う 2 本の線）
  const strip = (wr, p0, p1, a, b, nor, uv, color, k = 1) => {
    const A = a(p0), B = a(p1), C = b(p1), D = b(p0), s0 = mul(color, shade(p0) * k), s1 = mul(color, shade(p1) * k);
    wr.quad(A, B, C, D, nor, uv(A), uv(B), uv(C), uv(D), [s0, s1, s1, s0]);
  };
  const along = (fn) => {
    for (let i = 0; i < n; i++) fn(i / n, (i + 1) / n, i);
  };
  const asphalt = roadStyle({ type: 'residential' }).color || [1, 1, 1];

  // ---- 床: 車道・歩道・一段高い通路 ----
  U.strips.forEach(([f0, f1, kind, h0, h1], k) => {
    const h = (p) => lerp(h0, h1, p) + (kind === 'walk' ? 0 : ROAD_LIFT), y = (p) => floor(p) + h(p);
    const wr = kind === 'road' ? w.deck : w.pave, color = kind === 'road' ? asphalt : kind === 'walk' ? COL.walk : COL.path;
    const next = U.strips[k + 1], prev = U.strips[k - 1];
    const kerb0 = kind === 'walk' && prev?.[2] === 'road' ? KERB : 0, kerb1 = kind === 'walk' && next?.[2] === 'road' ? KERB : 0;
    const L = (p) => f0 * width(p) + kerb0, R = (p) => f1 * width(p) - kerb1;
    along((p0, p1) => {
      strip(wr, p0, p1, (p) => at(p, L(p), y(p)), (p) => at(p, R(p), y(p)), UP, uvF, color);
      if (kerb0) strip(w.pave, p0, p1, (p) => at(p, L(p) - kerb0, y(p)), (p) => at(p, L(p), y(p)), UP, uvF, COL.curbTop);
      if (kerb1) strip(w.pave, p0, p1, (p) => at(p, R(p), y(p)), (p) => at(p, R(p) + kerb1, y(p)), UP, uvF, COL.curbTop);
      if (kerb0) strip(w.pave, p0, p1, (p) => at(p, L(p) - kerb0, floor(p)), (p) => at(p, L(p) - kerb0, y(p)), outward, uvS, COL.curbFace);
      if (kerb1) strip(w.pave, p0, p1, (p) => at(p, R(p) + kerb1, floor(p)), (p) => at(p, R(p) + kerb1, y(p)), inward, uvS, COL.curbFace);
      // 一段高い通路と車道の境の壁（上に 0.1 m の縁）
      if (kind === 'path' && prev) {
        const e = (p) => f0 * width(p), top = (p) => y(p) + 0.1;
        strip(w.con, p0, p1, (p) => at(p, e(p), floor(p) - 0.3), (p) => at(p, e(p), top(p)), outward, uvS, COL.beam);
        strip(w.con, p0, p1, (p) => at(p, e(p), top(p)), (p) => at(p, e(p) + 0.3, top(p)), UP, uvF, COL.beam, 1.05);
        strip(w.con, p0, p1, (p) => at(p, e(p) + 0.3, y(p)), (p) => at(p, e(p) + 0.3, top(p)), inward, uvS, COL.beam);
      }
    });
    if (kind === 'path' && prev) {
      // 平たい縦の棒の手すり。中は暗い（区間ごとに書いて、棒の色に影を掛ける）
      along((p0, p1) => {
        const from = w.post.col.length;
        writeEdgeRailing(w.post, [p0, p1].map((p) => {
          const q = at(p, f0 * width(p) + 0.15, y(p) + 0.1);
          return [q[0], q[2], q[1]];
        }), 'pale', 0.16);
        const s = shade((p0 + p1) / 2);
        for (let i = from; i < w.post.col.length; i++) w.post.col[i] *= s;
      });
    }
    if (kind === 'road' && U.dash) {
      // 真ん中の破線（3 m と 3.5 m）
      const m = [(CELL.solid + 0.5) / CELLS, 0.5];
      for (let s = 1.5; s + 3 < U.len; s += 6.5) {
        const p0 = s / U.len, p1 = (s + 3) / U.len, mid = (p) => ((f0 + f1) / 2) * width(p), Y = (p) => y(p) + 0.006, c = mul([0.8, 0.8, 0.78], shade((p0 + p1) / 2));
        w.marks.quad(at(p0, mid(p0) - 0.06, Y(p0)), at(p1, mid(p1) - 0.06, Y(p1)), at(p1, mid(p1) + 0.06, Y(p1)), at(p0, mid(p0) + 0.06, Y(p0)), UP, m, m, m, m, c);
      }
    }
  });

  // 歩道の縁の車止めと、X の柵（高さ 1 m、幅 1.6 m。交互に並ぶ）
  if (U.guard) {
    const [, f1, , h0, h1] = U.strips[0], g = (p) => f1 * width(p) - 0.32, y = (p) => floor(p) + lerp(h0, h1, p);
    const box = (a, b, r, s) => bar(w.post, a, b, r, mul(COL.guard, s));
    for (let t = 1.2, i = 0; t < U.len - 0.6; i++) {
      const cross = i % 2 === 1, p0 = t / U.len, p1 = Math.min(1, (t + 1.6) / U.len), k = shade((p0 + p1) / 2), A = (h) => at(p0, g(p0), y(p0) + h), B = (h) => at(p1, g(p1), y(p1) + h);
      box(A(0), A(cross ? 1.02 : 1.0), cross ? 0.03 : 0.055, k);
      if (cross) {
        box(B(0), B(1.02), 0.03, k);
        box(A(0.98), B(0.98), 0.025, k);
        box(A(0.12), B(0.94), 0.015, k);
        box(A(0.94), B(0.12), 0.015, k);
      }
      t += cross ? 3.1 : 1.5;
    }
  }

  // ---- 側壁と天井 ----
  for (const side of [0, 1]) {
    const cham = cfg.chamfer[side], nor = side ? outward : inward, base = side ? U.strips[U.strips.length - 1] : U.strips[0];
    const X = (p, m) => (side ? width(p) - m : m); // 壁から m メートル内側
    const y0 = (p) => floor(p) + lerp(base[3], base[4], p) - 0.05, yt = (p) => ceil(p) - (cham ? cham[1] : 0);
    if (U.ribs && !side) {
      // 縦溝の付いた淡い板（溝の間隔 0.6 m）と、その上の梁
      const beam = 0.35, yb = (p) => yt(p) - beam, m = Math.round(U.len / 0.6), pitch = U.len / m, D = 0.12;
      for (let i = 0; i < m; i++) {
        const q = [0, 0.5, 0.63, 0.87, 1].map((v) => (i + v) / m), depth = [D, D, 0, 0, D];
        for (let j = 0; j < 4; j++) {
          const slope = depth[j] !== depth[j + 1], k = slope ? 0.8 : 1, wr = w.con;
          const a = (p, d, y) => at(p, X(p, d), y(p));
          const A = a(q[j], depth[j], y0), B = a(q[j + 1], depth[j + 1], y0), C = a(q[j + 1], depth[j + 1], yb), E = a(q[j], depth[j], yb);
          const col = depth[j] + depth[j + 1] === 0 ? COL.ribBack : COL.rib, s0 = mul(col, shade(q[j]) * k), s1 = mul(col, shade(q[j + 1]) * k);
          const t = slope ? (depth[j] > depth[j + 1] ? 1 : -1) : 0, no = [nor[0] + U.u[0] * t, 0, nor[2] + U.u[1] * t], l = Math.hypot(no[0], no[2]);
          wr.quad(A, B, C, E, no.map((v) => v / l), uvS(A), uvS(B), uvS(C), uvS(E), [s0, s1, s1, s0]);
        }
      }
      along((p0, p1) => {
        strip(w.con, p0, p1, (p) => at(p, X(p, 0.16), yb(p)), (p) => at(p, X(p, 0.16), yt(p)), nor, uvS, COL.beam);
        strip(w.con, p0, p1, (p) => at(p, X(p, 0), yb(p)), (p) => at(p, X(p, 0.16), yb(p)), DOWN, uvF, COL.beam, 0.7);
      });
      // 板と梁と斜めの天井の小口（口の縁取りとのあいだ。ないと、斜めから見たとき外の景色が見える）
      for (const p of [0, 1]) {
        const no = [U.u[0] * (p ? 1 : -1), 0, U.u[1] * (p ? 1 : -1)], V = (m, y) => at(p, X(p, m), y), T = [V(0, yt(p)), V(0.16, yt(p)), V(cham ? cham[0] : 0.16, cham ? ceil(p) : yt(p))];
        const E = [V(0, y0(p)), V(0.16, y0(p)), V(0.16, yt(p)), V(0, yt(p))];
        w.con.quad(...E, no, ...E.map(uvS), COL.rib);
        if (cham) w.con.tri(...T, no, ...T.map(uvS), COL.beam);
      }
    } else {
      const yj = (p) => floor(p) + 2.35;
      along((p0, p1) => {
        strip(w.con, p0, p1, (p) => at(p, X(p, 0), y0(p)), (p) => at(p, X(p, 0), yt(p)), nor, uvS, COL.wall);
        if (base[2] === 'walk') strip(w.post, p0, p1, (p) => at(p, X(p, 0.012), yj(p) - 0.02), (p) => at(p, X(p, 0.012), yj(p) + 0.02), nor, uvS, COL.joint); // 型枠の継ぎ目
      });
    }
    if (cham) {
      // 天井の角の斜めの面
      const nl = Math.hypot(cham[0], cham[1]), no = [nor[0] * (cham[1] / nl), -cham[0] / nl, nor[2] * (cham[1] / nl)], b0 = U.ribs && !side ? 0.16 : 0;
      along((p0, p1) => strip(w.con, p0, p1, (p) => at(p, X(p, b0), yt(p)), (p) => at(p, X(p, cham[0]), ceil(p)), no, uvS, COL.ceil, 1.15));
      // 角の灯り（8 m おきの細長い箱）
      for (let s = 4; s < U.len - 2; s += 8) {
        const p0 = s / U.len, p1 = (s + 0.9) / U.len, m0 = cham[0] * 0.62, yL = (p) => ceil(p) - cham[1] * 0.42;
        const q = (a, b, no2, c) => w.post.quad(a(p0), a(p1), b(p1), b(p0), no2, FLAT, FLAT, FLAT, FLAT, c);
        q((p) => at(p, X(p, m0 - 0.1), yL(p) - 0.12), (p) => at(p, X(p, m0 + 0.1), yL(p) - 0.12), DOWN, COL.lamp);
        q((p) => at(p, X(p, m0 + 0.1), yL(p) - 0.12), (p) => at(p, X(p, m0 + 0.1), yL(p) + 0.1), nor, mul(COL.lamp, 0.6));
      }
    }
  }
  const m0 = cfg.chamfer[0]?.[0] || 0, m1 = cfg.chamfer[1]?.[0] || 0;
  along((p0, p1) => {
    const K = 3; // 型枠の板の幅で 3 つに分け、板ごとに少し明るさを変える
    for (let j = 0; j < K; j++) {
      const e = (p, t) => lerp(m0, width(p) - m1, t);
      strip(w.con, p0, p1, (p) => at(p, e(p, j / K), ceil(p)), (p) => at(p, e(p, (j + 1) / K), ceil(p)), DOWN, uvF, COL.ceil, 0.92 + 0.08 * ((j * 7 + Math.round(p0 * n)) % 3));
    }
  });
  writePortal(w, U, cfg, 0, { width, floor, ceil });
  writePortal(w, U, cfg, 1, { width, floor, ceil });
}

// 口の淡い石の縁取り（台の壁の面から 0.1 m 手前）。p: 口（0 西・1 東）
function writePortal(w, U, cfg, p, { width, floor, ceil }) {
  const W = width(p), S = passagePoint(U, p, 0), N = passagePoint(U, p, 1), e = [(N[0] - S[0]) / W, (N[1] - S[1]) / W], out = p ? 1 : -1;
  let no = [-e[1], e[0]];
  if ((no[0] * U.u[0] + no[1] * U.u[1]) * out < 0) no = [-no[0], -no[1]];
  const D = 0.1, nor = [no[0], 0, no[1]];
  const at = ([m, y], d = D) => [S[0] + e[0] * m + no[0] * d, y, S[1] + e[1] * m + no[1] * d], uv = ([m, y]) => [m / 4, y / 4];
  const L = ceil(p), yS = floor(p) - 0.4, last = U.strips[U.strips.length - 1], yN = floor(p) + (last[2] === 'path' ? lerp(last[3], last[4], p) : 0) - 0.4;
  const [c0, c1] = cfg.chamfer, [j0, j1] = cfg.jamb, b = cfg.band, r = cfg.rise;
  // 内側の輪郭（口の形）: 南の下から時計回りに北の下まで
  const inner = [[0, yS], ...(c0 ? [[0, L - c0[1]], [c0[0], L]] : [[0, L]]), ...(c1 ? [[W - c1[0], L], [W, L - c1[1]]] : [[W, L]]), [W, yN]];
  const outer = [
    [-j0, yS], ...(c0 ? [[-j0, L - c0[1] + 0.35], [c0[0] - 0.4, L + b]] : [[-j0, L + b]]),
    ...(r ? [[W * 0.2, L + b], [W * 0.29, L + b + r], [W * 0.71, L + b + r], [W * 0.8, L + b]] : []),
    ...(c1 ? [[W - c1[0] + 0.4, L + b], [W + j1, L - c1[1] + 0.35]] : [[W + j1, L + b]]), [W + j1, yN],
  ];
  // 正面（口の部分を抜いた輪）
  const { points, indices } = triangulate([...outer, ...inner.slice().reverse()], []);
  for (let i = 0; i < indices.length; i += 3) {
    const [A, B, C] = [0, 1, 2].map((k) => points[indices[i + k]]);
    w.con.tri(at(A), at(B), at(C), nor, uv(A), uv(B), uv(C), COL.stone);
  }
  // 縁の厚み: 外の輪郭は上と横、内の輪郭は口の中へ
  const rim = (line, sg) => {
    for (let i = 0; i + 1 < line.length; i++) {
      const a = line[i], q = line[i + 1], l = Math.hypot(q[0] - a[0], q[1] - a[1]) || 1, m = [((a[1] - q[1]) / l) * sg, ((q[0] - a[0]) / l) * sg]; // 輪郭の外（sg = 1）・内（−1）
      const nn = [e[0] * m[0], m[1], e[1] * m[0]];
      w.con.quad(at(a, 0), at(q, 0), at(q), at(a), nn, uv(a), uv(q), uv(q), uv(a), mul(COL.stone, sg > 0 ? 0.95 : 0.8));
    }
  };
  rim(outer, 1);
  rim(inner, -1);
  // 石の継ぎ目: まぐさは縦（真ん中へ向けて放射状）、縦の石は 0.9 m おきに横
  const line = (a, q, t = 0.018) => {
    const l = Math.hypot(q[0] - a[0], q[1] - a[1]) || 1, m = [(-(q[1] - a[1]) / l) * t * 0.5, ((q[0] - a[0]) / l) * t * 0.5], V = [[a[0] - m[0], a[1] - m[1]], [q[0] - m[0], q[1] - m[1]], [q[0] + m[0], q[1] + m[1]], [a[0] + m[0], a[1] + m[1]]].map((v) => at(v, D + 0.012));
    w.post.quad(...V, nor, FLAT, FLAT, FLAT, FLAT, COL.stoneJoint);
  };
  for (let y = floor(p) + 0.75; y < L - (c0 ? c0[1] : 0.3); y += 0.9) line([-j0, y], [0, y]);
  for (let y = yN + 1.15; y < L - (c1 ? c1[1] : 0.3); y += 0.9) line([W, y], [W + j1, y]);
  const top = (m) => { // 外の輪郭の上の高さ
    for (let i = 0; i + 1 < outer.length; i++) if (outer[i][0] <= m && outer[i + 1][0] >= m && outer[i + 1][0] > outer[i][0]) return lerp(outer[i][1], outer[i + 1][1], (m - outer[i][0]) / (outer[i + 1][0] - outer[i][0]));
    return L + b;
  };
  const x0 = c0 ? c0[0] : 0.3, x1 = W - (c1 ? c1[0] : 0.3), K = Math.max(4, Math.round((x1 - x0) / 0.95));
  for (let i = 1; i < K; i++) {
    const m = lerp(x0, x1, i / K), t = (m - W / 2) / W;
    if (cfg.plaque && Math.abs(m - W / 2) < 0.75) continue;
    const mt = m + t * 0.8;
    line([m, L], [mt, top(mt) - 0.01]);
  }
  if (cfg.plaque) {
    // 中央の四角い石の板（縁のある面が 5 cm 手前に出る。輪郭より少し高い）
    const hw = 0.62, y0 = L + 0.28, y1 = L + b + r + 0.3, P = [[W / 2 - hw, y0], [W / 2 + hw, y0], [W / 2 + hw, y1], [W / 2 - hw, y1]], d = D + 0.06;
    w.con.quad(...P.map((v) => at(v, d)), nor, ...P.map(uv), COL.plaque);
    P.forEach((a, i) => {
      const q = P[(i + 1) % 4], nn = i === 0 ? DOWN : i === 2 ? UP : [e[0] * (i === 1 ? 1 : -1), 0, e[1] * (i === 1 ? 1 : -1)];
      w.con.quad(at(a, 0), at(q, 0), at(q, d), at(a, d), nn, uv(a), uv(q), uv(q), uv(a), mul(COL.plaque, 0.85));
    });
    const I = 0.12, Q = [[W / 2 - hw + I, y0 + I], [W / 2 + hw - I, y0 + I], [W / 2 + hw - I, y1 - I], [W / 2 - hw + I, y1 - I]];
    Q.forEach((a, i) => {
      const q = Q[(i + 1) % 4], l = Math.hypot(q[0] - a[0], q[1] - a[1]), m = [(-(q[1] - a[1]) / l) * 0.012, ((q[0] - a[0]) / l) * 0.012];
      w.post.quad(...[[a[0] - m[0], a[1] - m[1]], [q[0] - m[0], q[1] - m[1]], [q[0] + m[0], q[1] + m[1]], [a[0] + m[0], a[1] + m[1]]].map((v) => at(v, d + 0.012)), nor, FLAT, FLAT, FLAT, FLAT, COL.stoneJoint);
    });
  }
}

// 台の脇の外階段（PASSAGE_STAIRS）。返り値: 当たり判定の線分 [{ ax, az, bx, bz }…]（外の縁と下の端）
export function writePassageStairs(w, proj, list = PASSAGE_STAIRS) {
  const segs = [];
  for (const s of list) {
    const A = proj.project(...s.a), B = proj.project(...s.b), L = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1, u = [(B[0] - A[0]) / L, (B[1] - A[1]) / L];
    const out = [-u[1] * s.wall, u[0] * s.wall]; // 外（壁の反対）の側。進む向きの左は (u_z, −u_x)
    const hw = s.width / 2, y0 = s.y[0] - DATUM, y1 = s.y[1] - DATUM, n = Math.max(2, Math.round((y1 - y0) / 0.17)), run = L / n, rise = (y1 - y0) / n;
    const P = (t, m, y) => [A[0] + u[0] * t + out[0] * m, y, A[1] + u[1] * t + out[1] * m];
    const uv = (v) => [(v[0] + v[2]) / 4, v[1] / 4], uvF = (v) => [v[0] / 4, v[2] / 4], back = [-u[0], 0, -u[1]], face = [out[0], 0, out[1]];
    const q = (nor, color, map, ...V) => w.con.quad(...V, nor, ...V.map(map), color);
    for (let i = 0; i < n; i++) {
      const t0 = i * run, t1 = t0 + run, y = y0 + rise * (i + 1);
      q(back, COL.riser, uv, P(t0, -hw, y - rise), P(t0, hw, y - rise), P(t0, hw, y), P(t0, -hw, y));
      q(UP, COL.step, uvF, P(t0, -hw, y), P(t1, -hw, y), P(t1, hw, y), P(t0, hw, y));
      const V = [P(t0, hw, y0 - 0.6), P(t1, hw, y0 - 0.6), P(t1, hw, y - 0.16), P(t0, hw, y - 0.16)], S = [P(t0, hw, y - 0.16), P(t1, hw, y - 0.16), P(t1, hw, y), P(t0, hw, y)];
      (w.brick || w.con).quad(...V, face, ...V.map(uv), PLATFORM_BRICK); // 外の側面はレンガ、段の口は石（写真帖 J08-425）
      q(face, COL.step, uv, ...S);
    }
    // 外の縁の手すり（上の端は台の縁。quays.js の open の切れ目）
    writeEdgeRailing(w.post, [P(0.1, hw - 0.08, y0 + rise), P(L, hw - 0.08, y1)].map((v) => [v[0], v[2], v[1]]), 'green', 0.14);
    const a = P(0, hw, 0), b = P(L, hw, 0), c = P(0, -hw, 0);
    segs.push({ ax: a[0], az: a[2], bx: b[0], bz: b[2] }, { ax: c[0], az: c[2], bx: a[0], bz: a[2] });
  }
  return segs;
}

// passages: projectUnderpasses の一覧（T.passages）。返り値: { group, segs（階段の当たり判定） }
export function buildUnderpasses(passages, proj, mats) {
  const w = { deck: new MeshWriter(), pave: new MeshWriter(), con: new MeshWriter(), post: new MeshWriter(), marks: new MeshWriter(), brick: new MeshWriter() };
  for (const U of passages) writePassage(w, U);
  const segs = writePassageStairs(w, proj), group = new THREE.Group();
  group.name = 'underpasses';
  for (const [k, mat] of [['deck', mats.deck], ['pave', mats.deckPave], ['con', mats.concrete || mats.quai], ['post', mats.raised.post], ['marks', mats.deckMarks], ['brick', mats.quai]]) {
    if (w[k].empty) continue;
    const m = new THREE.Mesh(w[k].toGeometry(), mat);
    m.name = `underpass-${k}`;
    m.castShadow = k === 'con' || k === 'post' || k === 'brick';
    m.receiveShadow = true;
    if (k === 'marks') m.renderOrder = 1;
    group.add(m);
  }
  return { group, segs };
}
