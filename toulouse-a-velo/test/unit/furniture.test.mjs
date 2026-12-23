import * as THREE from 'three';
import test from 'node:test';
import assert from 'node:assert/strict';
import { BIKE_LANE, CAR_L, CAR_W, FurnitureSet, parkMode, buildFurniture, carColor, carGeometry, curbAt, furnitureMaterial, narrowBollards, parkingStalls, planFurniture, riverSide, ringSamples, rightSide, slotsAlong, FURNITURE_FAR } from '../../src/world/furniture.js';
import { RaisedIndex, planStreets, writeStreets } from '../../src/world/streets.js';
import { LocalProjection, pointInPolygon, ringBounds } from '../../src/geo.js';
import { historicCoreTest } from '../../src/config.js';
import { MeshWriter } from '../../src/world/meshwriter.js';
import { inLaneBand } from '../../src/world/markings.js';

const road = (id, type, width, pts, extra = {}) => ({ id, type, name: extra.name || `Rue ${id}`, width, pts, nodeIds: pts.map((_, i) => id * 100 + i), bridge: false, tunnel: false, oneway: false, surface: '', sidewalk: '', ...extra });
const box = (x0, z0, x1, z1) => ({ outer: [[x0, z0], [x1, z0], [x1, z1], [x0, z1]], holes: [] });
const area = (id, type, x0, z0, x1, z1, name = '') => {
  const a = { id, type, name, tags: {}, ...box(x0, z0, x1, z1) };
  a.bounds = ringBounds(a.outer);
  a.area = (x1 - x0) * (z1 - z0);
  return a;
};

// 十字路: 東西の通り（tertiary 8 m: 両側に駐車）と南北の通り（secondary 5 m: 片側だけ）、東西の通りの北西側に広場
function town(old = () => false, extraRoads = [], clip = { minX: -200, minZ: -200, maxX: 200, maxZ: 200 }, extraAreas = []) {
  const roads = [
    road(1, 'tertiary', 8, [[-200, 0], [0, 0], [200, 0]]),
    road(2, 'secondary', 5, [[0, -200], [0, 0]]),
    road(3, 'secondary', 5, [[0, 0], [0, 200]]),
    ...extraRoads,
  ];
  const areas = [area(9, 'plaza', -90, 4.3, -30, 50, 'Place Test'), area(10, 'parking', 40, -80, 90, -40), ...extraAreas];
  const parsed = { roads, areas, rails: [] };
  const plan = planStreets(parsed, old);
  const raised = new RaisedIndex();
  const stats = writeStreets(parsed, plan, clip, { buildings: [box(10, 9, 60, 30)] }, () => new MeshWriter(), raised);
  return { parsed, plan, clip, raised, curbs: stats.curbs, opts: { parsed, plan, clip, curbs: stats.curbs, inOldTown: old, heightAt: (x, z) => raised.heightAt(x, z) } };
}

test('位置の計算: 道全体で決まる間隔、外周の点、縁石の補間', () => {
  const all = slotsAlong(0, 100, 27, 5).map((p) => p.s);
  assert.deepEqual(all, [5, 32, 59, 86]);
  // タイルの境で分けても同じ位置（k も同じ）
  const a = slotsAlong(0, 40, 27, 5), b = slotsAlong(40.01, 100, 27, 5);
  assert.deepEqual(a.concat(b).map((p) => p.k), slotsAlong(0, 100, 27, 5).map((p) => p.k));
  const ring = [[0, 0], [20, 0], [20, 10], [0, 10]];
  const pts = ringSamples(ring, 10, 1, 5);
  assert.equal(pts.length, 6);
  for (const p of pts) assert.ok(p.x > 0.5 && p.x < 19.5 && p.z > 0.5 && p.z < 9.5, `内側 ${p.x},${p.z}`);
  const rows = [{ s: 0, ax: 0, az: 4, cx: 0, cz: 4.2, nx: 0, nz: 1, e: 2 }, { s: 10, ax: 10, az: 4, cx: 10, cz: 4.2, nx: 0, nz: 1, e: 3 }];
  const p = curbAt(rows, 5);
  assert.equal(p.ax, 5);
  assert.equal(p.ux, 1);
  assert.equal(rightSide(p), true, '東向きの道の南（+z）の縁石は右側');
  assert.ok(['#e6e6e3', '#151618'].includes(carColor(0)) && carColor(0.999));
});

test('駐車場の区画: 車が駐車場の中に収まり、重ならない', () => {
  const a = area(1, 'parking', 0, 0, 40, 30);
  const st = parkingStalls(a);
  assert.ok(st.length >= 20, `${st.length} 区画`);
  for (const s of st) assert.ok(pointInPolygon(s.x, s.z, a));
  for (let i = 0; i < st.length; i++) for (let j = i + 1; j < st.length; j++) assert.ok(Math.hypot(st[i].x - st[j].x, st[i].z - st[j].z) >= 2.49);
});

test('小物の配置: 路上駐車は自転車の通る幅を残し、交差点をあけ、街灯は歩道の上', () => {
  const { opts, raised } = town();
  const out = planFurniture(opts);
  // 東西の通り（8 m）は両側、南北の通り（5 m）は片側だけ
  const ew = out.cars.filter((c) => Math.abs(c.z) < 4 && Math.abs(c.x) > 4);
  assert.ok(ew.some((c) => c.z > 0) && ew.some((c) => c.z < 0), '東西の通りの両側');
  const ns = out.cars.filter((c) => Math.abs(c.x) < 2.5 && Math.abs(c.z) > 4);
  assert.ok(ns.length > 0);
  assert.ok(ns.every((c) => c.x > 0) || ns.every((c) => c.x < 0), '南北の通りは片側だけ');
  for (const c of ew) {
    // 縁石（|z| = 4）から 15 cm あけて幅 1.8 m。残りの車道は 3 m 以上
    assert.ok(Math.abs(Math.abs(c.z) - (4 - 0.15 - CAR_W / 2)) < 1e-6);
    assert.ok(Math.hypot(c.x, c.z) > 11, `交差点の近く ${c.x},${c.z}`);
  }
  assert.ok(8 - 2 * (0.15 + CAR_W) >= BIKE_LANE && 5 - (0.15 + CAR_W) >= BIKE_LANE);
  // 車の向きは通りに沿う（右側の車は進む向き）
  for (const c of ew) assert.ok(Math.abs(Math.sin(c.a)) < 1e-6);
  // 街灯は一段高い歩道の上、車道の外
  assert.ok(out.lights.length > 6);
  for (const l of out.lights) {
    assert.ok(raised.heightAt(l.x, l.z) > 0 && l.y > 0, `街灯 ${l.x},${l.z}`);
    assert.ok(Math.abs(l.z) > 4.2 || Math.abs(l.x) > 2.7);
  }
  // 広場に接する縁石（x = -90〜-30 の北側）に花崗岩の車止めが 1.4 m おき
  const bol = out.bollards.filter((b) => b.z > 4 && b.x > -88 && b.x < -32).sort((a, b) => a.x - b.x);
  assert.ok(bol.length > 30, `${bol.length} 本`);
  for (let i = 1; i < bol.length; i++) assert.ok(Math.abs(bol[i].x - bol[i - 1].x - 1.4) < 0.05);
  // 駐車場の車と、当たり判定（車は箱、ほかは円）
  assert.ok(out.cars.some((c) => c.x > 40 && c.z < -40));
  assert.equal(out.colliders.filter((c) => c.hl).length, out.cars.length + out.containers.length + out.shelters.length);
  // 旧市街に灰色の街灯はない。路上駐車は旧市街でも同じ（街路写真帖: 車の通る通りの片側に駐車）
  const old = planFurniture(town(() => true).opts);
  assert.equal(old.lights.length, 0);
  assert.equal(old.cars.filter((c) => Math.abs(c.z) < 4 || Math.abs(c.x) < 2.5).length, out.cars.filter((c) => Math.abs(c.z) < 4 || Math.abs(c.x) < 2.5).length);
});

test('狭い住宅街の通り（4 m）は片側に歩道へ半分乗り上げて駐車。狭い tertiary には止めない', () => {
  assert.equal(parkMode({ type: 'residential', width: 4 }, 2), 'kerb');
  assert.equal(parkMode({ type: 'residential', width: 4 }, 1.2), null, '歩道が狭い');
  assert.equal(parkMode({ type: 'tertiary', width: 4 }, 2), null);
  assert.equal(parkMode({ type: 'residential', width: 3.5 }, 2), null, '自転車の通る幅が残らない');
  assert.equal(parkMode({ type: 'residential', width: 5 }, 2), 'one');
  assert.equal(parkMode({ type: 'tertiary', width: 8.5 }, 2), 'both');
  assert.equal(parkMode({ type: 'service', width: 8 }, 2), null);
  // 一方通行の狭い通り（車線だけの幅）: 縁石の外の広い舗装の上に（歩く幅を残せるときだけ）
  assert.equal(parkMode({ type: 'tertiary', width: 3, oneway: true }, 3.2), 'walk');
  assert.equal(parkMode({ type: 'residential', width: 3.5, oneway: true }, 3.2), 'walk');
  assert.equal(parkMode({ type: 'residential', width: 3.5, oneway: true }, 2.2), null, '歩く幅が残らない');
  assert.equal(parkMode({ type: 'residential', width: 3.5 }, 3.2), null, '両方向の通りはしない');
  const narrow = road(4, 'residential', 4, [[-200, 100], [200, 100]]);
  const { opts, raised } = town(() => false, [narrow]);
  const out = planFurniture(opts);
  const cars = out.cars.filter((c) => Math.abs(c.z - 100) < 3);
  assert.ok(cars.length > 20, `${cars.length} 台`);
  const side = Math.sign(cars[0].z - 100);
  for (const c of cars) {
    assert.equal(Math.sign(c.z - 100), side, '片側だけ');
    // 車道（幅 4 m）のうち車がふさぐのは 1 m 未満。残りは BIKE_LANE 以上
    const inner = Math.abs(c.z - 100) - CAR_W / 2;
    assert.ok(2 - inner <= 4 - BIKE_LANE + 1e-6, `${c.z}`);
    // 歩道側の車輪は歩道の上: 歩道側が上がるように傾け、少し持ち上げる
    assert.ok(c.y > 0.03 && Math.abs(c.roll) > 0.03);
  }
  // 傾きの向き: 行列で歩道側の角が高くなる
  const set = buildFurniture(opts);
  set.cull(0, 100, true);
  const mesh = set.group.children.find((m) => m.name === 'cars');
  const k = out.cars.indexOf(cars[0]);
  const M = new THREE.Matrix4().fromArray(mesh.instanceMatrix.array, out.cars.slice(0, k).filter((c) => Math.hypot(c.x, c.z - 100) <= FURNITURE_FAR).length * 16);
  const hi = new THREE.Vector3(0, 0, 0.8).applyMatrix4(M), lo = new THREE.Vector3(0, 0, -0.8).applyMatrix4(M);
  const [kerbSide, roadSide] = Math.sign(hi.z - 100) === side ? [hi, lo] : [lo, hi];
  assert.ok(kerbSide.y > roadSide.y + 0.05, `${kerbSide.y} ${roadSide.y}`);
  assert.ok(raised.heightAt(kerbSide.x, kerbSide.z) > 0.05 && raised.heightAt(roadSide.x, roadSide.z) < 0.02);
});

test('路上駐車: 同じ通りの区間の継ぎ目では途切れず、ほかの車道の交わる交差点の前後はあける', () => {
  // 東西の住宅街の通り（z = 100、幅 6 m）を x = 0 で 2 つの区間に分けたもの（IGN は幅の変わる所でも道を切る）。
  // x = -100 には南北の通りが交わる
  const a = road(6, 'residential', 6, [[-200, 100], [-100, 100], [0, 100]], { name: 'Rue Longue', oneway: true, parkSide: 'right' });
  const b = road(7, 'residential', 6, [[0, 100], [200, 100]], { name: 'Rue Longue', oneway: true, parkSide: 'right' });
  const c = road(8, 'residential', 6, [[-100, 100], [-100, 190]], { name: 'Rue Courte' });
  const footway = road(9, 'footway', 2, [[60, 100], [60, 190]]);
  const out = planFurniture(town(() => false, [a, b, c, footway]).opts);
  const cars = out.cars.filter((k) => Math.abs(k.z - 100) < 4);
  assert.ok(cars.some((k) => Math.abs(k.x) < 10.5), `継ぎ目（以前は 11 m あけていた）: ${cars.map((k) => k.x.toFixed(0)).join(' ')}`);
  assert.ok(cars.some((k) => Math.abs(k.x - 60) < 7), '小道の交わる所もあけない');
  assert.ok(!cars.some((k) => Math.abs(k.x + 100) < 8), '交差点');
});

test('路上駐車: 駐車の帯を足した通りは、決めた側に縁石のない所だけ反対側に止める', () => {
  // 東行きの通り（z = 100、右＝南に駐車）の x = -150〜-60 の南に、すぐ脇を並んで走る別の車道（縁石が取れない）
  const a = road(6, 'residential', 6, [[-200, 100], [200, 100]], { name: 'Rue Longue', oneway: true, parkSide: 'right', parkAuto: true });
  const b = road(7, 'residential', 6, [[-150, 106], [-60, 106]], { name: 'Rue Voisine' });
  const out = planFurniture(town(() => false, [a, b]).opts);
  const cars = out.cars.filter((k) => Math.abs(k.z - 100) < 4);
  const north = cars.filter((k) => k.z < 100), south = cars.filter((k) => k.z > 100);
  assert.ok(north.length >= 5 && north.every((k) => k.x > -160 && k.x < -50), `北: ${north.map((k) => k.x.toFixed(0)).join(' ')}`);
  assert.ok(south.length > 20 && !south.some((k) => k.x > -145 && k.x < -65), `南: ${south.map((k) => k.x.toFixed(0)).join(' ')}`);
});

test('旧市街の小物は右岸の歴史的な中心だけ（Place Olivier・Château d\'eau は外と同じ）', () => {
  const core = historicCoreTest(new LocalProjection(43.5994, 1.4395));
  assert.equal(core(-407, 130), false, 'Place Olivier');
  assert.equal(core(-215, 40), false, 'Château d\'eau');
  assert.equal(core(-600, 200), false, 'Saint-Cyprien');
  assert.equal(core(300, -530), true, 'Capitole');
  assert.equal(core(-200, -470), true, 'Place Saint-Pierre');
  assert.equal(core(1500, -530), false, '旧市街の外');
});

test('広場の車止め: 広場の下を通る道は使わず、広場の縁の車道に沿って立てる', () => {
  // 広場の真ん中を通る車道（広場の舗装に隠れる）
  const under = road(5, 'residential', 5, [[-150, 30], [-10, 30]]);
  const { opts } = town(() => false, [under]);
  const out = planFurniture(opts);
  const inPlaza = out.bollards.filter((b) => b.x > -88 && b.x < -32 && b.z > 6 && b.z < 48);
  assert.equal(inPlaza.length, 0, inPlaza.map((b) => `${b.x.toFixed(1)},${b.z.toFixed(1)}`).join(' '));
  assert.ok(out.bollards.filter((b) => b.z > 4 && b.z < 6 && b.x > -88 && b.x < -32).length > 30, '東西の通りの縁');
});

test('タイルの境: 2 つの範囲に分けて作っても、街灯は同じ所に同じ数', () => {
  const key = (l) => `${l.x.toFixed(2)},${l.z.toFixed(2)}`;
  const full = planFurniture(town().opts).lights.filter((l) => l.x < -20).map(key).sort();
  const a = planFurniture(town(() => false, [], { minX: -200, minZ: -200, maxX: -100, maxZ: 200 }).opts).lights;
  const b = planFurniture(town(() => false, [], { minX: -100, minZ: -200, maxX: 200, maxZ: 200 }).opts).lights;
  const both = a.concat(b).filter((l) => l.x < -20).map(key).sort();
  assert.deepEqual(both, full);
});

test('小物のメッシュ: 種類ごとに 1 つの InstancedMesh、近い物だけ描く', () => {
  const { opts } = town();
  const cw = { circles: 0, rings: 0, addCircle() { this.circles++; }, addRing() { this.rings++; } };
  const set = buildFurniture(opts, cw);
  assert.ok(set.group.children.length >= 4 && set.group.children.length <= 12);
  assert.equal(cw.rings, set.stats.cars + set.stats.containers + set.stats.shelters);
  set.cull(0, 0, true);
  const cars = set.group.children.find((m) => m.name === 'cars');
  assert.ok(cars.isInstancedMesh && cars.count === set.stats.cars && cars.visible);
  // 視錐台カリングの球は描く物だけを囲む（自転車のまわり FURNITURE_FAR m の球ではない）
  set.cull(250, 0, true);
  const sp = cars.boundingSphere;
  assert.ok(cars.count > 0 && cars.count < set.stats.cars);
  assert.ok(sp.radius < 260, `${sp.radius}`);
  const tmp = new THREE.Matrix4(), v = new THREE.Vector3();
  for (let i = 0; i < cars.count; i++) assert.ok(v.setFromMatrixPosition(tmp.fromArray(cars.instanceMatrix.array, i * 16)).distanceTo(sp.center) <= sp.radius);
  set.cull(0, FURNITURE_FAR + 300, true);
  assert.ok(set.group.children.every((m) => m.count === 0 && !m.visible), '遠くでは描かない');
  set.cull(0, FURNITURE_FAR + 305);
  assert.equal(cars.count, 0);
  // 車の形: 約 150 三角形、長さ 4.2 m、塗装の印
  const g = carGeometry();
  const n = g.getAttribute('position').count / 3;
  assert.ok(n > 80 && n < 200, `${n} 三角形`);
  g.computeBoundingBox();
  assert.ok(Math.abs(g.boundingBox.max.x - g.boundingBox.min.x - CAR_L) < 0.1);
  assert.ok(g.getAttribute('paint') && !g.getAttribute('uv'));
  assert.ok(furnitureMaterial().vertexColors);
  const fs = new FurnitureSet();
  fs.add('x', carGeometry(), furnitureMaterial(), []);
  assert.equal(fs.group.children.length, 0);
});

test('バス・自転車レーンの上に路上駐車しない（markings.js と同じ断面）', () => {
  const gb = { ...road(4, 'tertiary', 11, [[-200, 100], [200, 100]]), name: 'Avenue de Grande Bretagne' };
  const metz = { ...road(5, 'tertiary', 11, [[-200, -100], [200, -100]]), name: 'Rue de Metz', oneway: true };
  const plain = road(6, 'tertiary', 11, [[-200, 200], [200, 200]]);
  // 駐車場の区画が Grande-Bretagne の車道（z 94.5〜105.5）とレーンにかかる（データのずれ）
  const { opts } = town(() => false, [gb, metz, plain], undefined, [area(11, 'parking', 100, 88, 170, 112)]);
  const out = planFurniture(opts);
  assert.ok(out.cars.some((c) => Math.abs(c.z - 200) < 6), 'レーンのない通りには止める');
  assert.ok(out.cars.some((c) => c.x > 100 && c.z > 88 && c.z < 94), '駐車場のレーンにかからない所には止める');
  for (const c of out.cars) assert.ok(!inLaneBand(c.x, c.z, [gb, metz], opts.plan.layout, CAR_W / 2 - 0.35), `車 ${c.x.toFixed(1)},${c.z.toFixed(1)} がレーンにかかる`);
  for (const [r, z0] of [[gb, 100], [metz, -100]]) {
    const lanes = opts.plan.layout(r).pics.filter((p) => p.kind === 'bike' || p.kind === 'bus').map((p) => z0 + p.off);
    assert.ok(lanes.length > 0, r.name);
    for (const c of out.cars) for (const z of lanes) assert.ok(Math.abs(c.x) > 210 || Math.abs(c.z - z) > 1.5, `${r.name}: 車 ${c.x.toFixed(1)},${c.z.toFixed(1)} がレーンの上`);
  }
});

test('バス停の待合所は旧市街の外の幹線道路の広い歩道に、モリス柱は旧市街の広い歩道に', () => {
  // 東西の幹線道路（8 m）を 6 本。両側 4 m 先に建物（歩道は建物の壁まで約 4 m）
  const extra = [], buildings = [];
  for (let i = 0; i < 6; i++) {
    const z = -150 + i * 60;
    extra.push(road(20 + i, 'secondary', 8, [[-195, z], [195, z]], { name: `Boulevard ${i}` }));
  }
  const make = (old) => {
    const parsed = { roads: extra, areas: [], rails: [] };
    const plan = planStreets(parsed, old);
    const raised = new RaisedIndex();
    const clip = { minX: -200, minZ: -200, maxX: 200, maxZ: 200 };
    for (const r of extra) buildings.push(box(-190, r.pts[0][1] + 8, 190, r.pts[0][1] + 20), box(-190, r.pts[0][1] - 20, 190, r.pts[0][1] - 8));
    const stats = writeStreets(parsed, plan, clip, { buildings }, () => new MeshWriter(), raised);
    return { out: planFurniture({ parsed, plan, clip, curbs: stats.curbs, inOldTown: old, heightAt: (x, z) => raised.heightAt(x, z) }), raised };
  };
  const { out, raised } = make(() => false);
  assert.ok(out.shelters.length > 0, '待合所がある');
  assert.equal(out.columns.length, 0, '旧市街の外にモリス柱はない');
  for (const sh of out.shelters) {
    assert.ok(raised.heightAt(sh.x, sh.z) > 0, '歩道の上');
    // 開いた側（模型の +z）が車道（最寄りの通りの中心線）を向く
    const zr = extra.map((r) => r.pts[0][1]).reduce((a, b) => (Math.abs(b - sh.z) < Math.abs(a - sh.z) ? b : a));
    const fz = Math.cos(sh.a); // 模型の +z の z 成分
    assert.ok(fz * (zr - sh.z) > 0, `${sh.x},${sh.z} の待合所の向き`);
  }
  const old = make(() => true).out;
  assert.equal(old.shelters.length, 0, '旧市街に待合所はない');
  assert.ok(old.columns.length > 0, '旧市街のモリス柱');
  // 歩道に止めた二輪（写真帖 L11-213）: 旧市街の歩道だけ、縁石に直角（模型の前後 = x 軸が南北）に、ほかの小物と重ならない
  assert.equal(out.motos.length, 0, '旧市街の外に二輪はない');
  assert.ok(old.motos.length > 4, `旧市街の二輪 ${old.motos.length}`);
  const oldRaised = make(() => true).raised;
  for (const m of old.motos) {
    assert.ok(oldRaised.heightAt(m.x, m.z) > 0, '歩道の上');
    assert.ok(Math.abs(Math.sin(m.a)) > 0.95, `縁石に直角 ${m.a}`);
    for (const o of [...old.bins, ...old.lights, ...old.columns]) assert.ok(Math.hypot(o.x - m.x, o.z - m.z) > 0.5, 'ほかの小物と重ならない');
  }
});

test('旧市街の壁付けの角灯（夜の明かり）: 壁のある側だけ、22 m おきに左右交互、広場の中・旧市街の外には置かない', () => {
  // 東西の通り（幅 8 m）の北側に建物の壁（z = -7 より北）。南側は建物なし
  const solid = (x, z) => z < -7 && z > -40;
  const out = planFurniture({ ...town(() => true).opts, solid });
  const lamps = out.wallLamps.filter((l) => Math.abs(l.z) < 12);
  assert.ok(lamps.length >= 3, `${lamps.length} 個`);
  for (const l of lamps) {
    assert.ok(l.z < -6.4 && l.z > -7.4, `壁の手前 ${l.z}`);
    assert.ok(!(l.x < -30 && l.x > -90 && l.z > 4), '広場の中ではない');
    // 位置は道の始点（x = -200）からの距離 22 × (k + 1/2) m で決まる。北側は k が奇数か偶数の片方だけ
    const k = (l.x + 200) / 22 - 0.5;
    assert.ok(Math.abs(k - Math.round(k)) < 1e-6, `位置 ${l.x}`);
  }
  assert.equal(new Set(lamps.map((l) => Math.round((l.x + 200) / 22 - 0.5) % 2)).size, 1, '左右交互（壁のある側は 1 つおき）');
  assert.equal(planFurniture({ ...town(() => false).opts, solid }).wallLamps.length, 0, '旧市街の外にはない');
  // FurnitureSet は灯具の位置（高さ 4 m）だけを覚え、模型は作らない
  const fs = new FurnitureSet();
  fs.addLamps('wall-lamps', [{ x: 1, y: 2, z: 3, a: 0 }]);
  assert.deepEqual(fs.lampHeads[0].slice(0, 6), [1, 6, 3, 2, 4, 2]);
  assert.equal(fs.group.children.length, 0);
  // ポン・ヌフの街灯（橋が覚えた灯具の世界座標）。タイルの範囲の外の物は足さない
  fs.addBridgeLamps([{ x: 10, z: 0, y: 5, head: 11.6 }, { x: 500, z: 0, y: 5, head: 11.6 }], { minX: 0, minZ: -10, maxX: 100, maxZ: 10 });
  assert.equal(fs.lampHeads.length, 2);
  assert.deepEqual(fs.lampHeads[1].slice(0, 5), [10, 11.6, 0, 5, 11.6 - 5]);
});

test('橋の縁の欄干や街灯を木と取り違えた点は植えない（deckEdgeTree）', async () => {
  const { deckEdgeTree } = await import('../../src/world/trees.js');
  // 川底 −14 m、橋面 0 m（|z| < 6）、岸（x > 50）は 0 m
  const T = { deckGrid: {}, top: (x) => (x > 50 ? 0 : -14), deck: (x, z) => (Math.abs(z) < 6 && x < 50 ? 0 : null) };
  assert.equal(deckEdgeTree(T, { x: 0, z: 8, h: 15 }), true, 'てっぺんが欄干の高さ');
  assert.equal(deckEdgeTree(T, { x: 0, z: 8, h: 21 }), false, '橋より高い川岸の木は残す');
  assert.equal(deckEdgeTree(T, { x: 0, z: 8, h: 9 }), false, '橋面より低い木は残す');
  assert.equal(deckEdgeTree(T, { x: 0, z: 12, h: 15 }), false, '橋から離れた木は残す');
  assert.equal(deckEdgeTree(T, { x: 53, z: 0, h: 2 }), false, '岸の上の木は残す');
  assert.equal(deckEdgeTree({ flat: true }, { x: 0, z: 8, h: 15 }), false);
});

test('車道の上に立つ木は縁石の外へ寄せる（curbTrees）', async () => {
  const { curbTrees } = await import('../../src/world/trees.js');
  const { RoadNetwork } = await import('../../src/game/roadnet.js');
  const roads = [
    road(1, 'residential', 6, [[0, 0], [100, 0]]),
    road(2, 'cycleway', 2.5, [[0, 30], [100, 30]]),
    road(3, 'pedestrian', 8, [[0, 60], [100, 60]]),
  ];
  const net = new RoadNetwork(roads);
  const pts = [
    { x: 20, z: 1.5, y: 0, h: 12, r: 4 }, // 車道の中（北寄り）→ 北の歩道へ
    { x: 40, z: -3.4, y: 0, h: 12, r: 4 }, // 縁石のすぐ外（0.4 m）→ 歩道の中へ
    { x: 60, z: 8, y: 0, h: 12, r: 4 }, // 道の外 → そのまま
    { x: 50, z: 30.3, y: 0, h: 8, r: 3 }, // 自転車道の上 → 縁の外
    { x: 50, z: 61, y: 0, h: 8, r: 3 }, // 歩行者の通り → そのまま
    { x: 80, z: 0.5, y: 0, h: 12, r: 4 }, // 車道の中。北の歩道は建物 → 南へ
    { x: 80.5, z: -0.5, y: 0, h: 12, r: 4 }, // 同じ所へ寄る木は 1 本だけ
  ];
  const out = curbTrees(pts, net, (x, z) => !(x > 70 && z > 3 && z < 20));
  const at = (x) => out.filter((p) => Math.abs(p.x - x) < 1.5);
  assert.equal(at(20).length, 1);
  assert.ok(Math.abs(at(20)[0].z - 4.1) < 1e-6, `z=${at(20)[0].z}`);
  assert.ok(Math.abs(at(40)[0].z + 4.1) < 1e-6);
  assert.equal(at(60)[0].z, 8);
  assert.ok(out.some((p) => p.x === 50 && Math.abs(p.z - 31.85) < 1e-6), JSON.stringify(out.filter((p) => p.x === 50)));
  assert.ok(out.some((p) => p.x === 50 && p.z === 61));
  assert.equal(at(80).length, 1);
  assert.ok(Math.abs(at(80)[0].z + 4.1) < 1e-6);
  for (const p of out) assert.ok(!net.onRoad(p.x, p.z, 0.3, (s) => s.road.type !== 'pedestrian'), `(${p.x}, ${p.z}) は道の上`);
});

test('上り・下りの車道のあいだの帯（中央分離帯）には車止めを立てない', async () => {
  const { betweenCarriageways } = await import('../../src/world/furniture.js');
  const stub = (segs) => ({
    nearestCar: (x, z, r, accept = () => true) => {
      let best = null;
      for (const q of segs) {
        const dx = q[2] - q[0], dz = q[3] - q[1], L2 = dx * dx + dz * dz;
        const t = Math.max(0, Math.min(1, ((x - q[0]) * dx + (z - q[1]) * dz) / L2));
        const qx = q[0] + dx * t, qz = q[1] + dz * t, d = Math.hypot(x - qx, z - qz);
        if (d - q[4] > r || !accept(qx, qz)) continue;
        if (!best || d - q[4] < best.edge) best = { edge: d - q[4], ux: dx / Math.sqrt(L2), uz: dz / Math.sqrt(L2) };
      }
      return best;
    },
  });
  // 北向きの車道（x = 0、幅 6）の東の縁石（x = 3）。帯は東へ（n = +x）
  const p = (e) => ({ cx: 3, cz: 0, nx: 1, nz: 0, ux: 0, uz: -1, e });
  const self = [0, 50, 0, -50, 3];
  assert.equal(betweenCarriageways(stub([self, [11, 50, 11, -50, 3]]), p(2.5)), true, '5 m のすき間の向こうに下りの車道');
  assert.equal(betweenCarriageways(stub([self, [11, -50, 11, 50, 3]]), p(2.5)), true, '向きが逆でも平行');
  assert.equal(betweenCarriageways(stub([self]), p(2.5)), false, '向こうに車道がない歩道');
  assert.equal(betweenCarriageways(stub([self, [30, 50, 30, -50, 3]]), p(2.5)), false, '建物の向こうの車道');
  assert.equal(betweenCarriageways(stub([self, [-20, 8, 20, 8, 3]]), p(2.5)), false, '交わる脇の道');
});

test('川岸の歩道: 帯の外 30 m 以内に建物を通らずに川があれば川側（車止めを立てない）', () => {
  // 東向きの道の北（+z）の 8 m の歩道。川は z > 20（欄干と下の河岸の先）
  const ctx = { riverAt: (x, z) => z > 20 };
  const p = { cx: 0, cz: 5, nx: 0, nz: 1, e: 8 };
  assert.equal(riverSide(ctx, p), true);
  assert.equal(riverSide(ctx, { ...p, nz: -1, cz: -5 }), false, '建物側');
  assert.equal(riverSide({ riverAt: (x, z) => z > 60 }, p), false, '川が遠い');
  assert.equal(riverSide(ctx, p, (x, z) => z > 14 && z < 18), false, '川との間に建物（川に背を向けた家並み）');
});

test('狭い歩道の車止め: 1.5 km までは全部の通り、1.8 km まで通りごとに一部（外ほど少ない）、その外はなし', () => {
  const share = (d) => {
    let n = 0;
    for (let i = 0; i < 2000; i++) if (narrowBollards({ name: `Rue ${i}`, id: i }, d)) n++;
    return n / 2000;
  };
  assert.equal(share(1400), 1);
  const a = share(1550), b = share(1700);
  assert.ok(a > 0.5 && a < 0.67, `1.55 km ${a}`);
  assert.ok(b > 0.15 && b < 0.32, `1.7 km ${b}`);
  assert.equal(share(1850), 0);
  assert.equal(narrowBollards({ name: 'Rue Sainte-Philomène' }, 1584), true, '写真帖 N12-332');
  assert.equal(narrowBollards({ name: 'Rue Jean Micoud' }, 1646), false, '写真帖 K13-425');
  // 同じ通りは区間が変わっても同じ
  assert.equal(narrowBollards({ name: 'Rue de la Colombette', id: 1 }, 1650), narrowBollards({ name: 'Rue de la Colombette', id: 2 }, 1650));
});
