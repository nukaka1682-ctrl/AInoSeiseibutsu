import test from 'node:test';
import assert from 'node:assert/strict';
import { bridgeGroups, buildBridges, makeDeckTest, setupDecks } from '../../src/world/bridges.js';
import { DECK_LIFT, ROAD_Y, deckLook, deckPlan, writeDeckCatenary, writePlannedDeck } from '../../src/world/decks.js';
import { MeshWriter } from '../../src/world/meshwriter.js';
import { LocalProjection } from '../../src/geo.js';
import { DATUM, LATTICE, Terrain, surfaceFns } from '../../src/world/terrain.js';
import { latticeFor } from '../../src/data/terrainbake.js';

const way = (id, type, width, pts, more = {}) => ({ id, type, name: 'Pont Saint Michel', width, bridge: true, tunnel: false, layer: 1, oneway: true, pts, ...more });
// Pont Saint-Michel の形: 北の車道（親）・トラムの線路・南の車道・南の歩道（z は南が正。東へ向かう線の左は南）
const saintMichel = () => {
  const north = way(1, 'secondary', 5, [[0, 0], [60, 0], [120, 6]]);
  const south = way(2, 'secondary', 4, [[0, 15], [60, 15], [120, 21]]);
  const walk = way(3, 'pedestrian', 6, [[-6, 20], [60, 20], [117, 25.7]]);
  const tram = { id: 9, type: 'tram', bridge: true, pts: [[-5, 7.5], [60, 7.5], [125, 13.8]] };
  return { roads: [north, south, walk], tram, north, south, walk };
};
// 面 pos（三角形の頂点の並び）のうち、高さ y の水平な面の広さ
const area = (pos, y) => {
  let s = 0;
  for (let i = 0; i < pos.length; i += 9) {
    if ([1, 4, 7].some((j) => Math.abs(pos[i + j] - y) > 1e-4)) continue;
    s += Math.abs((pos[i + 3] - pos[i]) * (pos[i + 8] - pos[i + 2]) - (pos[i + 6] - pos[i]) * (pos[i + 5] - pos[i + 2])) / 2;
  }
  return s;
};
const at = (pairs, k, t) => pairs[k].find((q) => t >= q.a0 && t <= q.b0);

test('橋面の割り付け: 何本かの way の橋は 1 枚の橋面に（車道・トラムの帯・歩道がすき間なく並ぶ）', () => {
  const { roads, tram, north } = saintMichel();
  const v = bridgeGroups(roads).get(north);
  assert.equal(v.members.length, 3, '3 本の way が 1 つのまとまり');
  const plan = deckPlan(north, v, [tram]);
  for (const strips of plan.pairs) {
    // 右の縁から左の縁まで、重なりもすき間もない
    let a0 = -v.extR, a1 = -v.extR;
    for (const q of strips) {
      assert.ok(Math.abs(q.a0 - a0) < 0.05 && Math.abs(q.a1 - a1) < 0.05, `${q.type}: ${q.a0} ← ${a0}`);
      [a0, a1] = [q.b0, q.b1];
    }
    assert.ok(Math.abs(a0 - v.extL) < 0.05 && Math.abs(a1 - v.extL) < 0.05);
    assert.deepEqual(strips.map((q) => q.type), ['walk', 'lane', 'tram', 'lane', 'walk']);
  }
  // 北の車道は親の線の上、トラムは 2 本の車道のあいだの全部、南の歩道は車道の外側から橋の縁まで
  const mid = plan.pairs.length >> 1;
  assert.equal(at(plan.pairs, mid, 0).type, 'lane');
  const t = at(plan.pairs, mid, 7.5);
  assert.equal(t.type, 'tram');
  assert.ok(Math.abs(t.a0 - 2.5) < 0.1 && Math.abs(t.b0 - 13) < 0.3 && t.rails.length === 1, `${t.a0}〜${t.b0}`);
  assert.equal(plan.liftAt(30, 0), DECK_LIFT.lane);
  assert.equal(plan.liftAt(30, 7.5), DECK_LIFT.tram);
  assert.equal(plan.liftAt(30, 20), DECK_LIFT.walk);
  // 親の橋の始まりより手前にはみ出した歩道は、はみ出した分だけ
  const out = plan.outside(roads[2].pts);
  assert.equal(out.length, 1);
  assert.ok(Math.abs(out[0][0][0] - -6) < 1e-6 && Math.abs(out[0][out[0].length - 1][0]) < 0.2, JSON.stringify(out));
  // 車道のない橋（歩道橋）には割り付けがない
  assert.equal(deckPlan(roads[2], { members: [roads[2]], extL: 3, extR: 3 }), null);
});

test('橋面: 歩道は車道より一段高く、外の縁にだけ手すり。レールは帯に切り込む（重ねない）', () => {
  const { roads, tram, north } = saintMichel();
  const v = bridgeGroups(roads).get(north), plan = deckPlan(north, v, [tram]);
  const w = { deck: new MeshWriter(), pave: new MeshWriter(), body: new MeshWriter(), marks: new MeshWriter() };
  writePlannedDeck(w, plan, deckLook(north, 'modern'));
  // 上向きの面の広さの合計が橋の広さと同じ（重なりなし・すき間なし）
  const lanes = area(w.deck.pos, ROAD_Y), tramA = area(w.pave.pos, ROAD_Y + DECK_LIFT.tram), walkA = area(w.pave.pos, ROAD_Y + DECK_LIFT.walk);
  const all = plan.length * (v.extL + v.extR);
  assert.ok(Math.abs(lanes + tramA + walkA - all) < all * 0.02, `${lanes} + ${tramA} + ${walkA} = ${all}`);
  assert.ok(lanes > 0 && tramA > 0 && walkA > 0);
  // 手すりは 2 本の外の縁だけ（橋の中には立たない）
  const ys = [];
  for (let i = 0; i < w.body.pos.length; i += 3) if (w.body.pos[i + 1] > 1 && w.body.pos[i] > 20 && w.body.pos[i] < 50) ys.push(w.body.pos[i + 2]);
  assert.ok(ys.length > 0 && ys.every((z) => z < -v.extR + 0.5 || z > v.extL - 0.5), '手すりは外の縁だけ');
  // 架線柱は線路の脇、または複線の真ん中
  const twin = deckPlan(north, v, [{ ...tram, pts: tram.pts.map(([x, z]) => [x, z - 1.55]) }, { ...tram, pts: tram.pts.map(([x, z]) => [x, z + 1.55]) }]);
  const cw = new MeshWriter(), poles = writeDeckCatenary(cw, twin);
  assert.equal(poles.length, Math.round(plan.length / 35));
  for (const [x, z] of poles) if (x < 60) assert.ok(Math.abs(z - 7.5) < 0.1, `柱 ${x},${z}`);
  assert.equal(cw.lampHeads.length, poles.length * 2, '柱ごとに 2 つの灯り');
});

test('橋の見え方: 名前で決めた手すりと歩道。運河の橋はえんじ色、川の橋は淡いコンクリート', () => {
  assert.deepEqual(['rail', 'pave'].map((k) => deckLook({ name: 'Pont Saint Michel' }, 'modern')[k]), ['dark', 'pale']);
  assert.deepEqual(['rail', 'pave'].map((k) => deckLook({ name: 'Pont Pierre de Coubertin' }, 'land')[k]), ['dark', 'pale']);
  assert.equal(deckLook({ name: 'Allée Michel Viala' }, 'land').rail, 'concrete');
  assert.equal(deckLook({ name: 'Pont des Minimes' }, 'land').pave, 'red');
});

test('橋の上の高さ: 歩道は一段高く、車道のあいだのトラムの帯も橋の上（水に落ちない）。幅は左右別', () => {
  const { roads, tram } = saintMichel();
  const P = new LocalProjection(LATTICE.lat, LATTICE.lon);
  // 橋の下は深い谷（両岸の地面は橋の端の高さ）
  const [n, w] = P.unproject(-200, -200), [so, e] = P.unproject(300, 200), g = latticeFor({ s: so, w, n, e }), data = new Float32Array(g.cols * g.rows);
  for (let r = 0; r < g.rows; r++) for (let c = 0; c < g.cols; c++) {
    const x = P.project(g.lat - r * g.dLat, g.lon + c * g.dLon)[0];
    data[r * g.cols + c] = DATUM + (x > 5 && x < 115 ? -8 : 0);
  }
  const T = new Terrain({ near: { ...g, data } }, P);
  setupDecks(T, roads, P, (x) => (x > 5 && x < 115 ? 6 : 0), [tram]);
  const S = surfaceFns(T, () => 0), road = S.surfaceY(30, 0);
  assert.ok(road > -1, `橋の車道 ${road}`);
  assert.ok(Math.abs(S.surfaceY(30, 20) - road - DECK_LIFT.walk) < 1e-3, '南の歩道は一段高い');
  assert.ok(Math.abs(S.rideY(30, 20) - S.rideY(30, 0)) < 1e-3, '勾配・崖の判定には段を入れない');
  assert.ok(Math.abs(S.surfaceY(30, 7.5) - road - DECK_LIFT.tram) < 1e-3, 'トラムの帯');
  assert.ok(T.deck(30, -6) == null, '橋の北の外（親の way は北の端なので、南と同じ幅ではない）');
  const on = makeDeckTest(roads);
  assert.ok(on(30, 7.5) && on(30, 0) && on(30, 20), '橋の幅の中はどこでも');
  assert.ok(!on(30, -8) && !on(30, 26));
});

test('橋: 近代の橋は buildBridges で歩道・車道・手すりが 1 回だけ描かれる（並んだ way は重ねない）', () => {
  const { roads, tram } = saintMichel();
  const M = Object.fromEntries(['deck', 'deckWalk', 'deckPave', 'deckMarks', 'bridge'].map((k) => [k, { name: k }]));
  const g = buildBridges(roads, roads, M, (x) => (x > 5 && x < 115 ? 10 : 0), [-1000, -1000, 1000, 1000], null, [tram]);
  const by = Object.fromEntries(g.children.map((m) => [m.material.name, m]));
  assert.ok(by.deck && by.deckPave && by.bridge);
  assert.ok(g.userData.lamps.length > 0, '架線柱の灯り');
  // 車道の面の広さ = 2 本の車道の分だけ
  const lanes = area(by.deck.geometry.attributes.position.array, ROAD_Y);
  assert.ok(Math.abs(lanes - 120.15 * 9) < 25, `車道の広さ ${lanes}`);
});
