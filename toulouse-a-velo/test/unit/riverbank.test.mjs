import test from 'node:test';
import assert from 'node:assert/strict';
import { COVER } from '../../src/data/cover.js';
import { WILD, addThicket, bankShrubs, markWild, wildGround, wildShore, wildTest } from '../../src/world/riverbank.js';
import { shapeTrees } from '../../src/world/trees.js';

// 東西 200 m の岸。北（z < 0）が川、南が陸
const edges = Array.from({ length: 20 }, (_, i) => [i * 10, 0, i * 10 + 10, 0, 0, -1]);
const shore = wildShore(edges);

test('川岸の線からの距離: 陸の側が正、水の側が負。端の角でも向きを間違えない', () => {
  assert.ok(Math.abs(shore.at(50, 7) - 7) < 1e-9 && Math.abs(shore.at(50, -4) + 4) < 1e-9);
  assert.equal(shore.at(50, 80), null);
  // 出っ張った角（川へ突き出す岸）: 角から斜めに 3 m 沖の点は水の側
  const cape = wildShore([[0, 0, 10, 0, 0, -1], [10, 0, 10, 10, 1, 0]]);
  assert.ok(cape.at(12, -2) < 0 && cape.at(8, 3) > 0);
  assert.deepEqual([cape.find(12, 4).nx, cape.find(5, 2).nz], [1, -1]);
});

test('川岸の低木: 岸の 1.4 m 先から陸へ 9 m まで、約 3 m おきに切れ目なく。高さ 1.3〜10 m で、置く場所はいつも同じ', () => {
  const S = bankShrubs(shore);
  assert.ok(S.length > 120 && S.length < 320, `${S.length} 本`);
  assert.ok(S.every((s) => s.shrub && s.z > -1.5 && s.z < 9.01 && s.h >= 1.3 && s.h < 10 && s.r >= 1.3 && s.r <= 3.2));
  assert.deepEqual(bankShrubs(shore), S);
  // 岸の 6 m 以内は、どの 6 m の区間にも低木がある
  for (let x = 3; x < 197; x += 3) assert.ok(S.some((s) => Math.abs(s.x - x) < 4 && s.z < 6), `x = ${x}`);
  // 斜面の低木は岸の上の高さから下げて立てる
  assert.ok(S.filter((s) => s.z < 0).every((s) => Math.abs(s.gz - 0.4) < 1e-9 && s.dy < 0) && S.filter((s) => s.z > 0).every((s) => s.dy === undefined));
});

test('川岸の低木: 堤の下は足元の道の縁まで（道の際は低く）、堤の上と砂利の張り出しには植えない', () => {
  // 堤: 斜面の足元が z = 20（川から 20 m）、幅 3 m の道。d = 20 + 8 − z …（川の側が負）
  const dykeAt = (x, z) => ({ out: 0, run: 8, d: z - 28, dyke: { foot: { w: 3 } } });
  const S = bankShrubs(shore, dykeAt), pathEdge = 28 - 8 - 0.3 - 3;
  assert.ok(S.some((s) => s.z > 11) && S.every((s) => pathEdge - s.z >= Math.max(1.2, s.r * 0.75) - 1e-9));
  assert.ok(S.filter((s) => pathEdge - s.z < 3).every((s) => s.h < 1.4 + 3 * 0.8 + 1e-9), '道の際は低い');
  const open = { ...shore, isOpen: (x) => x > 80 && x < 110 };
  assert.ok(bankShrubs(open).every((s) => s.x <= 80 || s.x >= 110));
  const wild = wildTest(open, dykeAt);
  assert.ok(wild(20, 10) && !wild(95, 10) && !wild(20, 24) && !wild(20, 30));
});

test('川辺の木（LiDAR）: 岸の近くの木だけ葉が根元から茂り、水の上の木は水面に立つ。道にかかる木は下枝が高い', () => {
  const at = (z, more = {}) => ({ x: 50, z, y: 0, h: 14, r: 5, ...more });
  const [land, wet, far, off, road] = markWild([at(6), at(-5), at(WILD.land + 4), at(-WILD.water - 3), at(9, { x: 120 })], shore, {
    inWater: (x, z) => z < 0, waterY: () => -3, roadGap: (x) => (x > 100 ? 2 : 9),
  });
  assert.ok(land.wild && !land.abs && wet.wild && wet.abs && wet.y === -3 && !far.wild && !off.wild && road.low === 3);
  const [a, b, c, s] = shapeTrees([land, far, road, { x: 0, z: 0, h: 3, r: 2, shrub: true }]);
  const bottom = (t) => t.crownY - t.crownH;
  assert.ok(bottom(a) < 1.5 && bottom(b) > 1.55 && Math.abs(bottom(c) - 3) < 1e-9);
  assert.ok(Math.abs(a.crownY + a.crownH - 14) < 1e-9, '木の高さは変わらない');
  assert.ok(bottom(s) < 0 && s.crownY + s.crownH > 2.9 && s.trunkH === 0, '低木は地面から');
});

test('茂みを木の一覧に足す: LiDAR の川辺の木のそばに土手の木を重ねず、低木は道と建物を避ける', () => {
  const tree = { x: 20, z: 2, h: 12, r: 4, wild: true };
  const out = addThicket([tree], {
    bank: [{ x: 23, z: 1, h: 9, r: 3, y: 1, abs: true }, { x: 40, z: 1, h: 9, r: 3, y: 1, abs: true }],
    shrubs: [{ x: 60, z: 3, h: 2, r: 2, shrub: true }, { x: 70, z: 3, h: 2, r: 2, shrub: true }, { x: 80, z: -1, h: 2, r: 2, shrub: true, gx: 80, gz: 0.4, dy: -0.6 }],
    free: (x) => x !== 70, roadGap: (x, z) => (x === 60 && z === 3 ? 1.6 : 9), groundH: (x, z) => 5 + z,
  });
  assert.deepEqual(out.map((p) => p.x), [20, 40, 60, 80]);
  assert.ok(out[1].wild && out[2].y === 8 && Math.abs(out[3].y - 4.8) < 1e-9 && out[2].abs);
  const near = addThicket([], { shrubs: [{ x: 60, z: 3, h: 2, r: 2, shrub: true }], roadGap: () => 1.2 });
  assert.equal(near.length, 0);
});

test('茂みの下の地面: 灰色の舗装や土になっている所も木の下の地面に、道の際は草に', () => {
  const rect = { minX: 0, minZ: -20, maxX: 100, maxZ: 40 }, grid = { cols: 100, rows: 60, data: new Uint8Array(6000).fill(COVER.public) };
  const road = { pts: [[0, 5], [100, 5]], width: 2 };
  const n = wildGround(grid, rect, shore, null, [road]), v = (x, z) => grid.data[Math.floor(z - rect.minZ) * 100 + Math.floor(x)];
  assert.ok(n > 700);
  assert.deepEqual([v(50, 1.5), v(50, 3.5), v(50, 5.5), v(50, 20.5)], [COVER.trees, COVER.lawn, COVER.lawn, COVER.public]);
  assert.equal(wildGround(grid, { minX: 500, minZ: 500, maxX: 600, maxZ: 600 }, shore), 0);
});
