import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { DATUM, DECK_TOP, LATTICE, Terrain, offDeck, roadLevel, surfaceFns } from '../../src/world/terrain.js';
import { latticeFor } from '../../src/data/terrainbake.js';
import { cliffSeams } from '../../src/world/cliffcells.js';
import { MeshWriter } from '../../src/world/meshwriter.js';
import { LocalProjection, closestOnSegment } from '../../src/geo.js';
import { PASSAGE_STAIRS, UNDERPASSES, applyUnderpasses, inPassage, locatePassage, passageFloor, passagePoint, projectUnderpasses, stripCentre } from '../../src/world/underpassdata.js';
import { buildUnderpasses, passageShade, writePassage, writePassageStairs } from '../../src/world/underpass.js';
import { manualChains, quaySegments } from '../../src/world/quays.js';
import { RoadNetwork as RoadNet } from '../../src/game/roadnet.js';
import { Bike } from '../../src/game/bike.js';

const P = new LocalProjection(43.6, 1.44);
const PASSAGES = projectUnderpasses(P);
function synth(elev, proj = new LocalProjection(LATTICE.lat, LATTICE.lon), R = 200) {
  const [n, w] = proj.unproject(-R, -R), [s, e] = proj.unproject(R, R), g = latticeFor({ s, w, n, e }), data = new Float32Array(g.cols * g.rows);
  for (let r = 0; r < g.rows; r++) for (let c = 0; c < g.cols; c++) data[r * g.cols + c] = elev(...proj.project(g.lat - r * g.dLat, g.lon + c * g.dLon));
  return new Terrain({ near: { ...g, data } }, proj);
}

test('台の下のトンネル: 四角形の中の位置と、帯ごとの走る面の高さ', () => {
  assert.deepEqual(PASSAGES.map((u) => u.id), ['sejourne', 'fitte']);
  for (const U of PASSAGES) {
    assert.ok(U.len > 25 && U.len < 45, `${U.id} 長さ ${U.len}`);
    for (const [p, f] of [[0, 0], [0.3, 0.7], [1, 1], [0.5, 0.05]]) {
      const q = locatePassage(U, ...passagePoint(U, p, f));
      assert.ok(Math.abs(q.p - p) < 1e-3 && Math.abs(q.f - f) < 1e-3, `${U.id} ${p},${f} → ${q.p},${q.f}`);
    }
    // 南北の幅: 右岸は 9〜11.5 m、左岸は斜めに横切る
    const a = passagePoint(U, 0.5, 0), b = passagePoint(U, 0.5, 1);
    assert.ok(Math.hypot(b[0] - a[0], b[1] - a[1]) > 9 && b[1] < a[1], '北の壁は南の壁の北');
    // 天井まで 4 m 以上
    assert.ok(U.ceil.every((c, k) => c - U.floor[k] > 4));
  }
  const [S, F] = PASSAGES, y = (U, p, f, flat) => passageFloor(U, { p, f }, flat) + DATUM;
  assert.ok(Math.abs(y(S, 0.5, 0.5) - 134.1) < 1e-6);
  assert.ok(Math.abs(y(S, 0.5, 0.1) - 134.23) < 1e-6, '歩道は 13 cm 高い');
  assert.ok(Math.abs(y(S, 0.5, 0.1, true) - 134.1) < 1e-6, '勾配の判定では歩道の段を数えない');
  assert.ok(Math.abs(y(F, 0, 0.8) - 136.6) < 1e-6 && Math.abs(y(F, 0, 0.8, true) - 136.6) < 1e-6, '左岸の歩行者の通路は 2 m 高い');
  assert.ok(!inPassage(locatePassage(S, ...passagePoint(S, -0.1, 0.5))) && !inPassage(null));
});

test('台の下のトンネル: 上の短い橋はふつうの道に戻し、くぐる道は口で切って中を通れる「地面の下の道」にする', () => {
  const [S] = PASSAGES, at = (p, f) => passagePoint(S, p, f);
  const ids = (n) => Array.from({ length: n }, (_, i) => `n${i}`);
  const roads = [
    { id: 1, type: 'secondary', width: 12, bridge: true, layer: 1, pts: [at(0.5, -0.1), at(0.5, 1.1)], nodeIds: ids(2) }, // 上の大通り
    { id: 2, type: 'residential', width: 7, name: 'Avenue de l’Ancien Vélodrome', pts: [at(-1, 0.4), at(0.5, 0.45), at(2, 0.5)], nodeIds: ids(3) }, // くぐる道
    { id: 3, type: 'steps', width: 2, pts: [P.project(...PASSAGE_STAIRS[0].a), P.project(...PASSAGE_STAIRS[0].b)], nodeIds: ids(2) },
    { id: 4, type: 'secondary', width: 12, bridge: true, layer: 1, pts: [[500, 500], [540, 500]], nodeIds: ids(2) }, // 離れた橋
    { id: 5, type: 'footway', width: 2, pts: [at(0.5, -3), at(0.5, -0.4)], nodeIds: ids(2) }, // 口に触れない道
  ];
  assert.deepEqual(applyUnderpasses(roads, P), { over: 1, under: 1, stairs: 1 });
  assert.ok(!roads.find((r) => r.id === 1).bridge && roads.find((r) => r.id === 4).bridge && !roads.some((r) => r.id === 3));
  const parts = roads.filter((r) => String(r.id).startsWith('2')), inside = parts.find((r) => r.passage);
  assert.equal(parts.length, 3);
  assert.ok(inside.tunnel && inside.passage === 'sejourne' && inside.name === 'Avenue de l’Ancien Vélodrome');
  assert.ok(parts.filter((r) => r !== inside).every((r) => !r.tunnel && !r.passage));
  // 口の点は両側の道で同じ点・同じ番号、中の点は車道の真ん中
  for (const m of [0, 1]) {
    const q = passagePoint(S, m, stripCentre(S, 'road')), hits = parts.flatMap((r) => r.pts.map((p, i) => [p, r.nodeIds[i]])).filter(([p]) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-6);
    assert.equal(hits.length, 2);
    assert.equal(hits[0][1], hits[1][1]);
  }
  for (const p of inside.pts) assert.ok(Math.abs(locatePassage(S, ...p).f - stripCentre(S, 'road')) < 1e-3);
  // 道のつながり: 中の道は走れる。ほかの地下道は走れない
  const net = new RoadNet([...roads, { id: 9, type: 'residential', width: 6, tunnel: true, pts: [[300, 300], [340, 300]], nodeIds: ['a', 'b'] }]);
  assert.ok(net.onRoad(...at(0.5, 0.45), 0) && !net.onRoad(320, 300, 0));
  assert.equal(net.streetNameAt(...at(0.5, 0.45), true)?.id, inside.id);
  assert.notEqual(net.streetNameAt(...at(0.5, 0.45))?.id, inside.id, '台の上では下の道の名前を出さない');
  assert.deepEqual([roadLevel(inside), roadLevel({ bridge: true }), roadLevel({}), roadLevel(null)], ['under', true, false, false]);
});

test('台の下のトンネル: 走る面は高さで選ぶ（中にいれば中の床、上の大通りでは台の上）', () => {
  const [S] = PASSAGES, T = { h: () => 140 - DATUM, passages: PASSAGES, deck: () => null, under: Terrain.prototype.under, nearPassage: Terrain.prototype.nearPassage };
  const f = surfaceFns(T, () => 0.14), at = (p, q) => passagePoint(S, p, q);
  assert.ok(Math.abs(f.groundAt(...at(0.5, 0.5), 134.2 - DATUM) - (134.1 - DATUM)) < 1e-6, '中');
  assert.ok(Math.abs(f.groundAt(...at(0.5, 0.5), 140 - DATUM) - (140.14 - DATUM)) < 1e-6, '台の上');
  assert.ok(Math.abs(f.surfaceY(...at(0.5, 0.5)) - (140.14 - DATUM)) < 1e-6, '高さが分からなければ台の上');
  assert.ok(Math.abs(f.rideY(...at(0.5, 0.1), 134.2 - DATUM) - (134.1 - DATUM)) < 1e-6);
  assert.ok(Math.abs(f.spawnY(...at(0.5, 0.5), null, 'under') - (134.1 - DATUM)) < 1e-6 && Math.abs(f.spawnY(...at(0.5, 0.5)) - (140.14 - DATUM)) < 1e-6);
  assert.ok(T.nearPassage(...at(-0.1, 0.5)) && !T.nearPassage(0, 0));
});

test('自転車: トンネルのまわりでは道の上でも段で止まる（台の縁・一段高い通路）。橋の横へは落ちない', () => {
  // x < 0 は高さ 5 m の台、x ≥ 0 は 0 m。どこも道の上
  const run = (terrain, y0, x0, y = (x) => (x < 0 ? 5 : 0)) => {
    const b = new Bike(), T = terrain;
    b.place(x0, 0, Math.PI / 2, y0); // 東へ
    b.speed = 5;
    const world = { collision: { resolve: (x, z) => ({ x, z, hit: false }), blockedByWater: () => false, outOfBounds: () => false }, terrain: T, roadnet: { onRoad: () => true, nearestSegment: () => null }, rideY: y, surfaceAt: y, groundAt: y, heightAt: y };
    for (let i = 0; i < 240; i++) b.step(1 / 60, { throttle: 1, brake: 0, steer: 0, sprint: false }, world);
    return b.x;
  };
  const flat = { deck: () => null };
  assert.ok(run({ ...flat, nearPassage: () => true }, 5, -6) < 0.1, '台の縁で止まる');
  assert.ok(run({ ...flat, nearPassage: () => false }, 5, -6) > 5, 'ふつうの道の段は越える');
});

test('橋の面: 端の先は橋ではない（幅の広い橋でも）。横へは落ちず、端からは出られる', () => {
  const T = synth(() => 140);
  // 幅 24 m の橋: 最初の線分が 8 m と短い（端の先 5 m は、2 本目の線分からは幅の半分の中）
  T.setDecks([{ pts: [[0, 0], [8, 0], [40, 0]], y: Array(9).fill(1), step: 5, half: 12 }]);
  assert.equal(T.deck(-1, 0), null);
  assert.equal(T.deck(-3, 2), null);
  assert.equal(T.deck(41, 0), null);
  const hit = {};
  assert.equal(T.deck(10, 11, Infinity, hit), 1);
  assert.ok(Math.abs(hit.s - 10) < 1e-9 && Math.abs(hit.t - 11) < 1e-9);
  assert.equal(T.deck(10, 13), null);
  const S = 1 + DECK_TOP;
  assert.equal(offDeck(T, 20, 11.6, 0, 1, S, S, -5), true); // 横へ
  assert.equal(offDeck(T, 39.5, 0, 1, 0, S, S, -5), false); // 端から道へ
  assert.equal(offDeck(T, 20, 0, 1, 0, S, S, S), false);
  assert.equal(offDeck(null, 0, 0, 1, 0, S, S, -5), false);
});

test('トンネルを描く: 面は箱の中におさまり、壁は内側・天井は下を向く。口から離れるほど暗い', () => {
  assert.ok(passageShade(0) === 1 && passageShade(5) < 0.45 && passageShade(40) > 0.16);
  for (const U of PASSAGES) {
    const w = { deck: new MeshWriter(), pave: new MeshWriter(), con: new MeshWriter(), post: new MeshWriter(), marks: new MeshWriter() };
    writePassage(w, U);
    const n = [U.u[1], -U.u[0]], top = Math.max(...U.ceil) + 2, low = Math.min(...U.floor) - 0.6;
    let south = 0, north = 0, down = 0;
    for (const [k, m] of Object.entries(w)) {
      assert.ok(m.pos.length === m.nor.length && m.pos.every(Number.isFinite) && m.col.every(Number.isFinite), k);
      for (let i = 0; i < m.pos.length; i += 9) {
        const c = [0, 1, 2].map((j) => (m.pos[i + j] + m.pos[i + 3 + j] + m.pos[i + 6 + j]) / 3), q = locatePassage(U, c[0], c[2]);
        assert.ok(c[1] > low && c[1] < top && q.p > -0.02 && q.p < 1.02 && q.f > -0.2 && q.f < 1.2, `${U.id} ${k} ${c} ${q.p},${q.f}`);
        if (k !== 'con' || q.p < 0.05 || q.p > 0.95) continue;
        const inw = m.nor[i] * n[0] + m.nor[i + 2] * n[1];
        if (m.nor[i + 1] < -0.99) down++;
        else if (q.f < 0.005) south += inw > 0 ? 1 : -1000;
        else if (q.f > 0.995) north += inw < 0 ? 1 : -1000;
      }
    }
    assert.ok(south > 10 && north > 10 && down > 30, `${U.id} 南 ${south} 北 ${north} 天井 ${down}`);
  }
  // 外階段: 壁の反対の側に手すり、当たり判定は外の縁と下の端
  const w = { con: new MeshWriter(), post: new MeshWriter() }, segs = writePassageStairs(w, P);
  assert.equal(segs.length, PASSAGE_STAIRS.length * 2);
  PASSAGE_STAIRS.forEach((s, i) => {
    const a = P.project(...s.a), b = P.project(...s.b), L = Math.hypot(b[0] - a[0], b[1] - a[1]), q = segs[i * 2];
    assert.ok(Math.abs(Math.hypot(q.bx - q.ax, q.bz - q.az) - L) < 1e-6);
    // 上る向きの左（u_z, −u_x）へ測った位置: 壁が左（1）なら外の縁は右
    const left = ((q.ax - a[0]) * (b[1] - a[1]) - (q.az - a[1]) * (b[0] - a[0])) / L;
    assert.ok(Math.abs(left + (s.wall * s.width) / 2) < 1e-6, `${i}: ${left}`);
  });
  const ys = w.con.pos.filter((_, i) => i % 3 === 1);
  assert.ok(Math.max(...ys) < 141 - DATUM && Math.min(...ys) > 133.5 - DATUM);
  const M = new THREE.MeshBasicMaterial(), g = buildUnderpasses(PASSAGES, P, { deck: M, deckPave: M, concrete: M, raised: { post: M }, deckMarks: M, quai: M });
  assert.deepEqual(g.group.children.map((c) => c.name), ['underpass-deck', 'underpass-pave', 'underpass-con', 'underpass-post', 'underpass-marks', 'underpass-brick']);
});

test('大通りの台の壁: 点ごとの高さ。トンネルの口はまぐさから上だけで、下の道が横切っても切れない。階段の上の端は手すり壁なし', () => {
  const chains = manualChains(P);
  for (const U of UNDERPASSES) {
    const own = chains.filter((c) => c.spec.mouths && c.spec.id.startsWith(U.id));
    assert.equal(own.length, 2);
    const L = PASSAGES.find((q) => q.id === U.id), road = { id: 1, type: 'residential', width: 7, pts: [passagePoint(L, -0.4, 0.4), passagePoint(L, 1.4, 0.4)] };
    const segs = quaySegments(own, [road]);
    assert.equal(segs.length, own.reduce((s, c) => s + c.pts.length - 1, 0), '切れない');
    const gap = segs.filter((q) => q.gap != null);
    // 口の幅の合計は、トンネルの西と東の端の幅
    const len = gap.reduce((s, q) => s + Math.hypot(q.bx - q.ax, q.bz - q.az), 0), [sw, se, nw, ne] = [U.sw, U.se, U.nw, U.ne].map((p) => P.project(...p));
    assert.ok(Math.abs(len - Math.hypot(nw[0] - sw[0], nw[1] - sw[1]) - Math.hypot(ne[0] - se[0], ne[1] - se[1])) < 0.6, `${U.id} 口の幅 ${len}`);
    for (const q of gap) assert.ok(q.gap > q.ab + 1.5 && q.gap < q.at - 0.5, `${U.id} まぐさ ${q.gap} 足元 ${q.ab} 上 ${q.at}`);
    assert.ok(segs.every((q) => q.coping) && segs.some((q) => q.noParapet) && segs.filter((q) => q.noParapet).length <= 4);
  }
  const wall = quaySegments(chains.filter((c) => c.spec.id === 'champeaux-est'));
  assert.ok(wall.length && wall.every((q) => q.railing === 'pale' && q.concrete === 'plain'));
  // 切石の柱と階段の上の門柱は、台の壁の線の上（壁からの距離）
  const onWall = (c, p) => Math.min(...c.pts.slice(1).map((b, i) => Math.sqrt(closestOnSegment(...P.project(...p), c.pts[i].x, c.pts[i].z, b.x, b.z).d2)));
  for (const id of ['sejourne-ouest', 'sejourne-est']) {
    const c = chains.find((q) => q.spec.id === id), at = [...c.spec.pilasters, ...c.spec.piers];
    assert.ok(at.length >= 3 && at.every((p) => onWall(c, p) < 1.2), `${id} ${at.map((p) => onWall(c, p).toFixed(2))}`);
  }
  // 左岸の口の東の、庭の擁壁（高い側は庭）
  const garden = quaySegments(chains.filter((c) => c.spec.id === 'champeaux-jardin'));
  assert.ok(garden.length && garden.every((q) => q.at - q.ab > 3 && q.at - q.ab < 4));
});

test('崖: 段が 3 つ出会う所でも、台の上・通路・車道がそれぞれの高さのまま（solveCliffs）', () => {
  // 台（z < 0.3）が 10 m、その南の西側（x < 1.2）が 5 m の通路、東側が 0 m の車道
  const H = (x, z) => (z < 0.3 ? 10 : x < 1.2 ? 5 : 0), T = synth((x, z) => DATUM + H(x, z)), S = [];
  const seg = (ax, az, bx, bz, at, ab) => {
    const l = Math.hypot(bx - ax, bz - az);
    S.push({ ax, az, bx, bz, nx: -(bz - az) / l, nz: (bx - ax) / l, at, bt: at, ab, bb: ab, ea: 1, eb: 1 });
  };
  seg(-60, 0.3, 1.2, 0.3, 10, 5);
  seg(1.2, 0.3, 60, 0.3, 10, 0);
  seg(1.2, 60, 1.2, 0.3, 5, 0); // 北へ進む: 左（西）が上の段
  S[2].nx = 1;
  S[2].nz = 0;
  T.setCliffs(S);
  T.solveCliffs();
  for (const [x, z] of [[-3, 0], [-3, 0.6], [1, 0.1], [1, 0.6], [1.4, 0.1], [1.4, 0.6], [4, 2], [-0.5, 3], [1, 8], [1.4, 8]]) assert.ok(Math.abs(T.h(x, z) - H(x, z)) < 0.05, `(${x}, ${z}) ${T.h(x, z)} ≠ ${H(x, z)}`);
  // 段のついたまま終わる壁: 残るすき間は縦の面でふさぐ
  const T2 = synth((x, z) => DATUM + (z < 0.3 ? 4 : 0));
  T2.setCliffs([{ ax: -40, az: 0.3, bx: 1.1, bz: 0.3, nx: 0, nz: 1, at: 4, bt: 4, ab: 0, bb: 0, ea: 1, eb: 1 }]);
  T2.solveCliffs();
  const seams = cliffSeams(T2, { minX: -50, maxX: 50, minZ: -50, maxZ: 50 });
  assert.ok(seams.length > 0 && seams.length < 60, `${seams.length}`);
  for (const [a, b, nx, nz] of seams) {
    assert.ok(a[0] > -45 && a[0] < 8 && Math.abs(a[1]) < 8 && a[3] >= a[2] && b[3] >= b[2] && a[3] < 4.1 && a[2] > -0.1);
    assert.ok(Math.abs(Math.hypot(nx, nz) - 1) < 1e-6);
  }
});
