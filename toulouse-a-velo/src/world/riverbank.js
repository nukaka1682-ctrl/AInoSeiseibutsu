// 川岸の茂み。街の外れのガロンヌ川の岸（ground.js の「自然の岸」）は、航空写真（20 cm）でも写真帖（M09-042・N09-051・N09-115・
// O08-007・K08-008）でも、ポプラ・柳・ヤナギ類の低木が道の際から水面の上まで切れ目なく茂っている。LiDAR で見つけた木は樹冠の
// てっぺんだけなので、そのまま植えると芝生に離れて立つ丸い木になり、川と対岸が丸見えだった。
// - LiDAR の木のうち岸のそばの物（wild）は、葉が根元近くから茂る形にし、水の上に張り出した木も植える（trees.js）
// - 木のあいだと水際を、地面まで葉のある低木で埋める（bankShrubs）
// three.js を使わない（単体テストできる）
import { Grid, closestOnSegment, hash01 } from '../geo.js';
import { COVER } from '../data/cover.js';

const REACH = 36; // 岸の線を探す距離（m）
export const WILD = { land: 18, water: 12 }; // LiDAR の木を川辺の木にする範囲（岸の線から陸へ・水へ。m）
const CELL = 3.1; // 低木の間隔（m）

// 芝や砂利のまま水辺まで開けた岸 [緯度, 経度, 半径 m]
export const OPEN_SHORES = [
  [43.5978, 1.4377, 125], // Prairie des Filtres の北半分（航空写真: 芝が水際まで。木はまばら）
  [43.58948, 1.43272, 13], // Passerelle Robert Poujade の下手の砂利の張り出し（車止めの杭が並ぶ）
];

// edges: 自然の岸の辺 [ax, az, bx, bz, nx, nz（水へ向く向き）]。返す at(x, z): 岸の線からの距離（陸の側が正。REACH m 以内になければ null）
export function wildShore(edges, proj = null, open = OPEN_SHORES) {
  const grid = new Grid(20), clear = proj ? open.map(([la, lo, r]) => [...proj.project(la, lo), r * r]) : [];
  edges.forEach((e, i) => grid.insertSegment(e[0], e[1], e[2], e[3], i));
  const find = (x, z, reach = REACH) => {
    let best = null, seg = null, d2 = reach * reach;
    grid.queryPoint(x, z, reach, (i) => {
      const e = edges[i], c = closestOnSegment(x, z, e[0], e[1], e[2], e[3]);
      if (c.d2 > d2 + 1e-6) return;
      // 角（2 本の辺から同じ距離）では、正面に近い辺で陸か水かを決める
      const f = -((x - c.x) * e[4] + (z - c.z) * e[5]);
      if (c.d2 > d2 - 1e-6 && best != null && Math.abs(f) <= Math.abs(best)) return;
      d2 = Math.min(d2, c.d2);
      best = f;
      seg = { x: c.x, z: c.z, nx: e[4], nz: e[5] };
    });
    return best == null ? null : { ...seg, d: Math.sign(best || 1) * Math.sqrt(d2) };
  };
  const at = (x, z, reach) => find(x, z, reach)?.d ?? null;
  return { edges, at, find, isOpen: (x, z) => clear.some(([cx, cz, r2]) => (x - cx) ** 2 + (z - cz) ** 2 < r2) };
}

// 植物の茂る所か: 自然の岸の線から陸へ land m まで、または堤（dykeAt: dykedata.js の dykeLocator）の足元から川まで
export function wildTest(shore, dykeAt = null, land = 8) {
  return (x, z) => {
    const m = dykeAt?.(x, z);
    if (m && m.out < 1) return m.d < -m.run - 0.05 && !shore.isOpen(x, z);
    const d = shore.at(x, z, Math.max(land, WILD.water));
    return d != null && d < land && !shore.isOpen(x, z);
  };
}

// なめらかな乱数（0〜1）。茂みの高さを 10〜20 m の波でゆらす
function noise(x, z) {
  const i = Math.floor(x), j = Math.floor(z), u = x - i, v = z - j, h = (a, b) => hash01((Math.imul(a, 73856093) ^ Math.imul(b, 19349663)) | 0, 3);
  const s = u * u * (3 - 2 * u), t = v * v * (3 - 2 * v);
  return (h(i, j) * (1 - s) + h(i + 1, j) * s) * (1 - t) + (h(i, j + 1) * (1 - s) + h(i + 1, j + 1) * s) * t;
}

// 茂みの低木: { x, z, h, r, shrub: true }。岸の線の 1.4 m 水の側（土手の斜面）から陸へ 9 m（堤の下は足元の道まで）に、CELL m おきに
export function bankShrubs(shore, dykeAt = null, { land = 9, foot = 34 } = {}) {
  const out = [], seen = new Set();
  for (const e of shore.edges) {
    const m0 = dykeAt?.((e[0] + e[2]) / 2 - e[4] * 2, (e[1] + e[3]) / 2 - e[5] * 2), R = m0 && m0.out < 1 && m0.d < 0 ? foot : land;
    const i0 = Math.floor((Math.min(e[0], e[2]) - R) / CELL), i1 = Math.floor((Math.max(e[0], e[2]) + R) / CELL);
    const j0 = Math.floor((Math.min(e[1], e[3]) - R) / CELL), j1 = Math.floor((Math.max(e[1], e[3]) + R) / CELL);
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
      const key = i * 65536 + j;
      if (seen.has(key)) continue;
      const seed = (Math.imul(i, 73856093) ^ Math.imul(j, 19349663)) | 0;
      const x = (i + 0.12 + hash01(seed, 11) * 0.76) * CELL, z = (j + 0.12 + hash01(seed, 12) * 0.76) * CELL;
      const c = shore.find(x, z, R + 1);
      if (!c) continue;
      const { d } = c;
      seen.add(key);
      const m = dykeAt?.(x, z), below = !!m && m.out < 1 && m.d < 0;
      if (d < -1.4 || d > (below ? foot : land) || shore.isOpen(x, z)) continue;
      const edge = below ? -m.run - 0.3 - m.dyke.foot.w - m.d : Infinity; // 足元の道の縁からの距離
      if (edge < 1.2) continue;
      if (hash01(seed, 13) > (d < 6 ? 0.94 : below ? 0.72 : 0.55)) continue;
      const k = noise(x / 13, z / 13);
      let h = 1.3 + k * 3 + hash01(seed, 14) * 0.9;
      if (hash01(seed, 15) < 0.07) h += 2.5 + hash01(seed, 16) * 2.5; // ところどころに若い木
      h = Math.min(h, 1.4 + edge * 0.8); // 道の際は低く
      const r = Math.max(1.3, Math.min(0.6 * h + 0.6, 3.2));
      if (edge < r * 0.75) continue;
      // 土手の斜面（岸の線より水の側）の低木は、岸の線の上の高さから 1 m につき 0.6 m 下げて立てる（川床の高さではなく）
      out.push({ x, z, h, r, shrub: true, ...(d < 0 ? { gx: c.x - c.nx * 0.4, gz: c.z - c.nz * 0.4, dy: d * 0.6 } : {}) });
    }
  }
  return out;
}

// 1 つのタイル（街全体）の木の一覧 points に、川岸の木と茂みを足す。bank: ground.js が土手に置いた木（LiDAR の木のない岸の代わり。
// LiDAR の川辺の木から 6 m 以内には置かない）、shrubs: bankShrubs の低木。free(x, z): 置ける所（建物の中・橋の下・範囲の外でない）、
// roadGap(x, z): 道の縁までの距離、groundH(x, z): 地面の高さ
export function addThicket(points, { bank = [], shrubs = [], free = () => true, roadGap = () => Infinity, groundH = () => 0 } = {}) {
  const grid = new Grid(8), out = points.slice();
  for (const p of points) if (p.wild) grid.insertPoint(p.x, p.z, p);
  for (const t of bank) {
    let near = false;
    grid.queryPoint(t.x, t.z, 6, (p) => (near ||= Math.hypot(p.x - t.x, p.z - t.z) < 6));
    if (!near && free(t.x, t.z) && roadGap(t.x, t.z) > 0.8) out.push({ ...t, wild: true });
  }
  for (const t of shrubs) {
    if (!free(t.x, t.z) || roadGap(t.x, t.z) < Math.max(0.9, t.r * 0.75)) continue;
    const { gx, gz, dy, ...q } = t;
    out.push({ ...q, abs: true, y: gx == null ? groundH(t.x, t.z) : groundH(gx, gz) + dy });
  }
  return out;
}

// 地面の覆い（data/cover.js の格子）: 茂みの下は木の下の地面に、道の際 1.6 m は草に。赤外線写真の影や地籍の外の「公道」のため、
// 堤と川のあいだに灰色のアスファルトや茶色い土の四角い継ぎはぎが出ていた。返り値: 塗った格子の数
export function wildGround(grid, rect, shore, dykeAt = null, roads = [], { land = 8, foot = 34 } = {}) {
  const { cols, rows, data } = grid, sx = (rect.maxX - rect.minX) / cols, sz = (rect.maxZ - rect.minZ) / rows;
  const each = (ax, az, bx, bz, R, fn) => {
    if (Math.max(ax, bx) + R < rect.minX || Math.min(ax, bx) - R > rect.maxX || Math.max(az, bz) + R < rect.minZ || Math.min(az, bz) - R > rect.maxZ) return;
    const c0 = Math.max(0, Math.floor((Math.min(ax, bx) - R - rect.minX) / sx)), c1 = Math.min(cols - 1, Math.floor((Math.max(ax, bx) + R - rect.minX) / sx));
    const r0 = Math.max(0, Math.floor((Math.min(az, bz) - R - rect.minZ) / sz)), r1 = Math.min(rows - 1, Math.floor((Math.max(az, bz) + R - rect.minZ) / sz));
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) fn(r * cols + c, rect.minX + (c + 0.5) * sx, rect.minZ + (r + 0.5) * sz);
  };
  const zone = new Uint8Array(data.length), wild = wildTest(shore, dykeAt, land);
  let n = 0;
  for (const [ax, az, bx, bz] of shore.edges) {
    const m = dykeAt?.((ax + bx) / 2, (az + bz) / 2);
    each(ax, az, bx, bz, m && m.out < 1 ? foot : land, (i, x, z) => {
      if (zone[i]) return;
      zone[i] = 1;
      if (wild(x, z)) zone[i] = 2;
    });
  }
  if (!zone.includes(2)) return 0;
  for (const r of roads) {
    if (r.tunnel || r.bridge || !r.pts || r.pts.length < 2) continue;
    const h = (r.width || 3) / 2 + 1.6;
    for (let k = 0; k + 1 < r.pts.length; k++) {
      const [ax, az] = r.pts[k], [bx, bz] = r.pts[k + 1];
      each(ax, az, bx, bz, h, (i, x, z) => {
        if (zone[i] === 2 && closestOnSegment(x, z, ax, az, bx, bz).d2 < h * h) zone[i] = 3; // 道とその際
      });
    }
  }
  for (let i = 0; i < data.length; i++) {
    if (zone[i] < 2) continue;
    data[i] = zone[i] === 3 ? COVER.lawn : COVER.trees;
    n++;
  }
  return n;
}

// LiDAR の木のうち、自然の岸のそばの物に wild の印を付ける。水の上の木（樹冠が張り出す・水の中に立つ柳）は水面の高さに立てる。
// roadGap(x, z): 道の縁までの距離（m）。道の上に張り出す木は、下枝を道の上 3 m より高くする
export function markWild(points, shore, { dykeAt = null, inWater = () => false, waterY = () => 0, roadGap = () => Infinity } = {}) {
  if (!shore?.edges.length) return points;
  return points.map((p) => {
    if (p.x == null || !(p.h > 0)) return p;
    const m = dykeAt?.(p.x, p.z), below = !!m && m.out < 1 && m.d < -m.run;
    if (m && m.out < 1 && !below) return p; // 堤の上の並木
    const d = shore.at(p.x, p.z);
    if (d == null || d < -WILD.water || (d > WILD.land && !below)) return p;
    const wet = inWater(p.x, p.z), gap = roadGap(p.x, p.z);
    return { ...p, wild: true, ...(wet ? { abs: true, y: waterY(p.x, p.z) } : {}), ...(gap < p.r ? { low: 3 } : {}) };
  });
}
