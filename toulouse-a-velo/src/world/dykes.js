// ガロンヌ川の堤の描画（断面と位置は dykedata.js）: コンクリートの板の斜面・草・丸い笠の手すり壁・階段・金網の柵
import * as THREE from 'three';
import { hash01 } from '../geo.js';
import { MeshWriter } from './meshwriter.js';
import { crestSpans, dykeLocator, fenceRange, onCrest, pathEdge } from './dykedata.js';

const LIFT = 0.06; // 地形の平面から、上に重ねる面（板・草）を浮かせる高さ
export const DYKE_TEX = { u: 20, v: 16 }; // 板のテクスチャの 1 周（m。横は堤に沿って、縦は斜面を足元から上へ）

// 手すり壁の断面 [陸の側への位置, 天端からの高さ]: 厚さ 45 cm、丸い笠
const CAP = [[-0.02, -0.2], [-0.02, 0.68], [0.03, 0.78], [0.11, 0.85], [0.225, 0.88], [0.34, 0.85], [0.42, 0.78], [0.47, 0.68], [0.47, -0.1]];
const RUST = [0.42, 0.3, 0.24], WIRE = [0.5, 0.52, 0.52], IRON = [0.24, 0.26, 0.27], GRASS = [0.96, 0.98, 0.86], STAIR = [0.86, 0.83, 0.75];
const FLAT_UV = [0.5, 0.5];

export function buildDykes(dykes, mats, proj) {
  const group = new THREE.Group(), cells = new Map(), CHUNK = 250;
  group.name = 'dykes';
  const W = (d, s) => {
    const k = `${d.id},${Math.floor(s / CHUNK)}`;
    if (!cells.has(k)) cells.set(k, { slab: new MeshWriter(), grass: new MeshWriter(), solid: new MeshWriter(), iron: new MeshWriter() });
    return cells.get(k);
  };
  const V = (p, up = LIFT) => [p[0], p[2] + up, p[1]];
  const tri = (w, a, b, c, uv, col) => {
    const ux = b[0] - a[0], uy = b[2] - a[2], uz = b[1] - a[1], vx = c[0] - a[0], vy = c[2] - a[2], vz = c[1] - a[1];
    let n = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
    const l = Math.hypot(...n);
    if (l < 1e-3) return;
    n = n.map((v) => (v / l) * Math.sign(n[1] || 1));
    w.tri(V(a), V(b), V(c), n, uv(a), uv(b), uv(c), col);
  };
  for (const d of dykes) {
    const { secs } = d;
    for (let i = 0; i + 1 < secs.length; i++) {
      // 長い区間は 50 m ごとに分ける（光の当たり方は同じ平面のまま。区切りごとにまとめるため）
      const a0 = secs[i], b0 = secs[i + 1], n = Math.max(1, Math.ceil((b0.s - a0.s) / 50));
      const mixP = (p, q, f) => p.map((v, k) => v + (q[k] - v) * f), mixS = (f) => ({ s: a0.s + (b0.s - a0.s) * f, F: mixP(a0.F, b0.F, f), T: mixP(a0.T, b0.T, f), C: mixP(a0.C, b0.C, f), G: mixP(a0.G, b0.G, f), crest: a0.crest + (b0.crest - a0.crest) * f });
      for (let k = 0; k < n; k++) {
        const a = mixS(k / n), b = mixS((k + 1) / n), w = W(d, a.s), len = (q) => Math.hypot(q.T[0] - q.F[0], q.T[1] - q.F[1], q.T[2] - q.F[2]);
        const at = new Map([[a.F, [a.s / DYKE_TEX.u, 0]], [b.F, [b.s / DYKE_TEX.u, 0]], [a.T, [a.s / DYKE_TEX.u, len(a) / DYKE_TEX.v]], [b.T, [b.s / DYKE_TEX.u, len(b) / DYKE_TEX.v]]]), uv = (p) => at.get(p);
        tri(w.slab, a.T, b.T, b.F, uv);
        tri(w.slab, a.T, b.F, a.F, uv);
        // 草: 遊歩道の外の天端の縁と、陸の側の斜面
        const g = (p) => [p[0] / 6, -p[1] / 6], e = pathEdge(d) + 0.05, E = (q) => mixP(q.T, q.C, Math.min(1, e / q.crest));
        if (a.crest > e || b.crest > e) {
          const [p, q] = [E(a), E(b)];
          tri(w.grass, p, q, b.C, g, GRASS);
          tri(w.grass, p, b.C, a.C, g, GRASS);
        }
        if (!a0.wall && !b0.wall) {
          tri(w.grass, a.C, b.C, b.G, g, GRASS);
          tri(w.grass, a.C, b.G, a.G, g, GRASS);
        }
      }
    }
    // 手すり壁
    const cap = (w, s, dir) => { // 切れ目・端の断面
      const P = CAP.map(([o, h]) => onCrest(secs, s, o, h)), t = onCrest(secs, s + 0.5, 0), u = onCrest(secs, s - 0.5, 0), l = Math.hypot(t[0] - u[0], t[2] - u[2]) || 1, nn = [((t[0] - u[0]) / l) * dir, 0, ((t[2] - u[2]) / l) * dir];
      for (let k = 1; k + 1 < P.length; k++) w.tri(P[0], P[k], P[k + 1], nn, FLAT_UV, FLAT_UV, FLAT_UV, d.parapet);
    };
    const spans = crestSpans(secs, d.open || [], 6);
    spans.forEach(([s0, s1], i) => {
      const w = W(d, s0).solid, k = 0.93 + hash01(Math.round(s0 / 6), 41) * 0.12, col = d.parapet.map((c) => c * k);
      let v = 0;
      for (let j = 0; j + 1 < CAP.length; j++) {
        const [o0, h0] = CAP[j], [o1, h1] = CAP[j + 1], a = onCrest(secs, s0, o0, h0), b = onCrest(secs, s1, o0, h0), c = onCrest(secs, s1, o1, h1), e = onCrest(secs, s0, o1, h1), dv = Math.hypot(o1 - o0, h1 - h0);
        const L = Math.hypot(b[0] - a[0], b[2] - a[2]) || 1, lx = (b[2] - a[2]) / L, lz = -(b[0] - a[0]) / L; // 川へ向く向き
        const n = [(lx * (h1 - h0)) / dv, (o1 - o0) / dv, (lz * (h1 - h0)) / dv];
        w.quad(a, b, c, e, n, [s0 / 4, v / 4], [s1 / 4, v / 4], [s1 / 4, (v + dv) / 4], [s0 / 4, (v + dv) / 4], col);
        v += dv;
      }
      if (!i || Math.abs(spans[i - 1][1] - s0) > 0.05) cap(w, s0, -1);
      if (i + 1 === spans.length || Math.abs(spans[i + 1][0] - s1) > 0.05) cap(w, s1, 1);
    });
    for (const st of d.stairs || []) writeStairs(W, d, st.map((ll) => proj.project(...ll)));
    const f = d.fence && fenceRange(d, proj);
    if (f) writeMeshFence(W, d, f);
  }
  const order = { slab: -29.4, grass: -29.6 };
  for (const c of cells.values()) {
    for (const [k, mat] of [['slab', mats.flat.dyke], ['grass', mats.flat.grass], ['solid', mats.concrete], ['iron', mats.raised.post]]) {
      if (c[k].empty) continue;
      const m = new THREE.Mesh(c[k].toGeometry(), mat);
      if (order[k]) m.renderOrder = order[k];
      m.castShadow = k === 'solid' || k === 'iron';
      m.receiveShadow = true;
      m.matrixAutoUpdate = false;
      m.name = `dyke-${k}`;
      group.add(m);
    }
  }
  return group;
}

// 箱（中心の線 p → q、幅の半分 half、上の面の高さは p・q、下の面は depth 下）
function beam(w, p, q, half, depth, col) {
  const dx = q[0] - p[0], dz = q[2] - p[2], l = Math.hypot(dx, dz) || 1, sx = (-dz / l) * half, sz = (dx / l) * half;
  const A = (v, s, y) => [v[0] + sx * s, v[1] - y, v[2] + sz * s], U = FLAT_UV;
  w.quad(A(p, -1, 0), A(q, -1, 0), A(q, 1, 0), A(p, 1, 0), [0, 1, 0], U, U, U, U, col);
  for (const s of [-1, 1]) w.quad(A(p, s, depth), A(q, s, depth), A(q, s, 0), A(p, s, 0), [(sx * s) / half, 0, (sz * s) / half], U, U, U, U, col);
  for (const [v, s] of [[p, -1], [q, 1]]) w.quad(A(v, -1, depth), A(v, 1, depth), A(v, 1, 0), A(v, -1, 0), [(dx / l) * s, 0, (dz / l) * s], U, U, U, U, col);
}

// 斜面を斜めに下りる階段: 上端は天端から 1 m 川の側、下端は足元の道の際。踏み面 25〜30 cm、両側に黒っぽい鉄の手すり
function writeStairs(W, d, [top, bottom]) {
  const find = dykeLocator([d], 20), a = find(...top), b = find(...bottom);
  if (!a || !b) return;
  const w = W(d, a.s), at = (m, off) => [m.x - m.nx * off, m.z - m.nz * off];
  const A = at(a, -1), B = at(b, -b.run - 1), foot = footY(d, b.s), H = a.y - foot, n = Math.max(4, Math.round(H / 0.17)), L = Math.hypot(B[0] - A[0], B[1] - A[1]);
  const ux = (B[0] - A[0]) / L, uz = (B[1] - A[1]) / L, half = 0.8, P = (f, y) => [A[0] + (B[0] - A[0]) * f, y, A[1] + (B[1] - A[1]) * f];
  // 天端からの踊り場
  const c = at(a, 0.6);
  beam(w.solid, [c[0], a.y + 0.05, c[1]], [A[0] + a.nx * 0.5, a.y + 0.05, A[1] + a.nz * 0.5], 1, 1.8, STAIR);
  for (let i = 0; i < n; i++) beam(w.solid, P(i / n, a.y - (H * (i + 1)) / n + 0.02), P((i + 1) / n, a.y - (H * (i + 1)) / n + 0.02), half, 1.7, STAIR.map((v) => v * (i % 2 ? 1 : 0.97)));
  for (const s of [-1, 1]) {
    const side = (f, y) => [A[0] + (B[0] - A[0]) * f - uz * (half - 0.05) * s, y, A[1] + (B[1] - A[1]) * f + ux * (half - 0.05) * s], line = (f) => a.y - H * f;
    for (const h of [0.5, 0.95]) for (let k = 0; k < 8; k++) beam(w.iron, side(k / 8, line(k / 8) + h), side((k + 1) / 8, line((k + 1) / 8) + h), 0.025, 0.05, IRON);
    const m = Math.round(L / 1.5);
    for (let k = 0; k <= m; k++) {
      const p = side(k / m, line(k / m) + 0.95);
      beam(w.iron, [p[0] - ux * 0.025, p[1], p[2] - uz * 0.025], [p[0] + ux * 0.025, p[1], p[2] + uz * 0.025], 0.025, 1.05, IRON);
    }
  }
}
const footY = (d, s) => {
  let i = 0;
  while (i + 2 < d.secs.length && d.secs[i + 1].s < s) i++;
  const a = d.secs[i], b = d.secs[i + 1];
  return a.F[2] + ((b.F[2] - a.F[2]) * (s - a.s)) / (b.s - a.s);
};

// スポーツ場の横の高い金網: 3 m ごとの錆びた鉄の柱（高さ 3.6 m）と、横に張った針金
function writeMeshFence(W, d, [from, to]) {
  const o = pathEdge(d) + 0.1, h = 3.6, n = Math.round((to - from) / 3);
  for (let i = 0; i <= n; i++) {
    const s = from + ((to - from) * i) / n, p = onCrest(d.secs, s, o, h + (i % 2 ? 0 : 0.25)), q = onCrest(d.secs, s + 0.06, o, h + (i % 2 ? 0 : 0.25)), w = W(d, s).iron;
    beam(w, p, [q[0], p[1], q[2]], 0.03, h + 0.4, RUST);
    if (i === n) break;
    for (const y of [0.1, 1.2, 2.4, 3.5]) beam(w, onCrest(d.secs, s, o, y), onCrest(d.secs, s + (to - from) / n, o, y), 0.008, 0.016, WIRE);
  }
}
