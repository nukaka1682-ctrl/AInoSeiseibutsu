import test from 'node:test';
import assert from 'node:assert/strict';
import { bridgeGroups, buildBridges, setupDecks } from '../../src/world/bridges.js';
import { endReach, fillet, inMulti, joinSeam, landMap, multiArea, planDeckPatches, reachAt, ringArea, sitePaint, wallsUnderDecks, writeLandIsles, writeSitePaint } from '../../src/world/deckpatch.js';
import { DECK_LIFT, ROAD_Y } from '../../src/world/decks.js';
import { DECK_SHAPES, projectShapes, tracedGround } from '../../src/world/deckshapes.js';
import { MeshWriter } from '../../src/world/meshwriter.js';
import { makeSoftObstacles } from '../../src/world/streets.js';
import { DATUM, LATTICE, Terrain } from '../../src/world/terrain.js';
import { latticeFor } from '../../src/data/terrainbake.js';
import { LocalProjection } from '../../src/geo.js';

const P = new LocalProjection(LATTICE.lat, LATTICE.lon);
function synth(elev) {
  const [n, w] = P.unproject(-200, -200), [s, e] = P.unproject(200, 200);
  const g = latticeFor({ s, w, n, e }), data = new Float32Array(g.cols * g.rows);
  for (let r = 0; r < g.rows; r++) for (let c = 0; c < g.cols; c++) data[r * g.cols + c] = DATUM + elev(...P.project(g.lat - r * g.dLat, g.lon + c * g.dLon));
  return new Terrain({ near: { ...g, data } }, P);
}
const road = (id, pts, { bridge = false, width = 8, type = 'secondary', name = 'Pont' } = {}) => ({ id, type, name, width, pts, bridge, tunnel: false, layer: bridge ? 1 : 0, oneway: false });
const none = [];

test('へこんだ角を弧に: 半径どおりに広がり、出っ張った角とまっすぐな辺はそのまま', () => {
  const L = [[[[0, 0], [30, 0], [30, 10], [10, 10], [10, 30], [0, 30], [0, 0]]]], R = 6, out = fillet(L, R);
  assert.ok(Math.abs(multiArea(L) - 500) < 1e-9);
  // 直角の角を半径 R の弧にすると R²(1 − π/4) 広がる
  assert.ok(Math.abs(multiArea(out) - 500 - R * R * (1 - Math.PI / 4)) < 0.3, `${multiArea(out)}`);
  assert.ok(inMulti(out, 11, 11) && !inMulti(out, 14, 14) && !inMulti(out, 31, 5));
});

test('橋の端: 斜めの岸壁まで橋面を延ばす（岸壁の上の地面に着いた所まで。着いている側はそのまま）', () => {
  // 東の岸壁は斜め: x > 9 + 1.6 z が陸（z が正の側ほど遠い）。way の終わり x = 15 は、まん中では岸の上
  const T = synth((x, z) => (x < -15 || x > 9 + 1.6 * z ? 0 : -6));
  setupDecks(T, [road(1, [[-15, 0], [15, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[15, 0], [90, 0]])], P, () => 0, none, none);
  const d = T.decks[0];
  d.hide = null;
  T.setPatches([]);
  const x = endReach(T, d, 1, { extL: 6, extR: 6 });
  assert.ok(x, '落ち込んだ所がある');
  // 左（t が正）は南: 遠い側ほど長く延ばす
  const r = [2, 3, 4].map((t) => reachAt(x, t)?.r);
  assert.ok(r[0] > 1 && r[1] > r[0] && r[2] > r[1] && r[2] < 7, `${r}`);
  assert.ok(!(reachAt(x, -5.5)?.r > 0), '陸に着いている側は延ばさない');
  // 西の端は陸に着いている
  assert.equal(endReach(T, d, 0, { extL: 6, extR: 6 }), null);
  // 計画に入れると、延ばした所も橋の面になる（走る面・当たり判定）
  const out = setupDecks(T, [road(1, [[-15, 0], [15, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[15, 0], [90, 0]])], P, () => 0, none, none);
  assert.equal(out.patches.ext.size, 1);
  const y = T.deck(16.5, 4);
  assert.ok(y != null && Math.abs(y - T.deck(14.5, 4)) < 0.3, `${y}`);
  assert.equal(T.deck(16.5, -4), null);
});

test('橋どうしの重なる所: 1 枚の橋面に（車道に歩道がかからない・角は弧）', () => {
  // 東西の橋に、同じ高さで南から橋が突き当たる
  const T = synth((x, z) => (Math.abs(x) > 38 || z > 58 ? 0 : -6)), roads = [road(1, [[-40, 0], [0, 0]], { bridge: true }), road(6, [[0, 0], [40, 0]], { bridge: true }), road(2, [[0, 0], [0, 60]], { bridge: true, type: 'residential', name: 'Rampe', width: 6 }), road(3, [[-90, 0], [-40, 0]]), road(4, [[40, 0], [90, 0]]), road(5, [[0, 60], [0, 90]], { type: 'residential' })];
  const { zones, skip } = setupDecks(T, roads, P, () => 0, none, none).patches;
  assert.equal(zones.length, 1);
  const q = zones[0];
  assert.ok(roads.slice(0, 3).every((r) => skip.get(r).size > 0));
  // 突き当たる橋の車道は、東西の橋の歩道を抜けて車道につながる
  for (const z of [3, 4.6, 5.8, 8]) {
    assert.ok(q.inside(0, z));
    assert.equal(T.deckLift(0, z), DECK_LIFT.lane, `z = ${z}`);
  }
  // 東西の橋の反対側の歩道は途切れない
  assert.equal(T.deckLift(0, -5.5), DECK_LIFT.walk);
  // 角: 弧の分だけ広い（どちらの橋の幅にも入らない点）
  const halfW = bridgeGroups(roads).get(roads[0]).extL, halfS = bridgeGroups(roads).get(roads[2]).extL;
  assert.ok(q.inside(halfS + 0.5, halfW + 0.5) && !q.inside(halfS + 5, halfW + 5));
  // 面の高さは東西の橋の縦断面
  assert.ok(Math.abs(T.deck(0.1, 1) - T.deckY(T.decks.find((d) => d.pts === roads[0].pts), 40)) < 0.05);
});

test('橋面の下に隠れる岸壁: 手すり壁をなくし、上端を橋面の下に。橋の外は元のまま', () => {
  const T = synth((x) => (Math.abs(x) > 13 ? 0 : -6));
  setupDecks(T, [road(1, [[-15, 0], [15, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[15, 0], [90, 0]])], P, () => 0, none, none);
  T.setQuayWalls([{ ax: 13, az: -30, bx: 13, bz: 30, nx: -1, nz: 0, wa: 0, wb: 0, at: 0.02, bt: 0.02, ab: -6, bb: -6 }]);
  assert.equal(wallsUnderDecks(T), 1);
  const half = T.decks[0].extL, len = (q) => Math.hypot(q.bx - q.ax, q.bz - q.az), hid = T.quayWalls.filter((q) => q.noParapet);
  assert.ok(Math.abs(T.quayWalls.reduce((s, q) => s + len(q), 0) - 60) < 1e-6, '長さは変わらない');
  assert.ok(Math.abs(hid.reduce((s, q) => s + len(q), 0) - 2 * half) < 3.1, `隠れる長さ ${hid.reduce((s, q) => s + len(q), 0)}`);
  assert.ok(hid.every((q) => q.at <= T.deck(13, 0) + 1e-6 && Math.max(Math.abs(q.az), Math.abs(q.bz)) < half + 1.6));
  // 掘割り・切り通しの擁壁（上の縁の柵はこの線から決める）も同じように切り分ける。鎖の中の位置 s と、端の印は切り分けたあとの物
  const wall = (z0, z1, s, first, last) => ({ ax: 13, az: z0, bx: 13, bz: z1, nx: -1, nz: 0, at: 0.02, bt: 0.02, ab: -6, bb: -6, rail: { kind: 'road', chain: 0, s, first, last } });
  T.rail = { walls: [wall(-30, 0, 0, true, false), wall(0, 30, 30, false, true)] };
  wallsUnderDecks(T);
  const W = T.rail.walls, below = W.filter((q) => q.under);
  assert.ok(Math.abs(W.reduce((s, q) => s + len(q), 0) - 60) < 1e-6 && Math.abs(below.reduce((s, q) => s + len(q), 0) - 2 * half) < 3.1);
  assert.ok(below.every((q) => q.at <= T.deck(13, 0) + 1e-6 && Math.max(Math.abs(q.az), Math.abs(q.bz)) < half + 1.6) && W.filter((q) => !q.under).every((q) => q.at === 0.02));
  assert.ok(W.every((q) => Math.abs(q.rail.s - (q.az + 30)) < 1e-6), JSON.stringify(W.map((q) => [q.az, q.rail.s])));
  assert.deepEqual([W.map((q) => !!q.rail.first).indexOf(true), W.map((q) => !!q.rail.last).indexOf(true), W.filter((q) => q.rail.first || q.rail.last).length], [0, W.length - 1, 2]);
});

// 運河の橋: 地図は幅 12 m の長方形。実物は両端で丸く広がる
const FLARE = [[-15, -14], [-14, -10], [-10, -7], [0, -6], [10, -7], [14, -10], [15, -14]], KERB = [[-19, -8], [-12, -4.5], [0, -4], [12, -4.5], [19, -8]];
const turn = (l) => l.map(([x, z]) => [-x, -z]);
const flared = (more = {}) => ({ name: 'Pont', c: [0, 0], rims: [FLARE, turn(FLARE)], kerbs: [KERB, turn(KERB)], cuts: [], islands: [], pave: 'red', ...more });

test('なぞった輪郭の橋: 橋面・車道・歩道・島はなぞった線どおり、高さは縦断面から岸の地面へなめらかに', () => {
  // 東の岸は橋の端より 0.6 m 高い
  const T = synth((x) => (x < -14.5 ? 0 : x > 14.5 ? 0.6 : -6)), roads = [road(1, [[-15, 0], [15, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[15, 0], [90, 0]])];
  const out = setupDecks(T, roads, P, () => 0, none, [flared({ islands: [{ pave: 'pale', ring: [[-5, -0.5], [5, -0.5], [5, 0.5], [-5, 0.5]] }] })]);
  const { zones, skip, ext } = out.patches, q = zones[0];
  assert.equal(zones.length, 1);
  assert.equal(ext.size, 0);
  assert.equal(skip.get(roads[0]).size, q.parts[0].g.plan.pairs.length, 'way ごとの橋面は描かない');
  // 広がった角は橋の面、まん中の細い所の外は橋ではない（地図の幅の中でも）
  assert.ok(T.deck(-12, -10) == null && T.deck(-14.5, -11.5) != null && T.deck(0, -5.8) != null);
  assert.equal(T.deck(0, -6.2), null);
  assert.equal(T.deckLift(0, 3), DECK_LIFT.lane);
  assert.equal(T.deckLift(0, -5), DECK_LIFT.walk);
  assert.equal(T.deckLift(0, 0), DECK_LIFT.walk, '車道の中の島');
  assert.ok(Math.abs(multiArea(q.isles[0].area) - 10) < 0.05);
  // 岸の側の縁では地面の高さ（自転車で段がない）。橋の中ほどは縦断面のまま
  for (const z of [-3, 0, 3]) assert.ok(Math.abs(T.deck(14.9, z) - T.top(16, z)) < 0.12, `東 ${T.deck(14.9, z)} ← ${T.top(16, z)}`);
  assert.ok(Math.abs(T.deck(0, 2) - T.deckY(T.decks[0], 15)) < 0.02);
  // 橋の下の地面は橋面より下
  for (let x = -12; x <= 12; x += 3) for (let z = -5; z <= 5; z += 2.5) assert.ok(T.h(x, z) < T.deck(x, z) - 0.05, `${x},${z}: ${T.h(x, z)} ${T.deck(x, z)}`);
  // 街の歩道はこの面の縁で止まる
  const soft = makeSoftObstacles({ areas: [], rails: [] }, { minX: -100, minZ: -100, maxX: 100, maxZ: 100 }, T.deckAreas);
  assert.ok(soft.inside(-14.5, -11.5) && !soft.inside(-12, -10));

  // 岸の側の辺（道がそのまま続く所）の前後の岸壁には手すり壁を立てない（橋面のすぐ外でも。車道を横切っていた）
  T.setQuayWalls([{ ax: 15.6, az: -40, bx: 15.6, bz: 40, nx: -1, nz: 0, wa: 0, wb: 0, at: 0.6, bt: 0.6, ab: -6, bb: -6 }]);
  wallsUnderDecks(T);
  const hidden = T.quayWalls.filter((w) => w.noParapet);
  assert.ok(Math.abs(hidden.reduce((l, w) => l + Math.abs(w.bz - w.az), 0) - 28) < 3.1 && hidden.every((w) => Math.abs(w.az) < 15.6 && w.at < 0.75), JSON.stringify(hidden.map((w) => [w.az, w.bz, w.at])));

  // 描いた面: 車道の広さは縁石の線の内側、欄干はなぞった線の上だけ（岸の側の縁には立たない）
  const mats = Object.fromEntries(['deck', 'deckWalk', 'deckPave', 'deckMarks', 'deckMural', 'bridge', 'ashlar'].map((k) => [k, { name: k }]));
  const g = buildBridges([roads[0]], roads, mats, () => 0, [-100, -100, 100, 100], T, none);
  const of = (k) => g.children.find((m) => m.material === mats[k]).geometry.attributes.position.array, tri = (pos, fn) => {
    let s = 0;
    for (let i = 0; i < pos.length; i += 9) s += fn(...[0, 3, 6].map((k) => [pos[i + k], pos[i + k + 1], pos[i + k + 2]]));
    return s;
  };
  const flat = (a, b, c) => Math.abs((b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])) / 2;
  assert.ok(Math.abs(tri(of('deck'), flat) - multiArea(q.L)) < 1, `${tri(of('deck'), flat)} ${multiArea(q.L)}`);
  const body = of('bridge');
  let rail = 0, land = 0;
  for (let i = 0; i < body.length; i += 3) {
    const [x, y, z] = [body[i], body[i + 1], body[i + 2]];
    if (y < (T.deck(x * 0.99, z * 0.99) ?? 0) + ROAD_Y + 0.6) continue;
    rail++;
    if (Math.abs(z) < 5) land++;
  }
  assert.ok(rail > 100, `欄干の頂点 ${rail}`);
  assert.equal(land, 0, '道の続く所に欄干はない');
});

test('なぞった輪郭が橋の途中で終わる所: 線を橋の幅の角へ寄せて、way ごとの橋面とすき間なくつなぐ', () => {
  const seam = { P: [20, -6], Q: [20, 6], a: [20, -4], b: [20, 4], o: [1, 0] };
  const l = joinSeam([[0, -7], [40, -7.4]], 1, [seam], (m) => [m.P, m.Q]);
  assert.deepEqual(l[l.length - 1], [20, -6]);
  assert.ok(l.length === 3 && l[1][0] < 15.1 && Math.abs(l[1][1] - -7.15) < 0.05, JSON.stringify(l));
  assert.deepEqual(joinSeam([[40, 7], [0, 7]], 0, [seam], (m) => [m.P, m.Q])[0], [20, 6]);
  assert.deepEqual(joinSeam([[0, -7], [10, -7]], 1, [seam], (m) => [m.P, m.Q]), [[0, -7], [10, -7]], '横断面に届かない線はそのまま');
  // 120 m の高架の、西の 30 m だけなぞる
  const T = synth((x) => (x < -14.5 || x > 104 ? 0 : -6)), roads = [road(1, [[-15, 0], [40, 0], [105, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[105, 0], [150, 0]])];
  const rims = [[[-15, -14], [-14, -10], [-10, -7], [40, -7]], [[40, 7], [-10, 7], [-14, 10], [-15, 14]]], kerbs = [[[-19, -8], [-12, -4.5], [40, -4.5]], [[40, 4.5], [-12, 4.5], [-19, 8]]];
  const { zones, skip } = setupDecks(T, roads, P, () => 0, none, [{ ...flared(), rims, kerbs, cuts: [[21, 0]] }]).patches, q = zones[0], { plan } = q.parts[0].g, S = plan.S[q.parts[0].k1 + 1];
  assert.ok(Math.abs(S - 36) < 2.1 && skip.get(roads[0]).size === q.parts[0].k1 + 1 && !q.parts[0].full, `${S}`);
  for (const t of [plan.extL, -plan.extR]) assert.ok(q.D[0][0].some((p) => Math.hypot(p[0] - plan.at(S, t)[0], p[1] - plan.at(S, t)[1]) < 0.02), '縁の角が合う');
  for (const t of [-5, 0, 5]) assert.ok(Math.abs(T.deck(S - 15 - 0.05, t) - T.deck(S - 15 + 0.05, t)) < 0.02, '高さが合う');
  assert.equal(T.deck(S - 15 + 20, 6.5), null);
});

test('航空写真からなぞった橋のデータ: 向き・線の組・島', () => {
  const deg = 111132, C = [43.604462, 1.444247];
  for (const s of DECK_SHAPES) {
    const D = [[[...s.rims.flat(), s.rims[0][0]]]], area = ringArea(s.rims.flat());
    assert.ok(area > 100, `${s.name}: 輪郭は地図で時計回り（${area}）`);
    assert.equal(s.rims.length, s.kerbs.length, s.name);
    assert.ok(Math.hypot((s.at[0] - C[0]) * deg, (s.at[1] - C[1]) * 80600) < 3000, `${s.name}: キャピトル広場から 3 km 以内`);
    // 縁石は橋面の中（岸の上に延びる端は除く）で、欄干の線より内側
    s.kerbs.forEach((k, i) => {
      const inn = k.filter(([x, z]) => inMulti(D, x, z));
      assert.ok(inn.length >= 1, `${s.name} 縁石 ${i}`);
      assert.ok(Math.sign((k[k.length - 1][0] - k[0][0]) * (s.rims[i][s.rims[i].length - 1][0] - s.rims[i][0][0]) + (k[k.length - 1][1] - k[0][1]) * (s.rims[i][s.rims[i].length - 1][1] - s.rims[i][0][1])) > 0, `${s.name} 縁石 ${i} の向き`);
    });
    // 島は、橋面の中か、岸へ続く車道の上（橋面の輪郭のそば）
    const [X, Z] = [0, 1].map((k) => s.rims.flat().map((p) => p[k])), inn = (v, l) => v > Math.min(...l) - 8 && v < Math.max(...l) + 8;
    // 路面の絵と横断歩道は、橋のそば（交差点の向こう側の横断歩道まで）
    const near = ([x, z]) => x > Math.min(...X) - 42 && x < Math.max(...X) + 42 && z > Math.min(...Z) - 42 && z < Math.max(...Z) + 42;
    for (const v of s.paint || []) assert.ok(['green', 'mint', 'red', 'white', 'joint', 'dash', 'yield', 'hatch', 'arrow', 'bike', 'bus'].includes(v.c) && (v.ring || v.line || v.at).every(near) && (!v.at || Math.abs(Math.hypot(...v.to) - 1) < 0.1), `${s.name} ${v.c}`);
    for (const v of s.zebras || []) assert.ok(near(v.a) && near(v.b) && v.len >= 2 && v.len <= 5.5 && Math.hypot(v.b[0] - v.a[0], v.b[1] - v.a[1]) < 21, `${s.name} 横断歩道 ${v.a}`);
    for (const q of s.islands || []) assert.ok(Math.abs(ringArea(q.ring)) > 1 && q.ring.every(([x, z]) => inn(x, X) && inn(z, Z)), `${s.name} 島`);
  }
});

test('路面の絵: 破線・点線・塗った帯の縁・横断歩道の縞の形', () => {
  const box = (mp) => mp.map(([r]) => [Math.min(...r.map((p) => p[0])), Math.max(...r.map((p) => p[0])), Math.min(...r.map((p) => p[1])), Math.max(...r.map((p) => p[1]))].map((v) => Math.round(v * 100) / 100));
  // 3 m の線と 1.5 m のすき間。折れ目でも数え続ける
  const [d] = sitePaint({ paint: [{ c: 'dash', line: [[0, 0], [4, 0], [10, 0]] }] });
  assert.deepEqual(box(d.mp).map((b) => b.slice(0, 2)), [[0, 3], [4.5, 7.5], [9, 10]]);
  assert.ok(Math.abs(multiArea(d.mp) - 7 * 0.15) < 1e-6);
  assert.equal(sitePaint({ paint: [{ c: 'yield', line: [[0, 0], [6, 0]] }] })[0].mp.length, 6);
  // 塗った帯: 両側 / 進む向きの左（地図で上が北なら、東へ進むとき北）の縁に白い破線
  const both = sitePaint({ paint: [{ c: 'green', line: [[0, 0], [9, 0]], w: 1.6, edge: 'both' }] }), left = sitePaint({ paint: [{ c: 'red', line: [[0, 0], [9, 0]], w: 1.6, edge: 'left' }] });
  assert.deepEqual([both.length, left.length], [3, 2]);
  assert.ok(box(left[1].mp).every((b) => b[3] < -0.7 && b[2] > -0.9));
  assert.ok(Math.abs(multiArea(both[0].mp) - 9 * 1.6) < 1e-6);
  // 横断歩道: 歩く線に沿って 1.1 m おきの縞。向きを決めなければ歩く線に直角、決めれば斜め
  const [z] = sitePaint({ zebras: [{ a: [0, 0], b: [0, 8], len: 3 }] }), [t] = sitePaint({ zebras: [{ a: [0, 0], b: [0, 8], len: 3, dir: [2, 2] }] });
  assert.equal(z.mp.length, 7);
  assert.ok(box(z.mp).every((b) => b[0] === -1.5 && b[1] === 1.5 && b[2] >= 0 && b[3] <= 8));
  assert.ok(Math.abs(multiArea(t.mp) - 7 * 0.5 * 3 * Math.SQRT1_2) < 1e-6);
  // 斜線の帯は帯の中だけ
  const h = sitePaint({ paint: [{ c: 'hatch', line: [[0, 0], [12, 0]], w: 1.7 }] });
  assert.equal(h.length, 3);
  assert.ok(box(h[2].mp).every((b) => b[2] >= -0.86 && b[3] <= 0.86));
  assert.deepEqual(sitePaint({}), []);
});

test('路面の絵と車道の島は、橋面の上と岸の車道の上に分けて、それぞれの高さに描く', () => {
  const T = synth((x) => (x < -14.5 ? 0 : x > 14.5 ? 0.6 : -6)), roads = [road(1, [[-15, 0], [15, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[15, 0], [90, 0]])];
  const extra = { bare: true, islands: [{ pave: 'pale', ring: [[10, -0.5], [20, -0.5], [20, 0.5], [10, 0.5]] }], paint: [{ c: 'green', line: [[-8, 2], [24, 2]], w: 1.5 }, { c: 'arrow', at: [[0, 3], [22, 3]], to: [1, 0] }], zebras: [{ a: [18, -4], b: [18, 4], len: 3 }], aprons: [[[16, -6], [26, -6], [26, 6], [16, 6]]] };
  const { zones } = setupDecks(T, roads, P, () => 0, none, [flared(extra)]).patches, q = zones[0], land = landMap(T, q);
  const at = (fn) => {
    const w = new MeshWriter();
    fn(w);
    const v = [];
    for (let i = 0; i < w.pos.length; i += 3) v.push([w.pos[i], w.pos[i + 1], w.pos[i + 2]]);
    return v;
  };
  const deck = at((w) => writeSitePaint(w, q)), out = at((w) => writeSitePaint(w, q, true));
  assert.ok(deck.length > 0 && out.length > 0 && [...deck, ...out].flat().every(Number.isFinite));
  const edge = Math.max(...deck.map((p) => p[0]));
  assert.ok(edge > 14 && Math.abs(Math.min(...out.map((p) => p[0])) - edge) < 0.6, `橋面 〜${edge}、岸 ${Math.min(...out.map((p) => p[0]))}〜`);
  assert.ok(Math.max(...out.map((p) => p[0])) > 23.4);
  // 岸の上では地面の高さ（岸壁の線のすぐ手前で下がった所は橋面の続き）
  assert.ok(Math.abs(land(22, 0.1, 0) - T.top(22, 0) - 0.1) < 1e-9 && land(16, 0, 0) > 0.3);
  const isle = at((w) => writeLandIsles(w, q));
  assert.ok(isle.length > 0 && Math.max(...isle.map((p) => p[0])) > 19.9 && Math.min(...isle.map((p) => p[0])) > 13 && Math.max(...isle.map((p) => p[1])) > 0.15);
  // たもとの車道の面にも歩道は作らない
  assert.equal(T.deckAreas.filter((a) => a.apron).length, 1);
  const soft = makeSoftObstacles({ areas: [], rails: [] }, { minX: -100, minZ: -100, maxX: 100, maxZ: 100 }, T.deckAreas);
  assert.ok(soft.inside(22, 5) && !soft.inside(28, 5));
});

test('なぞった橋のまわりには、地図の道から決める横断歩道を引かない', () => {
  const g = tracedGround(P), s = projectShapes(P).find((q) => q.name === 'Pont Montaudran'), [x, z] = s.c;
  assert.ok(g.covers(x, z) && g.covers(...s.aprons[0][0].map((v, i) => v + (i ? 3 : 2))) && !g.covers(x + 80, z) && !g.covers(0, 0));
  for (const v of s.zebras) assert.ok(g.covers(v.a[0], v.a[1] + 5));
  assert.equal(g.zebras.length, DECK_SHAPES.reduce((n, q) => n + (q.zebras || []).length, 0));
});

test('つぎ目のない所では何もしない', () => {
  const T = synth((x) => (Math.abs(x) > 14.5 ? 0 : -6));
  const { zones, skip, ext } = setupDecks(T, [road(1, [[-15, 0], [15, 0]], { bridge: true }), road(2, [[-90, 0], [-15, 0]]), road(3, [[15, 0], [90, 0]])], P, () => 0, none, none).patches;
  assert.deepEqual([zones.length, skip.size, ext.size], [0, 0, 0]);
  assert.deepEqual(planDeckPatches(T, []).zones, []);
});
