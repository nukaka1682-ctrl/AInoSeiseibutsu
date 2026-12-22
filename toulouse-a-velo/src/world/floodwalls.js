// 運河の水面より低い道と、水のあいだの防水壁。
// 運河沿いの大通りは橋の下を掘割りでくぐり、道は運河の水面より 1〜2 m 低い（Port Saint-Étienne〜Pont Montaudran、
// Pont des Minimes、Pont Mendès France）。地形モデルでは薄い壁が消えて、水面の縁が宙に浮いて見えていた。実物は水面の少し上までの
// コンクリートの壁と、その上の柵（写真帖 K13-089・160: 白っぽい縦の板の柵、H10-058・059: 明るい灰色の手すり）。
import * as THREE from 'three';
import { Grid, closestOnSegment, hash01, signedArea } from '../geo.js';
import { MeshWriter } from './meshwriter.js';
import { CAR_ROADS } from './parse.js';
import { RAIL_COL, WALL_COL, trenchFenceAt, writeBalustrade, writeRailing } from './railbridges.js';

const STEP = 2.5; // 水際を調べる間隔（m）
const TOP = 0.45; // 壁の上端の、水面からの高さ（m）
const THICK = 0.36; // 壁の厚さ（m）
const FLAT_UV = [0.5, 0.5];

// 防水壁の線。water: 水域（ground.js。運河だけ）、roads: 道、waterDepthAt(x, z): 水の深さ（陸なら 0）。
// 道のそば（中心から near m 以内）で、岸のすぐ外の地面が水面より低い所を、水際に沿ってつなぐ（抜けは gap m まで、両端は水面より
// 高い地面まで延ばす）。返り値: [{ pts: [{ x, z, nx, nz（陸の側）, top, bot }…], kind: 上の柵 }]
export function findFloodWalls(terrain, water, roads, waterDepthAt, { near = 10.5, low = 0.1, minLen = 12, gap = 10, fences = [] } = {}) {
  const grid = new Grid(20), segs = [];
  for (const r of roads) {
    if (!CAR_ROADS.has(r.type) || r.bridge || r.tunnel) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      grid.insertSegment(...r.pts[i], ...r.pts[i + 1], segs.length);
      segs.push([...r.pts[i], ...r.pts[i + 1]]);
    }
  }
  const lowRoad = (x, z, wl) => {
    let hit = false;
    grid.queryPoint(x, z, near, (k) => {
      if (hit) return;
      const c = closestOnSegment(x, z, ...segs[k]);
      if (c.d2 < near * near && terrain.h(c.x, c.z) < wl + 0.2) hit = true;
    });
    return hit;
  };
  const out = [];
  for (const a of water) {
    if (a.kind !== 'canal' || a.patch) continue;
    for (const [ring, hole] of [[a.outer, false], ...(a.holes || []).map((h) => [h, true])]) {
      const s = (signedArea(ring) > 0 ? 1 : -1) * (hole ? -1 : 1), P = [];
      for (let i = 0; i < ring.length; i++) {
        const p = ring[i], q = ring[(i + 1) % ring.length], L = Math.hypot(q[0] - p[0], q[1] - p[1]);
        if (L < 1e-6) continue;
        const n = Math.max(1, Math.round(L / STEP)), nx = ((q[1] - p[1]) / L) * s, nz = (-(q[0] - p[0]) / L) * s;
        for (let k = 0; k < n; k++) {
          const x = p[0] + ((q[0] - p[0]) * k) / n, z = p[1] + ((q[1] - p[1]) * k) / n, wl = terrain.waterLevel(x, z, a);
          const g = Math.min(...[0.6, 2, 4].map((o) => terrain.h(x + nx * o, z + nz * o)));
          const land = !(waterDepthAt(x + nx * 0.6, z + nz * 0.6) > 0);
          P.push({ x, z, nx, nz, wl, g, land, on: land && g < wl + low && lowRoad(x, z, wl) });
        }
      }
      const n = P.length, first = P.findIndex((p) => !p.on);
      if (n < 6 || !P.some((p) => p.on)) continue;
      // 印の付いた点の続き（輪を 1 周。抜けは gap m まで）
      const at = (i) => P[(first + i + n) % n], runs = [], G = Math.round(gap / STEP);
      for (let i = 0; i < n; i++) {
        if (!at(i).on) continue;
        const last = runs[runs.length - 1];
        if (last && i - last[1] <= G && Array.from({ length: i - last[1] - 1 }, (_, k) => at(last[1] + 1 + k)).every((p) => p.land)) last[1] = i;
        else runs.push([i, i]);
      }
      for (const [i0, i1] of runs) {
        if ((i1 - i0) * STEP < minLen) continue;
        let a0 = i0, a1 = i1;
        for (let k = 0; k < 3 && at(a0 - 1).land; k++) a0--;
        for (let k = 0; k < 3 && at(a1 + 1).land; k++) a1++;
        const pts = [];
        for (let i = a0; i <= a1; i++) {
          const p = at(i), v = [at(i - 1), p, at(i + 1)];
          let nx = v.reduce((t, q) => t + q.nx, 0), nz = v.reduce((t, q) => t + q.nz, 0);
          const l = Math.hypot(nx, nz) || 1;
          pts.push({ x: p.x, z: p.z, nx: nx / l, nz: nz / l, top: p.wl + TOP, wl: p.wl, bot: Math.min(p.g, p.wl) - 0.5 });
        }
        const m = pts[pts.length >> 1];
        out.push({ pts, kind: trenchFenceAt(fences, m.x, m.z, ['slats']) || 'light' });
      }
    }
  }
  return out;
}

// 防水壁の水際か（ground.js: ここには草の土手や石の岸を作らない）
export function onFloodWall(list) {
  const grid = new Grid(20), segs = [];
  for (const { pts } of list) for (let i = 0; i + 1 < pts.length; i++) {
    grid.insertSegment(pts[i].x, pts[i].z, pts[i + 1].x, pts[i + 1].z, segs.length);
    segs.push([pts[i].x, pts[i].z, pts[i + 1].x, pts[i + 1].z]);
  }
  return (x, z, r = 1) => {
    let hit = false;
    grid.queryPoint(x, z, r, (k) => {
      if (!hit && closestOnSegment(x, z, ...segs[k]).d2 < r * r) hit = true;
    });
    return hit;
  };
}

// 当たり判定の線分（壁の陸の側の面）
export function floodSegments(list) {
  return list.flatMap(({ pts }) => pts.slice(1).map((b, i) => ({ ax: pts[i].x, az: pts[i].z, bx: b.x, bz: b.z })));
}

export function buildFloodWalls(list, mats) {
  const group = new THREE.Group();
  group.name = 'flood-walls';
  for (const { pts, kind } of list) {
    const face = new MeshWriter(), flat = new MeshWriter(), iron = new MeshWriter();
    let s = 0;
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = pts[i], b = pts[i + 1], L = Math.hypot(b.x - a.x, b.z - a.z), t = 0.92 + hash01(Math.floor(s / 5), 47) * 0.12, c = WALL_COL.grey.map((v) => v * t);
      const A = [a.x + a.nx * THICK, a.z + a.nz * THICK], B = [b.x + b.nx * THICK, b.z + b.nz * THICK]; // 陸の側の面
      const n = [(a.nx + b.nx) / 2, 0, (a.nz + b.nz) / 2];
      const quad = (w, p, q, y0a, y0b, y1a, y1b, nn, uv) => {
        // 表が nn を向く並び
        const flip = (q[0] - p[0]) * nn[2] - (q[1] - p[1]) * nn[0] < 0, [P, Q, ya, yb, ta, tb, u, v] = flip ? [q, p, y0b, y0a, y1b, y1a, s + L, s] : [p, q, y0a, y0b, y1a, y1b, s, s + L];
        const U = (k, y) => (uv ? [k / 4, y / 4] : FLAT_UV);
        w.quad([P[0], ya, P[1]], [Q[0], yb, Q[1]], [Q[0], tb, Q[1]], [P[0], ta, P[1]], nn, U(u, ya), U(v, yb), U(v, tb), U(u, ta), c);
      };
      quad(face, A, B, a.bot, b.bot, a.top, b.top, n, true);
      quad(flat, [a.x, a.z], [b.x, b.z], a.wl - 1, b.wl - 1, a.top, b.top, [-n[0], 0, -n[2]], false);
      // 笠（両側へ 4 cm 出る）
      const o = 0.04, cap = c.map((v) => v * 1.06), V = (p, k, y) => [p.x + p.nx * k, y, p.z + p.nz * k];
      const [p, q] = (b.x - a.x) * n[2] - (b.z - a.z) * n[0] < 0 ? [b, a] : [a, b];
      flat.quad(V(p, THICK + o, p.top), V(q, THICK + o, q.top), V(q, -o, q.top), V(p, -o, p.top), [0, 1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, cap);
      flat.quad(V(p, THICK + o, p.top - 0.12), V(q, THICK + o, q.top - 0.12), V(q, THICK + o, q.top), V(p, THICK + o, p.top), n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, cap);
      s += L;
    }
    const line = pts.map((p) => [p.x + (p.nx * THICK) / 2, p.z + (p.nz * THICK) / 2, p.top]);
    if (kind === 'slats') writeBalustrade(flat, line, true);
    else writeRailing(iron, line, RAIL_COL[kind] || RAIL_COL.light, false);
    for (const [w, mat, shadow] of [[face, mats.concrete, true], [flat, mats.raised.post, true], [iron, mats.raised.post, false]]) {
      if (w.empty) continue;
      const m = new THREE.Mesh(w.toGeometry(), mat);
      m.castShadow = shadow;
      m.receiveShadow = true;
      m.matrixAutoUpdate = false;
      m.name = 'flood-wall';
      group.add(m);
    }
  }
  return group;
}
