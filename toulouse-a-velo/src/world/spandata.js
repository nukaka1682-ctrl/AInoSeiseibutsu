// 測った橋（ガロンヌ川の近代の橋・カタラン橋・アラージュ橋）の寸法。描くのは spans.js、橋面は decks.js。
//
// 橋脚の位置と橋面の幅は、IGN の LiDAR HD の点群（2024 年ごろ。橋面・橋の下の面・橋脚の笠）から測った。桁の形は写真:
// - Pont Saint-Michel（Freyssinet、1955〜61 年）: 65.2 m の 5 径間。V 字に開いた脚が桁に続く橋脚が 4 つ（Commons の写真。
//   5 本の桁と、脚のあいだのすき間）。橋面の幅 26.3 m
// - Pont Saint-Pierre（1987 年）: 36.9 + 3 × 55 + 36.9 m（fr.wikipedia）。下弦が弧の鋼のトラスと、橋面の両脇に立つ四角い塔
//   （利用者の写真 NCM_0105・0125）。車道 8.8 m、両側に 75 cm 高い 1.5 m の歩道
// - Pont des Catalans（Séjourné、1908 年）: 38.5・42・46・42・38.5 m の 5 つのアーチ。幅 3.25 m の石のアーチを 10 m 離して 2 列に
//   並べ、鉄筋コンクリートの床を両側へ 3 m 張り出す（fr.wikipedia、利用者の写真 NCM_0102・0103）。歩道の内側に一段低い自転車の帯
// - Pont Garigliano・Pont de la Croix de Pierre: 深さ約 2 m の平らな桁。Garigliano の橋脚は 40.5 m おき
// - Pont du Halage de Tounis: 20.5 m おきの石の水切り。橋脚は川の流れに合わせて斜め（上流と下流で 7.5 m ずれる）
import { closestOnSegment } from '../geo.js';

// name・supports: 橋脚の中心 [緯度, 経度]（橋の軸の上）。ends: 橋台の前の面。width: 橋面の幅（欄干の外まで）
export const SPAN_LIST = [
  {
    id: 'saint-michel', name: /^Pont Saint[- ]Michel$/i, form: 'vlegs', width: 26.3,
    supports: [[43.592566, 1.436351], [43.592497, 1.437153], [43.592428, 1.437956], [43.592361, 1.438758]],
    ends: [[43.592634, 1.435549], [43.592296, 1.439561]],
    lift: { tram: 0.15 }, // トラムの帯も歩道とほぼ同じ高さ（車道より 15〜20 cm 高い）
  },
  {
    id: 'saint-pierre', name: /^Pont Saint[- ]Pierre$/i, form: 'warren', width: 13.2,
    supports: [[43.601543, 1.434333], [43.601981, 1.434650], [43.602419, 1.434966], [43.602857, 1.435282]],
    ends: [[43.601244, 1.434117], [43.603153, 1.435496]],
    lift: { walk: 0.78 }, rideIn: 2.0, // 歩道と車道のあいだにも手すり（自転車は歩道に上がれない）
  },
  {
    id: 'catalans', name: /^Pont des Catalans$/i, form: 'twin', width: 22.4,
    supports: [[43.603900, 1.428014], [43.603463, 1.427984], [43.602990, 1.427951], [43.602554, 1.427921]],
    ends: [[43.604276, 1.428040], [43.602178, 1.427895]],
    cycle: 2.05, lift: { cycle: 0.1, walk: 0.22 }, // 縁から 2.05 m が歩道、その内側から車道までが自転車の帯
  },
  {
    id: 'garigliano', name: /^Pont Garigliano$/i, form: 'girder', width: 20.2, depth: 2.2,
    supports: [[43.584201, 1.437211], [43.584176, 1.437711], [43.584150, 1.438212], [43.584125, 1.438714]],
    ends: [[43.584100, 1.439214]],
  },
  {
    id: 'croix-de-pierre', name: /^Pont de la Croix[- ]de[- ]Pierre$/i, form: 'girder', width: 20.7, depth: 1.9,
    supports: [[43.584635, 1.430381], [43.584762, 1.429659]], ends: [],
  },
  {
    id: 'halage', name: /^Pont du Halage de Tounis$/i, form: 'masonry', width: 9.85, skew: 3.75, pier: 3,
    supports: [[43.594179, 1.440623], [43.593995, 1.440646], [43.593812, 1.440669], [43.593626, 1.440693], [43.593440, 1.440716], [43.593256, 1.440739], [43.593070, 1.440762]],
    ends: [],
  },
];

// 折れ線 pts の上で点 p にいちばん近い位置 { s: 始点からの距離, t: 横（左 = offsets の L 側が正）, L: 全長 }。両端の外へは延ばす
export function locateOnLine(pts, [x, z]) {
  let best = null, L = 0;
  const n = pts.length - 1;
  for (let i = 0; i < n; i++) {
    const [ax, az] = pts[i], [bx, bz] = pts[i + 1], l = Math.hypot(bx - ax, bz - az) || 1, ux = (bx - ax) / l, uz = (bz - az) / l;
    const c = closestOnSegment(x, z, ax, az, bx, bz);
    if (!best || c.d2 < best.d2) {
      let s = c.t * l;
      const along = (x - ax) * ux + (z - az) * uz;
      if ((i === 0 && along < 0) || (i === n - 1 && along > l)) s = along;
      best = { d2: c.d2, s: L + s, t: -(x - ax) * uz + (z - az) * ux };
    }
    L += l;
  }
  return { s: best.s, t: best.t, L };
}

// 測った橋の way に span を付ける: { spec, piers: [s…]（way の始点から。s の順）, ends: [s…], extL, extR（線から橋面の左右の縁まで）}。
// 橋脚か橋台が 1 つも way の中に入らない way（同じ名前の続きの橋）には付けない。parse.js の parseOsm から
export function measureSpans(roads, proj) {
  const out = [];
  if (!proj) return out;
  for (const r of roads) {
    const spec = r.bridge && !r.tunnel && r.pts.length >= 2 && SPAN_LIST.find((q) => q.name.test(r.name || ''));
    if (!spec) continue;
    const at = (list) => list.map((p) => locateOnLine(r.pts, proj.project(...p)));
    const P = at(spec.supports), E = at(spec.ends), inside = (q) => q.s > -3 && q.s < q.L + 3 && Math.abs(q.t) < 30, all = [...P, ...E].filter(inside);
    if (!P.some(inside)) continue;
    const t = all.reduce((s, q) => s + q.t, 0) / all.length;
    const order = (list) => list.map((q) => q.s).sort((a, b) => a - b);
    r.span = { spec, piers: order(P), ends: order(E), extL: spec.width / 2 + t, extR: spec.width / 2 - t };
    out.push(r);
  }
  return out;
}
