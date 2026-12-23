// 鉄道の擁壁・橋・大通りの掘割り（src/data/railbake.js・src/world/railbridges.js）と、運河の防水壁（src/world/floodwalls.js）
import test from 'node:test';
import assert from 'node:assert/strict';
import { LocalProjection } from '../../src/geo.js';
import { chainAxes, railDecks, railFromElevation, railWalls, underRoads, wallInProfile } from '../../src/data/railbake.js';
import { clampToRoads, deckTop, extendRailBridges, groundTracks, nearRailWall, prepareRail, railFences, railHold, railPortals, railWallChains, retainingWallTest, trenchFenceAt } from '../../src/world/railbridges.js';
import { manualChains, snapPathsToQuays, underBridgeLines } from '../../src/world/quays.js';
import { buildFloodWalls, findFloodWalls, floodSegments, onFloodWall } from '../../src/world/floodwalls.js';
import { DATUM } from '../../src/world/terrain.js';

const P = new LocalProjection(43.6, 1.44);
const ll = (x, z) => P.unproject(x, z);
const near = (a, b, e, m = '') => assert.ok(Math.abs(a - b) <= e, `${m} ${a} ≒ ${b}`);
const road = (o) => ({ type: 'residential', name: '', width: 6, bridge: false, tunnel: false, layer: 0, ...o });

test('擁壁の断面: 垂直の段の位置・上下の高さ・どちらが高いか。45° の法面は壁ではない', () => {
  const prof = (f) => Array.from({ length: 33 }, (_, i) => f(i * 0.5));
  const cut = wallInProfile(prof((d) => (d < 8 ? 100 : 106)));
  near(cut.d, 7.75, 0.5, '段の位置');
  assert.deepEqual([cut.top, cut.bot, cut.rise], [106, 100, true]);
  const fill = wallInProfile(prof((d) => (d < 6 ? 106 : 100)));
  assert.equal(fill.rise, false, '外側が低い（盛り土）');
  assert.equal(wallInProfile(prof((d) => 100 + Math.max(0, d - 5))), null, '45° の斜面');
  assert.equal(wallInProfile(prof((d) => (d < 8 ? 100 : 101))), null, '1 m の段は小さすぎる');
});

test('線路に沿う擁壁: 切り通しの両側の壁を、上の段を左に見る向きの 1 本の線に。並んだ線路から見た同じ壁は重ねない', () => {
  // 線路は z = -2 と z = 2（東西）。z = ±8 が高さ 6 m の壁（線路が下）
  const dtm = (x, z) => (Math.abs(z) < 8 ? 100 : 106);
  const rails = [-2, 2].map((z) => ({ pts: [[0, z], [120, z]] }));
  const W = railWalls(rails, dtm);
  assert.equal(W.length, 2, `壁 ${W.length} 本`);
  for (const w of W) {
    assert.equal(w.cut, true);
    const a = w.pts[0], b = w.pts[w.pts.length - 1];
    near(Math.abs(a.z), 8, 0.4, '壁の位置');
    near(a.top - a.bot, 6, 0.2, '壁の高さ');
    // 進む向き (ux, uz) の右 (-uz, ux) が低い側（線路の側）
    const rz = Math.sign(b.x - a.x);
    assert.ok(rz * Math.sign(a.z) < 0, '右が線路');
    assert.ok(Math.abs(b.x - a.x) > 110, '途切れない');
  }
  // 道のそばだけに絞る
  const near40 = railWalls(rails, dtm, { nearRoad: (x) => x < 40 });
  assert.ok(near40.length === 2 && near40.every((w) => w.pts.every((p) => p.x < 53)));
  // 盛り土（線路が上）
  const bank = railWalls([{ pts: [[0, 0], [80, 0]] }], (x, z) => (Math.abs(z) < 5 ? 106 : 100));
  assert.ok(bank.length === 2 && bank.every((w) => w.cut === false));
});

// 盛り土（|x| > 9、高さ 6 m、幅 ±12 m）を南北の通り（|x| < 9）が横切り、その上を幅 10 m の桁が渡る
const bankDtm = (x, z) => (Math.abs(z) < 12 && Math.abs(x) > 9 ? 106 : 100);
const bankDsm = (x, z) => (Math.abs(x) <= 9 ? (Math.abs(z) < 5 ? 106 : 100) : bankDtm(x, z));

test('鉄道の橋: 桁の縁・下の地面の高さと、橋台の線を標高から見つける', () => {
  const { decks, walls } = railDecks([{ pts: [[-12, 0], [12, 0]], tracks: 2 }], bankDtm, bankDsm);
  assert.equal(decks.length, 1);
  const d = decks[0];
  near(d.low, 100, 0.1, '下の地面');
  for (const line of [d.L, d.R]) {
    near(Math.abs(line[0][1]), 5, 0.6, '桁の縁');
    near(line[0][2], 106, 0.2, '桁の上の高さ');
    near(Math.abs(line[0][0]), 9, 1, '桁の端は橋台');
  }
  assert.equal(walls.length, 2, '両端の橋台');
  for (const w of walls) {
    assert.ok(w.pts.some((p) => p.on) && w.pts.some((p) => !p.on), '桁の下と翼壁');
    near(w.pts[0].top - w.pts[0].bot, 6, 0.5, '橋台の高さ');
    // 上の段（盛り土）を左に見る向き
    const a = w.pts[0], b = w.pts[w.pts.length - 1], right = -(b.z - a.z);
    assert.ok(Math.sign(right) === -Math.sign(a.x), '右が通りの側');
  }
  // 下に何もない（平らな盛り土の上の）橋の印の線には桁を作らない
  assert.equal(railDecks([{ pts: [[-12, 0], [12, 0]], tracks: 1 }], () => 106, () => 106).decks.length, 0);
});

test('続きの橋の線は 1 本につなぎ、折り返す線・線路の数の違う線はつながない', () => {
  const a = { pts: [[0, 0], [10, 0]], tracks: 2 };
  assert.equal(chainAxes([a, { pts: [[20, 1], [10, 0]], tracks: 2 }]).length, 1);
  assert.equal(chainAxes([a, { pts: [[20, 1], [10, 0]], tracks: 1 }]).length, 2);
  assert.equal(chainAxes([a, { pts: [[10, 0], [1, 1]], tracks: 2 }]).length, 2);
});

test('橋の下をくぐる道: 桁・道の橋の下の道を、つながる道へたどる。高速道路の高架の下は数えない', () => {
  const under = road({ pts: [[0, -40], [0, 40]] }), next = road({ pts: [[0, 40], [0, 90]] }), far = road({ pts: [[200, 0], [260, 0]] });
  const bridge = (type) => road({ type, bridge: true, layer: 1, pts: [[-20, 0], [20, 0]] });
  const pts = (roads) => underRoads(roads, []).map((r) => r.pts);
  assert.deepEqual(pts([under, next, far, bridge('secondary')]), [under.pts, next.pts]);
  assert.deepEqual(pts([under, next, far, bridge('motorway')]), []);
  // 橋の端につながるだけの道は、くぐっていない
  assert.deepEqual(pts([road({ pts: [[20, 0], [60, 0]] }), bridge('secondary')]), []);
  // 道のりは橋から測る: 長い道（400 m）でも、橋に近い方の端につながる道は足し、遠い方の端の先は足さない（Port Saint-Étienne の
  // 掘割りは 270 m の道の北の端で名前が変わり、その先の 120 m の壁が抜けていた）
  const long = road({ pts: [[0, -20], [0, 380]] }), north = road({ pts: [[0, -90], [0, -20]] }), beyond = road({ pts: [[0, 380], [0, 420]] }), second = road({ pts: [[0, -160], [0, -90]] }), third = road({ pts: [[0, -200], [0, -160]] });
  assert.deepEqual(pts([long, north, second, third, beyond, bridge('secondary')]), [long.pts, north.pts, second.pts], '橋から 130 m まで');
  // 鉄道の桁の下
  const deck = { L: [[-10, -4, 106], [10, -4, 106]], R: [[-10, 4, 106], [10, 4, 106]] };
  assert.deepEqual(underRoads([under, far], [deck]).map((r) => r.pts), [under.pts]);
});

// 上の標高から作った JSON を、ゲームの側で読む
function railCase(roads) {
  const rails = [{ type: 'rail', pts: [[-120, 0], [-12, 0]] }, { type: 'rail', bridge: true, axis: [[-12, 0], [12, 0]], tracks: 1, pts: [[-12, 0], [12, 0]] }, { type: 'rail', pts: [[12, 0], [120, 0]] }];
  const raw = railFromElevation({ rails, roads, proj: P, dtm: (x, z) => bankDtm(x, z) + DATUM - 100, dsm: (x, z) => bankDsm(x, z) + DATUM - 100 });
  return { raw, rails, rail: prepareRail(raw, P, roads, rails) };
}

test('鉄道の壁の読み込み: 高さは基準面から、桁の下の橋台は動かさず、桁の輪郭と上の高さが引ける', () => {
  const street = road({ pts: [[0, -80], [0, 80]] });
  const { raw, rail, rails } = railCase([street]);
  assert.ok(raw.walls.some((w) => w.kind === 'abut') && raw.decks.length === 1);
  const on = rail.segs.filter((q) => q.rail.on);
  assert.ok(on.length > 2 && on.every((q) => Math.abs(q.at - 6) < 0.3 && Math.abs(q.ab) < 0.3), '橋台は 0〜6 m');
  for (const q of on) assert.ok(-q.nx * Math.sign(q.ax) > 0.9, '法線は低い側（通り）を向く');
  assert.ok(rail.inDeck(0, 0) && !rail.inDeck(0, 9) && !rail.inDeck(30, 0));
  near(deckTop(rail.decks[0], 0, 0), 6, 0.3, '桁の上');
  // 桁の上の線路は地面に描かない
  const T = { h: (x, z) => bankDtm(x, z) - 100 };
  const lines = groundTracks(rail, rails[1], T);
  assert.ok(lines.every((l) => l.every(([x]) => Math.abs(x) > 7.5)), '橋の線は盛り土の上だけ');
  assert.deepEqual(groundTracks(rail, rails[0], T), [rails[0].pts], 'ほかの線はそのまま');
  assert.equal(prepareRail(null, P), null);
});

const rawWall = (kind, pts, top = 6, bot = 0) => ({ walls: [{ kind, pts: pts.map(([x, z]) => [...ll(x, z), top + DATUM, bot + DATUM]) }], decks: [] });

test('壁を道の縁へ寄せる: 車道の中に立つ壁は線路の側へ、寄せきれない所（道が横切る所）は印を付ける', () => {
  // 壁は z = 0（西へ進む: 左 = 南が上の段）。上の段の道の中心は z = 2.5、半幅 3 → 縁 0.35 m の外まで北（低い側）へ寄せる
  const line = Array.from({ length: 21 }, (_, i) => ({ x: 50 - i * 2.5, z: 0, top: 6, bot: 0 }));
  const raw = rawWall('cut', [[50, 0], [0, 0]]);
  const rail = prepareRail(raw, P, [road({ pts: [[-10, 2.5], [60, 2.5]] })], []);
  assert.ok(rail.segs.length > 10 && rail.segs.every((q) => q.az < -0.8 && q.az > -1.4), `寄せた壁 ${rail.segs[5]?.az}`);
  // 横切る車道の所は切れる
  const cross = prepareRail(raw, P, [road({ pts: [[25, -30], [25, 30]] })], []);
  assert.ok(cross.segs.length > 0 && cross.segs.every((q) => Math.min(Math.abs(q.ax - 25), Math.abs(q.bx - 25)) > 3), '車道の幅は空ける');
  const moved = clampToRoads(line, 'cut', rail.index.ground);
  assert.ok(moved[10].z < -0.8 && !moved[10].cut);
  // 橋につながる道の端は、その先が橋（壁はその下を通る）なので、端より先の壁を押さない
  const toBridge = prepareRail(raw, P, [road({ pts: [[25, 20], [25, 1]] }), road({ bridge: true, pts: [[25, 1], [25, -30]] })], []);
  assert.ok(toBridge.segs.every((q) => Math.abs(q.az) < 0.05), '橋の下は元の線のまま');
  // 斜めに橋へ入る道（短い線分に分かれている）の角も、橋の端のすぐそばでは壁を切らない
  const slant = prepareRail(raw, P, [road({ width: 8, pts: [[14, 8], [20, 3], [23, 1.5], [25, 0.2]] }), road({ bridge: true, pts: [[25, 0.2], [25, -30]] })], []);
  const len = slant.segs.reduce((s, q) => s + Math.hypot(q.bx - q.ax, q.bz - q.az), 0);
  assert.ok(len > 49, `壁は切れない（${len.toFixed(0)} m）`);
});

test('掘割りの壁は、下の段を走る道と上の段を走る道のあいだに置く（両方は無理なら中間。切らない）', () => {
  const raw = rawWall('road', [[50, 0], [0, 0]]); // 西へ進む: 左 = 南（z > 0）が上の段、北（z < 0）が下の段
  const at = (roads) => {
    const segs = prepareRail(raw, P, roads, []).segs, m = segs.filter((q) => q.ax > 15 && q.ax < 35);
    assert.ok(segs.reduce((s, q) => s + Math.hypot(q.bx - q.ax, q.bz - q.az), 0) > 49, '切れない');
    return m.reduce((s, q) => s + q.az, 0) / m.length;
  };
  const low = (z, width = 6) => road({ width, pts: [[-10, z], [60, z]] });
  near(at([low(-8)]), 0, 0.05, '離れた道は押さない');
  near(at([low(-2.35)]), 1, 0.1, '下の道の縁の外まで、高い側へ');
  near(at([low(2.35)]), -1, 0.1, '上の道の縁の外まで、低い側へ');
  near(at([low(-2.35), low(1.35, 2)]), 0.5, 0.1, '両方は無理なら中間');
  // 小道の線は、quays.js の snapPathsToQuays で壁のどちらか側へ寄せる
  const path = road({ type: 'pedestrian', pts: [[-10, 0.7], [60, 0.5]] });
  assert.ok(snapPathsToQuays([path], railWallChains(raw, P)) === 1);
  assert.ok(path.pts.filter(([x]) => x > 5 && x < 45).every(([, z]) => z > 3.5), `上の歩道は壁の裏へ ${path.pts.map((p) => p[1].toFixed(1))}`);
});

test('壁の端どうしをつなぐ: 向かい合う端はまっすぐな壁で、相手のない桁の下の端は翼壁で。道が横切る所はつながない', () => {
  // 上の段はどちらも左。橋台（x = 40 → 20）と、3 m 離れて続く掘割りの壁（x = 17 → 0）
  const two = (on = 0) => ({ walls: [
    { kind: 'abut', deck: null, pts: [[40, 0], [20, 0]].map(([x, z]) => [...ll(x, z), 6 + DATUM, DATUM, on]) },
    { kind: 'road', pts: [[17, 0.6], [0, 0.6]].map(([x, z]) => [...ll(x, z), 5 + DATUM, 1 + DATUM]) },
  ], decks: [] });
  const at = (segs, x) => segs.find((q) => Math.min(q.ax, q.bx) <= x && Math.max(q.ax, q.bx) >= x);
  const w = (q, x) => q.ea + (q.eb - q.ea) * ((x - q.ax) / (q.bx - q.ax));
  const joined = prepareRail(two(), P, [], []).segs, mid = at(joined, 18.5);
  assert.ok(mid && mid.nz < -0.9, 'すき間に壁');
  near(w(at(joined, 19.5), 19.5), 1, 0.01, 'つないだ端はすぼめない');
  near(w(at(joined, 16), 16), 1, 0.01, 'つないだ端はすぼめない');
  near(w(at(joined, 39.9), 39.9), 0, 0.05, '反対の端はすぼむ');
  near((mid.at + mid.bt) / 2, 5.5, 0.3, '高さは両方の端のあいだ');
  // 通り抜ける小道があればつながず、どちらの端もすぼめる
  const cut = prepareRail(two(), P, [road({ type: 'footway', width: 1.5, pts: [[18.5, -20], [18.5, 20]] })], []).segs;
  assert.ok(!at(cut, 18.5) && w(at(cut, 20.1), 20.1) < 0.1);
  // つなぐ相手のない桁の下の端（翼壁のない橋台）は、6 m 延ばしてすぼめる
  const wing = two(1);
  wing.walls.length = 1;
  const S = prepareRail(wing, P, [], []).segs;
  near(w(at(S, 21), 21), 1, 0.01, '桁の下はそのまま');
  assert.ok(at(S, 17) && w(at(S, 17), 17) > 0.3 && w(at(S, 17), 17) < 0.7 && !at(S, 13.5), '翼壁');
});

test('掘割りの壁: ほかに決めた壁（岸壁）と重なる所は使わない。そばに別の擁壁・LiDAR の塀を重ねない', () => {
  const raw = rawWall('road', [[60, 0], [0, 0]]);
  const all = prepareRail(raw, P, [], []);
  const cut = prepareRail(raw, P, [], [], { avoid: [{ ax: 40, az: 1, bx: 60, bz: 1 }] });
  assert.ok(all.segs.some((q) => q.ax > 50) && cut.segs.length > 0 && cut.segs.every((q) => q.ax < 41));
  const by = nearRailWall(all);
  assert.ok(by(30, 5) && !by(30, 9));
  const wall = retainingWallTest(raw, P);
  assert.ok(wall(30, 3) && !wall(30, 5) && !retainingWallTest(null, P)(30, 0));
});

test('切り通しの上の柵: 線路の切り通しはコンクリートの柵、掘割りは所ごとの種類。上に通りがない所・短い線は立てない', () => {
  const street = road({ pts: [[-10, 5], [70, 5]] });
  const kinds = (raw, roads, fences) => {
    const rail = prepareRail(raw, P, roads, []);
    if (fences) rail.trenchFences = fences;
    return railFences(rail).map((f) => [f.kind, Math.round(f.len / 10) * 10]);
  };
  // 壁は西へ進む（左 = 南 = 通りの側が上の段）
  assert.deepEqual(kinds(rawWall('cut', [[60, 0], [0, 0]]), [street]), [['concrete', 60]]);
  assert.deepEqual(kinds(rawWall('road', [[60, 0], [0, 0]]), [street], []), [['light', 60]]);
  assert.deepEqual(kinds(rawWall('road', [[60, 0], [0, 0]]), [street], [{ x: 0, z: 0, r: 30, kind: 'dark' }]), [['light', 30], ['dark', 30]]);
  assert.deepEqual(kinds(rawWall('cut', [[60, 0], [0, 0]]), []), []);
  assert.deepEqual(kinds(rawWall('cut', [[5, 0], [0, 0]]), [street]), []);
  // 通りの橋の橋面の下に入る区間（under。deckpatch.js の wallsUnderDecks）には立てない（橋の車道を横切っていた）
  const rail = prepareRail(rawWall('road', [[60, 0], [0, 0]]), P, [street], []);
  rail.walls.forEach((q) => Math.min(q.ax, q.bx) >= 20 && Math.max(q.ax, q.bx) <= 40 && (q.under = true));
  const parts = railFences(rail).map((f) => f.line.map((p) => p[0]));
  assert.ok(parts.length === 2 && parts.every((xs) => Math.max(...xs) <= 24 || Math.min(...xs) >= 36), JSON.stringify(parts));
  assert.equal(trenchFenceAt([{ x: 0, z: 0, r: 9, kind: 'dark' }, { x: 0, z: 0, r: 20, kind: 'slats' }], 5, 0, ['slats']), 'slats');
  assert.equal(trenchFenceAt([], 0, 0), null);
});

test('線路をまたぐ道の橋の端が壁の内側にあれば、壁の外まで延ばす（測った縦断面も）', () => {
  // 壁は x = 20 を南へ進む: 左 = 東（x > 20）が上の段、西が線路の側
  const raw = rawWall('cut', [[20, -40], [20, 40]]);
  const bridge = road({ type: 'secondary', bridge: true, pts: [[-12, 0], [12, 0]] }), after = road({ type: 'secondary', pts: [[12, 0], [80, 0]] });
  const prof = { a: ll(-12, 0), b: ll(12, 0), y: [DATUM + 6, DATUM + 6, DATUM + 6, DATUM + 6, DATUM + 6, DATUM + 6] };
  const n = extendRailBridges([bridge, after], raw, P, [prof]);
  assert.equal(n, 1);
  near(bridge.pts[bridge.pts.length - 1][0], 20.8, 0.1, '橋は壁の外まで');
  assert.deepEqual(after.pts[0], bridge.pts[bridge.pts.length - 1], '続く道は橋の端から');
  near(P.project(...prof.b)[0], 20.8, 0.2, '縦断面の端');
  assert.ok(prof.y.length > 6);
  // ほかの擁壁の線（A620 の高架の下の壁）。上の高さが分からなければ、縦断面は橋の端の高さのまま延ばす
  const b2 = road({ bridge: true, pts: [[-12, 0], [12, 0]] }), a2 = road({ pts: [[12, 0], [80, 0]] }), p2 = { a: ll(-12, 0), b: ll(12, 0), y: [6, 6, 6, 6, 6, 6].map((v) => v + DATUM) };
  assert.equal(extendRailBridges([b2, a2], null, P, [p2], { lines: [[[20, -30, null], [20, 30, null]]] }), 1);
  assert.equal(underBridgeLines(manualChains(P)).length, 2, 'A620 の高架の下の南北の壁');
  near(b2.pts[b2.pts.length - 1][0], 20.8, 0.1);
  assert.ok(p2.y.every((v) => Math.abs(v - DATUM - 6) < 1e-6));
  // 壁の外で終わる橋はそのまま
  const ok = road({ bridge: true, pts: [[-12, 0], [24, 0]] }), out = road({ pts: [[24, 0], [80, 0]] });
  assert.equal(extendRailBridges([ok, out], raw, P, []), 0);
});

test('線路の上へ道の高さを広げない重みと、本線の門形の架線柱', () => {
  const g = { cols: 21, rows: 21, ax: 1 / 5, bx: 10, az: 1 / 5, bz: 10 };
  const hold = railHold({ near: g }, [{ type: 'rail', pts: [[-50, 0], [50, 0]] }]);
  const at = (x, z) => hold[Math.round(g.az * z + g.bz) * g.cols + Math.round(g.ax * x + g.bx)];
  assert.ok(at(0, 0) === 0 && at(0, 5) > 0 && at(0, 5) < 1 && at(0, 10) === 1);
  // 並んだ 4 線は 1 つの門がまたぐ。門の間隔はおよそ 58 m
  const rails = [0, 4, 8, 12].map((z) => ({ pts: [[0, z], [300, z]] }));
  const G = railPortals(rails);
  assert.ok(G.length >= 5 && G.length <= 6, `門 ${G.length}`);
  for (const p of G) assert.ok(p.t.length === 4 && p.b - p.a > 17 && p.b - p.a < 18, '4 線と両側の余裕');
});

// 南北の運河（|x| < 10、水面 0.6 m）の東に、掘割りの道
const canalT = (land) => ({ h: (x, z) => (Math.abs(x) < 10 ? -2 : land(x, z)), waterLevel: () => 0.6 });
const canal = { kind: 'canal', outer: [[-10, -60], [10, -60], [10, 60], [-10, 60]], holes: [], depth: 0.6 };
const depth = (x, z) => (Math.abs(x) < 10 && Math.abs(z) < 60 ? 3 : 0);

test('運河の防水壁: 水面より低い車道と水のあいだに、水面の少し上までの壁と柵', () => {
  const T = canalT((x, z) => (x > 0 && Math.abs(z) < 40 ? -1.2 : 2));
  const low = road({ type: 'secondary', width: 8, pts: [[16, -80], [16, 80]] });
  const F = findFloodWalls(T, [canal], [low], depth);
  assert.equal(F.length, 1);
  const { pts, kind } = F[0];
  assert.equal(kind, 'light');
  for (const p of pts) {
    near(p.x, 10, 0.01, '水際');
    assert.ok(p.nx > 0.99, '法線は陸の側');
    near(p.top, 1.05, 0.01, '水面の 0.45 m 上');
    assert.ok(p.bot < p.wl);
  }
  const span = Math.abs(pts[pts.length - 1].z - pts[0].z);
  assert.ok(span > 80 && span < 100, `長さ ${span}（両端は高い地面まで延ばす）`);
  const by = onFloodWall(F);
  assert.ok(by(10, 0) && !by(-10, 0) && !by(10, 58));
  assert.equal(floodSegments(F).length, pts.length - 1);
  // 柵の種類は掘割りの上の縁と同じ所ごとの一覧から（白い板の柵だけ）
  assert.equal(findFloodWalls(T, [canal], [low], depth, { fences: [{ x: 10, z: 0, r: 50, kind: 'slats' }] })[0].kind, 'slats');
  assert.equal(findFloodWalls(T, [canal], [low], depth, { fences: [{ x: 10, z: 0, r: 50, kind: 'dark' }] })[0].kind, 'light');
  // 道がない・道の方が高い・川: 壁なし
  assert.equal(findFloodWalls(T, [canal], [], depth).length, 0);
  assert.equal(findFloodWalls(canalT(() => 2), [canal], [low], depth).length, 0);
  assert.equal(findFloodWalls(T, [{ ...canal, kind: 'river' }], [low], depth).length, 0);
  // メッシュ: 陸の側の面は低い地面まで、柵は水面の上
  const g = buildFloodWalls(F, { concrete: {}, raised: { post: {} } });
  assert.equal(g.children.length, 3);
  const y = [...g.children[0].geometry.getAttribute('position').array].filter((_, i) => i % 3 === 1);
  near(Math.max(...y), 1.05, 0.01);
  assert.ok(Math.min(...y) < -1.6);
});
