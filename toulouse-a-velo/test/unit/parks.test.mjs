import test from 'node:test';
import assert from 'node:assert/strict';
import { paleBasins, parkPaths, sandParks, sandPlazaRings } from '../../src/world/parks.js';
import { markAreas } from '../../src/data/cover.js';
import { LocalProjection, ringBounds } from '../../src/geo.js';

const sq = (x, z, s) => [[x, z], [x + s, z], [x + s, z + s], [x, z + s]];
const area = (name, outer, extra = {}) => ({ type: 'grass', name, tags: { leisure: 'park', name }, outer, holes: [], bounds: ringBounds(outer), ...extra });

test('公園の中の小道は砂の園路（幅は公園ごと）。舗装の公園・公園の外・舗装と分かっている小道はそのまま', () => {
  const areas = [area('Jardin du Grand Rond', sq(0, 0, 100)), area('Square Charles de Gaulle', sq(200, 0, 100)), area('Jardin Royal', sq(400, 0, 100))];
  const road = (pts, extra = {}) => ({ type: 'footway', width: 2, pts, ...extra });
  const roads = [
    road([[10, 50], [90, 50]]), // Grand Rond
    road([[210, 50], [290, 50]]), // Square Charles de Gaulle（灰色の舗装）
    road([[410, 50], [490, 50]]), // Jardin Royal
    road([[10, 150], [90, 150]]), // 公園の外
    road([[10, 60], [90, 60]], { surface: 'asphalt' }),
    { type: 'residential', width: 6, pts: [[10, 70], [90, 70]] },
  ];
  assert.equal(parkPaths(roads, areas), 2);
  assert.deepEqual(roads.map((r) => r.surface || ''), ['fine_gravel', '', 'fine_gravel', '', 'asphalt', '']);
  assert.equal(roads[0].width, 9);
  assert.equal(roads[2].width, 4);
  assert.deepEqual(sandParks(areas).map((a) => a.name), ['Jardin du Grand Rond', 'Jardin Royal']);
});

test('Grand Rond の噴水の水盤は浅い淡い水、砂の広場は噴水のまわりの円', () => {
  const proj = new LocalProjection(43.59577, 1.45257);
  const basin = { type: 'water', kind: 'pond', depth: 0.7, outer: sq(-15, -15, 30), holes: [], bounds: ringBounds(sq(-15, -15, 30)) };
  const far = { type: 'water', kind: 'pond', depth: 0.7, outer: sq(300, 300, 30), holes: [], bounds: ringBounds(sq(300, 300, 30)) };
  paleBasins([basin, far], proj);
  assert.equal(basin.kind, 'fountain');
  assert.equal(basin.depth, 0.35);
  assert.equal(far.kind, 'pond');
  const [ring] = sandPlazaRings(proj);
  assert.ok(ring.every(([x, z]) => Math.abs(Math.hypot(x, z) - 30) < 0.5));
});

test('面の中の格子に印を付ける（markAreas）', () => {
  const grid = { cols: 10, rows: 10 };
  const mask = new Uint8Array(100);
  markAreas(mask, grid, { minX: 0, minZ: 0, maxX: 10, maxZ: 10 }, [{ outer: sq(2, 2, 4), bounds: ringBounds(sq(2, 2, 4)) }], 255);
  assert.equal(mask[3 * 10 + 3], 255);
  assert.equal(mask[8 * 10 + 8], 0);
  assert.equal(mask.filter((v) => v).length, 16);
});
