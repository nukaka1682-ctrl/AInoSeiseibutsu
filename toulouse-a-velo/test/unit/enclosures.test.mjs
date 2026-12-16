import test from 'node:test';
import assert from 'node:assert/strict';
import { buildEnclosures, wallProfile } from '../../src/world/enclosures.js';

// 5 m の格子の段差（z = 0 の北が 3 m 高い）を、少しずつ角度を付けて横切る塀。地面にそのまま沿わせると上端がのこぎりの歯になる
const step = { flat: false, h: (x, z) => (Math.floor(z / 5) + (Math.floor(x / 5) % 2 ? 0.4 : 0) < 0 ? 0 : -3) };

test('地形の上の塀: 上端はなめらか、地面より下がらず、足は地面に埋まる', () => {
  const P = wallProfile(step, -40, -6, 40, 6, 2);
  assert.ok(P.length > 30);
  const l = Math.hypot(80, 12), nx = (-12 / l) * 0.2, nz = (80 / l) * 0.2; // 塀の両側の面（厚さ 0.4 m）
  for (let i = 0; i < P.length; i++) {
    const p = P[i], g = [step.h(p.x, p.z), step.h(p.x + nx, p.z + nz), step.h(p.x - nx, p.z - nz)];
    // 低い側から塀の高さ以上（段差の所の土留めの壁は、高い側 + 胸壁まで）
    assert.ok(p.top >= Math.min(Math.min(...g) + 2, Math.max(...g) + 1) - 1e-9, `低い側から ${2} m 以上 ${p.top}`);
    assert.ok(p.top >= Math.max(...g) + 1 - 1e-9, `高い側にも胸壁 ${p.top}`);
    assert.ok(p.base < Math.min(...g), `足が地面より上 ${p.base}`);
    if (i) assert.ok(Math.abs(p.top - P[i - 1].top) < 0.8, `上端の段 ${P[i - 1].top} → ${p.top}`);
  }
  // 2 点おきの上端の上下（のこぎりの歯）がない: 2 階差分の符号の変わる回数が少ない
  let flips = 0;
  for (let i = 2; i < P.length; i++) {
    const d1 = P[i - 1].top - P[i - 2].top, d2 = P[i].top - P[i - 1].top;
    if (d1 * d2 < -1e-6) flips++;
  }
  assert.ok(flips <= 2, `上下の繰り返し ${flips}`);
});

test('地形の上の塀: 平らな地面では上端 = 地面 + 高さ。平らな地形では今までどおり', () => {
  const plane = { flat: false, h: () => 1.5 };
  for (const p of wallProfile(plane, 0, 0, 10, 0, 2.5)) assert.ok(Math.abs(p.top - 4) < 1e-9);
  const mats = { enclosureBrick: {}, enclosureRender: {}, roof: {} };
  const g = buildEnclosures([[0, 0, 10, 0, 2.5], [0, 5, 0, 20, 1.8]], mats, null, plane);
  assert.ok(g.children.length >= 2);
  const f = buildEnclosures([[0, 0, 10, 0, 2.5]], mats, null, null);
  assert.ok(f.children.length >= 2);
});

test('盛り土の脇の塀は土留め: 上端は盛り土の上 + 胸壁（低い側から測った塀の高さは使わない）、盛り土の側に平らな面の印', () => {
  // 東西の塀（z = 0）。北（z < 0）は 5 m の格子で 3 m 下がる斜面の下、南（z > 0）の 5 m 先は盛り土の上（3 m 高い）
  const emb = { flat: false, h: (x, z) => (z >= 5 ? 3 : z <= 0 ? 0 : (3 * z) / 5) };
  const P = wallProfile(emb, -20, 0, 20, 0, 4); // LiDAR の塀の高さ 4 m（低い側の地面から）
  for (const p of P) {
    assert.ok(p.fill && p.fill.y === 3, `土留めの印 ${JSON.stringify(p.fill)}`);
    assert.ok(Math.abs(p.top - 4) < 1e-9, `上端は盛り土 + 1 m ${p.top}`);
  }
  // 法線 (-uz, ux) = (0, 1) の側（南）が盛り土
  assert.equal(P[0].fill.s, 1);
  // 平らな地面・ゆるい坂では印なし
  for (const p of wallProfile({ flat: false, h: (x, z) => 0.1 * z }, -20, 0, 20, 0, 2)) assert.equal(p.fill, null);
  // メッシュも作れる（平らな面の分のメッシュが増える）
  const mats = { enclosureBrick: {}, enclosureRender: {}, roof: {} };
  assert.ok(buildEnclosures([[-20, 0, 20, 0, 2]], mats, null, emb).children.length >= 3);
});

test('写真で決めた塀に沿う LiDAR の塀の切れ端は除く（Purpan の病院の塀の脇の 6.8 m のレンガの切れ端）。離れた塀・直角の塀は残す', async () => {
  const { clearNamedAreas, fixedWalls } = await import('../../src/world/enclosures.js');
  const { LocalProjection } = await import('../../src/geo.js');
  const proj = new LocalProjection(43.6059, 1.4020);
  const fixed = fixedWalls(proj);
  assert.ok(fixed.length >= 5);
  const P = (lat, lon) => proj.project(lat, lon);
  const piece = [...P(43.605913, 1.402111), ...P(43.605949, 1.402032), 6.8]; // 線から約 4 m、平行
  const far = [...P(43.6062, 1.4040), ...P(43.6062, 1.4041), 2]; // 離れた塀
  const [ax, az] = P(43.605913, 1.402111);
  const across = [ax, az, ax - 3.4, az + 5.9, 2]; // 塀に直角（塀の向きは東南東 (59, 34.4)）
  const out = clearNamedAreas([piece, far, across], [], proj);
  assert.ok(!out.includes(piece));
  assert.ok(out.includes(far) && out.includes(across));
});

test('堤防の裾の壁（Boulevard Richard Wagner）: low は足元の地面から h（後ろの堤防の上に胸壁をのせない）、fence は上に鉄の手すり', async () => {
  const { fixedWalls, writeFence } = await import('../../src/world/enclosures.js');
  const { MeshWriter } = await import('../../src/world/meshwriter.js');
  const { LocalProjection } = await import('../../src/geo.js');
  // 北（z < 0）の 6 m 先は 4 m 高い堤防。低い壁にしないと、土留めとみなして堤防 + 胸壁の高さ（5 m）になる
  const levee = { flat: false, h: (x, z) => (z <= -6 ? 4 : z >= -1 ? 0 : (4 * (-1 - z)) / 5) };
  for (const p of wallProfile(levee, -20, 0, 20, 0, 2.1, { rail: 2.1, retain: Infinity })) assert.ok(Math.abs(p.top - 2.1) < 1e-9, `上端 ${p.top}`);
  assert.ok(wallProfile(levee, -20, 0, 20, 0, 2.1).every((p) => p.top > 4), '既定は土留め');
  // 写真で決めた壁に low・fence が付く
  const proj = new LocalProjection(43.6035, 1.4225);
  const wag = fixedWalls(proj).filter((w) => w[6].fence);
  assert.ok(wag.length >= 4 && wag.every((w) => w[6].low && w[6].concrete && w[5] === 'render'));
  // 手すり: 上の棒と 0.16 m おきの桟（10 m で約 63 本）。手すりの上端は笠木 + 高さ
  const w = new MeshWriter();
  writeFence(w, [{ x: 0, z: 0, top: 2 }, { x: 10, z: 0, top: 2.5 }], 1);
  const g = w.toGeometry(), pos = g.getAttribute('position');
  let top = -Infinity;
  for (let i = 0; i < pos.count; i++) top = Math.max(top, pos.getY(i));
  assert.ok(Math.abs(top - 3.5) < 1e-6, `手すりの上端 ${top}`);
  assert.ok(pos.count / 18 > 60 && pos.count / 18 < 70, `桟の数 ${pos.count / 18}`);
  // メッシュ: 手すりは金属の材質で
  const mats = { enclosureBrick: {}, enclosureRender: {}, roof: {}, monumentMetal: { metal: true } };
  const grp = buildEnclosures([[-20, 0, 20, 0, 2.1, 'render', { low: true, fence: 1 }]], mats, null, levee);
  assert.ok(grp.children.some((m) => m.material === mats.monumentMetal));
});
