// トラムの線路（parse.js の doubleTrams）
import test from 'node:test';
import assert from 'node:assert/strict';
import { doubleTrams } from '../../src/world/parse.js';

const tram = (id, pts) => ({ id, type: 'tram', tracks: 1, pts });
const gapAt = (a, b, i) => Math.hypot(a.pts[i][0] - b.pts[i][0], a.pts[i][1] - b.pts[i][1]);
const near = (p, q, d = 0.35) => Math.hypot(p[0] - q[0], p[1] - q[1]) < d;

test('1 本の線のトラムは、間隔 3.1 m の複線に。続く way の継ぎ目でも食い違わない', () => {
  const A = tram('a', [[0, 0], [60, 0], [100, 10]]), B = tram('b', [[100, 10], [140, 30], [200, 30]]), train = { id: 't', type: 'rail', tracks: 1, pts: [[0, 50], [100, 50]] };
  const out = doubleTrams([A, B, train]);
  assert.equal(out.length, 5);
  assert.equal(out.find((r) => r.id === 't'), train, '鉄道はそのまま');
  const [a1, a2] = out.filter((r) => r.id === 'a'), [b1, b2] = out.filter((r) => r.id === 'b');
  for (const r of [a1, a2, b1, b2]) assert.ok(r.tracks === 2 && r.axis === (r.id === 'a' ? A.pts : B.pts));
  assert.ok(Math.abs(gapAt(a1, a2, 0) - 3.1) < 1e-6);
  // 継ぎ目: a の終わりと b の始まりが同じ 2 点
  assert.ok(near(a1.pts[2], b1.pts[0], 1e-6) && near(a2.pts[2], b2.pts[0], 1e-6), `${a1.pts[2]} ${b1.pts[0]}`);
});

test('上下線が 2 本の線で入っている区間は分けない。2 本に分かれる所では、端を複線の端に寄せる', () => {
  const up = tram('u', [[0, 0], [200, 0]]), down = tram('d', [[200, 3.3], [0, 3.3]]);
  assert.deepEqual(doubleTrams([up, down]).map((r) => r.id), ['u', 'd']);
  assert.ok(doubleTrams([up, down]).every((r) => r.tracks === 1 && !r.axis));
  // 東へ来た 1 本の線が、(0, 0) で左右 8 m ずつに分かれて 100 m 並ぶ（Avenue de Muret の島のホーム）
  const single = tram('s', [[-150, 0], [0, 0]]);
  const n = tram('n', [[0, 0], [12, -4], [30, -4], [130, -4]]), s = tram('p', [[0, 0], [12, 4], [30, 4], [130, 4]]);
  const out = doubleTrams([single, n, s]), pair = out.filter((r) => r.id === 's'), N = out.find((r) => r.id === 'n'), S = out.find((r) => r.id === 'p');
  assert.equal(out.length, 4);
  const ends = pair.map((r) => r.pts[r.pts.length - 1]);
  assert.ok(ends.some((e) => near(e, N.pts[0], 1e-6)) && ends.some((e) => near(e, S.pts[0], 1e-6)), '分かれた線は、それぞれ別の線路の端から');
  assert.ok(N.pts[0][1] < 0 && S.pts[0][1] > 0, '交差しない側へ');
  assert.ok(near(N.pts[3], [130, -4], 1e-9) && near(S.pts[3], [130, 4], 1e-9), '先のほうは動かない');
});
