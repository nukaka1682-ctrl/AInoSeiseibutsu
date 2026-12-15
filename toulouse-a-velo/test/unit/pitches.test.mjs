import test from 'node:test';
import assert from 'node:assert/strict';
import { orientedRect, pitchKind, pitchLines, photoSurfaceFor } from '../../src/world/pitches.js';
import { pitchTags } from '../../src/data/ign.js';
import { LocalProjection } from '../../src/geo.js';

test('競技場: IGN の種類 → OSM の形の tags → 面と線の種類', () => {
  const kind = (nature, nature_detaillee) => pitchKind(pitchTags({ nature, nature_detaillee }));
  assert.deepEqual(kind('Terrain de tennis', null), { surface: 'hard', lines: 'tennis' });
  assert.deepEqual(kind('Grand terrain de sport', 'Terrain de football'), { surface: 'grass', lines: 'soccer' });
  assert.deepEqual(kind('Grand terrain de sport', 'Terrain de rugby'), { surface: 'grass', lines: 'rugby' });
  assert.deepEqual(kind('Grand terrain de sport', null), { surface: 'grass', lines: null });
  assert.deepEqual(kind('Piste de sport', "Stade d'athlétisme"), { surface: 'tartan', lines: null, infield: true });
  assert.deepEqual(kind('Bassin de natation', null), { surface: 'water', lines: null });
  assert.deepEqual(kind('Petit terrain multi-sports', 'City-stade'), { surface: 'asphalt', lines: 'court' });
  assert.deepEqual(kind('Petit terrain multi-sports', 'Terrain de basket-ball'), { surface: 'asphalt', lines: 'court' });
  assert.deepEqual(kind('Petit terrain multi-sports', 'Terrain de volley-ball'), { surface: 'sand', lines: null });
  assert.deepEqual(kind('Petit terrain multi-sports', 'Terrain de pelote basque'), { surface: 'concrete', lines: null });
  // OSM の surface が優先。写真で決めた面はさらに優先
  assert.equal(pitchKind({ leisure: 'pitch', sport: 'tennis', surface: 'clay' }).surface, 'clay');
  assert.equal(pitchKind({ leisure: 'pitch', sport: 'tennis' }, 'blue').surface, 'blue');
  assert.equal(pitchKind({ leisure: 'pitch' }).surface, 'grass'); // 種類のない古いデータは今までどおり芝
});

test('競技場: 向きのある外接長方形（30° 傾いた 36 × 18 m）', () => {
  const a = Math.PI / 6, c = [100, -50];
  const P = (u, v) => [c[0] + u * Math.cos(a) - v * Math.sin(a), c[1] + u * Math.sin(a) + v * Math.cos(a)];
  const ring = [P(-18, -9), P(18, -9), P(18, 9), P(-18, 9)];
  const r = orientedRect(ring);
  assert.ok(Math.abs(r.L - 36) < 1e-6 && Math.abs(r.W - 18) < 1e-6);
  assert.ok(Math.abs(r.c[0] - c[0]) < 1e-6 && Math.abs(r.c[1] - c[1]) < 1e-6);
  assert.ok(Math.abs(Math.abs(r.u[0] * Math.cos(a) + r.u[1] * Math.sin(a)) - 1) < 1e-9); // 長い辺の向き
  assert.ok(Math.abs(r.fill - 1) < 1e-9);
});

test('競技場: 白線（並んだテニスコートの数・線は面の中・長方形でない形には引かない）', () => {
  const box = (L, W) => [[-L / 2, -W / 2], [L / 2, -W / 2], [L / 2, W / 2], [-L / 2, W / 2]];
  // 2 面並んだテニスコート（36 × 35 m）: 1 面 6 本 × 2
  const two = pitchLines('tennis', box(36, 35));
  assert.equal(two.length, 12);
  for (const pl of two) for (const [x, z] of pl) assert.ok(Math.abs(x) <= 18 && Math.abs(z) <= 17.5);
  // 大きすぎる・小さすぎるテニスの多角形（何面も並んだ区画）には引かない
  assert.equal(pitchLines('tennis', box(70, 36)).length, 0);
  // サッカー場: 外枠・中央線・センターサークル・両側の 2 つのエリアとアーク
  const soccer = pitchLines('soccer', box(105, 68));
  assert.equal(soccer.length, 9);
  for (const pl of soccer) for (const [x, z] of pl) assert.ok(Math.abs(x) <= 52.5 && Math.abs(z) <= 34);
  // L 字の多角形（長方形の 3/4）には引かない
  assert.equal(pitchLines('soccer', [[0, 0], [100, 0], [100, 30], [50, 30], [50, 60], [0, 60]]).length, 0);
  assert.equal(pitchLines(null, box(36, 18)).length, 0);
});

test('競技場: 写真で決めた面（点を含む外周）', () => {
  const proj = new LocalProjection(43.591, 1.437);
  const [x, z] = proj.project(43.591046, 1.437194); // Île du Ramier の北の赤土のコート
  const ring = [[x - 15, z - 15], [x + 15, z - 15], [x + 15, z + 15], [x - 15, z + 15]];
  assert.equal(photoSurfaceFor(ring, (la, lo) => proj.project(la, lo)), 'clay');
  const far = ring.map(([px, pz]) => [px + 500, pz]);
  assert.equal(photoSurfaceFor(far, (la, lo) => proj.project(la, lo)), null);
});

test('競技場: 陸上競技場のトラックの帯と内側の芝（中のコートの穴は芝から除く）', async () => {
  const { trackParts } = await import('../../src/world/pitches.js');
  // 外周 160 × 90 m の競技場の形、中に 40 × 20 m のコートの穴
  const R = 45, hs = 35, outer = [];
  for (const [sx, a0] of [[hs, -Math.PI / 2], [-hs, Math.PI / 2]]) for (let i = 0; i <= 16; i++) { const a = a0 + (Math.PI * i) / 16; outer.push([sx + Math.cos(a) * R, Math.sin(a) * R]); }
  const hole = [[-20, -10], [20, -10], [20, 10], [-20, 10]];
  const tp = trackParts(outer, [hole]);
  assert.ok(tp);
  const area = (ps) => ps.reduce((s, p) => {
    const ring = (r) => Math.abs(r.reduce((t, q, i) => t + q[0] * r[(i + 1) % r.length][1] - r[(i + 1) % r.length][0] * q[1], 0)) / 2;
    return s + ring(p.outer) - p.holes.reduce((t, h) => t + ring(h), 0);
  }, 0);
  const total = Math.PI * R * R + 4 * hs * R;
  const inner = Math.PI * 37.5 * 37.5 + 4 * hs * 37.5;
  assert.ok(Math.abs(area(tp.band) - (total - inner)) / (total - inner) < 0.03); // 幅 7.5 m の帯
  assert.ok(Math.abs(area(tp.infield) - (inner - 800)) / inner < 0.03); // 内側からコートを除いた芝
  assert.ok(tp.lanes.length >= 5);
  assert.equal(trackParts([[0, 0], [30, 0], [30, 20], [0, 20]]), null); // 小さすぎる形には使わない
});

test('体育館の屋根: 測った建物は航空写真の色、ほかの大きな体育館は淡い灰色の金属、小さな建物・ほかの用途はそのまま', async () => {
  const { sportsHallTags } = await import('../../src/data/ign.js');
  const sq = (la, lo, m) => {
    const dla = m / 2 / 111320, dlo = m / 2 / 80600;
    return [[lo - dlo, la - dla], [lo + dlo, la - dla], [lo + dlo, la + dla], [lo - dlo, la + dla]];
  };
  const sport = { usage_1: 'Sportif' };
  // 表にある Saint-Michel の近くの白い屋根（3 km 以内で測った建物の中の点）
  const t = sportsHallTags({ building: 'yes' }, sport, sq(43.628140, 1.460459, 30));
  assert.equal(t['roof:shape'], 'flat');
  assert.equal(t['roof:colour'], '#c9d0ce');
  // 瓦と測った建物は瓦のまま
  assert.equal(sportsHallTags({ building: 'yes' }, sport, sq(43.584479, 1.424154, 30))['roof:colour'], undefined);
  // 表にない大きな体育館（30 × 30 m）は淡い灰色、小さな建物（15 × 15 m）・ほかの用途・材料の測られた屋根はそのまま
  assert.equal(sportsHallTags({ building: 'yes' }, sport, sq(43.55, 1.40, 30))['roof:colour'], '#dcdfdc');
  assert.equal(sportsHallTags({ building: 'yes' }, sport, sq(43.55, 1.40, 15))['roof:colour'], undefined);
  assert.equal(sportsHallTags({ building: 'yes' }, { usage_1: 'Résidentiel' }, sq(43.55, 1.40, 30))['roof:colour'], undefined);
  assert.equal(sportsHallTags({ building: 'yes', 'roof:material': 'roof_tiles' }, sport, sq(43.55, 1.40, 30))['roof:material'], 'roof_tiles');
});
