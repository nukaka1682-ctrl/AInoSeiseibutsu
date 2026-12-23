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

test('生け垣の縦断面: 0.5 m ごとに分け、上端は刈り込みのゆるいでこぼこ（±7 cm）、端の位置は変えない', async () => {
  const { hedgeProfile } = await import('../../src/world/enclosures.js');
  const P = [{ x: 0, z: 0, base: 1, top: 2 }, { x: 2, z: 0, base: 1, top: 2.2 }, { x: 4, z: 0, base: 1, top: 2 }];
  const H = hedgeProfile(P, 5);
  assert.equal(H.length, 9);
  assert.deepEqual([H[0].x, H.at(-1).x], [0, 4]);
  for (const p of H) {
    const lin = p.x <= 2 ? 2 + 0.1 * p.x : 2.2 - 0.1 * (p.x - 2);
    assert.ok(Math.abs(p.top - lin) <= 0.07 + 1e-9 && p.base === 1, `${p.x}: ${p.top}`);
  }
  assert.ok(new Set(H.map((p) => (p.top - (p.x <= 2 ? 2 + 0.1 * p.x : 2.2 - 0.1 * (p.x - 2))).toFixed(3))).size > 4, 'でこぼこ');
});

test('庭の塀の上の格子柵: 塀の上端から高さ gh の 1 枚の面（u は 1 m で 1 周）。格子柵の材質があれば庭の塀の一部に付く', async () => {
  const { writeGrille } = await import('../../src/world/enclosures.js');
  const { MeshWriter } = await import('../../src/world/meshwriter.js');
  const w = new MeshWriter();
  writeGrille(w, [{ x: 0, z: 0, top: 1 }, { x: 3, z: 0, top: 1.2 }, { x: 5, z: 0, top: 1.2 }], 0.9, [0.1, 0.1, 0.1]);
  const g = w.toGeometry(), pos = g.getAttribute('position'), uv = g.getAttribute('uv');
  assert.equal(pos.count, 12);
  let ymax = -Infinity, umax = -Infinity;
  for (let i = 0; i < pos.count; i++) { ymax = Math.max(ymax, pos.getY(i)); umax = Math.max(umax, uv.getX(i)); }
  assert.ok(Math.abs(ymax - 2.1) < 1e-6 && Math.abs(umax - 5) < 1e-6);
  // 庭の塀（kind 'garden'、高さ 2 m）をたくさん作ると、格子柵の材質のメッシュができる
  const plane = { flat: false, h: () => 0 };
  const mats = { enclosureBrick: {}, enclosureRender: {}, roof: {}, hedge: {}, grille: { alphaTest: 0.5 } };
  const segs = [];
  for (let i = 0; i < 40; i++) segs.push([i * 13.7, i * 7.3, i * 13.7 + 8, i * 7.3, 2, 'garden']);
  const grp = buildEnclosures(segs, mats, null, plane);
  const gm = grp.children.find((m) => m.material === mats.grille);
  assert.ok(gm && !gm.castShadow, '格子柵のメッシュ（影なし）');
  assert.ok(grp.children.some((m) => m.material === mats.hedge), '生け垣のメッシュ');
});

test('塀のない生け垣（kind hedge: Embouchure の運河の側）: 地面から h、厚さ約 0.9 m、葉の材質だけで作る（平らな地面でも）', async () => {
  const { fixedWalls } = await import('../../src/world/enclosures.js');
  const { LocalProjection } = await import('../../src/geo.js');
  const proj = new LocalProjection(43.6142, 1.4321);
  const hedge = fixedWalls(proj, { minX: -700, maxX: 300, minZ: -200, maxZ: 400 }).filter((w) => w[5] === 'hedge');
  assert.ok(hedge.length >= 5 && hedge.every((w) => w[4] > 0.9 && w[4] < 1.2));
  // 右岸の堤の天端（写真帖 K08-008〜011）は、手すり壁と道の陸の側に人の背より高い月桂樹の生け垣
  const crest = new LocalProjection(43.60446, 1.4268), tall = fixedWalls(crest, { minX: -60, maxX: 60, minZ: -60, maxZ: 60 }).filter((w) => w[5] === 'hedge');
  assert.ok(tall.length === 3 && tall.every((w) => w[4] > 2.3 && w[4] < 3));
  const mats = { enclosureBrick: {}, enclosureRender: {}, roof: {}, hedge: { leaf: true } };
  for (const terrain of [{ flat: false, h: (x) => x * 0.05 }, null]) {
    const grp = buildEnclosures([[0, 0, 10, 0, 1.05, 'hedge']], mats, null, terrain);
    assert.equal(grp.children.length, 1);
    const m = grp.children[0], pos = m.geometry.getAttribute('position');
    assert.equal(m.material, mats.hedge);
    let zmin = Infinity, zmax = -Infinity, ytop = -Infinity;
    for (let i = 0; i < pos.count; i++) { zmin = Math.min(zmin, pos.getZ(i)); zmax = Math.max(zmax, pos.getZ(i)); if (pos.getX(i) < 0.2) ytop = Math.max(ytop, pos.getY(i)); }
    assert.ok(Math.abs(zmax - zmin - 0.9) < 0.15, `厚さ ${zmax - zmin}`);
    assert.ok(ytop > 0.9 && ytop < 1.2, `始点の上端 ${ytop}`);
  }
});

test('ツタに覆われた塀（kind ivy: Terre-Cabade 墓地の南の塀）: 高さ約 3 m・厚さ約 0.7 m の葉の壁、上端は大きくでこぼこ', async () => {
  const { fixedWalls } = await import('../../src/world/enclosures.js');
  const { LocalProjection } = await import('../../src/geo.js');
  const proj = new LocalProjection(43.6064, 1.4635);
  const fw = fixedWalls(proj, { minX: -900, maxX: 900, minZ: -900, maxZ: 900 });
  const ivy = fw.filter((w) => w[5] === 'ivy');
  assert.ok(ivy.length >= 8 && ivy.every((w) => w[4] > 2.8 && w[4] < 3.4));
  assert.ok(fw.some((w) => w[5] === 'render' && w[4] === 3), '西の端の漆喰の塀');
  const mats = { enclosureBrick: {}, enclosureRender: {}, roof: {}, hedge: { leaf: true } };
  const grp = buildEnclosures([[0, 0, 20, 0, 3.1, 'ivy']], mats, null, null);
  assert.equal(grp.children.length, 1);
  const m = grp.children[0], pos = m.geometry.getAttribute('position');
  assert.equal(m.material, mats.hedge);
  let zmin = Infinity, zmax = -Infinity, ylo = Infinity, yhi = -Infinity;
  for (let i = 0; i < pos.count; i++) {
    zmin = Math.min(zmin, pos.getZ(i)); zmax = Math.max(zmax, pos.getZ(i));
    if (pos.getY(i) > 2) { ylo = Math.min(ylo, pos.getY(i)); yhi = Math.max(yhi, pos.getY(i)); }
  }
  assert.ok(Math.abs(zmax - zmin - 0.7) < 0.15, `厚さ ${zmax - zmin}`);
  assert.ok(yhi - ylo > 0.3 && yhi < 3.5 && ylo > 2.5, `上端のでこぼこ ${ylo}〜${yhi}`);
});

test('墓地の外周の塀: 外形の辺に沿って高さ 2.4 m の灰色の塀。道の上（門）はあけ、道に重なる辺は道の外へずらし、別の墓地と接する辺と沿う LiDAR の塀は除く', async () => {
  const { cemeteryWalls, clearNamedAreas } = await import('../../src/world/enclosures.js');
  const sq = (x0, z0, x1, z1) => ({ type: 'cemetery', outer: [[x0, z0], [x1, z0], [x1, z1], [x0, z1]], bounds: { minX: x0, minZ: z0, maxX: x1, maxZ: z1 } });
  // 40 m 四方の墓地 2 つが x = 40 の辺で接する。南の辺（z = 0）を x = 20 で幅 6 m の道が横切る
  const areas = [sq(0, 0, 40, 40), sq(40, 0, 80, 40), { type: 'grass', outer: [[0, 0], [1, 0], [1, 1]], bounds: { minX: 0, minZ: 0, maxX: 1, maxZ: 1 } }];
  const onRoad = (x, z) => Math.abs(x - 20) < 3 && Math.abs(z) < 5;
  const w = cemeteryWalls(areas, null, null, onRoad);
  assert.ok(w.every((s) => s[4] === 2.4 && s[5] === 'render' && s[6].concrete));
  const len = (f) => w.filter(f).reduce((t, [ax, az, bx, bz]) => t + Math.hypot(bx - ax, bz - az), 0);
  assert.ok(Math.abs(len(([ax, , bx]) => ax === 40 && bx === 40)) < 1e-9, '接する辺には立てない');
  const south = len(([, az, , bz]) => az === 0 && bz === 0 && true);
  assert.ok(south > 70 && south < 75, `南の辺は道の分だけあく ${south}`);
  assert.ok(!w.some(([ax, az, bx, bz]) => az === 0 && bz === 0 && Math.min(ax, bx) < 20 && Math.max(ax, bx) > 20), '道の上に塀はない');
  // 外形が道の上まで描かれた辺（北の辺 z = 40 の上を幅 4 m の道が通り、中心は z = 41.5）は塀を道の外（墓地の中）へずらす
  const along40 = (x, z) => Math.abs(z - 41.5) < 2 + 0.3 || onRoad(x, z);
  const north = cemeteryWalls(areas, null, null, along40).filter(([, az, , bz]) => az === bz && az > 30);
  assert.ok(north.length > 0 && north.every(([, az]) => az < 39.2 && az > 38.5), `北の塀は道の外へ ${north.map((s) => s[1])}`);
  // Saint-Cyprien（左岸）の墓地は少し低い灰褐色の石積み
  const sc = cemeteryWalls(areas, { project: () => [1e6, 1e6], unproject: () => [43.5914, 1.428] });
  assert.ok(sc.length && sc.every((s) => s[4] === 2 && s[6].tint[0] > s[6].tint[2] + 0.1));
  // 範囲（タイル）には中点の入る区間だけ
  const tile = cemeteryWalls(areas, null, { minX: 0, minZ: -1, maxX: 40, maxZ: 1 });
  assert.ok(tile.length > 0 && tile.every(([ax, az, bx, bz]) => (az + bz) / 2 === 0 && (ax + bx) / 2 < 40));
  // 外周に沿う LiDAR の塀は除く（直角の塀は残す）
  const along = [10, 1, 16, 1, 3], across = [10, 10, 10, 20, 2];
  const out = clearNamedAreas([along, across], areas, { project: () => [1e6, 1e6] });
  assert.ok(!out.includes(along) && out.includes(across));
});

test('墓地の中の墓: 外形の長い辺の向きの列に墓と礼拝堂。外周の塀の際・道（中の通路）・木の幹の近くには置かず、列ごとに当たり判定の箱', async () => {
  const { planTombs, TOMB_STEP, TOMB_ROW } = await import('../../src/world/tombs.js');
  const { addTombs, FURNITURE_FAR, TOMB_FAR } = await import('../../src/world/furniture.js');
  // 60 × 40 m の墓地。x = 30 を南北に、z = 20 を東西に幅 4 m の通路が通る。(10, 20) に木
  const cem = { type: 'cemetery', outer: [[0, 0], [60, 0], [60, 40], [0, 40]], bounds: { minX: 0, minZ: 0, maxX: 60, maxZ: 40 } };
  const plan = planTombs([cem], null, { free: (x, z) => Math.abs(x - 30) > 2.6 && Math.abs(z - 20) > 2.6, groundH: () => 1, trunks: [[10, 20]] });
  const all = plan.tombs.concat(plan.chapels);
  const cells = Math.floor(55 / TOMB_STEP) * (Math.floor(35 / TOMB_ROW) - 2);
  assert.ok(all.length > cells * 0.55 && all.length < cells, `墓 ${plan.tombs.length}・礼拝堂 ${plan.chapels.length}`);
  assert.ok(plan.chapels.length > 0 && plan.chapels.length < all.length * 0.2);
  assert.ok(all.every((t) => t.x >= 2.5 && t.x <= 57.5 && t.z >= 2.5 && t.z <= 37.5 && t.y === 1), '塀の際に置かない');
  assert.ok(!all.some((t) => Math.abs(t.x - 30) <= 2.6), '通路の上に置かない');
  assert.ok(!all.some((t) => Math.abs(t.z - 20) <= 2.6 + 1.1), '墓の端も通路にかからない');
  assert.ok(!all.some((t) => Math.hypot(t.x - 10, t.z - 20) < 1.2), '木の幹の近くに置かない');
  // 墓の長い向き（模型の z）は列に直角（列は x の向き）
  assert.ok(all.every((t) => Math.abs(Math.sin(t.a)) < 1e-9));
  // 当たり判定: 続いた墓をまとめた箱（通路で切れる）
  assert.ok(plan.runs.length >= 2 * Math.floor(35 / TOMB_ROW) && plan.runs.every((r) => r.x + r.hl < 28 || r.x - r.hl > 32));
  // 小物に足すと近くだけ描く（墓は TOMB_FAR m、礼拝堂はもっと遠くまで）
  const parts = [], set = { add: (name, g, m, items, o) => parts.push({ name, n: items.length, far: o.far }), stats: {} };
  const rings = [];
  addTombs(set, plan, { addRing: (r) => rings.push(r) });
  assert.deepEqual(parts.map((p) => p.name), ['tombs', 'chapels']);
  assert.ok(parts[0].far === TOMB_FAR && TOMB_FAR < parts[1].far && parts[1].far <= FURNITURE_FAR);
  assert.equal(rings.length, plan.runs.length);
  assert.equal(set.stats.tombs, plan.tombs.length);
});
