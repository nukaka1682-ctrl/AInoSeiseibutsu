// 地形（地面の本当の高さ）。IGN LiDAR HD の地形モデル（MNT、地面だけの高さ）から作った 5 m の格子（data/terrainbake.js）。
// - 高さは y = 標高 − DATUM（145 m）。ポン・ヌフの右岸の端がほぼ y = 0、旧市街は −2.5〜+1、サン・シプリアンは −8〜−6、
//   ガロンヌ川の水面は −12.5、ジョリモンは +47、ペシュ・ダヴィッドは +93〜+114
// - 格子は緯度・経度に固定する（トゥールーズ全体のエリアの座標で 5 m ごと）。どのエリア・どのタイルでも、同じ緯度経度なら
//   同じ高さになる（タイルの継ぎ目ができない）
// - 格子の各マスは対角線 (c, r)–(c+1, r+1) で 2 枚の三角形に分け、高さはその平面。地面のメッシュも上に重ねる面（道路・歩道・
//   標示）も、この格子の線と対角線で切り分けて同じ平面に載せる（split）ので、地面が上の面を突き抜けることがない
// - 川・運河の上は「岸から延ばした」高さ（水面はステンシルの穴から見る）。水面の高さは別の格子（level）
// - 橋の上の高さは deck()（bridges.js の setupDecks が橋ごとの縦断面を登録する）
// FLAT_TERRAIN は今までの平らな世界（地面 y = 0）と同じ結果になる（地形のファイルがないときと単体テスト）。
import { Grid, closestOnSegment, pointInRing } from '../geo.js';
import { labelAt, solveCliffCells } from './cliffcells.js';
import { inPassage, locatePassage, passageFloor } from './underpassdata.js';

export const DATUM = 145; // y = 標高 − DATUM（m）
export const DRAPE_TOL = 0.04; // 地面に重ねる面: 頂点だけ載せた平面と地面の差がこれ以下なら三角形を切らない（MeshWriter の tol）
export const DRAPE_LIFT = 0.05; // 地面に重ねる平らな面を地面から浮かせる高さ（DRAPE_TOL より大きく。地面が突き抜けない）
export const DECK_TOP = 0.08; // 橋の車道の面（bridges.js の topY と同じ）
export const TERRAIN_VERSION = 1;
// 格子の基準: トゥールーズ全体のエリアの原点。どのエリアの地形ファイルもこの格子の一部を切り出したもの
export const LATTICE = { lat: 43.5994, lon: 1.4395, step: 5 };
// 岸壁の線を焼き込む範囲（旧市街のまわりのガロンヌ川・運河。data/quaybake.js、ground.js の QUAY_LATLON・QUAY_RADIUS + 150 と同じ円）
export const QUAY_ZONE = { lat: 43.5994, lon: 1.4364, radius: 1400 };
// 水辺から遠くても崖の線（擁壁）を焼き込む円。Rue du Pont Saint-Pierre（サン・シプリアン。航空写真と 0.5 m の地形モデル）:
// Pont Saint-Pierre の左岸の取り付けは、両側を垂直の擁壁で囲んだ盛り土の道（橋の端で約 5 m、南西へ下って地面につながる）。
// 5 m の格子ではなだらかな灰色の丘になっていた。壁は南西へ 0.5 m まで低くなって終わるので、円の中は 0.6 m のしきい値でなぞる
// （円は斜路だけを囲む。広げると La Grave の中庭の段まで壁になる）
// アレーヌ（航空写真・0.5 m の地形モデル）: 駅前の道は両側が垂直の擁壁の切り通し（深さ約 4 m）で、5 m の格子では草の
// くぼみになり、縁の道が横に傾いていた（円は切り通しだけ。西の地下鉄の中庭は除く）
export const EMBANKMENT_ZONES = [
  { lat: 43.60052, lon: 1.43347, radius: 62, minDrop: 0.6, minLen: 16 },
  { lat: 43.59360, lon: 1.41908, radius: 36, minDrop: 1.5, minLen: 16 },
];
const MAGIC = 0x54564154; // 'TAVT'

// 緯度経度の格子 g を、エリアの投影 proj のローカル座標から引けるようにする（列 = ax·x + bx、行 = az·z + bz）
function prepGrid(g, proj) {
  return {
    ...g,
    ax: 1 / (proj.kx * g.dLon), bx: (proj.lon0 - g.lon) / g.dLon,
    az: 1 / (proj.ky * g.dLat), bz: (g.lat - proj.lat0) / g.dLat,
  };
}

// 格子の平面補間（対角線 (c, r)–(c+1, r+1) で分けた三角形の平面）。u, v: 列・行（範囲内）
function planar(g, u, v) {
  const cols = g.cols, d = g.data;
  const c = Math.min(Math.floor(u), cols - 2), r = Math.min(Math.floor(v), g.rows - 2);
  const fu = u - c, fv = v - r, i = r * cols + c;
  const h00 = d[i], h10 = d[i + 1], h01 = d[i + cols], h11 = d[i + cols + 1];
  return fu >= fv ? h00 + fu * (h10 - h00) + fv * (h11 - h10) : h00 + fv * (h01 - h00) + fu * (h11 - h01);
}

// 崖のあるマスの平面補間: 格子点の高さを、崖の下の段（side > 0）か上の段（side < 0）の値（lv: 格子点の番号 → [下, 上]）で読む
function planarLevel(g, u, v, lv, side) {
  const cols = g.cols, d = g.data;
  const c = Math.min(Math.floor(u), cols - 2), r = Math.min(Math.floor(v), g.rows - 2);
  const fu = u - c, fv = v - r, i = r * cols + c, k = side > 0 ? 0 : 1;
  const at = (j) => {
    const e = lv.get(j);
    return e ? e[k] : d[j];
  };
  const h00 = at(i), h11 = at(i + cols + 1);
  if (fu >= fv) {
    const h10 = at(i + 1);
    return h00 + fu * (h10 - h00) + fv * (h11 - h10);
  }
  const h01 = at(i + cols);
  return h00 + fv * (h01 - h00) + fu * (h11 - h01);
}

const CELL_EDGE = 0.02; // 崖の線がマスを通るとみなす、マスの縁の外の幅（マスの一辺に対する割合）
const CLIFF_CELL = 1, TIN_CELL = 2; // マスの印: 崖の線が通る・堤の斜面の三角形がかかる
// 線分 (u0, v0)–(u1, v1) が箱 [a, b]–[c, d] に入るか
function inBox(u0, v0, u1, v1, a, b, c, d) {
  let t0 = 0, t1 = 1;
  for (const [p, e, lo, hi] of [[u0, u1 - u0, a, c], [v0, v1 - v0, b, d]]) {
    if (Math.abs(e) < 1e-12) {
      if (p < lo || p > hi) return false;
      continue;
    }
    const s = (lo - p) / e, t = (hi - p) / e;
    t0 = Math.max(t0, Math.min(s, t));
    t1 = Math.min(t1, Math.max(s, t));
  }
  return t0 <= t1;
}

// 四隅の高さ H（[左上, 右上, 左下, 右下]）のマスの平面補間（対角線の切り方は planar と同じ）
const planarOf = (H, fu, fv) => (fu >= fv ? H[0] + fu * (H[1] - H[0]) + fv * (H[3] - H[1]) : H[0] + fv * (H[2] - H[0]) + fu * (H[3] - H[2]));

// 凸多角形（頂点 [x, y, z, ...属性]）を、点 (ax, az) を通る向き (dx, dz) の直線で 2 つに切る（切れなければ元のまま 1 つ）
function cutByLine(poly, ax, az, dx, dz, out) {
  const n = poly.length, ks = new Array(n);
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i < n; i++) {
    const k = (poly[i][0] - ax) * dz - (poly[i][2] - az) * dx;
    ks[i] = k;
    if (k < lo) lo = k;
    if (k > hi) hi = k;
  }
  if (lo > -1e-4 || hi < 1e-4) {
    out.push(poly);
    return;
  }
  const neg = [], pos = [];
  for (let i = 0; i < n; i++) {
    const a = poly[i], ka = ks[i], j = (i + 1) % n, kb = ks[j];
    if (ka <= 0) neg.push(a);
    if (ka >= 0) pos.push(a);
    if ((ka < 0 && kb > 0) || (ka > 0 && kb < 0)) {
      const p = lerpV(a, poly[j], ka / (ka - kb));
      neg.push(p);
      pos.push(p);
    }
  }
  if (neg.length >= 3) out.push(neg);
  if (pos.length >= 3) out.push(pos);
}

// 双線形補間（遠くの格子・水面の格子。範囲外は端の値）。NaN の格子点は使わない（すべて NaN なら NaN）
function bilinear(g, u, v) {
  u = Math.min(Math.max(u, 0), g.cols - 1.0001);
  v = Math.min(Math.max(v, 0), g.rows - 1.0001);
  const c = Math.floor(u), r = Math.floor(v), fu = u - c, fv = v - r, i = r * g.cols + c, d = g.data;
  const w = [(1 - fu) * (1 - fv), fu * (1 - fv), (1 - fu) * fv, fu * fv], h = [d[i], d[i + 1], d[i + g.cols], d[i + g.cols + 1]];
  let s = 0, n = 0;
  for (let k = 0; k < 4; k++) {
    if (Number.isNaN(h[k])) continue;
    s += w[k] * h[k];
    n += w[k];
  }
  return n > 1e-6 ? s / n : NaN;
}

const lerpV = (a, b, t) => {
  const o = new Array(a.length);
  for (let k = 0; k < a.length; k++) o[k] = a[k] + (b[k] - a[k]) * t;
  return o;
};

// 凸多角形（頂点は [x, y, z, ...属性]）を、key(頂点) が整数になる直線ですべて切り分けて out に足す
function cutFamily(polys, key, out) {
  for (const poly of polys) {
    let lo = Infinity, hi = -Infinity;
    const ks = poly.map((v) => {
      const k = key(v);
      if (k < lo) lo = k;
      if (k > hi) hi = k;
      return k;
    });
    const k0 = Math.floor(lo) + 1, k1 = Math.ceil(hi) - 1;
    if (k0 > k1) {
      out.push(poly);
      continue;
    }
    let rest = poly, rk = ks;
    for (let k = k0; k <= k1; k++) {
      const below = [], above = [], ak = [];
      const n = rest.length;
      for (let i = 0; i < n; i++) {
        const a = rest[i], ka = rk[i], j = (i + 1) % n, kb = rk[j];
        if (ka <= k) below.push(a);
        if (ka >= k) {
          above.push(a);
          ak.push(ka);
        }
        if ((ka < k && kb > k) || (ka > k && kb < k)) {
          const p = lerpV(a, rest[j], (k - ka) / (kb - ka));
          below.push(p);
          above.push(p);
          ak.push(k);
        }
      }
      if (below.length >= 3) out.push(below);
      rest = above;
      rk = ak;
      if (rest.length < 3) break;
    }
    if (rest.length >= 3) out.push(rest);
  }
  return out;
}

export class Terrain {
  // data: { near, far, level, bridges }（decodeTerrain の結果）、proj: エリアの投影（LocalProjection）
  constructor(data, proj) {
    this.proj = proj;
    this.near = prepGrid(data.near, proj);
    this.near.data = this.near.data.slice(); // 手直し（terraincond.js）は Terrain ごと（同じ読み込み結果から 2 つ作っても 2 回ならさない）
    this.far = data.far ? prepGrid(data.far, proj) : null;
    this.level = data.level ? prepGrid(data.level, proj) : null;
    this.profiles = data.bridges || []; // 事前取得で測った橋の縦断面（緯度経度の両端と、5 m ごとの標高）
    this.report = data.report || null;
    // 事前取得で見つけた岸壁の線（data/quaybake.js。[{ pts: [[緯度, 経度, 上, 下, 水際か]…] }]。null: 古いファイル → sharpenQuays を使う）
    this.quayLines = data.quays || null;
    this.flat = false;
    this.datum = DATUM;
    this.conditioned = false; // 道路・岸壁で格子を手直ししたか（terraincond.js、ground.js の buildGroundBase）
    this.quayWalls = [];
    this.metroRaw = data.metro || []; // メトロの出入口（緯度経度。<エリア>-metro.json）
    this.railRaw = data.rail || null; // 鉄道の擁壁と橋（緯度経度。<エリア>-rail.json）
    this.rail = null; // ローカル座標にしたもの（ground.js の buildGroundBase。world/railbridges.js の prepareRail）
    this.metro = []; // ローカル座標にして、穴を埋めたもの（ground.js の buildGroundBase。world/metro.js）
    this.decks = [];
    this.maxHalf = 0;
    this.deckGrid = new Grid(40);
    this.deckSegs = [];
    this.passages = []; // 大通りの台の下のトンネル（underpassdata.js の projectUnderpasses。ground.js の buildGroundBase）
    this.tin = null; // 堤の斜面（setTin）
    this.areaLevels = new WeakMap();
    this.levelOverride = null; // (x, z) => 水面の高さ y（決まった所だけ。ほかは null。ground.js の buildGroundBase）
    // 地面の格子の線（ローカル座標での間隔）
    const g = this.near;
    this.cellX = 1 / g.ax;
    this.cellZ = 1 / g.az;
  }

  // 岸壁（terraincond.js の sharpenQuays の線）を覚える。壁は下の段の格子点の上に立ち、壁の裏（上の段の側）の 1 マスは
  // 斜面のまま（ground.js の歩道の板で隠す）。自転車・並木・街灯は板の上に載せる（top）
  setQuayWalls(walls) {
    this.quayWalls = walls;
    this.quayGrid = new Grid(20);
    this.quayBox = null;
    walls.forEach((q, i) => {
      const k = Math.max(q.wa || 0, q.wb || 0);
      const b = [Math.min(q.ax, q.bx) - k, Math.min(q.az, q.bz) - k, Math.max(q.ax, q.bx) + k, Math.max(q.az, q.bz) + k];
      this.quayGrid.insertBounds(...b, i);
      const B = this.quayBox || (this.quayBox = [Infinity, Infinity, -Infinity, -Infinity]);
      B[0] = Math.min(B[0], b[0]);
      B[1] = Math.min(B[1], b[1]);
      B[2] = Math.max(B[2], b[2]);
      B[3] = Math.max(B[3], b[3]);
    });
  }

  // 上に載る面の高さ: 地面か、岸壁の上の歩道の板（板の幅 wa/wb の中）の高い方。地面のメッシュ・道路の面は h のまま
  top(x, z) {
    const y = this.h(x, z);
    return this.quayBox ? Math.max(y, this.quayWalkAt(x, z)) : y;
  }

  // 大通りの台の下のトンネルの中の、走る面の高さ（地面 h はその上の台）。中でないか、yHint が中の面より 3 m 以上高い（台の上に
  // いる）なら null。flat: 歩道の低い段を数えない
  under(x, z, yHint, flat = false) {
    for (const U of this.passages) {
      const q = locatePassage(U, x, z, 0);
      if (!inPassage(q)) continue;
      const y = passageFloor(U, q, flat);
      return yHint < y + 3 ? y : null;
    }
    return null;
  }

  // トンネルの口のまわりか（margin m まで）。道の上でも、台の縁と通路の段で止める（bike.js）
  nearPassage(x, z, margin = 8) {
    return this.passages.some(({ box: b }) => x > b[0] - margin && z > b[1] - margin && x < b[2] + margin && z < b[3] + margin);
  }

  // 岸壁の上の歩道の板の高さ（板の上でなければ -Infinity）
  quayWalkAt(x, z) {
    const B = this.quayBox;
    if (!B || x < B[0] || z < B[1] || x > B[2] || z > B[3]) return -Infinity;
    let best = -Infinity;
    this.quayGrid.queryPoint(x, z, 0, (i) => {
      const q = this.quayWalls[i], dx = q.bx - q.ax, dz = q.bz - q.az, L2 = dx * dx + dz * dz;
      const t = ((x - q.ax) * dx + (z - q.az) * dz) / L2;
      if (t < -0.02 || t > 1.02) return;
      const tc = Math.min(1, Math.max(0, t)), d = -((x - q.ax - dx * tc) * q.nx + (z - q.az - dz * tc) * q.nz); // 壁から裏へ
      if (d <= 0.05 || d > (q.wa || 0) + ((q.wb || 0) - (q.wa || 0)) * tc) return;
      best = Math.max(best, q.at + (q.bt - q.at) * tc - 0.02);
    });
    return best;
  }

  // 点 (x, z) が岸壁の下の段の側、壁から reach m 以内なら、いちばん近い壁の上の点と向き・段差を返す（なければ null）
  quayBelow(x, z, reach) {
    const B = this.quayBox;
    if (!B || x < B[0] - reach || z < B[1] - reach || x > B[2] + reach || z > B[3] + reach) return null;
    let best = null;
    this.quayGrid.queryPoint(x, z, reach, (i) => {
      const q = this.quayWalls[i], dx = q.bx - q.ax, dz = q.bz - q.az, L2 = dx * dx + dz * dz;
      const t = Math.min(1, Math.max(0, ((x - q.ax) * dx + (z - q.az) * dz) / L2));
      const px = q.ax + dx * t, pz = q.az + dz * t, d = (x - px) * q.nx + (z - pz) * q.nz; // 壁から下の段へ
      if (d <= 0 || d > reach || (best && d >= best.d)) return;
      const drop = q.at + (q.bt - q.at) * t - (q.ab + (q.bb - q.ab) * t);
      best = { x: px, z: pz, nx: q.nx, nz: q.nz, d, drop, setts: !!q.setts };
    });
    return best;
  }

  // 地面の高さ（y）。5 m の格子の平面。格子の外は遠くの格子
  // side: 崖（岸壁）のあるマスで、どちらの段の高さを返すか（1: 下の段、-1: 上の段、なし: その点のある側）
  h(x, z, side) {
    const g = this.near, u = g.ax * x + g.bx, v = g.az * z + g.bz;
    if (side && side.H) return planarOf(side.H, u - side.c, v - side.r) - DATUM; // 崖のあるマスの切れ端（split の part.side）
    if (u >= 0 && v >= 0 && u <= g.cols - 1 && v <= g.rows - 1) {
      const cc = this.cliffCells, c = Math.min(Math.floor(u), g.cols - 2), r = Math.min(Math.floor(v), g.rows - 2);
      if (cc && cc[r * g.cols + c]) {
        const t = side || !(cc[r * g.cols + c] & TIN_CELL) ? null : this.tinAt(x, z);
        if (t) return t.p * x + t.q * z + t.r;
        const H = side ? null : this.pieceAt(r * g.cols + c, u, v, x, z);
        return (H ? planarOf(H, u - c, v - r) : planarLevel(g, u, v, this.cliffLevels, side || this.cliffSide(x, z))) - DATUM;
      }
      return planar(g, u, v) - DATUM;
    }
    return this.hFar(x, z);
  }

  // 崖（岸壁の線）を登録する。地面は線の所で上の段と下の段に切れる（5 m の格子のなまった斜面ではなく、垂直の段になる）。
  // segs: [{ ax, az, bx, bz, nx, nz（下の段へ向く向き）, at, bt（上の段の y）, ab, bb（下の段の y）, ea, eb（端の重み 0〜1。
  // 線の端・切れ目に向けて 0 にすると、段の高さが 0 へすぼむ）}]。
  // 格子点ごとに 2 つの高さ（下の段・上の段）を持つ: 線の下の段の側の点は「自分の高さ（壁の足元より高くなまっていれば足元まで
  // 下げる）」と「上の段を延ばした高さ（壁の上端）」、上の段の側の点は「壁の足元の高さ」と「自分の高さ（なまって低ければ
  // 壁の上端まで上げる）」。線が通るマスの中では、点のある側（side）の値で平面補間する。
  // keep(k): false の格子点（車道の芯など）は自分の高さを変えない
  setCliffs(segs, { reach = 7.5, clampNear = 3.5, keep = null } = {}) {
    const g = this.near, D = g.data, cols = g.cols, rows = g.rows;
    this.cliffSegs = segs;
    this.cliffGrid = new Grid(10);
    this.cliffLevels = new Map();
    this.cliffCells = null;
    this.pieces = null;
    this.levelCaps = new Map(); // 格子点の高さの上限（橋面の下。bridges.js の sinkUnderDecks）
    if (!segs.length && !this.tin) return;
    const cells = new Uint8Array(cols * rows);
    const best = new Map(); // 格子点 → いちばん近い線分 { d2, d, t, q }
    segs.forEach((q, i) => {
      this.cliffGrid.insertBounds(Math.min(q.ax, q.bx) - 0.1, Math.min(q.az, q.bz) - 0.1, Math.max(q.ax, q.bx) + 0.1, Math.max(q.az, q.bz) + 0.1, i);
      // 線が通るマス（縁から 0.02 マスまで。角を少しだけかすめるマスも。見落とすと、そのマスの角だけが壁の向こうの段の高さへ
      // とがって、壁に沿ってのこぎりの歯のような山が並ぶ）
      const u0 = g.ax * q.ax + g.bx, v0 = g.az * q.az + g.bz, u1 = g.ax * q.bx + g.bx, v1 = g.az * q.bz + g.bz;
      for (let r = Math.max(0, Math.floor(Math.min(v0, v1) - CELL_EDGE)); r <= Math.min(rows - 2, Math.floor(Math.max(v0, v1) + CELL_EDGE)); r++) {
        for (let c = Math.max(0, Math.floor(Math.min(u0, u1) - CELL_EDGE)); c <= Math.min(cols - 2, Math.floor(Math.max(u0, u1) + CELL_EDGE)); c++) {
          if (inBox(u0, v0, u1, v1, c - CELL_EDGE, r - CELL_EDGE, c + 1 + CELL_EDGE, r + 1 + CELL_EDGE)) cells[r * cols + c] = CLIFF_CELL;
        }
      }
      const c0 = Math.max(0, Math.ceil(g.ax * (Math.min(q.ax, q.bx) - reach) + g.bx)), c1 = Math.min(cols - 1, Math.floor(g.ax * (Math.max(q.ax, q.bx) + reach) + g.bx));
      const r0 = Math.max(0, Math.ceil(g.az * (Math.min(q.az, q.bz) - reach) + g.bz)), r1 = Math.min(rows - 1, Math.floor(g.az * (Math.max(q.az, q.bz) + reach) + g.bz));
      for (let r = r0; r <= r1; r++) {
        const z = (r - g.bz) / g.az;
        for (let c = c0; c <= c1; c++) {
          const x = (c - g.bx) / g.ax, cs = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz);
          if (cs.d2 > reach * reach) continue;
          const d = (x - cs.x) * q.nx + (z - cs.z) * q.nz, k = r * cols + c, b = best.get(k);
          // 同じ距離（折れ線の角）なら、線から離れている方（|d| の大きい方）の向きを使う
          if (!b || cs.d2 < b.d2 - 1e-6 || (cs.d2 < b.d2 + 1e-6 && Math.abs(d) > Math.abs(b.d))) best.set(k, { d2: cs.d2, d, t: cs.t, q });
        }
      }
    });
    for (const [k, { d2, d, t, q }] of best) {
      const orig = D[k];
      if (Number.isNaN(orig)) continue;
      const w = (q.ea ?? 1) + ((q.eb ?? 1) - (q.ea ?? 1)) * t;
      const top = q.at + (q.bt - q.at) * t + DATUM, bot = q.ab + (q.bb - q.ab) * t + DATUM;
      const dist = Math.sqrt(d2), near = Math.min(1, Math.max(0, (reach - dist) / (reach - clampNear)));
      const fixed = keep && !keep(k);
      let lo, hi;
      if (d > 0) {
        lo = fixed ? orig : orig - w * near * Math.max(0, orig - bot);
        hi = lo + w * Math.max(0, top - lo);
        D[k] = lo;
      } else {
        hi = fixed ? orig : orig + w * near * Math.max(0, top - orig);
        lo = hi - w * Math.max(0, hi - bot);
        D[k] = hi;
      }
      this.cliffLevels.set(k, [lo, hi]);
    }
    if (this.tin) this.markTin(cells);
    this.cliffCells = cells;
  }

  // 5 m の格子では表せない細い斜面（ガロンヌ川の堤の 45° の法面と、その上の道・裏の土手。dykes.js）を、三角形の平面で持つ。
  // 三角形の中の地面は格子でなくその平面。setCliffs の前に呼ぶ（マスの印は setCliffs が付ける）。
  // tris: [[A, B, C, 種類]…]（点は [x, z, y]）、soft: 外周の辺 [{ ax, az, bx, bz, nx, nz（外へ向く向き）, at, bt, ab, bb（辺の高さ） }]。
  // 外側の地面は、辺の高さに合わせてつながる（cliffcells.js）。inner: 中の辺 [[ax, az, bx, bz]…]（重ねる面を切る線）
  setTin(tris, soft, inner) {
    const box = (P) => [Math.min(...P.map((p) => p[0])), Math.min(...P.map((p) => p[1])), Math.max(...P.map((p) => p[0])), Math.max(...P.map((p) => p[1]))];
    this.tinGrid = new Grid(10);
    this.tin = [];
    for (const [A, B, C, kind] of tris) {
      const ux = B[0] - A[0], uz = B[1] - A[1], uy = B[2] - A[2], vx = C[0] - A[0], vz = C[1] - A[1], vy = C[2] - A[2], det = ux * vz - uz * vx;
      if (Math.abs(det) < 1e-3) continue; // つぶれた三角形
      const p = (uy * vz - vy * uz) / det, q = (ux * vy - vx * uy) / det;
      this.tinGrid.insertBounds(...box([A, B, C]), this.tin.length);
      this.tin.push({ A, B, C, kind, p, q, r: A[2] - p * A[0] - q * A[1], s: Math.sign(det) });
    }
    this.tinSoft = soft.map((q) => ({ ...q, soft: true }));
    this.tinLines = [...this.tinSoft.map((q) => [q.ax, q.az, q.bx, q.bz]), ...inner];
    this.softGrid = new Grid(10);
    this.tinSoft.forEach((q, i) => this.softGrid.insertBounds(...box([[q.ax, q.az], [q.bx, q.bz]]), i));
    this.tinLineGrid = new Grid(10);
    this.tinLines.forEach(([ax, az, bx, bz], i) => this.tinLineGrid.insertBounds(...box([[ax, az], [bx, bz]]), i));
  }

  // 点 (x, z) を含む堤の三角形（なければ null）
  tinAt(x, z) {
    if (!this.tin) return null;
    let hit = null;
    this.tinGrid.queryPoint(x, z, 0, (i) => {
      if (hit) return;
      const t = this.tin[i], { A, B, C, s } = t, e = (P, Q) => ((Q[0] - P[0]) * (z - P[1]) - (Q[1] - P[1]) * (x - P[0])) * s;
      if (e(A, B) >= -1e-6 && e(B, C) >= -1e-6 && e(C, A) >= -1e-6) hit = t;
    });
    return hit;
  }

  // 堤の三角形のかかるマスに印を付け、格子点を合わせる: 中の点は斜面の高さ、すぐ外の点は 5 m の格子でなまって辺より高ければ辺の高さまで
  // 下げる（keep(k): false の点はそのまま）
  markTin(cells, { reach = 7.5, near = 3.5 } = {}) {
    const g = this.near, D = g.data, { cols, rows } = g;
    const range = (pts, m, fn) => { // 点の集まりの箱（m マス広げる）のマス
      const u = pts.map((p) => g.ax * p[0] + g.bx), v = pts.map((p) => g.az * p[1] + g.bz);
      for (let r = Math.max(0, Math.floor(Math.min(...v) - m)); r <= Math.min(rows - 2, Math.floor(Math.max(...v) + m)); r++) {
        for (let c = Math.max(0, Math.floor(Math.min(...u) - m)); c <= Math.min(cols - 2, Math.floor(Math.max(...u) + m)); c++) fn(c, r);
      }
    };
    for (const { A, B, C } of this.tin) {
      range([A, B, C], CELL_EDGE, (c, r) => {
        const k = r * cols + c;
        if (cells[k] & TIN_CELL) return;
        const cross = [[A, B], [B, C], [C, A]].some(([p, q]) => inBox(g.ax * p[0] + g.bx, g.az * p[1] + g.bz, g.ax * q[0] + g.bx, g.az * q[1] + g.bz, c - CELL_EDGE, r - CELL_EDGE, c + 1 + CELL_EDGE, r + 1 + CELL_EDGE));
        if (cross || this.tinAt((c + 0.5 - g.bx) / g.ax, (r + 0.5 - g.bz) / g.az)) cells[k] |= TIN_CELL;
      });
    }
    const low = new Map(); // 外の格子点 → いちばん近い辺 { d2, y }
    for (const q of this.tinSoft) {
      range([[q.ax - reach, q.az - reach], [q.bx + reach, q.bz + reach], [q.ax + reach, q.az + reach], [q.bx - reach, q.bz - reach]], 1, (c, r) => {
        const x = (c - g.bx) / g.ax, z = (r - g.bz) / g.az, cs = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz), k = r * cols + c;
        if (cs.d2 > reach * reach || cs.d2 >= (low.get(k)?.d2 ?? Infinity)) return;
        low.set(k, { d2: cs.d2, y: q.ab + (q.bb - q.ab) * cs.t + DATUM });
      });
    }
    for (const [k, { d2, y }] of low) {
      const c = k % cols, x = (c - g.bx) / g.ax, z = ((k - c) / cols - g.bz) / g.az;
      if (this.tinAt(x, z) || Number.isNaN(D[k])) continue;
      D[k] -= Math.min(1, Math.max(0, (reach - Math.sqrt(d2)) / (reach - near))) * Math.max(0, D[k] - y);
    }
    for (const t of this.tin) {
      range([t.A, t.B, t.C], 1, (c, r) => {
        const x = (c - g.bx) / g.ax, z = (r - g.bz) / g.az;
        if (this.tinAt(x, z) === t) D[r * cols + c] = t.p * x + t.q * z + t.r + DATUM;
      });
    }
  }

  // 堤の斜面のかかるマスの格子点の番号
  tinNodes() {
    const out = new Set(), { cols } = this.near;
    if (this.tin && this.cliffCells) this.cliffCells.forEach((v, k) => v & TIN_CELL && [k, k + 1, k + cols, k + cols + 1].forEach((i) => out.add(i)));
    return out;
  }

  // 崖の線の通るマスの地面: 壁で区切った区画ごとの四隅の高さ（cliffcells.js）。マスの番号 → { L, H … }。
  // 格子の高さを書き直したら（川底・橋の下を下げる、高架の下の擁壁）もう一度呼ぶ。それまでは格子点の 2 つの高さ（cliffLevels）で読む
  solveCliffs() {
    this.pieces = this.cliffCells ? solveCliffCells(this.near, this.cliffCells, (c, r) => this.cellCliffs(c, r), this.tin ? this.cliffSegs.concat(this.tinSoft) : this.cliffSegs, DATUM, this.levelCaps) : null;
  }

  // マス (c, r) を通る崖の線と、堤の斜面の外周の辺（マスの縁から CELL_EDGE マスまで）
  cellCliffs(c, r) {
    const g = this.near, e = CELL_EDGE, X = [(c - e - g.bx) / g.ax, (c + 1 + e - g.bx) / g.ax], Z = [(r - e - g.bz) / g.az, (r + 1 + e - g.bz) / g.az], out = new Set();
    this.cliffGrid.query(Math.min(...X), Math.min(...Z), Math.max(...X), Math.max(...Z), (i) => out.add(this.cliffSegs[i]));
    if (this.tin) this.softGrid.query(Math.min(...X), Math.min(...Z), Math.max(...X), Math.max(...Z), (i) => out.add(this.tinSoft[i]));
    return [...out].filter((q) => inBox(g.ax * q.ax + g.bx, g.az * q.az + g.bz, g.ax * q.bx + g.bx, g.az * q.bz + g.bz, c - e, r - e, c + 1 + e, r + 1 + e));
  }

  // 崖のあるマス i の中の点の、区画の四隅の高さ（標高。区画の分からない細い隙間の中は、いちばん近い線の段）
  pieceAt(i, u, v, x, z) {
    const p = this.pieces?.get(i);
    if (!p) return null;
    const m = labelAt(p, u - p.c, v - p.r);
    if (m >= 0) return p.H[m];
    if (this.tin) { // 堤の斜面のすぐ外の細い切れ端は、いちばん近い辺の高さ
      let y = null, bd = 1;
      this.softGrid.queryPoint(x, z, 1, (j) => {
        const q = this.tinSoft[j], cs = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz);
        if (cs.d2 < bd) [bd, y] = [cs.d2, q.ab + (q.bb - q.ab) * cs.t + DATUM];
      });
      if (y != null) return [y, y, y, y];
    }
    const k = this.cliffSide(x, z) > 0 ? 0 : 1, { cols, data: D } = this.near;
    return [i, i + 1, i + cols, i + cols + 1].map((j) => this.cliffLevels.get(j)?.[k] ?? D[j]);
  }

  // 壁の線分 q の端（e: 0 = a、1 = b）の、段 side（1: 下、−1: 上）の高さ: 線分の少し内側の、その段の側の地面の高さ
  wallEnd(q, e, side) {
    const x = e ? q.bx : q.ax, z = e ? q.bz : q.az, L = Math.hypot(q.bx - q.ax, q.bz - q.az) || 1, k = ((e ? -1 : 1) * Math.min(0.06, L / 4)) / L;
    return this.h(x + (q.bx - q.ax) * k + q.nx * side * 0.03, z + (q.bz - q.az) * k + q.nz * side * 0.03);
  }

  // 点 (x, z) が、崖の線の通るマスの中か
  inCliffCell(x, z) {
    const g = this.near, c = Math.floor(g.ax * x + g.bx), r = Math.floor(g.az * z + g.bz);
    return c >= 0 && r >= 0 && c < g.cols - 1 && r < g.rows - 1 && (this.cliffCells[r * g.cols + c] & CLIFF_CELL) > 0;
  }

  // 点 (x, z) が、堤の斜面の三角形のかかるマスの中か
  inTinCell(x, z) {
    if (!this.tin || !this.cliffCells) return false;
    const g = this.near, c = Math.floor(g.ax * x + g.bx), r = Math.floor(g.az * z + g.bz);
    return c >= 0 && r >= 0 && c < g.cols - 1 && r < g.rows - 1 && (this.cliffCells[r * g.cols + c] & TIN_CELL) > 0;
  }

  // 点 (x, z) が、いちばん近い崖の線のどちら側か（1: 下の段、-1: 上の段）。近くに線がなければ 1
  cliffSide(x, z) {
    let bd2 = Infinity, bd = 1;
    this.cliffGrid.queryPoint(x, z, 8, (i) => {
      const q = this.cliffSegs[i], cs = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz);
      const d = (x - cs.x) * q.nx + (z - cs.z) * q.nz;
      if (cs.d2 < bd2 - 1e-6 || (cs.d2 < bd2 + 1e-6 && Math.abs(d) > Math.abs(bd))) {
        bd2 = cs.d2;
        bd = d;
      }
    });
    return bd >= 0 ? 1 : -1;
  }

  // 近くの格子の中か（遠くの地面のメッシュが近くの格子を使うか、遠くの格子を使うかを決める）
  inNear(x, z, margin = 0) {
    const g = this.near, u = g.ax * x + g.bx, v = g.az * z + g.bz, m = margin * g.ax;
    return u >= m && v >= m && u <= g.cols - 1 - m && v <= g.rows - 1 - m;
  }

  hFar(x, z) {
    const g = this.far;
    if (!g) {
      const n = this.near;
      return planar(n, Math.min(Math.max(n.ax * x + n.bx, 0), n.cols - 1), Math.min(Math.max(n.az * z + n.bz, 0), n.rows - 1)) - DATUM;
    }
    return bilinear(g, g.ax * x + g.bx, g.az * z + g.bz) - DATUM;
  }

  // 地面の法線（左右前後 2.5 m の差から。なめらかに変わる）
  normal(x, z, out = [0, 1, 0], side) {
    const e = 2.5;
    if (side && side.s) side = side.s;
    else if (side && side.H) { // 段が 3 つ出会う所の切れ端は、その面の傾き
      const g = this.near, H = side.H, up = side.up, dx = (up ? H[1] - H[0] : H[3] - H[2]) * g.ax, dz = (up ? H[3] - H[1] : H[2] - H[0]) * g.az, l = Math.hypot(dx, 1, dz);
      out[0] = -dx / l;
      out[1] = 1 / l;
      out[2] = -dz / l;
      return out;
    }
    // 堤の斜面の中はその平面の向き、すぐ外は斜面の側を見ない（足元の道が斜面の明るさにならないように）
    if (side == null && this.tin && (this.inTinCell(x + e, z) || this.inTinCell(x - e, z) || this.inTinCell(x, z + e) || this.inTinCell(x, z - e))) {
      const t = this.tinAt(x, z), at = (px, pz) => (this.tinAt(px, pz) ? null : this.h(px, pz)), y = t ? 0 : this.h(x, z);
      const slope = (a, b) => (a != null && b != null ? (a - b) / (2 * e) : a != null ? (a - y) / e : b != null ? (y - b) / e : 0);
      const dx = t ? t.p : slope(at(x + e, z), at(x - e, z)), dz = t ? t.q : slope(at(x, z + e), at(x, z - e)), l = Math.hypot(dx, 1, dz);
      out[0] = -dx / l;
      out[1] = 1 / l;
      out[2] = -dz / l;
      return out;
    }
    // 崖の近くでは、同じ段の面の傾きを使う（崖をまたいで測ると、平らな河岸が急な斜面の明るさになる）
    if (side == null && this.cliffCells && (this.inCliffCell(x + e, z) || this.inCliffCell(x - e, z) || this.inCliffCell(x, z + e) || this.inCliffCell(x, z - e))) side = this.cliffSide(x, z);
    const dx = (this.h(x + e, z, side) - this.h(x - e, z, side)) / (2 * e), dz = (this.h(x, z + e, side) - this.h(x, z - e, side)) / (2 * e);
    const l = Math.hypot(dx, 1, dz);
    out[0] = -dx / l;
    out[1] = 1 / l;
    out[2] = -dz / l;
    return out;
  }

  // (x, z) での、向き (fx, fz) への勾配（±len m の差）
  grade(x, z, fx, fz, len = 1.5) {
    return (this.h(x + fx * len, z + fz * len) - this.h(x - fx * len, z - fz * len)) / (2 * len);
  }

  // 外形 ring（[[x, z]…]）の中と頂点の地面の高さ: { min, max, p20, mean }
  range(ring, step = 5) {
    const hs = [];
    let minX = Infinity, minZ = Infinity, maxX = -Infinity, maxZ = -Infinity;
    for (const [x, z] of ring) {
      hs.push(this.h(x, z));
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minZ = Math.min(minZ, z); maxZ = Math.max(maxZ, z);
    }
    if (ring.length >= 3) {
      for (let z = Math.ceil(minZ / step) * step; z < maxZ; z += step) {
        for (let x = Math.ceil(minX / step) * step; x < maxX; x += step) if (pointInRing(x, z, ring)) hs.push(this.h(x, z));
      }
    }
    if (!hs.length) return { min: 0, max: 0, p20: 0, mean: 0 };
    hs.sort((a, b) => a - b);
    return { min: hs[0], max: hs[hs.length - 1], p20: hs[Math.floor((hs.length - 1) * 0.2)], mean: hs.reduce((s, v) => s + v, 0) / hs.length };
  }

  // 水面の高さ（y）。水面の格子（20 m ごと、地形モデルの川の上の平らな値）から。area: 水域（あれば、格子の外の池の高さに使う）
  waterLevel(x, z, area = null) {
    const o = this.levelOverride?.(x, z);
    if (o != null) return o;
    const g = this.level;
    if (g) {
      const L = bilinear(g, g.ax * x + g.bx, g.az * z + g.bz);
      if (!Number.isNaN(L)) return L - DATUM;
    }
    if (!area) return this.h(x, z) - 1;
    // 水面の格子にない小さな池: 岸のいちばん低い所の 0.6 m 下（池ごとに一定）
    let L = this.areaLevels.get(area);
    if (L == null) {
      L = Infinity;
      for (const [px, pz] of area.outer) L = Math.min(L, this.h(px, pz));
      L = (Number.isFinite(L) ? L : 0) - 0.6;
      this.areaLevels.set(area, L);
    }
    return L;
  }

  // 橋の縦断面を登録する（bridges.js の setupDecks）。list: [{ pts: [[x, z]…], y: [5 m ごとの y], step, half }]
  setDecks(list) {
    this.decks = list;
    this.setPatches([]);
    this.deckGrid = new Grid(40);
    this.deckSegs = [];
    this.maxHalf = 0;
    list.forEach((d, k) => {
      this.maxHalf = Math.max(this.maxHalf, d.half);
      let s = 0;
      for (let i = 0; i + 1 < d.pts.length; i++) {
        const [ax, az] = d.pts[i], [bx, bz] = d.pts[i + 1];
        const len = Math.hypot(bx - ax, bz - az);
        this.deckGrid.insertSegment(ax, az, bx, bz, this.deckSegs.length);
        this.deckSegs.push({ k, ax, az, bx, bz, s0: s, len });
        s += len;
      }
      d.length = s;
    });
  }

  // 橋面のつぎ目（deckpatch.js の planDeckPatches）: 重なる橋をまとめた 1 枚の面と、橋の端から岸壁まで延ばした面。
  // list: [{ box: [x0, z0, x1, z1], y(x, z): 橋面の高さ（面の外なら null）, up(x, z): 一段高い歩道の高さ, decks: 代わりになる橋の Set（なければ null）, d: 橋 }…]
  setPatches(list) {
    this.patches = list;
    this.patchGrid = list.length ? new Grid(20) : null;
    list.forEach((p, i) => this.patchGrid.insertBounds(...p.box, i));
  }

  // 橋の縦断面 d の、橋の始点からの距離 s での高さ
  deckY(d, s) {
    const f = Math.min(Math.max(s / d.step, 0), d.y.length - 1);
    const i = Math.min(Math.floor(f), d.y.length - 2);
    return i < 0 ? d.y[0] : d.y[i] + (d.y[i + 1] - d.y[i]) * (f - i);
  }

  // (x, z) を幅の中に含む橋ごとに fn(橋, 始点からの距離 s, 横の位置 t〔左が正〕)
  eachDeck(x, z, fn) {
    // 橋ごとに、いちばん近い線分を選ぶ（near に [橋の番号, 線分の番号, 距離², t] を並べる）
    let near = null; // 橋のない所では作らない
    this.deckGrid.queryPoint(x, z, Math.max(25, this.maxHalf + 1), (i) => { // 幅の広い橋（並んだ way をまとめた橋）も
      const sg = this.deckSegs[i], half = this.decks[sg.k].half;
      const c = closestOnSegment(x, z, sg.ax, sg.az, sg.bx, sg.bz);
      if (c.d2 > half * half) return;
      near ||= [];
      let j = 0;
      while (j < near.length && near[j] !== sg.k) j += 4;
      if (j < near.length && c.d2 >= near[j + 2]) return;
      near[j] = sg.k;
      near[j + 1] = i;
      near[j + 2] = c.d2;
      near[j + 3] = c.t;
    });
    if (near) for (let j = 0; j < near.length; j += 4) {
      const d = this.decks[near[j]], sg = this.deckSegs[near[j + 1]], u = near[j + 3];
      // 橋の両端より外（線の端の先）は橋ではない。いちばん近い線分で見る（ほかの線分も見ると、幅の広い橋の端の先の丸い範囲が
      // 橋の上になり、たもとの道で高さが 0.5〜1 m 跳んでいた）
      if ((u <= 0 && sg.s0 === 0) || (u >= 1 && sg.s0 + sg.len >= d.length - 1e-6)) continue;
      // 親の way の左右で橋の幅が違う（extL・extR）
      const t = (-(x - sg.ax) * (sg.bz - sg.az) + (z - sg.az) * (sg.bx - sg.ax)) / (sg.len || 1);
      if (d.extL != null && (t > d.extL || t < -d.extR)) continue;
      const s = sg.s0 + u * sg.len;
      if (d.hide?.some(([a, b]) => s >= a && s <= b)) continue; // なぞった輪郭の橋面が代わりになる区間（deckpatch.js）
      fn(d, s, t);
    }
  }

  // (x, z) の上の橋の面の高さ（y、車道の面は + DECK_TOP）。yHint: これより 1.2 m 以上高い橋は無視する（橋の下を走るとき）。なければ null
  // hit を渡すと、その橋の縦断面 d・始点からの距離 s・横の位置 t（左が正）を入れる（つぎ目の面なら patch も）
  deck(x, z, yHint = Infinity, hit = null) {
    let best = null, bd = null;
    this.eachDeck(x, z, (d, s, t) => {
      // yHint があるとき（自転車の高さ）は、歩道の内側の手すりまで（rideL・rideR）
      if (yHint < Infinity && d.rideL != null && (t > d.rideL || t < -d.rideR)) return;
      const y = this.deckY(d, s);
      if (y > yHint + 1.2 || (best != null && y <= best)) return;
      [best, bd] = [y, d];
      if (hit) {
        hit.d = d;
        hit.s = s;
        hit.t = t;
        hit.patch = null;
      }
    });
    this.patchGrid?.queryPoint(x, z, 0, (i) => {
      const p = this.patches[i], y = p.y(x, z);
      if (y == null || y > yHint + 1.2 || (best != null && y <= best && !p.decks?.has(bd))) return;
      [best, bd] = [y, p.d];
      if (hit) {
        hit.d = p.d;
        hit.patch = p;
      }
    });
    return best;
  }

  // 橋の上の一段高い歩道・トラムの帯の、橋の車道の面からの高さ（decks.js。車道・橋のない所は 0）。hit: deck に渡したもの
  liftOf(hit, x, z) {
    return (hit.patch ? hit.patch.up(x, z) : hit.d?.lift?.(hit.s, hit.t)) || 0;
  }

  deckLift(x, z, yHint = Infinity) {
    const hit = {};
    return this.deck(x, z, yHint, hit) == null ? 0 : this.liftOf(hit, x, z);
  }

  // 三角形 A, B, C（頂点 [x, y, z, ...]）の 3 頂点の地面の高さを結んだ平面と、三角形の中の地面との差の最大が tol 以下か。
  // 差は、辺と格子の線・対角線の交点と、中の格子点で最大になる（地面は格子の三角形ごとの平面なので）
  flatOver(A, B, C, tol) {
    const g = this.near;
    if (this.cliffCells) {
      // 崖のあるマスにかかる三角形は必ず切る
      const cc = this.cliffCells;
      const u0 = Math.max(0, Math.floor(g.ax * Math.min(A[0], B[0], C[0]) + g.bx)), u1 = Math.min(g.cols - 2, Math.floor(g.ax * Math.max(A[0], B[0], C[0]) + g.bx));
      const v0 = Math.max(0, Math.floor(g.az * Math.min(A[2], B[2], C[2]) + g.bz)), v1 = Math.min(g.rows - 2, Math.floor(g.az * Math.max(A[2], B[2], C[2]) + g.bz));
      for (let r = v0; r <= v1; r++) for (let c = u0; c <= u1; c++) if (cc[r * g.cols + c]) return false;
    }
    const P = [A, B, C], H = P.map((p) => this.h(p[0], p[2]));
    const fam = [(x, z) => g.ax * x + g.bx, (x, z) => g.az * z + g.bz, (x, z) => g.ax * x + g.bx - g.az * z - g.bz];
    for (let e = 0; e < 3; e++) {
      const p = P[e], q = P[(e + 1) % 3], hp = H[e], hq = H[(e + 1) % 3];
      for (const f of fam) {
        const kp = f(p[0], p[2]), kq = f(q[0], q[2]);
        const k0 = Math.floor(Math.min(kp, kq)) + 1, k1 = Math.ceil(Math.max(kp, kq)) - 1;
        for (let k = k0; k <= k1; k++) {
          const t = (k - kp) / (kq - kp);
          if (Math.abs(this.h(p[0] + (q[0] - p[0]) * t, p[2] + (q[2] - p[2]) * t) - (hp + (hq - hp) * t)) > tol) return false;
        }
      }
    }
    // 中の格子点
    const [ax, az] = [A[0], A[2]], bx = B[0] - ax, bz = B[2] - az, cx = C[0] - ax, cz = C[2] - az;
    const det = bx * cz - bz * cx;
    if (Math.abs(det) < 1e-6) return true;
    const u = P.map((p) => g.ax * p[0] + g.bx), v = P.map((p) => g.az * p[2] + g.bz);
    const c0 = Math.max(0, Math.ceil(Math.min(...u))), c1 = Math.min(g.cols - 1, Math.floor(Math.max(...u)));
    const r0 = Math.max(0, Math.ceil(Math.min(...v))), r1 = Math.min(g.rows - 1, Math.floor(Math.max(...v)));
    for (let r = r0; r <= r1; r++) {
      const z = (r - g.bz) / g.az - az;
      for (let c = c0; c <= c1; c++) {
        const x = (c - g.bx) / g.ax - ax;
        const l1 = (x * cz - z * cx) / det, l2 = (bx * z - bz * x) / det;
        if (l1 < -1e-9 || l2 < -1e-9 || l1 + l2 > 1 + 1e-9) continue;
        if (Math.abs(g.data[r * g.cols + c] - DATUM - (H[0] + l1 * (H[1] - H[0]) + l2 * (H[2] - H[0]))) > tol) return false;
      }
    }
    return true;
  }

  // 凸多角形 poly（頂点 [x, y, z, ...属性]）を地面の格子の線と対角線で切り分ける。切った各片は地面の 1 枚の三角形の中にある
  split(poly) {
    const g = this.near;
    const ku = (v) => g.ax * v[0] + g.bx, kv = (v) => g.az * v[2] + g.bz, kd = (v) => g.ax * v[0] + g.bx - (g.az * v[2] + g.bz);
    const polys = cutFamily(cutFamily(cutFamily([poly], ku, []), kv, []), kd, []);
    if (!this.cliffCells) return polys;
    // 崖のあるマスの中の切れ端は、崖の線でも切り、どちらの段かの印（side）を付ける（MeshWriter がその段の高さで載せる）
    const cc = this.cliffCells, out = [];
    for (const p of polys) {
      let cx = 0, cz = 0;
      for (const v of p) {
        cx += v[0];
        cz += v[2];
      }
      cx /= p.length;
      cz /= p.length;
      const c = Math.floor(g.ax * cx + g.bx), r = Math.floor(g.az * cz + g.bz);
      if (c < 0 || r < 0 || c >= g.cols - 1 || r >= g.rows - 1 || !cc[r * g.cols + c]) {
        out.push(p);
        continue;
      }
      let parts = [p];
      let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
      for (const v of p) {
        if (v[0] < x0) x0 = v[0];
        if (v[0] > x1) x1 = v[0];
        if (v[2] < z0) z0 = v[2];
        if (v[2] > z1) z1 = v[2];
      }
      const seen = new Set();
      this.cliffGrid.query(x0, z0, x1, z1, (i) => {
        if (seen.has(i)) return;
        seen.add(i);
        const q = this.cliffSegs[i], next = [];
        for (const part of parts) cutByLine(part, q.ax, q.az, q.bx - q.ax, q.bz - q.az, next);
        parts = next;
      });
      const inTin = (cc[r * g.cols + c] & TIN_CELL) > 0;
      if (inTin) {
        const done = new Set();
        this.tinLineGrid.query(x0, z0, x1, z1, (i) => {
          if (done.has(i)) return;
          done.add(i);
          const [ax, az, bx, bz] = this.tinLines[i], next = [];
          for (const part of parts) cutByLine(part, ax, az, bx - ax, bz - az, next);
          parts = next;
        });
      }
      for (const part of parts) {
        let px = 0, pz = 0;
        for (const v of part) {
          px += v[0];
          pz += v[2];
        }
        px /= part.length;
        pz /= part.length;
        const i = r * g.cols + c, u = g.ax * px + g.bx, v = g.az * pz + g.bz, t = inTin ? this.tinAt(px, pz) : null;
        if (t) { // 堤の斜面の平面（マスの四隅の高さで表す）
          const y = (a, b) => (t.p * (c + a - g.bx)) / g.ax + (t.q * (r + b - g.bz)) / g.az + t.r + DATUM;
          part.side = { H: [y(0, 0), y(1, 0), y(0, 1), y(1, 1)], c, r, up: true, s: 0, tin: t.kind };
          out.push(part);
          continue;
        }
        const H = this.pieceAt(i, u, v, px, pz);
        part.side = this.cliffSide(px, pz);
        if (H) {
          // s: 法線をまわりの同じ段の面の傾き（なめらか）から決める。格子点の 2 つの高さと合わない所（段が 3 つ）は、その面の傾き
          const k = part.side > 0 ? 0 : 1, same = !inTin && [i, i + 1, i + g.cols, i + g.cols + 1].every((j, n) => Math.abs((this.cliffLevels.get(j)?.[k] ?? g.data[j]) - H[n]) < 0.35);
          part.side = { H, c, r, up: u - c >= v - r, s: same ? part.side : 0 };
        }
        out.push(part);
      }
    }
    return out;
  }
}

// 平らな世界（今までと同じ。地形のファイルがないとき・単体テスト）
export const FLAT_TERRAIN = {
  flat: true,
  h: () => 0,
  top: () => 0,
  hFar: () => 0,
  inNear: () => false,
  normal: (x, z, out = [0, 1, 0]) => {
    out[0] = 0;
    out[1] = 1;
    out[2] = 0;
    return out;
  },
  grade: () => 0,
  range: () => ({ min: 0, max: 0, p20: 0, mean: 0 }),
  waterLevel: (x, z, area) => -(area?.depth ?? 10),
  setDecks() {},
  deck: () => null,
  decks: [],
};

// 水の上を通れるか（地形があるとき）。y: 自転車の高さ。橋の面の近くにいれば通れる。橋の線の外（水域が橋の端より先まで
// 続く所・橋として描かれていない道路）は、頭の上に橋がなく、地面の近くを走っていれば道路の上は通れる（橋の下の河岸から川へは出られない）
export function waterPass(terrain, x, z, y, onRoad) {
  const d = terrain.deck(x, z, y);
  if (d != null && Math.abs(d + DECK_TOP - y) < 1.5) return true;
  return onRoad(x, z) && terrain.deck(x, z) == null && Math.abs(y - terrain.h(x, z)) < 1.5;
}

// 欄干で止めるか。dHere / dAhead: いまの所・1 m 先の橋の面の高さ（Terrain.deck。橋がなければ null）、S / Sa: その走る面の高さ。
// 橋の上から、橋のない所へ step m 以上落ちるとき、または高さが step m 以上違う隣の橋の面（同じ橋の並んだ車道）へ移るとき
export function deckEdgeBlocked(dHere, dAhead, S, Sa, step = 0.5) {
  if (dHere == null) return false;
  if (dAhead == null) return S - Sa > step;
  return Math.abs(dAhead - dHere) > step && Math.abs(Sa - S) > step;
}

// 自転車（x, z、高さ y）が (ux, uz) へ 1 m 進むとき、橋の横から外へ落ちるか（欄干で止める）。橋の面の端の近く（END m）は、橋から
// 道へ出る所なので止めない（橋の端と道の間に 0.5 m 以上の段が残っている所が 100 か所ほどあり、そこで進めなくなる）
export function offDeck(terrain, x, z, ux, uz, y, S, Sa, END = 2) {
  if (!terrain?.deck || terrain.flat) return false;
  const a = {}, b = {}, here = terrain.deck(x, z, y, a);
  // shut: 端から先も橋面が続く（deckpatch.js のつぎ目。面の先が落ちていれば、そこは橋の縁）
  const end = (h) => !!h.d && !h.patch && ((h.s < END && !h.d.shut?.[0]) || (h.s > h.d.length - END && !h.d.shut?.[1]));
  if (here == null || end(a)) return false;
  const ahead = terrain.deck(x + ux, z + uz, y, b);
  return !end(b) && deckEdgeBlocked(here, ahead, S, Sa);
}

// 走る面の高さ。liftAt(x, z): 一段高い歩道の高さ（地面からの相対、0 か CURB_H）。
// surfaceY(x, z, yHint): 地面＋歩道、または橋の面（yHint より 1.2 m 以上高い橋は無視 = 橋の下）
export function surfaceFns(terrain, liftAt) {
  const top = terrain.top ? (x, z) => terrain.top(x, z) : (x, z) => terrain.h(x, z);
  const under = terrain.under ? (x, z, yHint, flat) => terrain.under(x, z, yHint, flat) : () => null; // 台の下のトンネルの中
  const surfaceY = (x, z, yHint = Infinity) => {
    const u = under(x, z, yHint);
    if (u != null) return u;
    const g = top(x, z) + liftAt(x, z);
    const hit = {}, d = terrain.deck(x, z, yHint, hit);
    return d == null ? g : Math.max(g, d + DECK_TOP + (terrain.liftOf?.(hit, x, z) || 0));
  };
  // 歩道の段を除いた面（勾配・崖の判定に使う）
  const rideY = (x, z, yHint = Infinity) => {
    const u = under(x, z, yHint, true);
    if (u != null) return u;
    const g = top(x, z);
    const d = terrain.deck(x, z, yHint);
    return d == null ? g : Math.max(g, d + DECK_TOP);
  };
  // スタート・ワープの高さ: 水の上なら一番上の橋、陸の上なら地面（橋の下の河岸に置いたとき、上の橋に載せない）。
  // onBridge: 置く道そのものが橋（陸の上の高架・運河や線路を越える橋）なら、陸の上でも一番上の橋の面。'under' なら台の下のトンネルの中
  const spawnY = (x, z, inWater = null, onBridge = false) => {
    if (onBridge === 'under') return surfaceY(x, z, -Infinity);
    return onBridge || inWater?.(x, z) ? surfaceY(x, z) : surfaceY(x, z, terrain.h(x, z) + liftAt(x, z) + 0.3);
  };
  return { surfaceY, rideY, spawnY, heightAt: (x, z) => surfaceY(x, z), groundAt: (x, z, y = Infinity) => surfaceY(x, z, y) };
}
// 道 road に置くときの spawnY の onBridge の値（橋の上・台の下のトンネルの中・ふつうの地面）
export const roadLevel = (road) => (road?.passage ? 'under' : !!road?.bridge);

// ---------------------------------------------------------------- ファイル（public/data/<エリア>-terrain.bin）
// 'TAVT'・ヘッダーの長さ（uint32）・ヘッダー（JSON）・格子ごとの圧縮データ（deflate-raw）。格子は (標高 − offset) / scale の
// uint16（65535 = 値なし）を、左・上・左上から予測した差（平面の予測）にして圧縮する
async function pipe(bytes, stream) {
  const out = new Response(new Blob([bytes]).stream().pipeThrough(stream));
  return new Uint8Array(await out.arrayBuffer());
}

function encodeGrid(g, scale, offset) {
  const { cols, rows, data } = g;
  const q = new Uint16Array(cols * rows);
  for (let i = 0; i < q.length; i++) {
    const v = data[i];
    q[i] = Number.isNaN(v) ? 65535 : Math.min(65534, Math.max(0, Math.round((v - offset) / scale)));
  }
  const res = new Uint16Array(q.length);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const i = r * cols + c;
      const L = c ? q[i - 1] : 0, U = r ? q[i - cols] : 0, UL = c && r ? q[i - cols - 1] : 0;
      res[i] = (q[i] - (L + U - UL)) & 0xffff;
    }
  }
  return new Uint8Array(res.buffer);
}

function decodeGrid(bytes, meta) {
  const { cols, rows, scale, offset } = meta;
  const res = new Uint16Array(bytes.buffer, bytes.byteOffset, cols * rows);
  const q = new Uint16Array(cols * rows);
  const data = new Float32Array(cols * rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const i = r * cols + c;
      const L = c ? q[i - 1] : 0, U = r ? q[i - cols] : 0, UL = c && r ? q[i - cols - 1] : 0;
      q[i] = (res[i] + L + U - UL) & 0xffff;
      data[i] = q[i] === 65535 ? NaN : offset + q[i] * scale;
    }
  }
  return data;
}

const GRID_CODING = { near: [0.02, 100], far: [0.1, 0], level: [0.02, 100] };

// data: { near, far, level（{ lat, lon, dLat, dLon, cols, rows, data: Float32Array（標高 m）} ）, bridges, report }
export async function encodeTerrain(data) {
  const header = { version: TERRAIN_VERSION, datum: DATUM, lattice: LATTICE, grids: {}, bridges: data.bridges || [], quays: data.quays || null, report: data.report || null };
  const blobs = [];
  for (const name of ['near', 'far', 'level']) {
    const g = data[name];
    if (!g) continue;
    const [scale, offset] = GRID_CODING[name];
    const z = await pipe(encodeGrid(g, scale, offset), new CompressionStream('deflate-raw'));
    header.grids[name] = { lat: g.lat, lon: g.lon, dLat: g.dLat, dLon: g.dLon, cols: g.cols, rows: g.rows, scale, offset, bytes: z.length };
    blobs.push(z);
  }
  const hj = new TextEncoder().encode(JSON.stringify(header));
  const total = 8 + hj.length + blobs.reduce((s, b) => s + b.length, 0);
  const out = new Uint8Array(total);
  const dv = new DataView(out.buffer);
  dv.setUint32(0, MAGIC, true);
  dv.setUint32(4, hj.length, true);
  out.set(hj, 8);
  let o = 8 + hj.length;
  for (const b of blobs) {
    out.set(b, o);
    o += b.length;
  }
  return out;
}

export async function decodeTerrain(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (dv.getUint32(0, true) !== MAGIC) throw new Error('地形のファイルの形式が違います');
  const hl = dv.getUint32(4, true);
  const header = JSON.parse(new TextDecoder().decode(bytes.subarray(8, 8 + hl)));
  if (header.version !== TERRAIN_VERSION) throw new Error(`地形のファイルの版が違います（${header.version}）`);
  const out = { bridges: header.bridges || [], quays: header.quays || null, report: header.report };
  let o = 8 + hl;
  for (const name of ['near', 'far', 'level']) {
    const m = header.grids[name];
    if (!m) continue;
    const raw = await pipe(bytes.subarray(o, o + m.bytes), new DecompressionStream('deflate-raw'));
    o += m.bytes;
    out[name] = { lat: m.lat, lon: m.lon, dLat: m.dLat, dLon: m.dLon, cols: m.cols, rows: m.rows, data: decodeGrid(raw, m) };
  }
  return out;
}
