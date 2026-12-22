import test from 'node:test';
import assert from 'node:assert/strict';
import { bridgeGroups, buildBridges, makeDeckTest, setupDecks } from '../../src/world/bridges.js';
import { MURAL, ROAD_Y, deckLook, deckPlan, writeDeckMural } from '../../src/world/decks.js';
import { SPAN_LIST, locateOnLine, measureSpans } from '../../src/world/spandata.js';
import { extrude, loft, spanFrame, trussDepth, twinArchSpans, vLegDepth, writeSpan } from '../../src/world/spans.js';
import { MeshWriter } from '../../src/world/meshwriter.js';
import { LocalProjection } from '../../src/geo.js';
import { DATUM, LATTICE, Terrain, surfaceFns, waterPass } from '../../src/world/terrain.js';
import { latticeFor } from '../../src/data/terrainbake.js';

const P = new LocalProjection(LATTICE.lat, LATTICE.lon);
const spec = (id) => SPAN_LIST.find((q) => q.id === id);
// 測った橋の、橋台から橋台まで（少し先まで）の道。flip: 逆向きの線、off: 線を左へずらす m
const roadOf = (id, name, width, { flip = false, off = 0, pad = 0 } = {}) => {
  const q = spec(id), all = [...q.ends, ...q.supports].map((p) => P.project(...p)).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let [a, b] = [all[0], all[all.length - 1]];
  if (flip) [a, b] = [b, a];
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]), u = [(b[0] - a[0]) / l, (b[1] - a[1]) / l], n = [-u[1], u[0]];
  const pt = (s) => [a[0] + u[0] * s + n[0] * off, a[1] + u[1] * s + n[1] * off];
  return { id: 1, type: 'secondary', name, width, bridge: true, tunnel: false, layer: 1, oneway: false, lanes: 2, pts: [pt(-pad), pt(l / 2), pt(l + pad)] };
};
const ys = (w) => w.pos.filter((_, i) => i % 3 === 1);
// 世界の頂点 → 橋の軸の座標 [s, t, y]
const local = (road, w, ext) => {
  const c = (ext.extL - ext.extR) / 2, out = [];
  for (let i = 0; i < w.pos.length; i += 3) {
    const q = locateOnLine(road.pts, [w.pos[i], w.pos[i + 2]]);
    out.push([q.s, q.t - c, w.pos[i + 1]]);
  }
  return out;
};

test('測った橋: 橋脚の位置と橋面の幅が線に付く。線の向きが逆でも同じ所', () => {
  const a = roadOf('saint-michel', 'Pont Saint Michel', 4, { off: 8 }), b = roadOf('saint-michel', 'Pont Saint Michel', 4, { off: -8, flip: true });
  const other = { ...a, name: 'Pont des Minimes' }, far = { ...a, pts: a.pts.map(([x, z]) => [x + 600, z]) };
  assert.equal(measureSpans([a, b, other, far], P).length, 2, '名前の違う橋・橋脚の入らない続きの橋には付かない');
  assert.equal(a.span.piers.length, 4);
  for (let i = 0; i + 1 < 4; i++) assert.ok(Math.abs(a.span.piers[i + 1] - a.span.piers[i] - 65.2) < 0.6, `径間 ${a.span.piers[i + 1] - a.span.piers[i]}`);
  const L = Math.hypot(a.pts[2][0] - a.pts[0][0], a.pts[2][1] - a.pts[0][1]);
  a.span.piers.forEach((s, i) => assert.ok(Math.abs(s + b.span.piers[3 - i] - L) < 0.5));
  // 線は橋の真ん中から 8 m 左: 左の縁まで 5 m、右の縁まで 21 m（逆向きの線でも、線の側が狭い）
  assert.ok(Math.abs(a.span.extL - (26.3 / 2 - 8)) < 0.4 && Math.abs(a.span.extR - (26.3 / 2 + 8)) < 0.4, `${a.span.extL} ${a.span.extR}`);
  assert.ok(Math.abs(b.span.extL - (26.3 / 2 + 8)) < 0.4);
  const v = bridgeGroups([a]).get(a);
  assert.ok(Math.abs(v.extL - a.span.extL) < 1e-6 && Math.abs(v.extR - a.span.extR) < 1e-6, '橋面の幅は測った値');
});

test('押し出しと積み上げの立体: 面は外を向き、閉じている', () => {
  const road = { pts: [[0, 0], [50, 0]] }, F = spanFrame(road, { extL: 5, extR: 5 });
  for (const make of [
    (w) => extrude(w, F, [[10, 0], [14, 0], [14, 3], [10, 3]], -2, 2, [1, 1, 1]),
    (w) => extrude(w, F, [[10, 3], [14, 3], [14, 0], [10, 0]], -2, 2, [1, 1, 1]), // 逆回りでも
    (w) => loft(w, F, [[10, -2], [14, -2], [14, 2], [10, 2]], 0, [[11, -1], [13, -1], [13, 1], [11, 1]], 3, [1, 1, 1]),
  ]) {
    const w = new MeshWriter();
    make(w);
    // 面の向きは立体の真ん中から外（下の面の法線だけは、照明のために上向きに替えてある）
    for (let i = 0; i < w.pos.length; i += 9) {
      const c = [0, 1, 2].map((k) => (w.pos[i + k] + w.pos[i + 3 + k] + w.pos[i + 6 + k]) / 3), d = [c[0] - 12, c[1] - 1.5, c[2]], n = w.nor.slice(i, i + 3);
      if (c[1] > 0.01) assert.ok(d[0] * n[0] + d[1] * n[1] + d[2] * n[2] > 0, `${c} ${n}`);
      // 巻き順の法線と同じ向き
      const e = [0, 1, 2].map((k) => w.pos[i + 3 + k] - w.pos[i + k]), f = [0, 1, 2].map((k) => w.pos[i + 6 + k] - w.pos[i + k]);
      const g = [e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]];
      if (c[1] > 0.01) assert.ok(g[0] * n[0] + g[1] * n[1] + g[2] * n[2] > 0);
    }
  }
});

test('Pont Saint-Michel: V 字の脚と 5 本の桁。脚の上のほうは桁ごとに分かれて、あいだが抜ける', () => {
  assert.ok(Math.abs(vLegDepth(12.6) - vLegDepth(12.8)) < 0.03 && vLegDepth(32.6) === 1.8 && vLegDepth(0) < 1.6);
  const road = roadOf('saint-michel', 'Pont Saint-Michel', 4), w = new MeshWriter();
  measureSpans([road], P);
  const ext = { extL: 13.15, extR: 13.15 };
  writeSpan(w, road, ext, road.span, { deck: () => 0, level: () => -12.4, ground: () => -8 });
  const V = local(road, w, ext), s0 = road.span.piers[1];
  assert.ok(V.every((q) => q.every(Number.isFinite)) && Math.max(...V.map((q) => q[2])) <= -0.5, '橋面より上には出ない');
  // 橋脚の足元（水面）は幅 8 m ほど、桁に着く所は橋脚の中心から 9.5〜12.8 m
  const foot = V.filter((q) => Math.abs(q[0] - s0) < 20 && Math.abs(q[2] + 12.4) < 0.7).map((q) => Math.abs(q[0] - s0));
  assert.ok(foot.length && Math.max(...foot) < 4.4, `足元 ${Math.max(...foot)}`);
  // 脚の上のほう（水面の 4〜9 m 上）には、桁と桁のあいだ（t = 2.7）に面がない
  const mid = [];
  for (let i = 0; i < V.length; i += 3) {
    const T3 = V.slice(i, i + 3), y = T3.map((q) => q[2]), t = T3.map((q) => q[1]);
    if (Math.abs(T3[0][0] - s0) < 13 && Math.min(...y) > -8.55 && Math.max(...y) < -2.6 && Math.min(...t) < 2.7 && Math.max(...t) > 2.75) mid.push(T3);
  }
  assert.equal(mid.length, 0, 'すき間が抜けている');
});

test('Pont Saint-Pierre: 下弦が弧のトラスと塔。歩道は 78 cm 高く、車道との境の手すりで自転車は止まる', () => {
  assert.ok(Math.abs(trussDepth(0) - 3.45) < 0.01 && Math.abs(trussDepth(27.5) - 0.9) < 0.01 && trussDepth(40) === trussDepth(27.5));
  const road = { ...roadOf('saint-pierre', 'Pont Saint-Pierre', 8.8), type: 'tertiary', oneway: true, lanes: 1 };
  measureSpans([road], P);
  assert.equal(road.span.piers.length, 4);
  const w = new MeshWriter(), ext = road.span;
  writeSpan(w, road, ext, road.span, { deck: () => 0, level: () => -11.5, ground: () => -7 });
  const V = local(road, w, ext), s0 = road.span.piers[1], near = V.filter((q) => Math.abs(q[0] - s0) < 1.5);
  // 塔は橋面の外（縁から外）に立ち、車道の 2.65 m 上まで
  const top = near.filter((q) => q[2] > 1.5);
  assert.ok(top.length && Math.abs(Math.max(...top.map((q) => q[2])) - 2.65) < 0.01 && top.every((q) => Math.abs(q[1]) > 6.55), '塔は橋面の外');
  // 径間の真ん中の下弦は浅い（橋の下がよく見える）
  const mid = V.filter((q) => Math.abs(q[0] - s0 - 27.5) < 6 && Math.abs(q[1]) < 6.4 && q[2] < 0);
  assert.ok(Math.min(...mid.map((q) => q[2])) > -1.5, `径間の真ん中の下端 ${Math.min(...mid.map((q) => q[2]))}`);
  assert.equal(w.lampHeads.length, 4 * 4 * 2 + 4, '街灯は橋脚から 6.5・20.5 m の両側と、両端の柱の上');
  // 橋面: 歩道の高さと、内側の手すり
  const v = bridgeGroups([road]).get(road), plan = deckPlan(road, v), look = deckLook(road, 'modern');
  assert.equal(plan.liftAt(60, 0), 0);
  assert.ok(Math.abs(plan.liftAt(60, 5.6) - 0.78) < 1e-9 && look.inner && look.rail === 'teal');
  // 橋の上の当たり判定: 車道の縁石まで。歩道には出られない
  const on = makeDeckTest([road]), at = (s, t) => plan.at(s, t);
  assert.ok(on(...at(60, 0)) && on(...at(60, 4)) && !on(...at(60, 5.4)) && !on(...at(60, -5.4)));
});

test('Pont Saint-Pierre の車道の絵: 上流の側の 6.1 m。線の向きが逆でも同じ所に、上を向く面で描く', () => {
  const boxes = [false, true].map((flip) => {
    const road = { ...roadOf('saint-pierre', 'Pont Saint-Pierre', 8.8, { flip }), oneway: true, lanes: 1 };
    measureSpans([road], P);
    const plan = deckPlan(road, bridgeGroups([road]).get(road)), w = new MeshWriter(), marks = new MeshWriter();
    writeDeckMural(w, marks, plan);
    for (const q of [w, marks]) {
      assert.ok(!q.empty);
      for (let i = 0; i < q.pos.length; i += 9) {
        const e = [q.pos[i + 3] - q.pos[i], q.pos[i + 5] - q.pos[i + 2]], f = [q.pos[i + 6] - q.pos[i], q.pos[i + 8] - q.pos[i + 2]];
        assert.ok(e[1] * f[0] - e[0] * f[1] > 0, '上を向く巻き順');
      }
    }
    // 橋の真ん中（北東へ向かう線の右＝南東が上流）からの横の位置と、絵の横の座標
    const [a, b] = flip ? [road.pts[2], road.pts[0]] : [road.pts[0], road.pts[2]], L = Math.hypot(b[0] - a[0], b[1] - a[1]), n = [-(b[1] - a[1]) / L, (b[0] - a[0]) / L];
    const ts = [], us = [];
    for (let i = 0; i < w.pos.length; i += 3) {
      const x = w.pos[i] - a[0], z = w.pos[i + 2] - a[1];
      ts.push(x * n[0] + z * n[1]);
      us.push(w.uv[(i / 3) * 2]);
    }
    return { t: [Math.min(...ts), Math.max(...ts)], u: [Math.min(...us), Math.max(...us)] };
  });
  for (const q of boxes) {
    assert.ok(Math.abs(q.t[0] - MURAL.t0) < 0.35 && q.t[1] > 4 && q.t[1] < 4.7, `横 ${q.t}`);
    assert.ok(Math.abs(q.u[0] + MURAL.s0 / MURAL.unit) < 0.05 && q.u[1] > 5.7 && q.u[1] < 6.1, `縦のくり返し ${q.u}`);
  }
});

test('Pont Saint-Pierre: 地形の上でも、自転車の高さでは手すりの内側だけが橋（歩道の外の木は橋の下と分かる）', () => {
  const road = { ...roadOf('saint-pierre', 'Pont Saint-Pierre', 8.8), type: 'tertiary' };
  measureSpans([road], P);
  const xs = road.pts.map((p) => p[0]), zs = road.pts.map((p) => p[1]);
  const [n, w] = P.unproject(Math.min(...xs) - 150, Math.min(...zs) - 150), [s, e] = P.unproject(Math.max(...xs) + 150, Math.max(...zs) + 150);
  const g = latticeFor({ s, w, n, e }), T = new Terrain({ near: { ...g, data: new Float32Array(g.cols * g.rows).fill(DATUM - 1) } }, P);
  setupDecks(T, [road], P, () => 6, []);
  const plan = deckPlan(road, bridgeGroups([road]).get(road)), at = (t) => plan.at(100, t);
  const y = surfaceFns(T, () => 0).surfaceY(...at(0));
  assert.ok(T.deck(...at(0), y) != null && T.deck(...at(4), y) != null);
  assert.ok(T.deck(...at(5.8), y) == null && T.deck(...at(5.8)) != null, '歩道: 自転車の高さでは橋の外、上から見れば橋');
  const on = makeDeckTest([road]);
  assert.ok(waterPass(T, ...at(3), y, on) && !waterPass(T, ...at(5.8), y, on));
});

test('Pont des Catalans: 細いアーチの列が 2 つ、あいだは抜ける。歩道の内側に一段低い自転車の帯', () => {
  const road = { ...roadOf('catalans', 'Pont des Catalans', 12.8), lanes: 4 };
  measureSpans([road], P);
  const sup = [road.span.ends[0], ...road.span.piers, road.span.ends[1]], arches = twinArchSpans(sup, () => 0, () => -16.5);
  assert.deepEqual(arches.map((q) => Math.round(2 * q.a)), [38, 42, 46, 42, 38], '径間（fr.wikipedia・点群）');
  for (const q of arches) assert.ok(Math.abs(q.spring + q.rise + 2.9) < 1e-9 && Math.abs(q.spring + 11.7) < 1e-9);
  const w = new MeshWriter(), ext = road.span;
  writeSpan(w, road, ext, road.span, { deck: () => 0, level: () => -16.5, ground: () => -8 });
  const V = local(road, w, ext), c = arches[2].c;
  // 2 列のアーチのあいだ（|t| < 4.9）は、橋脚の所でも持ち送りより下に何もない
  const inside = V.filter((q) => q[0] > sup[0] + 3 && q[0] < sup[5] - 3 && Math.abs(q[1]) < 3.5 && q[2] < -1.4);
  assert.equal(inside.length, 0, `${inside.slice(0, 3)}`);
  assert.ok(Math.max(...V.filter((q) => Math.abs(q[0] - c) < 1 && q[2] < -1.6).map((q) => Math.abs(q[1]))) < 8.4, 'アーチの列は縁より 3 m 内側');
  // 両端の橋台: 角の石の柱は橋面の縁の外まで広く、欄干の高さ（1.1 m）まで立つ
  for (const [s0, sg] of [[sup[0], -1], [sup[5], 1]]) {
    const C = V.filter((q) => (q[0] - s0) * sg > -1.2 && Math.abs(q[1]) > 11.2);
    assert.ok(C.some((q) => q[1] > 11.2) && C.some((q) => q[1] < -11.2) && Math.min(...C.map((q) => q[2])) < -8 && Math.abs(Math.max(...C.map((q) => q[2])) - 1.12) < 1e-6);
    assert.ok(Math.min(...C.filter((q) => q[2] > 0).map((q) => Math.abs(q[1]))) > 10.9, '柱の上は歩道をふさがない');
  }
  // 橋脚の上の小さなアーチの窓: 壁の面にその高さの三角形がない
  const s0 = road.span.piers[1];
  for (let i = 0; i < V.length; i += 3) {
    const m = [0, 1, 2].map((k) => (V[i][k] + V[i + 1][k] + V[i + 2][k]) / 3);
    if (Math.abs(Math.abs(m[1]) - 8.25) < 0.01) assert.ok(!(Math.abs(m[0] - s0) < 1.5 && m[2] > -7.3 && m[2] < -6), `窓がふさがっている ${m}`);
  }
  assert.equal(w.lampHeads.length, 20);
  const plan = deckPlan(road, bridgeGroups([road]).get(road));
  assert.deepEqual(plan.pairs[10].map((q) => q.type), ['walk', 'cycle', 'lane', 'cycle', 'walk']);
  assert.ok(plan.liftAt(100, 8) < plan.liftAt(100, 10.5) && plan.liftAt(100, 8) > 0);
});

test('測った橋は buildBridges で本体が 1 つだけ（決まった形の桁や橋脚を重ねない）', () => {
  const M = Object.fromEntries(['deck', 'deckWalk', 'deckPave', 'deckMarks', 'bridge'].map((k) => [k, { name: k }]));
  for (const [id, name, width] of [['garigliano', 'Pont Garigliano', 12], ['saint-pierre', 'Pont Saint-Pierre', 8.8]]) {
    const road = roadOf(id, name, width);
    measureSpans([road], P);
    const g = buildBridges([road], [road], M, () => 9, [-1e6, -1e6, 1e6, 1e6], null, []), body = g.children.filter((m) => m.material.name === 'bridge');
    assert.equal(body.length, 2, '手すりと橋の本体');
    const low = body.map((m) => Math.min(...m.geometry.attributes.position.array.filter((_, i) => i % 3 === 1)));
    assert.ok(Math.max(...low) > -1.5 && Math.min(...low) < -8, `${name}: 手すりの側 ${Math.max(...low)}、本体 ${Math.min(...low)}`);
    assert.ok(g.children.some((m) => m.material.name === 'deck' && [...m.geometry.attributes.position.array].some((y, i) => i % 3 === 1 && Math.abs(y - ROAD_Y) < 1e-6)));
  }
});
