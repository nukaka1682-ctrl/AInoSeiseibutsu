// 大通りの高い台の下をくぐる車道のトンネル（Pont des Catalans の両岸）と、台の脇の階段の寸法。描くのは underpass.js、
// 台の壁は quays.js の MANUAL_QUAYS（sejourne-*・fitte-*）。three.js を使わない（単体テストできる）。
//
// 本物（LiDAR の点群・航空写真・写真帖 J08-219〜221・J08-307・J08-425・K08-094・095・313〜315）: 橋のたもとの大通りは、両側が
// 高さ 5〜6 m のレンガの壁の、幅 30 m の台の上を平らに進み、その下を川沿いの道がコンクリートの箱のトンネルでくぐる。
// 5 m の地形モデルではトンネルの所が台を横切る溝になっていて、大通りが溝へ 5 m 落ち込み、地図の短い橋が低く架かっていた。
//
// ゲームでは、溝を台の高さまで埋めて（quays.js）大通りの橋をふつうの道に戻し、くぐる道の台の下の部分を「地面の下の道」
// （tunnel と passage。地面には描かない）にする。走る面の高さは terrain.js の under() が返す
import { DATUM } from './terrain.js';

// nw・sw・ne・se: トンネルの内側の壁の端 [緯度, 経度]（w: 西の口、e: 東の口、n: 北の壁、s: 南の壁）。floor・ceil: 車道と天井の標高
// [西の口, 東の口]。strips: 南の壁（0）から北の壁（1）までの帯 [始まり, 終わり, 種類, 車道からの高さ 西, 東]
// 種類: road 車道、walk 歩道、path 一段高い歩行者の通路（車道との境は壁と手すり）。ribs: 南の壁が縦の溝の付いた板、dash: 真ん中の破線、
// guard: 南の歩道の縁の車止めと X の柵
export const UNDERPASSES = [
  {
    id: 'sejourne', // Avenue Paul Séjourné の下の Avenue de l'Ancien Vélodrome（右岸）
    nw: [43.604675, 1.427886], sw: [43.604585, 1.42788], ne: [43.604668, 1.428263], se: [43.604572, 1.428256],
    floor: [134.0, 134.2], ceil: [138.6, 138.65],
    strips: [[0, 0.225, 'walk', 0.13, 0.13], [0.225, 0.965, 'road', 0, 0], [0.965, 1, 'walk', 0.13, 0.13]],
    dash: true, guard: true, // 写真帖 J08-307: 南の歩道だけ広く、縁に車止めと X の柵。北の壁の下は細い縁石
  },
  {
    id: 'fitte', // Allées Charles de Fitte の下の Rue Robert Champeaux（左岸。一方通行の 1 車線と、北の側に 2 m 高い歩行者の通路）
    nw: [43.60197, 1.42769], sw: [43.60187, 1.427707], ne: [43.60181, 1.428115], se: [43.601684, 1.4282],
    floor: [134.6, 133.1], ceil: [139.25, 138.1],
    strips: [[0, 0.1, 'walk', 0.13, 0.13], [0.1, 0.585, 'road', 0, 0], [0.585, 1, 'path', 2.0, 2.3]],
    ribs: true,
  },
];

// 台の脇の外階段（点群の段の斜面・航空写真・写真帖 J08-425）。a: 下の端、b: 上の端 [緯度, 経度]（階段の真ん中の線）、y: 標高 [下, 上]
// wall: 台の壁の側（上る向きの左が 1、右が −1）
export const PASSAGE_STAIRS = [
  { a: [43.604503, 1.427862], b: [43.604416, 1.427859], y: [135.4, 140.8], width: 1.5, wall: 1 }, // 右岸 西
  { a: [43.604497, 1.42825], b: [43.604403, 1.428249], y: [134.8, 140.75], width: 1.5, wall: -1 }, // 右岸 東
  { a: [43.602013, 1.427687], b: [43.602071, 1.427687], y: [137.2, 140.85], width: 1.6, wall: -1 }, // 左岸 西
  { a: [43.601972, 1.428092], b: [43.602085, 1.428094], y: [136.8, 140.85], width: 1.5, wall: 1 }, // 左岸 東
];

const lerp = (a, b, t) => a + (b - a) * t;

// ローカル座標にする: { id, sw, se, nw, ne: [x, z], floor・ceil: [y, y], strips, ribs, u: 西から東への向き, len, box }
export function projectUnderpasses(proj, list = UNDERPASSES) {
  return list.map((q) => {
    const [sw, se, nw, ne] = [q.sw, q.se, q.nw, q.ne].map((ll) => proj.project(...ll));
    const dx = se[0] - sw[0] + ne[0] - nw[0], dz = se[1] - sw[1] + ne[1] - nw[1], l = Math.hypot(dx, dz) || 1, P = [sw, se, nw, ne];
    return {
      ...q, sw, se, nw, ne, floor: q.floor.map((h) => h - DATUM), ceil: q.ceil.map((h) => h - DATUM), u: [dx / l, dz / l], len: l / 2,
      box: [Math.min(...P.map((p) => p[0])), Math.min(...P.map((p) => p[1])), Math.max(...P.map((p) => p[0])), Math.max(...P.map((p) => p[1]))],
    };
  });
}

// トンネルの中の位置（p: 西の口 0 〜 東の口 1、f: 南の壁 0 〜 北の壁 1）の点 [x, z]
export const passagePoint = (U, p, f) => [0, 1].map((k) => lerp(lerp(U.sw[k], U.se[k], p), lerp(U.nw[k], U.ne[k], p), f));

// 点 (x, z) の { p, f }（四角形の外の点も、辺を延ばした位置。遠すぎれば null）
export function locatePassage(U, x, z, margin = 30) {
  const [x0, z0, x1, z1] = U.box;
  if (x < x0 - margin || x > x1 + margin || z < z0 - margin || z > z1 + margin) return null;
  let p = 0.5, f = 0.5;
  for (let i = 0; i < 12; i++) { // 双線形の逆（ニュートン法。平行四辺形に近いので数回で決まる）
    const q = passagePoint(U, p, f), ex = x - q[0], ez = z - q[1];
    if (Math.abs(ex) + Math.abs(ez) < 1e-5) break;
    const a = passagePoint(U, p + 0.5, f), b = passagePoint(U, p - 0.5, f), c = passagePoint(U, p, f + 0.5), d = passagePoint(U, p, f - 0.5);
    const ax = a[0] - b[0], az = a[1] - b[1], bx = c[0] - d[0], bz = c[1] - d[1], det = ax * bz - az * bx;
    if (Math.abs(det) < 1e-6) return null;
    p += (ex * bz - ez * bx) / det;
    f += (ez * ax - ex * az) / det;
    if (Math.abs(p) > 20 || Math.abs(f) > 20) return null;
  }
  return { p, f };
}

export const inPassage = (q, e = 0) => !!q && q.p >= -e && q.p <= 1 + e && q.f >= -e && q.f <= 1 + e;

// 位置 { p, f } の帯と走る面の高さ y。flat: 歩道の低い段（0.3 m 未満）は数えない
export const passageStrip = (U, f) => U.strips.find(([a, b]) => f >= a && f <= b) || (f < 0.5 ? U.strips[0] : U.strips[U.strips.length - 1]);
export function passageFloor(U, { p, f }, flat = false) {
  const t = Math.min(1, Math.max(0, p)), [, , , h0, h1] = passageStrip(U, f), h = lerp(h0, h1, t);
  return lerp(U.floor[0], U.floor[1], t) + (flat && h < 0.3 ? 0 : h);
}
// 種類 kind の帯の真ん中の f（その帯がなければ車道の帯）
export const stripCentre = (U, kind) => {
  const s = U.strips.find((q) => q[2] === kind) || U.strips.find((q) => q[2] === 'road');
  return (s[0] + s[1]) / 2;
};

const CARS = /^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|service)/;
const segCross = (ax, az, bx, bz, cx, cz, dx, dz) => {
  const rx = bx - ax, rz = bz - az, sx = dx - cx, sz = dz - cz, den = rx * sz - rz * sx;
  if (Math.abs(den) < 1e-9) return null;
  const t = ((cx - ax) * sz - (cz - az) * sx) / den, w = ((cx - ax) * rz - (cz - az) * rx) / den;
  return t > 1e-6 && t < 1 - 1e-6 && w > -0.08 && w < 1.08 ? { t, w } : null;
};

// 道路をトンネルに合わせて直す（parse.js の parseOsm から。roads をその場で書き換える）:
// - トンネルの上を渡る短い橋（bridge）は、台の上のふつうの道に戻す（over: トンネルの id）
// - くぐる道は 2 つの口で切り、台の下の部分を tunnel・passage（トンネルの id）の道にする。点は車道（歩行者の道は通路）の帯の
//   真ん中へ寄せる（口の点は両側の道で同じ点）
// - 台の脇の階段（PASSAGE_STAIRS）は形を作って描くので、同じ所の地図の階段の線は消す
// 返り値: { over, under, stairs } 直した本数
export function applyUnderpasses(roads, proj) {
  const out = { over: 0, under: 0, stairs: 0 };
  if (!proj) return out;
  for (const U of projectUnderpasses(proj)) {
    const mouths = [['w', U.sw, U.nw, 0], ['e', U.se, U.ne, 1]];
    for (let i = roads.length - 1; i >= 0; i--) {
      const r = roads[i];
      if (r.tunnel || !r.pts || r.pts.length < 2) continue;
      const [x0, z0, x1, z1] = U.box;
      if (r.pts.every((p) => p[0] < x0 - 1) || r.pts.every((p) => p[0] > x1 + 1) || r.pts.every((p) => p[1] < z0 - 1) || r.pts.every((p) => p[1] > z1 + 1)) continue;
      if (r.bridge) {
        const a = r.pts[0], b = r.pts[r.pts.length - 1], q = locatePassage(U, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 60 && inPassage(q, 0.15)) {
          r.bridge = false;
          r.layer = 0;
          r.over = U.id;
          out.over++;
        }
        continue;
      }
      // 口の線で切った点の列。in: その点から次の点までがトンネルの中
      const kind = CARS.test(r.type) ? 'road' : 'path', fc = stripCentre(U, kind), P = [];
      r.pts.forEach((a, k) => {
        P.push({ x: a[0], z: a[1], id: r.nodeIds?.[k] });
        const b = r.pts[k + 1];
        if (!b) return;
        mouths.map(([m, s, n, p]) => ({ m, p, c: segCross(a[0], a[1], b[0], b[1], s[0], s[1], n[0], n[1]) })).filter((q) => q.c).sort((q, w) => q.c.t - w.c.t).forEach(({ m, p }) => {
          const [x, z] = passagePoint(U, p, fc);
          P.push({ x, z, id: `u_${U.id}_${m}_${kind}`, mouth: true });
        });
      });
      let any = false;
      for (let k = 0; k + 1 < P.length; k++) {
        const a = P[k], b = P[k + 1], L = Math.hypot(b.x - a.x, b.z - a.z);
        const along = L > 1e-6 ? Math.abs(((b.x - a.x) * U.u[0] + (b.z - a.z) * U.u[1]) / L) : 0;
        a.in = L > 0.05 && along > 0.8 && inPassage(locatePassage(U, (a.x + b.x) / 2, (a.z + b.z) / 2), 0.02);
        any ||= a.in;
      }
      if (!any) continue;
      P.forEach((q, k) => { // 中の点は帯の真ん中へ
        if (q.mouth || !(q.in || P[k - 1]?.in)) return;
        const w = locatePassage(U, q.x, q.z);
        [q.x, q.z] = passagePoint(U, Math.min(1, Math.max(0, w.p)), fc);
      });
      const runs = [];
      for (let k = 0; k + 1 < P.length;) {
        let j = k;
        while (j + 2 < P.length && !!P[j + 1].in === !!P[k].in) j++;
        runs.push([k, j + 1, !!P[k].in]);
        k = j + 1;
      }
      const s = U.strips.find((q) => q[2] === kind) || U.strips.find((q) => q[2] === 'road'), wide = (s[1] - s[0]) * Math.hypot(U.nw[0] - U.sw[0], U.nw[1] - U.sw[1]);
      const parts = runs.map(([a, b, under], n) => {
        const t = { ...r, id: n ? `${r.id}_u${n}` : r.id, pts: P.slice(a, b + 1).map((q) => [q.x, q.z]) };
        if (r.nodeIds) t.nodeIds = P.slice(a, b + 1).map((q) => q.id);
        if (under) Object.assign(t, { tunnel: true, passage: U.id, layer: 0, width: Math.min(r.width || 3, wide) });
        return t;
      }).filter((t) => t.pts.some((p) => Math.hypot(p[0] - t.pts[0][0], p[1] - t.pts[0][1]) > 0.02));
      roads.splice(i, 1, ...parts);
      out.under += parts.filter((t) => t.passage).length;
    }
  }
  const stairs = PASSAGE_STAIRS.map((s) => [proj.project(...s.a), proj.project(...s.b)]);
  for (let i = roads.length - 1; i >= 0; i--) {
    const r = roads[i];
    if (r.type !== 'steps' || r.bridge || r.tunnel) continue;
    const a = r.pts[0], b = r.pts[r.pts.length - 1], mx = (a[0] + b[0]) / 2, mz = (a[1] + b[1]) / 2;
    if (!stairs.some(([p, q]) => Math.hypot(mx - (p[0] + q[0]) / 2, mz - (p[1] + q[1]) / 2) < 6)) continue;
    roads.splice(i, 1);
    out.stairs++;
  }
  return out;
}
