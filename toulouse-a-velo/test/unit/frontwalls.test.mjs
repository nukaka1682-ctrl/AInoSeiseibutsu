import test from 'node:test';
import assert from 'node:assert/strict';
import { frontWalls } from '../../src/world/frontwalls.js';
import { RoadNetwork } from '../../src/game/roadnet.js';
import { buildEnclosures } from '../../src/world/enclosures.js';

const road = (id, type, width, pts) => ({ id, type, width, pts, nodeIds: pts.map((_, i) => id * 100 + i), name: '' });
// 東西の住宅街の道（幅 6 m、z = 0）。北側（z > 0）に家が並ぶ
const house = (id, x0, x1, z0, z1, extra = {}) => {
  const outer = [[x0, z0], [x1, z0], [x1, z1], [x0, z1]];
  return { id, outer, holes: [], inside: [(x0 + x1) / 2, (z0 + z1) / 2], bounds: { minX: x0, minZ: z0, maxX: x1, maxZ: z1 }, tags: { building: 'yes' }, info: { levels: 2, height: 6.5 }, ...extra };
};

test('郊外の家の前の塀: 歩道の後ろに家ごとの塀と門、家の壁が歩道に接する家・大きな建物・旧市街には作らない', () => {
  const net = new RoadNetwork([road(1, 'residential', 6, [[-200, 0], [200, 0]])]);
  const houses = [house(1, -50, -40, 9, 18), house(2, -34, -24, 8, 17), house(3, -18, -8, 10, 19)];
  const W = frontWalls(houses, net);
  const walls = W.filter((w) => w[5] === 'garden'), gates = W.filter((w) => w[5] === 'gate');
  assert.ok(walls.length >= 3 && gates.length >= 3, `塀 ${walls.length}・門 ${gates.length}`);
  for (const w of W) {
    // 塀の線: 車道の端（3 m）＋縁石 0.2 m＋歩道 1.6〜2.2 m
    assert.ok(w[1] > 4.7 && w[1] < 5.5 && Math.abs(w[1] - w[3]) < 1e-9, `z ${w[1]}`);
    assert.ok(w[0] > -54 && w[2] < -4, `x ${w[0]}〜${w[2]}`);
  }
  // 塀 + 門で家の前がふさがる（家と家のすき間 6 m 以下はつなぐ）
  const covered = W.map((w) => [Math.min(w[0], w[2]), Math.max(w[0], w[2])]).sort((a, b) => a[0] - b[0]);
  for (let i = 0; i + 1 < covered.length; i++) assert.ok(covered[i + 1][0] - covered[i][1] < 1e-6, `すき間 ${covered[i][1]}〜${covered[i + 1][0]}`);
  // 高さ: 塀は上に生け垣・格子柵がのる高さ、門は 1.25〜1.55 m
  for (const w of walls) assert.ok(w[4] >= 1.35 && w[4] <= 1.95);
  for (const g of gates) assert.ok(g[4] >= 1.25 && g[4] <= 1.55 && g[6].color.length === 3);

  // 家の壁が車道の端から 4 m（歩道のすぐ後ろ）: 塀なし
  assert.equal(frontWalls([house(4, -10, 0, 4, 12)], net).length, 0);
  // 大きな建物（集合住宅）・店・旧市街: 塀なし
  assert.equal(frontWalls([house(5, -40, 0, 9, 30)], net).length, 0);
  assert.equal(frontWalls([house(6, -10, 0, 9, 18, { tags: { building: 'commercial' } })], net).length, 0);
  assert.equal(frontWalls([house(7, -10, 0, 9, 18, { info: { levels: 4, height: 13 } })], net).length, 0);
  assert.equal(frontWalls(houses, net, { inOld: () => true }).length, 0);
  // LiDAR の塀がすでにある所には重ねない
  const lidar = [[-60, 5.2, 0, 5.2, 1.8, 'garden']];
  assert.equal(frontWalls(houses, net, { existing: lidar }).filter((w) => w[5] === 'garden').length, 0);
  // 範囲: 中点が入る区間だけ
  const half = frontWalls(houses, net, { bounds: { minX: -30, maxX: 100, minZ: -100, maxZ: 100 } });
  assert.ok(half.length > 0 && half.every((w) => (w[0] + w[2]) / 2 >= -30));
});

test('郊外の家の前の塀: 交差する道の角は開ける', () => {
  // 南北の道（x = 0、幅 6 m）との交差点の角の家
  const net = new RoadNetwork([road(1, 'residential', 6, [[-200, 0], [0, 0], [200, 0]]), road(2, 'residential', 6, [[0, -200], [0, 0], [0, 200]])]);
  const W = frontWalls([house(1, -16, -8, 8, 14)], net);
  assert.ok(W.length > 0);
  for (const w of W) assert.ok(Math.max(w[0], w[2]) <= -3 - 2.5 + 1e-6, `角 ${w[0]}〜${w[2]}`);
});

test('門の描画: 地形の上で、柱 2 本と格子の扉', () => {
  const terrain = { flat: false, h: () => 0 };
  const mat = (name) => ({ name });
  const materials = { enclosureBrick: mat('brick'), enclosureRender: mat('render'), roof: mat('roof'), grille: { name: 'grille', alphaTest: 0.5 }, hedge: mat('hedge') };
  const g = buildEnclosures([[0, 0, 1.8, 0, 1.4, 'gate', { color: [0.1, 0.1, 0.1] }]], materials, null, terrain);
  const names = g.children.map((m) => m.material.name).sort();
  assert.deepEqual(names, ['grille', 'render', 'roof']);
  const grille = g.children.find((m) => m.material.name === 'grille').geometry;
  grille.computeBoundingBox();
  assert.ok(Math.abs(grille.boundingBox.max.y - 1.42) < 0.05 && grille.boundingBox.min.x >= 0.39 && grille.boundingBox.max.x <= 1.41);
  // 平らな地形のエリアでは描かない
  assert.equal(buildEnclosures([[0, 0, 1.8, 0, 1.4, 'gate']], materials, null, { flat: true, h: () => 0 }).children.length, 0);
});
