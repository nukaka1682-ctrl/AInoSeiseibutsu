import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { DATUM, LATTICE, Terrain } from '../../src/world/terrain.js';
import { latticeFor } from '../../src/data/terrainbake.js';
import { MeshWriter } from '../../src/world/meshwriter.js';
import { LocalProjection } from '../../src/geo.js';
import { DYKES, clipDykes, dykeLocator, dykeOpenings, dykePaths, dykeSegs, dykeTest, dykeTin, dykeTrees, offDykes, projectDykes } from '../../src/world/dykedata.js';
import { buildDykes } from '../../src/world/dykes.js';

const P = new LocalProjection(LATTICE.lat, LATTICE.lon);
function synth(elev) {
  const [n, w] = P.unproject(-200, -200), [s, e] = P.unproject(200, 200);
  const g = latticeFor({ s, w, n, e });
  const data = new Float32Array(g.cols * g.rows);
  for (let r = 0; r < g.rows; r++) for (let c = 0; c < g.cols; c++) {
    const [x, z] = P.project(g.lat - r * g.dLat, g.lon + c * g.dLon);
    data[r * g.cols + c] = elev(x, z);
  }
  return new Terrain({ near: { ...g, data } }, P);
}
// 試し用の堤: 東へ進み（川は北、陸は南）、天端 y = 6、足元 y = −2（幅 8 m）、陸の斜面の足元 y = 2（天端の縁から 11 m）。
// x = 20〜50 は天端の縁が垂直の壁（下 y = 1）、x > 90 は天端がそのまま陸へ続く
const row = (x, more = {}) => [...P.unproject(x, 0.25 * Math.sin(x / 40)), DATUM + 6, DATUM - 2, 8, more.crest ?? 5, more.land ?? 11, DATUM + (more.g ?? 2)];
const SPEC = {
  id: 't', path: { w: 3.6, gap: 0.1 }, foot: { w: 4, surface: 'gravel' }, parapet: [1, 1, 1], stairs: [], openings: [],
  rows: [row(-120), row(-60), row(-20), row(19), row(20, { crest: 4.4, land: 4.4, g: 1 }), row(50, { crest: 4.4, land: 4.4, g: 1 }), row(51), row(89), row(90, { crest: 6, land: 6, g: 6 }), row(120, { crest: 6, land: 6, g: 6 })],
};
const spec = (more = {}) => projectDykes(P, DATUM, [{ ...SPEC, ...more }]);
// 堤のまわりの地面: 5 m の格子になまった形
const ground = (x, z) => DATUM + (z < -8 ? -2 : z < 0 ? -2 + (z + 8) : z < 5 ? 6 : x > 90 ? 6 : z < 11 ? 6 - ((z - 5) * 4) / 6 : 2);

test('堤の断面: 表は岸に沿って並び、斜面・天端・陸の斜面が折り重ならない', () => {
  const D = projectDykes(P);
  assert.deepEqual(D.map((d) => d.id), ['moulins', 'amidonniers']);
  assert.ok(Math.abs(D[0].length - 960) < 15 && Math.abs(D[1].length - 3290) < 30, D.map((d) => d.length.toFixed(0)).join(' '));
  for (const d of D) {
    d.secs.forEach((a, i) => {
      assert.ok(a.T[2] - a.F[2] > 4.5 && a.run > 1 && a.run < 11, `${d.id} ${a.s.toFixed(0)}`);
      const b = d.secs[i + 1];
      if (!b) return;
      assert.ok(b.s > a.s && Math.abs(b.T[2] - a.T[2]) < 1.1);
      for (const k of ['F', 'T', 'C', 'G']) assert.ok((b[k][0] - a[k][0]) * a.tx + (b[k][1] - a[k][1]) * a.tz > 0, `${d.id} ${k} ${a.s.toFixed(0)}`);
    });
  }
  // 川の側: 左岸は東、右岸は南から西
  assert.ok(D[0].secs[10].nx > 0.5 && D[1].secs[5].nz > 0.9);
  // 右岸のスポーツ場の横（端から 250〜410 m）は、足元まで約 5 m の垂直の壁
  const wall = D[1].secs.filter((q) => q.wall);
  assert.ok(wall.every((q) => q.s > 240 && q.s < 420) && Math.abs(wall[wall.length - 1].T[2] - wall[wall.length - 1].low - 5.5) < 0.3);
  // 範囲を絞ると、中の区間だけになる
  const [x, z] = P.project(43.6071, 1.417), c = clipDykes(D, { minX: x - 50, maxX: x + 50, minZ: z - 50, maxZ: z + 50 });
  assert.ok(c.length === 1 && c[0].id === 'amidonniers' && c[0].secs.length < 20 && c[0].secs.length > 2);
});

test('堤の地形: 45° の斜面と天端が平らな面になり、外の地面とは辺の高さでつながる', () => {
  const T = synth(ground), D = spec(), tin = dykeTin(D);
  T.setTin(tin.tris, tin.soft, tin.inner);
  T.setCliffs(tin.walls);
  T.solveCliffs();
  const loc = dykeLocator(D), axis = (x) => 0.25 * Math.sin(x / 40);
  for (const x of [-100, -47.3, -12, 0, 70]) {
    const z = axis(x);
    for (const [d, y] of [[-7, -1], [-4, 2], [-1, 5], [1, 6], [4.5, 6], [8, 4], [10, 2 + 4 / 6]]) assert.ok(Math.abs(T.h(x, z + d) - y) < 0.12, `(${x}, ${d}) ${T.h(x, z + d).toFixed(2)} ≠ ${y}`);
    // 足元の外（川の側）と、陸の斜面の足元の外: 段がない
    assert.ok(Math.abs(T.h(x, z - 8.2) + 2) < 0.12 && Math.abs(T.h(x, z - 12) + 2) < 0.12, `足元 (${x}) ${T.h(x, z - 8.2)}`);
    assert.ok(Math.abs(T.h(x, z + 11.2) - 2) < 0.12 && Math.abs(T.h(x, z + 14) - 2) < 0.15, `陸 (${x}) ${T.h(x, z + 11.2)}`);
  }
  // 垂直の壁の区間: 縁のすぐ外が 5 m 低い
  assert.ok(Math.abs(T.h(35, axis(35) + 4.2) - 6) < 0.1 && Math.abs(T.h(35, axis(35) + 4.6) - 1) < 0.2, `${T.h(35, axis(35) + 4.6)}`);
  assert.equal(tin.walls.filter((q) => q.concrete === 'plain' && q.noParapet).length, tin.walls.length);
  // 天端が続く区間: 天端の縁の外も同じ高さ
  assert.ok(Math.abs(T.h(105, axis(105) + 6.3) - 6) < 0.1);
  // 重ねる面は斜面の折れ目で切れて、頂点がすべて面の上に乗る
  const w = new MeshWriter({ drape: T, lift: 0 });
  w.quad([-40, 0, -14], [-10, 0, -14], [-10, 0, 14], [-40, 0, 14], [0, 1, 0], [0, 0], [1, 0], [1, 1], [0, 1], [1, 1, 1]);
  let onSlab = 0;
  for (let i = 0; i < w.pos.length; i += 3) {
    const [x, y, z] = [w.pos[i], w.pos[i + 1], w.pos[i + 2]], m = loc(x, z), want = m.d < -8 ? -2 : m.d < 0 ? 6 + m.d : m.d < 5 ? 6 : m.d < 11 ? 6 - ((m.d - 5) * 4) / 6 : 2;
    assert.ok(Math.abs(y - want) < 0.16, `(${x.toFixed(1)}, ${m.d.toFixed(2)}) ${y.toFixed(2)} ≠ ${want.toFixed(2)}`);
    if (m.d > -7.5 && m.d < -0.5) onSlab++;
  }
  assert.ok(onSlab > 10);
  // 面の向き: 斜面は 45°、足元の道は斜面を見ない
  const n = T.normal(-30, axis(-30) - 4, []), f = T.normal(-30, axis(-30) - 9, []);
  assert.ok(Math.abs(n[1] - Math.SQRT1_2) < 0.03 && n[2] < -0.65, n.join());
  assert.ok(f[1] > 0.98, f.join());
  // とげを取る処理から外す格子点
  assert.ok(T.tinNodes().size > 100);
});

test('堤の道: 天端の遊歩道は手すり壁のすぐ後ろ、足元の道は斜面のすぐ外へ。幅 3 m の車道は歩く道に', () => {
  const D = spec(), road = (id, type, width, pts, more = {}) => ({ id, type, width, pts, nodeIds: pts.map((_, i) => `${id}_${i}`), layer: 0, ...more });
  const roads = [
    road(1, 'pedestrian', 6, [[-110, 4.5], [-50, 3.2], [15, 4.4], [80, 3.9]]),
    road(2, 'residential', 3, [[-119, -13], [-40, -11.5], [30, -7], [118, -12]]), // 足元の道（地図では幅 3 m の車道、線は斜面にかかる）
    road(3, 'steps', 1.5, [[0, 3], [6, -9]]), // 斜面の階段
    road(4, 'footway', 2, [[-50, 3.2], [-50, 30]]), // 天端から陸へ下りる道
    road(5, 'residential', 6, [[-100, 25], [100, 25]], { name: 'Rue' }), // 離れた通り
    road(6, 'footway', 2, [[60, -40], [60, 20]]), // 堤を横切る道（沿っていない）
  ];
  roads[3].nodeIds[0] = roads[0].nodeIds[1]; // 天端の道とつながる
  assert.ok(dykePaths(roads, D) >= 2);
  const loc = dykeLocator(D, 40), get = (id) => roads.find((r) => r.id === id), mid = 0.45 + 0.1 + 1.8;
  assert.deepEqual([get(1).type, get(1).width, get(1).surface], ['footway', 3.6, 'asphalt']);
  for (const [x, z] of get(1).pts) assert.ok(Math.abs(loc(x, z).d - mid) < 0.05, `天端 (${x.toFixed(0)}) ${loc(x, z).d.toFixed(2)}`);
  assert.deepEqual([get(2).type, get(2).width, get(2).surface], ['footway', 4, 'gravel']);
  for (const [x, z] of get(2).pts) assert.ok(Math.abs(loc(x, z).d + 8 + 0.3 + 2) < 0.05, `足元 (${x.toFixed(0)}) ${loc(x, z).d.toFixed(2)}`);
  assert.equal(get(3), undefined);
  assert.ok(Math.abs(loc(...get(4).pts[0]).d - mid) < 0.05 && get(4).pts[1][1] === 30);
  assert.deepEqual(get(5).pts, [[-100, 25], [100, 25]]);
  assert.deepEqual(get(6).pts, [[60, -40], [60, 20]]);
  for (const r of roads) assert.equal(r.pts.length, r.nodeIds.length);
});

test('堤の手すり壁・木・岸壁の線', () => {
  const [d] = spec({ openings: [[...P.unproject(-80, 0), 4]], fence: [P.unproject(20, 0), P.unproject(50, 0)] }), loc = dykeLocator([d], 40);
  const roads = [{ id: 1, type: 'footway', width: 2, bridge: true, pts: [[70, -40], [70, 3]] }, { id: 2, type: 'primary', width: 12, bridge: true, pts: [[-10, -40], [-10, 40]] }];
  d.open = dykeOpenings(d, roads, P);
  assert.equal(d.open.length, 2); // 決めた切れ目と、歩道橋のたもと（上を越える車道の橋では切らない）
  const at = (x) => loc(x, 0.25 * Math.sin(x / 40)).s, segs = dykeSegs([d], P);
  const covered = (x, off) => segs.some((q) => {
    const [a, b] = [loc(q.ax, q.az), loc(q.bx, q.bz)];
    return Math.abs(a.d - off) < 0.1 && a.s <= at(x) && b.s >= at(x);
  });
  assert.ok(covered(-60, 0.225) && covered(-10, 0.225) && !covered(-80, 0.225) && !covered(70, 0.225));
  assert.ok(covered(35, 4.25) && !covered(60, 4.25)); // 壁の上の金網の柵
  // 木: 斜面の上の木は足元へ、遊歩道の上の木は草の縁へ。離れた木はそのまま
  const T = dykeTrees([{ x: -40, z: -5, h: 9 }, { x: -40, z: 2.5, h: 12 }, { x: -40, z: 20, h: 8 }], [d]).map((t) => loc(t.x, t.z).d);
  assert.ok(T[0] < -8 - 0.3 - 4 && T[1] > 0.45 + 0.1 + 3.6 && T[1] < 5.1 && T[2] > 19);
  // 岸壁の線は堤の上で切る
  const pts = [];
  for (let x = -190; x <= 190; x += 5) pts.push({ x, z: -6, top: 0, bot: -4 });
  const cut = offDykes([{ pts }], [d]);
  assert.equal(cut.length, 2);
  assert.ok(cut.every((c) => c.pts.every((p) => p.x < -119 || p.x > 119)));
  assert.ok(dykeTest([d])(0, -4) && !dykeTest([d])(0, -20));
});

test('堤の描画: 板・草・手すり壁が面の上に乗る', () => {
  const D = spec(), mat = new THREE.MeshBasicMaterial(), mats = { flat: { dyke: mat, grass: mat }, concrete: mat, raised: { post: mat } };
  D[0].open = [[100, 104]];
  D[0].stairs = [[P.unproject(-70, 0), P.unproject(-62, -9)]];
  const g = buildDykes(D, mats, P), loc = dykeLocator(D, 40), kinds = new Set(g.children.map((m) => m.name));
  assert.deepEqual([...kinds].sort(), ['dyke-grass', 'dyke-iron', 'dyke-slab', 'dyke-solid']);
  let top = -Infinity;
  for (const m of g.children) {
    const p = m.geometry.attributes.position, n = m.geometry.attributes.normal;
    for (let i = 0; i < p.count; i++) {
      const q = loc(p.getX(i), p.getZ(i));
      if (m.name === 'dyke-slab') {
        assert.ok(Math.abs(p.getY(i) - (6 + Math.max(-8, q.d) + 0.06)) < 0.15, `${q.d.toFixed(2)} ${p.getY(i).toFixed(2)}`);
        assert.ok(n.getY(i) > 0.6 && n.getY(i) < 0.8);
      }
      if (m.name === 'dyke-grass') assert.ok(q.d > 4 && n.getY(i) > 0.7);
      if (m.name === 'dyke-solid' && q.d > 0 && q.s > 20 && (q.s < 45 || q.s > 60)) top = Math.max(top, p.getY(i));
    }
  }
  assert.ok(Math.abs(top - 6.88) < 0.02, `手すり壁の上端 ${top}`);
});
