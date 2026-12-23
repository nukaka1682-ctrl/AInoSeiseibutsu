// 崖（岸壁・擁壁の線）の通る 5 m のマスの地面の高さ。three.js を使わない（単体テストできる）。
//
// 地面は 5 m の格子の三角形の平面で、壁の線の所だけ上の段と下の段に切れる。格子点ごとに「下の段・上の段」の 2 つの高さだけを
// 持たせると、段が 3 つ出会う所（台の上・歩行者の通路・その下の車道。河岸の壁に斜路の壁がぶつかる所）を表せず、地面に大きな穴や
// 切り立った三角形ができる。ここでは、マスの中を壁の線で区切った「区画」ごとに、四隅の高さの組を決める:
// - マスの中に細かい点（SAMPLES × SAMPLES）を置き、壁に隔てられていない点どうしを 1 つの区画にする
// - 区画から見える隅はその格子点の高さ。壁の向こうの隅は、区画に接する壁のうちその隅にいちばん近いものの、こちら側の段の高さ
// - 隣のマスと、壁に隔てられずにつながる区画どうしは、共有する隅を同じ高さにする（地面にすき間ができない）
import { closestOnSegment } from '../geo.js';

const N = 12; // マスの一辺の点の数
const at = (i) => (i + 0.5) / N;

// 線分 (u0, v0)–(u1, v1) が壁の線のどれかに隔てられているか（マスの中の座標）。壁どうしの継ぎ目から漏れないよう、壁の端を少し延ばす
function apart(W, u0, v0, u1, v1) {
  const ru = u1 - u0, rv = v1 - v0;
  for (const { a, b, e } of W) {
    const su = b[0] - a[0], sv = b[1] - a[1], den = ru * sv - rv * su;
    if (Math.abs(den) < 1e-12) continue;
    const t = ((a[0] - u0) * sv - (a[1] - v0) * su) / den;
    if (t < 0 || t > 1) continue;
    const w = ((a[0] - u0) * rv - (a[1] - v0) * ru) / den;
    if (w >= -e && w <= 1 + e) return true;
  }
  return false;
}

// 壁の線分 q（位置 t）の、段 low（下の段の側か）の区画から見た、壁の向こうの格子点（自分の高さ own）の高さ。端の重みで段をすぼめる
export function levelAcross(q, t, low, own, datum) {
  if (q.soft) return q.ab + (q.bb - q.ab) * t + datum; // 堤の斜面の外周の辺（terrain.js の setTin）: 外の地面は辺の高さにそろえる
  const w = (q.ea ?? 1) + ((q.eb ?? 1) - (q.ea ?? 1)) * t;
  return low ? own - w * Math.max(0, own - (q.ab + (q.bb - q.ab) * t + datum)) : own + w * Math.max(0, q.at + (q.bt - q.at) * t + datum - own);
}

// g: 格子（ax・bx・az・bz・cols・rows・data）、cells: 崖の通るマスの印、wallsOf(c, r): そのマスを通る壁の線分、segs: すべての線分、
// caps: 格子点の高さの上限（橋面の下）。
// 返り値: Map（マスの番号 → { W: 壁の線（マスの中の座標）, L: 点ごとの区画の番号, H: 区画ごとの四隅の高さ [左上, 右上, 左下, 右下] }）
export function solveCliffCells(g, cells, wallsOf, segs, datum, caps = null) {
  const { cols, rows, data: D } = g, out = new Map();
  // 壁の線の端（ほかの線分とつながらない端）: その先を、マスの縁かほかの壁まで延ばした線でも区切る（段は 0 にすぼんでいる）
  const key = (x, z) => `${Math.round(x * 10)},${Math.round(z * 10)}`, count = new Map();
  for (const q of segs) for (const k of [key(q.ax, q.az), key(q.bx, q.bz)]) count.set(k, (count.get(k) || 0) + 1);
  for (let i = 0; i < cells.length; i++) {
    if (!cells[i]) continue;
    const c = i % cols, r = (i - c) / cols, U = (x) => g.ax * x + g.bx - c, V = (z) => g.az * z + g.bz - r;
    const W = wallsOf(c, r).map((q) => {
      const a = [U(q.ax), V(q.az)], b = [U(q.bx), V(q.bz)], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
      return { q, a, b, e: 0.01 / l, n: [q.nx / g.ax, q.nz / g.az] };
    });
    for (const w of W.slice()) {
      for (const [p, o, x, z] of [[w.a, w.b, w.q.ax, w.q.az], [w.b, w.a, w.q.bx, w.q.bz]]) {
        if (p[0] < 0 || p[1] < 0 || p[0] > 1 || p[1] > 1 || count.get(key(x, z)) > 1) continue;
        const l = Math.hypot(p[0] - o[0], p[1] - o[1]) || 1, du = (p[0] - o[0]) / l, dv = (p[1] - o[1]) / l;
        let far = 1.5;
        for (const other of W) {
          if (other === w || other.ext) continue;
          const su = other.b[0] - other.a[0], sv = other.b[1] - other.a[1], den = du * sv - dv * su;
          if (Math.abs(den) < 1e-9) continue;
          const t = ((other.a[0] - p[0]) * sv - (other.a[1] - p[1]) * su) / den, m = ((other.a[0] - p[0]) * dv - (other.a[1] - p[1]) * du) / den;
          if (t > -0.03 && m > -0.02 && m < 1.02) far = Math.min(far, Math.max(0, t));
        }
        if (far > 0.02) W.push({ ext: true, a: p, b: [p[0] + du * far, p[1] + dv * far], e: 0 });
      }
    }
    // 区画
    const L = new Int8Array(N * N).fill(-1);
    let n = 0;
    for (let s = 0; s < N * N; s++) {
      if (L[s] >= 0) continue;
      const stack = [s];
      L[s] = n;
      while (stack.length) {
        const k = stack.pop(), a = k % N, b = (k - a) / N;
        for (const [da, db] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
          const p = a + da, q = b + db;
          if (p < 0 || q < 0 || p >= N || q >= N || L[q * N + p] >= 0 || apart(W, at(a), at(b), at(p), at(q))) continue;
          L[q * N + p] = n;
          stack.push(q * N + p);
        }
      }
      if (++n > 100) break;
    }
    out.set(i, { c, r, W, L, n, H: null });
  }
  // 区画ごとの、隅（own）と接する壁（adj）
  let base = 0;
  for (const cell of out.values()) {
    const { W, n } = cell;
    cell.base = base;
    base += n * 4;
    cell.own = [[0, 0], [1, 0], [0, 1], [1, 1]].map(([u, v]) => labelAt(cell, u, v));
    cell.adj = Array.from({ length: n }, () => new Set());
    for (const w of W) {
      if (w.ext) continue;
      const l = Math.hypot(w.n[0], w.n[1]) || 1;
      let t0 = 0, t1 = 1; // マスの中の部分だけ
      for (const j of [0, 1]) {
        const p = w.a[j], d = w.b[j] - p;
        if (Math.abs(d) < 1e-9) continue;
        t0 = Math.max(t0, Math.min(-p / d, (1 - p) / d));
        t1 = Math.min(t1, Math.max(-p / d, (1 - p) / d));
      }
      for (let k = 0; k <= 24 && t1 > t0; k++) {
        const t = t0 + ((t1 - t0) * (k + 0.5)) / 25, u = w.a[0] + (w.b[0] - w.a[0]) * t, v = w.a[1] + (w.b[1] - w.a[1]) * t;
        for (const s of [1, -1]) {
          const pu = u + (w.n[0] / l) * s * 0.012, pv = v + (w.n[1] / l) * s * 0.012;
          if (pu < 0 || pv < 0 || pu > 1 || pv > 1) continue;
          const m = labelAt(cell, pu, pv);
          if (m >= 0) cell.adj[m].add(s > 0 ? w : w.up || (w.up = { q: w.q, upper: true }));
        }
      }
    }
  }
  // 隣のマスとつながる区画の、共有する隅をまとめる
  const parent = new Int32Array(base).map((_, i) => i);
  const find = (i) => {
    while (parent[i] !== i) i = parent[i] = parent[parent[i]];
    return i;
  };
  for (const [i, A] of out) {
    for (const [di, ka, kb] of [[1, [1, 3], [0, 2]], [cols, [2, 3], [0, 1]]]) {
      const B = out.get(i + di);
      if (!B) continue;
      const seen = new Set();
      for (let m = 0; m < N; m++) {
        const a = di === 1 ? A.L[m * N + N - 1] : A.L[(N - 1) * N + m], b = di === 1 ? B.L[m * N] : B.L[m];
        if (a < 0 || b < 0 || seen.has(a * 128 + b)) continue;
        const [u0, v0, u1, v1] = di === 1 ? [at(N - 1), at(m), 1.0001, at(m)] : [at(m), at(N - 1), at(m), 1.0001];
        const [p0, q0, p1, q1] = di === 1 ? [-0.0001, at(m), at(0), at(m)] : [at(m), -0.0001, at(m), at(0)];
        if (apart(A.W, u0, v0, u1, v1) || apart(B.W, p0, q0, p1, q1)) continue;
        seen.add(a * 128 + b);
        for (let k = 0; k < 2; k++) parent[find(A.base + a * 4 + ka[k])] = find(B.base + b * 4 + kb[k]);
      }
    }
  }
  // 高さを決める
  const val = new Map(); // まとまり → { own, d2, y }
  for (const A of out.values()) {
    for (let m = 0; m < A.n; m++) for (let j = 0; j < 4; j++) {
      const id = find(A.base + m * 4 + j), k = (A.r + (j >> 1)) * cols + A.c + (j & 1), own = D[k];
      let e = val.get(id);
      if (!e) val.set(id, (e = { own: false, d2: Infinity, y: own }));
      if (e.own) continue;
      if (A.own[j] === m || Number.isNaN(own)) {
        e.own = true;
        e.y = own;
        continue;
      }
      const x = (A.c + (j & 1) - g.bx) / g.ax, z = (A.r + (j >> 1) - g.bz) / g.az;
      let d2 = Infinity, near = [];
      for (const w of A.adj[m]) {
        const cs = closestOnSegment(x, z, w.q.ax, w.q.az, w.q.bx, w.q.bz);
        if (cs.d2 > d2 + 1e-4) continue;
        if (cs.d2 < d2 - 1e-4) near = [];
        d2 = Math.min(d2, cs.d2);
        near.push({ q: w.q, low: !w.upper, t: cs.t });
      }
      if (!(d2 < e.d2)) continue;
      // いちばん近いのが 2 本の壁の継ぎ目なら、両方を当てる（台の壁に通路の壁が突き当たる所の通路では、台の側の隅は台の壁の足元。
      // 「通路の壁の上端」だけでは台の高さのままになる）
      e.d2 = d2;
      e.y = Math.min(near.sort((p, q) => p.low - q.low).reduce((y, w) => levelAcross(w.q, w.t, w.low, y, datum), own), caps?.get(k) ?? Infinity);
    }
  }
  for (const A of out.values()) {
    A.H = Array.from({ length: A.n }, (_, m) => [0, 1, 2, 3].map((j) => val.get(find(A.base + m * 4 + j)).y));
    delete A.adj;
    delete A.own;
    delete A.base;
  }
  return out;
}

// マスの中の点 (u, v) の区画の番号（壁に隔てられていない、いちばん近い点の区画。細い隙間の中などで見つからなければ −1）
export function labelAt(cell, u, v) {
  if (!cell.W.length) return 0;
  const a = Math.min(N - 1, Math.max(0, Math.floor(u * N))), b = Math.min(N - 1, Math.max(0, Math.floor(v * N)));
  if (!apart(cell.W, u, v, at(a), at(b))) return cell.L[b * N + a];
  let best = -1, bd = Infinity;
  for (let q = Math.max(0, b - 2); q <= Math.min(N - 1, b + 2); q++) for (let p = Math.max(0, a - 2); p <= Math.min(N - 1, a + 2); p++) {
    const d = (at(p) - u) ** 2 + (at(q) - v) ** 2;
    if (d >= bd || apart(cell.W, u, v, at(p), at(q))) continue;
    bd = d;
    best = cell.L[q * N + p];
  }
  return best;
}

// 残るすき間をふさぐ縦の面: 段のついたまま終わる壁の端（道が横切る所など）では、区画の面と隣のマスの面の高さがそろわない。
// マスの縁と壁の先の線に沿って、両側の面の高さが eps m より違う所の四角形 [[x, z, 下, 上], [x, z, 下, 上], nx, nz] を返す
// （n: 低い側へ向く向き）。T: 地形（near・pieces・h）、b: 範囲（マスの中心が入るもの）
export function cliffSeams(T, b, eps = 0.06) {
  const g = T.near, out = [], cols = g.cols;
  if (!T.pieces) return out;
  const X = (u) => (u - g.bx) / g.ax, Z = (v) => (v - g.bz) / g.az;
  // 点 (u0, v0) から (u1, v1) への辺の両側（法線 (nu, nv) の ± d）の高さを、区間ごとに比べる。壁の線 W が横切る区間は細かく分け、
  // 横切る所だけ除く
  const edge = (u0, v0, u1, v1, nu, nv, W) => {
    const d = 0.003, at = (s, k) => [u0 + (u1 - u0) * s + nu * d * k, v0 + (v1 - v0) * s + nv * d * k], h = (s, k) => T.h(X(at(s, k)[0]), Z(at(s, k)[1]));
    const part = (s0, s1, depth) => {
      const e = (s1 - s0) * 0.02, P = [s0 + e, (s0 + s1) / 2, s1 - e];
      if (W && ([1, -1].some((k) => apart(W, ...at(s0, k), ...at(s1, k))) || P.some((t) => apart(W, ...at(t, 1), ...at(t, -1))))) {
        if (depth) {
          part(s0, P[1], depth - 1);
          part(P[1], s1, depth - 1);
        }
        return;
      }
      const a0 = h(P[0], 1), a1 = h(P[2], 1), b0 = h(P[0], -1), b1 = h(P[2], -1), f = Math.abs(a0 - b0) > Math.abs(a1 - b1) ? a0 - b0 : a1 - b1;
      if (Math.abs(f) < eps) return;
      const p = at(s0, 0), q = at(s1, 0), k = f > 0 ? -1 : 1, nx = (nu * k) / g.ax, nz = (nv * k) / g.az, l = Math.hypot(nx, nz) || 1;
      out.push([[X(p[0]), Z(p[1]), Math.min(a0, b0), Math.max(a0, b0)], [X(q[0]), Z(q[1]), Math.min(a1, b1), Math.max(a1, b1)], nx / l, nz / l]);
    };
    for (let i = 0; i < 6; i++) part(i / 6, (i + 1) / 6, 4);
  };
  for (const [i, A] of T.pieces) {
    const { c, r } = A, x = X(c + 0.5), z = Z(r + 0.5);
    if (x < b.minX || x >= b.maxX || z < b.minZ || z >= b.maxZ) continue;
    const near = (j) => {
      const B = T.pieces.get(j);
      const shift = (w, C) => ({ a: [w.a[0] + C.c, w.a[1] + C.r], b: [w.b[0] + C.c, w.b[1] + C.r], e: w.e });
      return A.W.filter((w) => !w.ext).map((w) => shift(w, A)).concat(B ? B.W.filter((w) => !w.ext).map((w) => shift(w, B)) : []);
    };
    edge(c + 1, r, c + 1, r + 1, -1, 0, near(i + 1));
    edge(c, r + 1, c + 1, r + 1, 0, -1, near(i + cols));
    if (!T.pieces.has(i - 1)) edge(c, r, c, r + 1, 1, 0, near(i - 1));
    if (!T.pieces.has(i - cols)) edge(c, r, c + 1, r, 0, 1, near(i - cols));
    for (const w of A.W) {
      if (w.q?.soft) { // 堤の斜面の外周の辺: 外の地面の平面と辺の高さの残りの差
        let t0 = 0, t1 = 1;
        for (const [p, q] of [[w.a[0], w.b[0]], [w.a[1], w.b[1]]]) {
          if (Math.abs(q - p) < 1e-9) {
            if (p < 0 || p > 1) t1 = -1;
            continue;
          }
          const s = -p / (q - p), t = (1 - p) / (q - p);
          t0 = Math.max(t0, Math.min(s, t));
          t1 = Math.min(t1, Math.max(s, t));
        }
        if (t1 - t0 < 1e-3) continue;
        const at = (t) => [c + w.a[0] + (w.b[0] - w.a[0]) * t, r + w.a[1] + (w.b[1] - w.a[1]) * t], l = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) || 1;
        edge(...at(t0), ...at(t1), -(w.b[1] - w.a[1]) / l, (w.b[0] - w.a[0]) / l, null);
        continue;
      }
      if (!w.ext) continue;
      const l = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) || 1;
      // マスの中だけ
      let t = 1;
      for (const [p, q] of [[w.a[0], w.b[0]], [w.a[1], w.b[1]]]) if (q > 1) t = Math.min(t, (1 - p) / (q - p)); else if (q < 0) t = Math.min(t, p / (p - q));
      if (t <= 0) continue;
      edge(c + w.a[0], r + w.a[1], c + w.a[0] + (w.b[0] - w.a[0]) * t, r + w.a[1] + (w.b[1] - w.a[1]) * t, -(w.b[1] - w.a[1]) / l, (w.b[0] - w.a[0]) / l, null);
    }
  }
  return out;
}
