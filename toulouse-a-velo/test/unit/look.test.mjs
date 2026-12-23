import test from 'node:test';
import assert from 'node:assert/strict';
import { LocalProjection } from '../../src/geo.js';
import { OLD_TOWN, oldTownTest, saintCyprienTest, westQuarterTest } from '../../src/config.js';
import { CROWN_ASPECT, crownLimit, planeLobes, shapeTrees } from '../../src/world/trees.js';
import {
  TIME_OF_DAY, TIME_ORDER, TONE_MAPPING_GLSL, displayColor, environmentIntensity, linearToSrgb, neutralToneMap, probeEnvironment,
  shadowLook, sunDirection, toneMap,
} from '../../src/world/light.js';
import { facadeStyle } from '../../src/world/buildings.js';
import { FACADE_STYLES, MODERN_GROUND, STYLE, stylePlainColor } from '../../src/world/facades.js';
import { facingSquare } from '../../src/world/landmarkfacades.js';
import {
  FurnitureSet, LAMP_HEADS, binGeometry, candelabraGeometry, capitoleLampGeometry, discLampGeometry, furnitureMaterial, lampGeometry,
  lampNight, mastLampGeometry, swanLampGeometry,
} from '../../src/world/furniture.js';

test('旧市街の範囲: 環状の大通りの内側と左岸のサン・シプリアン', () => {
  const proj = new LocalProjection(43.5994, 1.4395);
  const inOld = oldTownTest(proj);
  const at = (lat, lon) => inOld(...proj.project(lat, lon));
  assert.ok(OLD_TOWN.length >= 10);
  assert.ok(at(43.6044, 1.4436), 'キャピトル');
  assert.ok(at(43.6083, 1.4419), 'サン・セルナン');
  assert.ok(at(43.6000, 1.4513), 'サン・テティエンヌ');
  assert.ok(at(43.5993, 1.4366), 'オテル・デュー（左岸）');
  assert.ok(at(43.6009, 1.4320), 'ラ・グラーヴ（左岸）');
  assert.ok(at(43.5994, 1.4385), 'ポン・ヌフの上（ガロンヌ川）');
  assert.ok(!at(43.6112, 1.4541), 'マタビオ駅（運河の外）');
  assert.ok(!at(43.5929, 1.4507), '植物園（グラン・ロンの南）');
  assert.ok(!at(43.5926, 1.4207), 'サン・シプリアンの住宅街（Rue de Cugnaux）');
  assert.ok(!at(43.6008, 1.4590), '大通りの東');
});

test('木の形: LiDAR の横に広い塊を平たい板にしない', () => {
  // 高さ 6 m・半径 9 m の塊（数本の木がつながったもの）
  const wide = shapeTrees([{ x: 0, z: 0, y: 0, h: 6, r: 9 }]);
  assert.ok(wide.length >= 2 && wide.length <= 3, `分ける: ${wide.length}`);
  for (const t of wide) {
    assert.ok(t.r <= crownLimit(6).rmax + 1e-9, `半径 ${t.r}`);
    assert.ok(t.crownH >= CROWN_ASPECT * t.r - 1e-9, `樹冠の高さ ${t.crownH} / 半径 ${t.r}`);
    assert.ok(t.crownY + t.crownH <= 6 + 1e-9);
    assert.ok(t.trunkH > 0);
  }
  // 分けた木の幹は、塊の範囲の中
  for (const t of wide) assert.ok(Math.hypot(t.x, t.z) <= 9 * 1.05 + 1e-9);
  // 置けない場所には分けない（元の位置に 1 本だけ）
  const blocked = shapeTrees([{ x: 10, z: 5, y: 0, h: 6, r: 9 }], () => false);
  assert.equal(blocked.length, 1);
  assert.deepEqual([blocked[0].x, blocked[0].z], [10, 5]);
  // ふつうの街路樹（高さ 20 m・半径 6 m）はそのまま 1 本
  const plane = shapeTrees([{ x: 0, z: 0, y: 0, h: 20, r: 6 }]);
  assert.equal(plane.length, 1);
  assert.ok(Math.abs(plane[0].r - Math.min(6.3, crownLimit(20).rmax)) < 1e-9);
  assert.ok(plane[0].crownY - plane[0].crownH >= 6, '大きなプラタナスは下枝が 6 m より上');
  assert.ok(Math.abs(plane[0].crownY + plane[0].crownH - 20) < 1e-9);
  // 実際の LiDAR の木の大きさの範囲（高さ 4〜45 m、半径 1.5〜9 m）のどれも、樹冠は平たくならず、木の高さに収まる
  for (let h = 4; h <= 45; h += 0.7) {
    for (let r = 1.5; r <= 9; r += 0.5) {
      const ts = shapeTrees([{ x: h * 31, z: r * 17, y: 0, h, r }]);
      assert.ok(ts.length >= 1 && ts.length <= 3);
      for (const t of ts) {
        assert.ok(t.crownH >= CROWN_ASPECT * t.r - 1e-9, `h ${h} r ${r}: ${t.crownH} / ${t.r}`);
        assert.ok(t.crownY + t.crownH <= h + 1e-9 && t.trunkH > 0, `h ${h} r ${r}`);
        assert.ok(2 * t.r <= Math.max(3, 0.9 * h + 2) + 1e-9, `h ${h} r ${r}: 直径 ${2 * t.r}`);
      }
    }
  }
  // 大きさの分からない木と、決定的な形
  const est = shapeTrees([[3, 4]]);
  assert.equal(est.length, 1);
  assert.ok(est[0].crownH >= CROWN_ASPECT * est[0].r);
  assert.deepEqual(shapeTrees([[3, 4]]), est);
});

// 立方体の 6 面（各面 size×size）の環境を作る
function cube(fn, S = 12) {
  const views = [
    { forward: [0, 1, 0], up: [0, 0, -1], right: [1, 0, 0] }, { forward: [0, -1, 0], up: [0, 0, 1], right: [1, 0, 0] },
    { forward: [1, 0, 0], up: [0, 1, 0], right: [0, 0, 1] }, { forward: [-1, 0, 0], up: [0, 1, 0], right: [0, 0, -1] },
    { forward: [0, 0, 1], up: [0, 1, 0], right: [-1, 0, 0] }, { forward: [0, 0, -1], up: [0, 1, 0], right: [1, 0, 0] },
  ];
  return views.map((f) => {
    const data = new Float32Array(S * S * 4);
    for (let j = 0; j < S; j++) {
      for (let i = 0; i < S; i++) {
        const u = (2 * (i + 0.5)) / S - 1, v = (2 * (j + 0.5)) / S - 1;
        const d = [0, 1, 2].map((k) => f.forward[k] + u * f.right[k] + v * f.up[k]);
        const l = Math.hypot(...d);
        const c = fn(d.map((x) => x / l));
        data.set([...c, 1], (j * S + i) * 4);
      }
    }
    return { ...f, data, size: S };
  });
}

test('光の較正: 環境の明るさの測り方とトーンマッピング', () => {
  // 一様な空 L: 上向きの面も壁も L
  const u = probeEnvironment(cube(() => [0.5, 0.6, 0.7]));
  for (const [k, v] of [[0, 0.5], [1, 0.6], [2, 0.7]]) {
    assert.ok(Math.abs(u.up[k] - v) < 0.02, `up ${u.up}`);
    assert.ok(Math.abs(u.side[k] - v) < 0.02, `side ${u.side}`);
    assert.ok(Math.abs(u.horizon[k] - v) < 1e-6);
  }
  // 上半分が空 1、下半分が地面 0: 上向きの面は 1、壁は半分
  const h = probeEnvironment(cube((d) => (d[1] > 0 ? [1, 1, 1] : [0, 0, 0])));
  assert.ok(Math.abs(h.up[0] - 1) < 0.03 && Math.abs(h.side[0] - 0.5) < 0.03, `${h.up} ${h.side}`);
  // 環境マップの強さ: 環境の拡散光が半球光の空の光の share 倍になる
  const k = environmentIntensity([0.4, 0.4, 0.4], [0.6, 0.7, 0.8], 1.2, 0.5);
  assert.ok(Math.abs(k * 0.4 - (0.5 * (0.2126 * 0.6 + 0.7152 * 0.7 + 0.0722 * 0.8) * 1.2) / Math.PI) < 1e-9);
  assert.equal(environmentIntensity([0, 0, 0], [1, 1, 1], 1, 0.5), null);
  // Neutral トーンマッピング: 暗い色から黒を差し引く。ゲームの toneMap は差し引かず、暗い色はそのまま。明るい色は 1 に収まる
  const dark = neutralToneMap([0.2, 0.1, 0.05]);
  assert.ok(Math.abs(dark[0] - 0.16) < 0.01 && dark[2] >= 0);
  assert.deepEqual(toneMap([0.2, 0.1, 0.05]), [0.2, 0.1, 0.05]);
  assert.deepEqual(toneMap([0.1, 0.1, 0.1], 2), [0.2, 0.2, 0.2]);
  for (const v of neutralToneMap([8, 4, 2])) assert.ok(v <= 1 && v > 0.5);
  for (const v of toneMap([8, 4, 2])) assert.ok(v <= 1 && v > 0.5);
  assert.match(TONE_MAPPING_GLSL, /vec3 CustomToneMapping\( vec3 color \)/);
  assert.ok(Math.abs(linearToSrgb(0.5) - 0.7354) < 1e-3);
  const c = displayColor([0.6, 0.7, 0.9]);
  assert.ok(c.every((v) => v > 0.7 && v <= 1));
});

test('ファサード: 旧市街のレンガ・材料不明の建物は半分がむき出しのレンガ、3 割強が漆喰（街路写真帖）、キャピトル広場の建物はアーケード', () => {
  const brickish = new Set([STYLE.brickStone, STYLE.brickShutters, STYLE.rose]);
  const share = (oldTown, mat) => {
    let n = 0;
    for (let id = 1; id <= 4000; id++) {
      const b = { id, tags: mat ? { 'building:material': mat } : {}, oldTown };
      if (brickish.has(facadeStyle(b))) n++;
    }
    return n / 4000;
  };
  // brickish はむき出しのレンガとばら色の漆喰（レンガの窓枠）
  assert.ok(share(true, null) >= 0.58 && share(true, null) <= 0.74, `旧市街・材料不明 ${share(true, null)}`);
  assert.ok(share(true, 'brick') >= 0.58 && share(true, 'brick') <= 0.74, `旧市街・レンガ ${share(true, 'brick')}`);
  const bare = new Set([STYLE.brickStone, STYLE.brickShutters]);
  let nb = 0;
  for (let id = 1; id <= 4000; id++) if (bare.has(facadeStyle({ id, tags: {}, oldTown: true }))) nb++;
  assert.ok(nb / 4000 > 0.42 && nb / 4000 < 0.58, `旧市街のむき出しのレンガ ${nb / 4000}`);
  // 左岸のサン・シプリアンは 2 割ほど（写真帖 L09-470〜474 など 24 枚）
  let nl = 0;
  for (let id = 1; id <= 4000; id++) if (bare.has(facadeStyle({ id, tags: { 'building:material': 'brick' }, oldTown: true, leftBank: true }))) nl++;
  assert.ok(nl / 4000 > 0.16 && nl / 4000 < 0.28, `サン・シプリアンのむき出しのレンガ ${nl / 4000}`);
  // 旧市街の範囲の外の Place du Ravelin のあたりの 4 階建ても同じ（以前は brickTown で 4 割）
  let nt = 0;
  for (let id = 1; id <= 4000; id++) if (bare.has(facadeStyle({ id, tags: { 'building:material': 'brick', start_date: '1890' }, oldTown: false, leftBank: true, info: { levels: 4, height: 13 } }))) nt++;
  assert.ok(nt / 4000 > 0.16 && nt / 4000 < 0.28, `Place du Ravelin のむき出しのレンガ ${nt / 4000}`);
  const proj = new LocalProjection(43.5994, 1.4395);
  const scy = saintCyprienTest(proj);
  const at = (lat, lon) => scy(...proj.project(lat, lon));
  assert.ok(at(43.5992, 1.4286) && at(43.5989, 1.4325) && at(43.5934, 1.4300), 'Place du Ravelin・Rue du Pont Saint-Pierre・Rue Sainte-Lucie');
  assert.ok(!at(43.6045, 1.4434) && !at(43.5985, 1.4205) && !at(43.5990, 1.4420), 'Capitole・Patte d\'Oie・右岸の河岸');
  const wbt = westQuarterTest(proj), westAt = (lat, lon) => wbt(...proj.project(lat, lon));
  assert.ok(westAt(43.6074, 1.4243) && westAt(43.5985, 1.4205) && westAt(43.5992, 1.4286), 'Amidonniers の Rue Saint-Bruno・Patte d\'Oie・Place du Ravelin');
  assert.ok(!westAt(43.6045, 1.4434) && !westAt(43.5990, 1.4420) && !westAt(43.6135, 1.4300) && !westAt(43.6080, 1.4320), 'Capitole・右岸の河岸・Embouchure・運河の東の Compans');
  assert.equal(facadeStyle({ id: 5, tags: {}, style: STYLE.arcade }), STYLE.arcade);
  // 背の高い集合住宅は、白いバルコニーの帯の漆喰・白い漆喰・現代的な様式（レンガ・石の建物は除く）。旧市街では 8 階以上で 25 m 以上だけ
  const tall = [STYLE.residence, STYLE.whiteModern, STYLE.whiteHome, STYLE.modern];
  const seen = new Set();
  for (let id = 1; id <= 50; id++) {
    const st = facadeStyle({ id, tags: {}, oldTown: false, info: { levels: 9, height: 28 } });
    assert.ok(tall.includes(st));
    seen.add(st);
    assert.ok(tall.includes(facadeStyle({ id, tags: {}, oldTown: true, info: { levels: 9, height: 28 } })));
    assert.ok(!tall.includes(facadeStyle({ id, tags: {}, oldTown: true, info: { levels: 8, height: 16 } })), '旧市街の階数だけ多い建物は古い様式');
  }
  assert.equal(seen.size, 4);
  assert.ok(![STYLE.residence].includes(facadeStyle({ id: 3, tags: { 'building:material': 'brick' }, oldTown: false, info: { levels: 9, height: 28 } })));
  // 旧市街の外の陸屋根の 4 階以上は戦後の建物（Avenue de Grande-Bretagne。レンガは現代のレンガの様式）。勾配屋根・旧市街・3 階は今まで
  const old = new Set([STYLE.brickStone, STYLE.brickShutters, STYLE.rose, STYLE.faubourg]);
  for (let id = 1; id <= 40; id++) {
    assert.ok(tall.includes(facadeStyle({ id, tags: { 'roof:shape': 'flat' }, oldTown: false, info: { levels: 5, height: 15 } })));
    assert.ok(tall.includes(facadeStyle({ id, tags: { 'roof:material': 'concrete' }, oldTown: false, info: { levels: 3, height: 12 } })));
    assert.equal(facadeStyle({ id, tags: { 'roof:shape': 'flat', 'building:material': 'brick' }, oldTown: false, info: { levels: 5, height: 15 } }), STYLE.brickGrid);
    assert.ok(!tall.includes(facadeStyle({ id, tags: { 'roof:shape': 'flat' }, oldTown: true, info: { levels: 5, height: 15 } })));
    assert.ok(!tall.includes(facadeStyle({ id, tags: { 'roof:shape': 'flat' }, oldTown: false, info: { levels: 3, height: 9 } })));
  }
  let oldShare = 0;
  for (let id = 1; id <= 400; id++) if (old.has(facadeStyle({ id, tags: { 'building:material': 'brick' }, oldTown: false, info: { levels: 5, height: 15 } }))) oldShare++;
  assert.ok(oldShare > 200, '勾配屋根のレンガの 5 階は古い様式のまま');
  assert.equal(stylePlainColor(STYLE.brickShutters), null);
  assert.match(stylePlainColor(STYLE.ochre), /^#[0-9a-f]{6}$/);

  // 広場に面した建物（広場の縁から 4 m 以内に、広場を向いた壁がある）
  const square = { outer: [[0, 0], [40, 0], [40, 30], [0, 30]], holes: [], bounds: { minX: 0, minZ: 0, maxX: 40, maxZ: 30 } };
  const box = (id, x0, z0, x1, z1) => ({ id, outer: [[x0, z0], [x1, z0], [x1, z1], [x0, z1]], holes: [], bounds: { minX: x0, minZ: z0, maxX: x1, maxZ: z1 } });
  const front = box(1, 5, -12, 30, 0); // 広場の北側に接する
  const back = box(2, 5, -40, 30, -25); // 通りをはさんだ向こう
  const side = box(3, 42, 5, 60, 25); // 東側（2 m 離れている）
  assert.deepEqual(facingSquare(square, [front, back, side]).map((b) => b.id), [1, 3]);
});

test('時間帯: 朝・午後・夕暮れ・夜がそろい、午後は較正した今の値のまま', () => {
  assert.deepEqual(TIME_ORDER, ['morning', 'afternoon', 'golden', 'night']);
  for (const id of TIME_ORDER) {
    const t = TIME_OF_DAY[id];
    assert.ok(t, id);
    assert.ok(t.name && t.sun && t.hemi && t.sky && t.bloom, id);
    assert.ok(t.night >= 0 && t.night <= 1);
    assert.ok(t.fogMix >= 0 && t.fogMix <= 1);
  }
  // 午後（scene.js の LIGHT・空の uniform・霧・露出。写真に合わせて較正した値）
  const a = TIME_OF_DAY.afternoon;
  assert.deepEqual(a.sun, { elevation: 38, azimuth: 225, color: '#fff0d8', intensity: 2.8 });
  assert.deepEqual(a.hemi, { sky: '#cfdcef', ground: '#a48a76', intensity: 1.3 });
  assert.deepEqual(a.sky, { turbidity: 3.5, rayleigh: 1.4, mieCoefficient: 0.004, mieDirectionalG: 0.82 });
  assert.equal(a.exposure, 1.1);
  assert.equal(a.fogTint, '#bdb5b2');
  assert.equal(a.fogMix, 0.35);
  assert.equal(a.night, 0);
  assert.equal(a.water, 0.16);
  assert.deepEqual(shadowLook(38), { dist: 600, normalBias: 1 }, '午後の影の箱は今のまま');
  // 夕暮れは影の箱を深く、ずらしを大きく
  const g = shadowLook(TIME_OF_DAY.golden.sun.elevation);
  assert.ok(g.dist > 600 && g.normalBias > 1 && g.normalBias <= 3);
  assert.equal(TIME_OF_DAY.night.night, 1);
});

test('夜の街灯: 灯具の位置は模型のガラス・灯具の高さにあり、向きに合わせて世界座標に回る', () => {
  for (const [name, geo] of [['lights', lampGeometry()], ['swan-lights', swanLampGeometry()], ['mast-lights', mastLampGeometry()], ['disc-lights', discLampGeometry()], ['candelabra', candelabraGeometry()], ['capitole-lights', capitoleLampGeometry()]]) {
    geo.computeBoundingBox();
    const bb = geo.boundingBox;
    for (const [x, y, z] of LAMP_HEADS[name]) {
      assert.ok(x >= bb.min.x && x <= bb.max.x && z >= bb.min.z && z <= bb.max.z, `${name} の灯具は模型の中`);
      assert.ok(y > bb.max.y - 2 && y < bb.max.y, `${name} の灯具は上の方 (${y} / ${bb.max.y})`);
    }
  }
  const fs = new FurnitureSet();
  fs.add('lights', lampGeometry(), furnitureMaterial(), [{ x: 10, y: 2, z: 5, a: Math.PI / 2 }]);
  fs.add('bins', binGeometry(), furnitureMaterial(), [{ x: 0, y: 0, z: 0 }]);
  assert.equal(fs.lampHeads.length, 1, '街灯でない小物は数えない');
  const [hx, hy, hz, gy, h] = fs.lampHeads[0];
  // 向き a = 90°（three.js の Y 軸まわり）: 模型の +x（腕）は世界の −z へ
  assert.ok(Math.abs(hx - 10) < 1e-9 && Math.abs(hz - (5 - 1.28)) < 1e-9);
  assert.equal(hy, 2 + 6.8);
  assert.equal(gy, 2);
  assert.equal(h, 6.8);
  assert.equal(lampNight.value, 0, '既定は夜でない');
});

test('時間帯: 太陽の高さ・方位から向きのベクトル', () => {
  const D = Math.PI / 180;
  for (const id of TIME_ORDER) {
    const { elevation, azimuth } = TIME_OF_DAY[id].sun;
    const v = sunDirection(elevation, azimuth);
    assert.ok(Math.abs(Math.hypot(...v) - 1) < 1e-12, '単位ベクトル');
    assert.ok(Math.abs(v[1] - Math.sin(elevation * D)) < 1e-12, 'y = sin(高さ)');
  }
  const morning = sunDirection(22, 105), golden = sunDirection(8, 278), afternoon = sunDirection(38, 225);
  assert.ok(morning[0] > 0.85, '朝は東（+x）');
  assert.ok(golden[0] < -0.95, '夕暮れは西（−x）');
  assert.ok(afternoon[0] < 0 && afternoon[2] > 0, '午後は南西（−x・+z）');
  assert.ok(Math.abs(afternoon[0] + afternoon[2]) < 1e-12);
  // 北（方位 0）は −z、南（180）は +z
  assert.ok(sunDirection(30, 0)[2] < 0 && sunDirection(30, 180)[2] > 0);
});

test('ファサード: 中心から 1.6 km より外の 2 階建てまでの家は、多くが漆喰の様式（レンガと分かっている家・中心の近くは今まで）', () => {
  const plaster = new Set([STYLE.cream, STYLE.ochre, STYLE.salmon, STYLE.taupe, STYLE.faubourg]);
  let far = 0, near = 0;
  for (let id = 1; id <= 400; id++) {
    if (plaster.has(facadeStyle({ id, tags: {}, oldTown: false, inside: [0, -3000], info: { levels: 2, height: 6 } }))) far++;
    if (plaster.has(facadeStyle({ id, tags: {}, oldTown: false, inside: [0, -800], info: { levels: 2, height: 6 } }))) near++;
  }
  assert.ok(far / 400 > 0.75, `郊外 ${far / 400}`);
  assert.ok(near < far);
});

test('プラタナスの樹冠: 3〜5 個の葉の塊に分かれ、元の樹冠にほぼ収まり、下の端は元より高い', () => {
  for (const [h, r] of [[20, 6], [14, 3.5], [9, 2.2]]) {
    for (const t of shapeTrees([{ x: 3.7, z: -8.1, y: 0, h, r }], undefined, null, () => true)) {
      const L = planeLobes(t);
      assert.ok(L.length >= 3 && L.length <= 5);
      const top = Math.max(...L.map((l) => l.y + l.ry)), bottom = Math.min(...L.map((l) => l.y - l.ry));
      const wide = Math.max(...L.map((l) => Math.hypot(l.dx, l.dz) + Math.max(l.rx, l.rz)));
      assert.ok(top <= t.crownY + t.crownH * 1.02 && top >= t.crownY + t.crownH * 0.85, `上 ${top}`);
      assert.ok(t.r >= t.crownH * 0.99 || t.r >= Math.min(r * 1.05, 2), '横に広い樹冠');
      assert.ok(bottom > t.crownY - t.crownH * 0.9, `下 ${bottom}`);
      assert.ok(wide <= t.r * 1.25 && wide >= t.r * 0.85, `横 ${wide}`);
    }
  }
});

test('旧市街の外の低いレンガの家は大半が漆喰（むき出しのレンガは内側で 4 分の 1、郊外で 6 分の 1）、郊外の家の 1 階は窓の並び', async () => {
  const { plainGroundFloor } = await import('../../src/world/buildings.js');
  const bare = new Set([STYLE.brickStone, STYLE.brickShutters]);
  const share = (inside, info) => {
    let n = 0;
    for (let id = 1; id <= 4000; id++) if (bare.has(facadeStyle({ id, tags: { 'building:material': 'brick' }, oldTown: false, inside, info }))) n++;
    return n / 4000;
  };
  const inner = share([900, 300], { levels: 2, height: 7 }), outer = share([1800, 900], { levels: 2, height: 7 });
  assert.ok(inner > 0.18 && inner < 0.3, `環状の大通りの近く ${inner}`);
  assert.ok(outer > 0.11 && outer < 0.21, `郊外 ${outer}`);
  const tall = share([900, 300], { levels: 5, height: 16 });
  assert.ok(tall > 0.33 && tall < 0.47, `5 階建てのレンガの建物は 4 割ほどがむき出し ${tall}`);
  assert.ok(share(undefined, { levels: 2, height: 7 }) > 0.18);
  const inOld = { id: 3, tags: { 'building:material': 'brick' }, oldTown: true, info: { levels: 2, height: 7 } };
  assert.ok([STYLE.brickStone, STYLE.brickShutters, STYLE.rose, STYLE.salmon, STYLE.ochre, STYLE.cream, STYLE.faubourg].includes(facadeStyle(inOld)));
  // 1 階
  const house = { id: 1, tags: { building: 'yes' }, oldTown: false, inside: [1800, 900], info: { levels: 2, height: 7 } };
  assert.equal(plainGroundFloor(house), true);
  assert.equal(plainGroundFloor({ ...house, tags: { building: 'commercial' } }), false, '店');
  assert.equal(plainGroundFloor({ ...house, inside: [900, 300] }), false, 'フォーブールの通りの家は店・馬車門のまま');
  assert.equal(plainGroundFloor({ ...house, info: { levels: 4, height: 13 } }), false);
  // 西の街並みのサン・シプリアンの外（Patte d'Oie・Amidonniers の Rue Saint-Bruno。写真帖 J07・K07・L07 の 24 枚）は、中心に近くても郊外の割合
  const west = (tags, extra = {}) => {
    let n = 0;
    for (let id = 1; id <= 4000; id++) if (bare.has(facadeStyle({ id, tags, oldTown: false, westQuarter: true, inside: [-1200, -600], info: { levels: 2, height: 7 }, ...extra }))) n++;
    return n / 4000;
  };
  const wb = west({ 'building:material': 'brick' }), wn = west({}, { info: { levels: 3, height: 9 } });
  assert.ok(wb > 0.11 && wb < 0.21, `左岸の西のレンガの家 ${wb}`);
  assert.ok(wn > 0.11 && wn < 0.21, `左岸の西の材料の分からない 3 階建て ${wn}`);
  assert.ok(west({ 'building:material': 'brick' }, { leftBank: true }) > 0.16, 'サン・シプリアンの中は STYLE_MIX.leftBank のまま');
  assert.equal(plainGroundFloor({ ...house, inside: [-1200, -600], westQuarter: true }), true, '左岸の西の家の 1 階は窓と車庫の扉');
  assert.equal(plainGroundFloor({ ...house, inside: [-500, 0], westQuarter: true, leftBank: true }), false, 'サン・シプリアンの家は店・馬車門のまま');
  assert.equal(plainGroundFloor({ ...house, oldTown: true }), false);
  assert.equal(plainGroundFloor({ ...house, inside: [900, 300], plainGround: true }), true);
});

test('旧市街の外の漆喰のレンガの家は、窓のない壁も漆喰の色', async () => {
  const { wallColor } = await import('../../src/world/buildings.js');
  let n = 0, m = 0;
  for (let id = 1; id <= 300; id++) {
    const b = { id, tags: { 'building:material': 'brick' }, oldTown: false, inside: [1800, 900], info: { levels: 2, height: 7 } };
    const pc = stylePlainColor(facadeStyle(b));
    const c = wallColor(b);
    if (pc) { n++; assert.ok(c[0] / c[2] < 3, `漆喰の色 ${c}`); } else m++;
    const o = wallColor({ ...b, oldTown: true });
    assert.ok(o[0] / o[2] > 3.2, `旧市街はレンガの色 ${o}`);
  }
  assert.ok(n > 200 && m > 20);
});

test('戦後の集合住宅の 1 階は車庫のシャッター・横長の窓・ガラスの玄関（19 世紀の馬車門や木の扉ではない）', () => {
  assert.equal(MODERN_GROUND.length, 4);
  assert.ok(MODERN_GROUND.includes('garage'));
  assert.ok(MODERN_GROUND.includes('entrance'));
  assert.ok(MODERN_GROUND.every((k) => ['garage', 'window', 'entrance'].includes(k)));
  assert.equal(STYLE.modern, 6);
  assert.equal(STYLE.residence, 11);
});

test('IGN の建てられた年: 1950 年以降は戦後の様式、1940 年より前は高さ・陸屋根の規則で戦後にしない', async () => {
  const { plainGroundFloor, buildYear } = await import('../../src/world/buildings.js');
  const MOD = new Set([STYLE.modern, STYLE.residence, STYLE.whiteModern, STYLE.whiteHome, STYLE.brickGrid]);
  const PLAIN = new Set([STYLE.pavillon, STYLE.pavillonWarm, STYLE.modern]);
  const mk = (id, year, mat, levels, height, extra = {}) => ({ id, tags: { 'building:material': mat, ...(year ? { start_date: String(year) } : {}), ...extra }, oldTown: false, inside: [900, 300], info: { levels, height } });
  assert.equal(buildYear(mk(1, 1960, 'concrete', 6, 15)), 1960);
  assert.equal(buildYear({ tags: { start_date: '1965-05' } }), 1965);
  assert.equal(buildYear({ tags: {} }), 0);
  for (let id = 1; id <= 200; id++) {
    // Rue des Fontaines の 1960 年の 6 階の棟（屋根が少し傾いていて、高さ・陸屋根の規則に入らない）
    assert.ok(MOD.has(facadeStyle(mk(id, 1960, 'concrete', 6, 15.3))), '1960 年の集合住宅');
    assert.ok(MOD.has(facadeStyle(mk(id, 1972, 'brick', 5, 16))), '1972 年のレンガの集合住宅');
    // 1950 年以降の家: 漆喰の平らな壁（レンガの窓枠・むき出しのレンガはない）
    assert.ok(PLAIN.has(facadeStyle(mk(id, 1965, 'brick', 2, 6))), '1965 年の家');
    // 1940 年より前: 7 階・陸屋根でも 19 世紀の様式
    assert.ok(!MOD.has(facadeStyle(mk(id, 1880, 'concrete', 7, 21))), '1880 年の 7 階');
    assert.ok(!MOD.has(facadeStyle(mk(id, 1890, 'concrete', 5, 16, { 'roof:shape': 'flat' }))), '1890 年の陸屋根');
  }
  let grid = 0;
  for (let id = 1; id <= 1000; id++) if (facadeStyle(mk(id, 1975, 'brick', 5, 16.7)) === STYLE.brickGrid) grid++;
  assert.ok(grid > 180 && grid < 320, `戦後のレンガ造りの棟のむき出しのレンガ ${grid / 1000}`);
  // 年の分からない建物は今までの規則（7 階以上は戦後）
  assert.ok(MOD.has(facadeStyle(mk(5, 0, 'concrete', 9, 27))));
  // 1950 年以降の家の 1 階は窓の並び（旧市街・環状の大通りの近くも）
  assert.equal(plainGroundFloor(mk(1, 1968, 'concrete', 2, 6)), true);
  assert.equal(plainGroundFloor({ ...mk(1, 1968, 'concrete', 2, 6), oldTown: true }), true);
  // 旧市街の中のレンガ・材料の分からない建物の年（改修や登録の年らしい）は使わない
  for (let id = 1; id <= 50; id++) {
    assert.ok(!MOD.has(facadeStyle({ ...mk(id, 1970, 'brick', 4, 15.8), oldTown: true })), '旧市街の 1970 年とされたレンガの家');
    assert.ok(!MOD.has(facadeStyle({ ...mk(id, 2010, undefined, 3, 11), oldTown: true })), '旧市街の 2010 年とされた材料不明の家');
  }
  assert.ok(MOD.has(facadeStyle({ ...mk(3, 1972, 'concrete', 5, 16), oldTown: true })), '旧市街のコンクリートの 1972 年の棟');
  assert.equal(plainGroundFloor(mk(1, 1880, 'concrete', 2, 6)), false, '19 世紀のフォーブールの家は店・馬車門のまま');
  assert.equal(plainGroundFloor(mk(1, 1968, 'concrete', 2, 6, { building: 'commercial' })), false);
});

test('1985 年以降の集合住宅: 3〜4 割はレンガ色の壁に白いベランダの様式（写真帖の 24 枚で 8 枚）。それより前の棟にはない', () => {
  const mk = (id, year, mat) => ({ id, tags: { 'building:material': mat, start_date: String(year) }, oldTown: false, inside: [900, 300], info: { levels: 5, height: 16 } });
  const share = (year, mat) => { let n = 0; for (let id = 1; id <= 2000; id++) if (facadeStyle(mk(id, year, mat)) === STYLE.brickModern) n++; return n / 2000; };
  assert.ok(share(1998, 'brick') > 0.36 && share(1998, 'brick') < 0.48, `レンガ ${share(1998, 'brick')}`);
  assert.ok(share(2005, 'concrete') > 0.2 && share(2005, 'concrete') < 0.32, `コンクリート ${share(2005, 'concrete')}`);
  assert.equal(share(1972, 'brick'), 0);
  assert.equal(STYLE.brickModern, FACADE_STYLES - 1);
  assert.match(stylePlainColor(STYLE.brickModern), /^#[0-9a-f]{6}$/, '窓のない壁も同じレンガ色');
});

test('白い漆喰の戦後の集合住宅は、4 割が 1 階に店の並び、6 割は店のない住宅の棟（1 階は戦後の玄関・車庫・窓）', () => {
  let shops = 0, home = 0;
  for (let id = 1; id <= 2000; id++) {
    const st = facadeStyle({ id, tags: {}, oldTown: false, info: { levels: 9, height: 28 } });
    if (st === STYLE.whiteModern) shops++;
    if (st === STYLE.whiteHome) home++;
  }
  const share = shops / (shops + home);
  assert.ok(share > 0.32 && share < 0.48, `店のある白い棟 ${share}`);
  assert.equal(STYLE.whiteHome, 16);
});

test('墓地の木は糸杉: 根元近くから高さ 8 m 以上までの細い円柱の濃い緑の樹冠（写真帖 I14-093 Terre-Cabade）', async () => {
  const { buildTrees, cemeteryTest } = await import('../../src/world/trees.js');
  const cem = { type: 'cemetery', outer: [[0, 0], [50, 0], [50, 50], [0, 50]], bounds: { minX: 0, minZ: 0, maxX: 50, maxZ: 50 } };
  const isCypress = cemeteryTest([cem, { type: 'grass', outer: [[60, 0], [80, 0], [80, 20]], bounds: { minX: 60, minZ: 0, maxX: 80, maxZ: 20 } }]);
  assert.ok(isCypress(10, 10) && !isCypress(70, 5) && !isCypress(-1, 10));
  const g = buildTrees([{ x: 10, z: 10, y: 0, h: 6, r: 3 }, { x: 100, z: 10, y: 0, h: 12, r: 4 }, { x: 30, z: 30, y: 0, h: 18, r: 6 }], { isCypress });
  const crowns = g.children[1], cyps = g.getObjectByName('cypress-crowns');
  const THREE = await import('three');
  const m = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), s = new THREE.Vector3();
  // 墓地の木（横に広い塊を 2〜3 本に分ける）は専用の紡錘形の樹冠、外の木はふつうの樹冠
  assert.ok(cyps.count >= 2 && crowns.count === 2, `糸杉 ${cyps.count}・ふつう ${crowns.count}（墓地の中の横に広い大木はふつうの木）`);
  for (let i = 0; i < cyps.count; i++) {
    cyps.getMatrixAt(i, m);
    m.decompose(p, q, s);
    assert.ok(Math.max(s.x, s.z) <= 1.31 && s.y >= 3.6, `糸杉の樹冠 半径 ${s.x}・高さの半分 ${s.y}`);
    assert.ok(p.y - s.y < 1, '根元近くから');
  }
  const box = new THREE.Box3().setFromBufferAttribute(cyps.geometry.attributes.position);
  assert.ok(box.max.y <= 1 && box.min.y >= -1 && box.max.x <= 1.15, '紡錘形は高さ ±1・半径 1 ほどに収まる（先が飛び出さない）');
  crowns.getMatrixAt(0, m);
  m.decompose(p, q, s);
  assert.ok(s.x > 1.5 && s.y / s.x < 2, `墓地の外は今まで ${s.x}・${s.y}`);
});

test('年の分からない小さな棟は、接する年の分かる一番大きな建物の年と壁の材料を引き継ぐ（写真帖 J08-185 Allée du Niger）', async () => {
  const { inheritYear } = await import('../../src/world/landmarkfacades.js');
  const { builtPostwar } = await import('../../src/world/buildings.js');
  const box = (id, x0, z0, x1, z1, tags = {}) => ({ id, outer: [[x0, z0], [x1, z0], [x1, z1], [x0, z1]], bounds: { minX: x0, minZ: z0, maxX: x1, maxZ: z1 }, tags: { building: 'yes', ...tags }, info: { area: (x1 - x0) * (z1 - z0), height: 25, levels: 8 } });
  const main = box(1, 0, 0, 40, 20, { start_date: '1998', 'building:material': 'concrete' });
  const small = box(2, 40, 5, 44, 9); // 階段室の塔（接する）
  const apart = box(3, 50, 5, 54, 9); // 離れた小さな棟
  const big = box(4, 0, 20, 30, 40); // 接するが大きい（年のない別の建物）
  const older = box(5, -4, 5, 0, 9, {}); // 1998 年の棟と 1890 年の小さな棟の両方に接する
  const tiny = box(6, -8, 5, -4, 9, { start_date: '1890', 'building:material': 'brick' });
  tiny.info.area = 16;
  const shed = box(7, 10, -4, 14, 0); // 低い小屋（高さ 3 m）
  shed.info.height = 3;
  const wing = box(8, 20, -10, 30, 0); // 本体の 1/8 の翼（100 m²・高さ 23 m）
  wing.info.height = 23;
  const lowWing = box(9, 30, -10, 40, 0); // 低い翼（12 m）は古い家かもしれないのでそのまま
  lowWing.info.height = 12;
  const n = inheritYear([main, small, apart, big, older, tiny, shed, wing, lowWing]);
  assert.equal(n, 3);
  assert.equal(wing.tags.start_date, '1998');
  assert.ok(!lowWing.tags.start_date);
  assert.ok(!shed.tags.start_date, '低い小屋はそのまま');
  assert.equal(small.tags.start_date, '1998');
  assert.equal(small.tags['building:material'], 'concrete');
  assert.ok(builtPostwar(small));
  // 旧市街（サン・シプリアンを含む）: 年の新しいレンガの棟は、高さ 20 m 以上・面積 400 m² 以上の大きな棟だけ戦後に
  const oldTown = (h, area) => ({ id: 9, oldTown: true, tags: { start_date: '2002', 'building:material': 'brick' }, info: { height: h, area, levels: 8 } });
  assert.ok(builtPostwar(oldTown(26.5, 627)) && !builtPostwar(oldTown(14, 627)) && !builtPostwar(oldTown(26.5, 150)));
  // 左岸のサン・シプリアンは、5 階以上で 1 階あたり 2.9 m までの棟も（写真帖 M09-465〜469 Rue Peyrolade の 1978 年の 7 階・17.8 m）
  const left = (h, lv, year = '1978') => ({ id: 10, oldTown: true, leftBank: true, tags: { start_date: year, 'building:material': 'brick' }, info: { height: h, area: 700, levels: lv } });
  assert.ok(builtPostwar(left(17.8, 7)), '7 階・17.8 m');
  assert.ok(!builtPostwar(left(17.8, 5)) && !builtPostwar(left(11, 4)) && !builtPostwar(left(17.8, 7, '1880')), '19 世紀の高い階・4 階まで・古い年');
  assert.ok(!builtPostwar({ ...left(17.8, 7), leftBank: false }), '右岸は IGN の階数を信じない');
  const { facadeStyle } = await import('../../src/world/buildings.js');
  assert.equal(facadeStyle(small), facadeStyle(main), '様式も本体と同じ');
  assert.ok(!apart.tags.start_date && !big.tags.start_date, '離れた棟・大きな棟はそのまま');
  assert.equal(older.tags.start_date, '1998', '接する中で一番大きい建物の年');
});
