import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { signedArea } from '../../src/geo.js';
import { gridPieces } from '../../src/world/gridpoly.js';
import { MeshWriter } from '../../src/world/meshwriter.js';

const areaOf = (p) => Math.abs(signedArea(p.outer)) - p.holes.reduce((s, h) => s + Math.abs(signedArea(h)), 0);
// 穴のあるぎざぎざの池
const wobble = (cx, cz, r, n, k, sign = 1) => Array.from({ length: n }, (_, i) => {
  const a = (sign * i * 2 * Math.PI) / n, q = r * (1 + 0.18 * Math.sin(a * k + 0.7) + 0.05 * Math.sin(a * 17));
  return [cx + q * Math.cos(a), cz + q * Math.sin(a)];
});

test('水面を升目で切る: 面積は変わらず、どの切れ端も 1 つの升目の中', () => {
  const outer = wobble(3, -5, 60, 90, 3), holes = [wobble(-12, 4, 13, 30, 2, -1), wobble(25, -20, 6, 14, 5, -1)];
  const P = gridPieces(outer, holes, 15);
  const total = Math.abs(signedArea(outer)) - holes.reduce((s, h) => s + Math.abs(signedArea(h)), 0);
  assert.ok(P.length > 40);
  assert.ok(Math.abs(P.reduce((s, p) => s + areaOf(p), 0) - total) < 1e-6 * total);
  for (const { outer: o } of P) {
    const xs = o.map((p) => p[0]), zs = o.map((p) => p[1]);
    assert.ok(Math.max(...xs) - Math.min(...xs) < 15 + 1e-6 && Math.max(...zs) - Math.min(...zs) < 15 + 1e-6);
  }
  // 1 つの升目に丸ごと入る島は、穴のまま残る
  const small = gridPieces([[1, 1], [14, 1], [14, 14], [1, 14]], [[[5, 5], [5, 9], [9, 9], [9, 5]]], 15);
  assert.ok(small.length === 1 && small[0].holes.length === 1);
});

test('升目の境の辺は、隣の切れ端とぴったり同じ点を使う（水面の細いすき間の線にならない）', () => {
  const P = gridPieces(wobble(0, 0, 50, 70, 4), [], 15), edges = new Map();
  const key = (p, q) => `${p[0]},${p[1]},${q[0]},${q[1]}`;
  for (const { outer } of P) outer.forEach((p, i) => edges.set(key(p, outer[(i + 1) % outer.length]), true));
  let shared = 0;
  for (const { outer } of P) outer.forEach((p, i) => {
    const q = outer[(i + 1) % outer.length];
    if (p[0] !== q[0] && p[1] !== q[1]) return; // 岸の辺
    assert.ok(edges.has(key(q, p)), `${p} → ${q}`);
    shared++;
  });
  assert.ok(shared > 60);
});

test('辺ごとに決める細分（MeshWriter の edge・face）: 隣り合う三角形が同じ点で切れ、内側の辺はどれもちょうど 2 枚で共有する', () => {
  // x = 7 で 3 m 落ちる段差のそばだけを細かく。3 枚の板を並べて描く
  const cliff = (a, b) => (a[0] < 7) !== (b[0] < 7);
  const w = new MeshWriter({ map: (x, y, z) => (x < 7 ? 3 : 0), maxEdge: 0.5, edge: cliff, face: () => false });
  for (let k = 0; k < 3; k++) w.quad([0, 0, k * 6], [16, 0, k * 6], [16, 0, k * 6 + 6], [0, 0, k * 6 + 6], [0, 1, 0], [0, 0], [1, 0], [1, 1], [0, 1], [1, 1, 1]);
  const pos = w.toGeometry().getAttribute('position'), count = new Map();
  const v = (i) => [pos.getX(i), pos.getZ(i)].map((t) => t.toFixed(4)).join(',');
  let area = 0;
  for (let i = 0; i < pos.count; i += 3) {
    const K = [v(i), v(i + 1), v(i + 2)];
    area += Math.abs((pos.getX(i + 1) - pos.getX(i)) * (pos.getZ(i + 2) - pos.getZ(i)) - (pos.getX(i + 2) - pos.getX(i)) * (pos.getZ(i + 1) - pos.getZ(i))) / 2;
    for (let j = 0; j < 3; j++) {
      const e = [K[j], K[(j + 1) % 3]].sort().join('|');
      count.set(e, (count.get(e) || 0) + 1);
    }
  }
  assert.ok(Math.abs(area - 16 * 18) < 1e-3);
  assert.ok(pos.count / 3 > 60, `三角形 ${pos.count / 3}`);
  for (const [e, n] of count) {
    const [a, b] = e.split('|').map((s) => s.split(',').map(Number));
    const border = (a[0] === b[0] && (a[0] === 0 || a[0] === 16)) || (a[1] === b[1] && (a[1] === 0 || a[1] === 18));
    assert.equal(n, border ? 1 : 2, e);
  }
});
