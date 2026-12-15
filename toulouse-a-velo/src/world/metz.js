// Rue de Metz の東半分（Place Esquirol の東から Rue Croix-Baragnon の先まで）は 2025〜2026 年に作り直された。
// 写真帖 K11-187〜223・K12-302〜310（Toulouse Métropole、2026-06-17。カメラは西向き）と航空写真:
//   - 壁から壁まで段差のない、淡いばら色がかったベージュの石の舗装（車道も同じ石。白線・横断歩道・縁石はない）
//   - 北側の家並みから約 3 m の所に、幅約 3 m の植え込み（低木と草）が 10 m 余りずつ途切れながら続き、若い木が立つ
//   - 路上駐車はない（配達の車が止まるだけ）
// 以前は車道のアスファルトと赤茶の歩道、路上駐車の並ぶ通りだった
import { closestOnSegment, hash01 } from '../geo.js';

// 作り直した区間（中点がこの箱 [南, 西, 北, 東] に入る Rue de Metz の way）。parse.js の NO_PARKING も使う
export const METZ_REDONE = { name: /^Rue de Metz$/i, box: [43.6000, 1.4452, 43.6012, 1.4508] };
// 植え込み: 経度 from〜to、道の中心線から北へ off m、半幅 half m。BED m の植え込みと GAP m のすき間を繰り返す
const BEDS = { from: 1.4472, to: 1.4507, off: 4.7, half: 1.4, bed: 12, gap: 4 };

const inBox = (la, lo, b) => la > b[0] && lo > b[1] && la < b[2] && lo < b[3];

// 植え込みの中心線（ローカル座標の折れ線）の一覧と半幅。道の一覧ごとに一度だけ計算する（タイルごとに呼ばれる）
const cache = new WeakMap();
export function metzBeds(roads, proj) {
  if (!proj) return null;
  if (!cache.has(roads)) cache.set(roads, computeBeds(roads, proj));
  return cache.get(roads);
}

function computeBeds(roads, proj) {
  const ways = roads.filter((r) => METZ_REDONE.name.test(r.name || '') && r.pts.length >= 2 && !r.bridge && !r.tunnel && (() => {
    const m = r.pts[r.pts.length >> 1], [la, lo] = proj.unproject(m[0], m[1]);
    return inBox(la, lo, METZ_REDONE.box);
  })());
  if (!ways.length) return null;
  const [x0] = proj.project(43.6005, BEDS.from), [x1] = proj.project(43.6005, BEDS.to);
  const north = proj.project(43.6015, 1.448)[1] < proj.project(43.6005, 1.448)[1] ? -1 : 1; // 北へ向かう z の符号
  // 脇の道（同じ通りでない道）の中心線に近い所には植え込みを置かない（交差点・出入口）
  const [wx, nz0] = proj.project(METZ_REDONE.box[2], METZ_REDONE.box[1]), [ex, sz0] = proj.project(METZ_REDONE.box[0], METZ_REDONE.box[3]);
  const near = (p) => p[0] > Math.min(wx, ex) - 30 && p[0] < Math.max(wx, ex) + 30 && p[1] > Math.min(nz0, sz0) - 30 && p[1] < Math.max(nz0, sz0) + 30;
  const others = roads.filter((r) => !METZ_REDONE.name.test(r.name || '') && r.pts.length >= 2 && !r.tunnel && r.pts.some(near));
  const nearOther = (x, z, d) => others.some((r) => r.pts.some((p, i) => i + 1 < r.pts.length && closestOnSegment(x, z, p[0], p[1], r.pts[i + 1][0], r.pts[i + 1][1]).d2 < d * d));
  // 中心線を北へずらした折れ線（way ごと）
  const shifted = ways.map((r) => r.pts.map((p, i) => {
    const a = r.pts[Math.max(0, i - 1)], b = r.pts[Math.min(r.pts.length - 1, i + 1)];
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    let nx = -(b[1] - a[1]) / L, nz = (b[0] - a[0]) / L;
    if (nz * north < 0) { nx = -nx; nz = -nz; }
    return [p[0] + nx * BEDS.off, p[1] + nz * BEDS.off];
  }));
  // x の区間 [a, b] の部分（ずらした折れ線を x で切る。通りはほぼ東西）
  const cut = (a, b) => {
    const out = [];
    for (const pl of shifted) {
      const seg = [];
      for (let i = 0; i + 1 < pl.length; i++) {
        let p = pl[i], q = pl[i + 1];
        if (p[0] > q[0]) [p, q] = [q, p];
        const lo = Math.max(a, p[0]), hi = Math.min(b, q[0]);
        if (hi - lo < 0.3) continue;
        const at = (x) => [x, p[1] + ((q[1] - p[1]) * (x - p[0])) / (q[0] - p[0] || 1)];
        seg.push(at(lo), at(hi));
      }
      if (seg.length) out.push(seg.sort((u, v) => u[0] - v[0]).filter((s, k, arr) => k === 0 || Math.hypot(s[0] - arr[k - 1][0], s[1] - arr[k - 1][1]) > 0.05));
    }
    return out;
  };
  const beds = [];
  const step = BEDS.bed + BEDS.gap;
  for (let a = Math.min(x0, x1); a + 3 < Math.max(x0, x1); a += step) {
    const b = Math.min(a + BEDS.bed, Math.max(x0, x1));
    for (const pl of cut(a, b)) {
      const m = pl[pl.length >> 1];
      if (pl.length < 2 || nearOther(m[0], m[1], 7) || nearOther(pl[0][0], pl[0][1], 5) || nearOther(pl[pl.length - 1][0], pl[pl.length - 1][1], 5)) continue;
      beds.push(pl);
    }
  }
  return beds.length ? { beds, half: BEDS.half } : null;
}

// 植え込みの低木（約 1.1 m ごと、左右に互い違い）と若い木（約 8 m ごと、真ん中）。[x, z, 番号] の一覧
export function bedPlants(beds, half, inB = () => true) {
  const shrubs = [], young = [];
  for (const line of beds) {
    let acc = 0, next = 0.6, nextTree = 2.5;
    for (let i = 0; i + 1 < line.length; i++) {
      const p = line[i], q = line[i + 1], L = Math.hypot(q[0] - p[0], q[1] - p[1]);
      if (L < 1e-6) continue;
      const ux = (q[0] - p[0]) / L, uz = (q[1] - p[1]) / L;
      for (; next < acc + L; next += 1.1) {
        const k = Math.round(p[0] * 7 + next * 13), off = (Math.round(next / 1.1) % 2 ? 1 : -1) * half * (0.2 + hash01(k, 71) * 0.5);
        const x = p[0] + ux * (next - acc) - uz * off, z = p[1] + uz * (next - acc) + ux * off;
        if (inB(x, z)) shrubs.push([x, z, k]);
      }
      for (; nextTree < acc + L; nextTree += 7 + hash01(Math.round(p[0] + nextTree), 72) * 2) {
        const x = p[0] + ux * (nextTree - acc), z = p[1] + uz * (nextTree - acc);
        if (inB(x, z)) young.push([x, z, Math.round(x * 3 + z * 5)]);
      }
      acc += L;
    }
  }
  return { shrubs, young };
}
