// 地形の格子の手直し（読み込んだあと、地面・道路・橋を作る前に 1 回だけ）と、橋の縦断面の整理。three.js を使わない（単体テストできる）。
// - conditionRoads: 車道の縦断面で格子をならす（5 m の格子のなまりで岸壁・切り通しの斜面に車道が載ってうねったり、
//   川側へ傾いたりしないように。水の上の区間は両岸の高さを結ぶ）
// - sharpenQuays: 旧市街のまわりの岸壁（上の河岸と下の遊歩道の段差）を、なまった斜面から 1 マスの段差に戻し、
//   垂直のレンガの壁を立てる線（walls）を返す（水辺から near m 以内、低い側が水面 + lowAbove m 以下、車道の上は触らない。
//   遊歩道へ下りる歩道・自転車道の坂と階段は残し、車道でない道を横切る壁は作らない。斜面に沿って走る遊歩道は下の段にする）
// - extendHeights: 測った範囲の外（遠くの地面の格子の NaN）を、縁の高さから地方の平均へゆるやかに移る丘で埋める
// - despike: 格子の 1 点だけの穴・とげ（測りの外れ）を近くの中央値に戻す
// - cleanProfile / fitDeckEnds: 測った橋の縦断面の外れ値を捨て、両端を取り付ける道路の高さに合わせる
import { CAR_ROADS } from './parse.js';
import { closestOnSegment, Grid, hash01 } from '../geo.js';

const smooth01 = (t) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));

// 格子点 (c, r) のローカル座標
const nodeX = (g, c) => (c - g.bx) / g.ax;
const nodeZ = (g, r) => (r - g.bz) / g.az;

// 道の中心線を step m 以下ごとに区切った点 [{ x, z, s }]
function samplePolyline(pts, step) {
  const out = [{ x: pts[0][0], z: pts[0][1], s: 0 }];
  let s = 0;
  for (let i = 0; i + 1 < pts.length; i++) {
    const [ax, az] = pts[i], [bx, bz] = pts[i + 1];
    const L = Math.hypot(bx - ax, bz - az);
    if (L < 1e-6) continue;
    const n = Math.max(1, Math.ceil(L / step));
    for (let k = 1; k <= n; k++) out.push({ x: ax + ((bx - ax) * k) / n, z: az + ((bz - az) * k) / n, s: s + (L * k) / n });
    s += L;
  }
  return out;
}

// 擁壁の線 segs を越えるかの判定（conditionRoads の barrier）: (k, x, z, px, pz) => 格子点 k = (x, z) から道の点 (px, pz) へ
// 線を横切るか。線から reach m より遠い格子点は調べない。線がなければ null
function barrierTest(g, segs, reach) {
  if (!segs || !segs.length) return null;
  const grid = new Grid(10), near = new Uint8Array(g.cols * g.rows);
  segs.forEach((q, i) => {
    grid.insertSegment(q.ax, q.az, q.bx, q.bz, i);
    const c0 = Math.max(0, Math.floor(g.ax * (Math.min(q.ax, q.bx) - reach) + g.bx)), c1 = Math.min(g.cols - 1, Math.ceil(g.ax * (Math.max(q.ax, q.bx) + reach) + g.bx));
    const r0 = Math.max(0, Math.floor(g.az * (Math.min(q.az, q.bz) - reach) + g.bz)), r1 = Math.min(g.rows - 1, Math.ceil(g.az * (Math.max(q.az, q.bz) + reach) + g.bz));
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) near[r * g.cols + c] = 1;
  });
  return (k, x, z, px, pz) => {
    if (!near[k]) return false;
    let hit = false;
    grid.query(Math.min(x, px), Math.min(z, pz), Math.max(x, px), Math.max(z, pz), (i) => {
      if (!hit && segmentsCross(x, z, px, pz, segs[i].ax, segs[i].az, segs[i].bx, segs[i].bz)) hit = true;
    });
    return hit;
  };
}

// 道の縦断面で地面の格子をならす。roads: 道路（parse.js）、inWater(x, z): 水の上か。
// 中心線を 5 m ごとに測り、水の上の点は両岸の点の高さを結び、前後 ±window m の三角の重みでならす。
// 3 回に分けて格子に書く（あとの回が優先）:
//  1. 小道（自転車道・歩行者の通り・歩道・小道・生活道路・サービス道路。階段は除く）: 道の縁から pathShoulder m までの
//     格子点を、いちばん近い小道の高さに、そこから pathFringe m かけて元の地面に戻す（利用者の指摘: 道がぼこぼこ。
//     車道だけをならしていたので、自転車道や河岸の遊歩道は 5 m の格子の地面の凸凹・横の傾きのままだった）
//  2. 車道の路肩: 車道の縁から shoulder m までの格子点を、いちばん近い車道の高さに（その先 fringe m かけて元の地面へ）。
//     車道の面にかかる格子の三角形の頂点がすべて車道の高さになるので、車道が横に傾かない。小道の芯の上は小道を優先
//  3. 車道の芯: 幅の半分 + 1 m までの格子点を車道の高さに（重なる道は重みで平均）
// barrier: [{ ax, az, bx, bz }] 擁壁・岸壁の線。格子点と道（いちばん近い点）の間にこの線があれば、その道の高さを格子点に広げない
// （盛り土の斜路の路肩が壁の外の地面まで持ち上げて、壁の外に灰色の丘ができていた。Rue du Pont Saint-Pierre）
// hold: 格子点ごとの重み（0〜1。railbridges.js の railHold）。車道の芯の外へ道の高さを広げる強さに掛ける。線路の上は 0
// （隣を走る道の高さが線路に広がり、切り通しが 10 m 埋まったり、盛り土が道の高さまで崩れたりしていた）
export function conditionRoads(terrain, roads, inWater = () => false, { window = 15, fringe = 6, shoulder = 6.1, pathShoulder = 4.5, pathFringe = 4, paths = true, barrier = [], hold = null } = {}) {
  if (!terrain || terrain.flat) return 0;
  const g = terrain.near, D = g.data, cols = g.cols, rows = g.rows;
  const DAT = terrain.datum;
  const blocked = barrierTest(g, barrier, shoulder + fringe + 12);
  // 橋（階段の歩道橋を除く）の端
  const bridgeEnds = new Grid(20);
  for (const r of roads) if (r.bridge && !r.tunnel && r.type !== 'steps' && r.pts?.length > 1) for (const p of [r.pts[0], r.pts[r.pts.length - 1]]) bridgeEnds.insertPoint(p[0], p[1], p);
  const atBridge = (p) => {
    let hit = false;
    bridgeEnds.queryPoint(p[0], p[1], 0.8, (q) => {
      if (Math.hypot(q[0] - p[0], q[1] - p[1]) < 0.8) hit = true;
    });
    return hit;
  };
  // 縦断面（元の地面から。格子に書く前に全部の道を測る）
  const profile = (r) => {
    const S = samplePolyline(r.pts, 5);
    if (S.length < 2) return null;
    for (const p of S) {
      p.wet = inWater(p.x, p.z);
      p.h = terrain.h(p.x, p.z);
    }
    // 水の上の点: 前後の陸の点の高さを結ぶ（片側しかなければその高さ）
    if (S.some((p) => p.wet)) {
      if (S.every((p) => p.wet)) return null;
      for (let i = 0; i < S.length; i++) {
        if (!S[i].wet) continue;
        let a = i, b = i;
        while (a >= 0 && S[a].wet) a--;
        while (b < S.length && S[b].wet) b++;
        const A = a >= 0 ? S[a] : null, B = b < S.length ? S[b] : null;
        S[i].h = A && B ? A.h + ((B.h - A.h) * (S[i].s - A.s)) / Math.max(1e-6, B.s - A.s) : (A || B).h;
      }
    }
    if (r.pts.length > 1 && atBridge(r.pts[0])) levelBridgeEnd(S);
    if (r.pts.length > 1 && atBridge(r.pts[r.pts.length - 1])) levelBridgeEnd(S.map((p) => ({ q: p, s: S[S.length - 1].s - p.s })).reverse(), (p) => p.q);
    // 前後 ±window m の三角の重みの平均（道の端では窓が片側だけになる）
    const ys = S.map((p, i) => {
      let sw = 0, sy = 0;
      for (let j = i; j >= 0 && p.s - S[j].s < window; j--) {
        const w = 1 - (p.s - S[j].s) / window;
        sw += w;
        sy += w * S[j].h;
      }
      for (let j = i + 1; j < S.length && S[j].s - p.s < window; j++) {
        const w = 1 - (S[j].s - p.s) / window;
        sw += w;
        sy += w * S[j].h;
      }
      return sy / sw;
    });
    return { S, ys, width: r.width || 6 };
  };
  const ground = (r) => !r.bridge && !r.tunnel && (r.layer || 0) >= 0 && r.pts && r.pts.length >= 2;
  const cars = [], minor = [];
  for (const r of roads) {
    if (!ground(r)) continue;
    if (CAR_ROADS.has(r.type) || MOTOR_TYPES.has(r.type)) {
      const p = profile(r);
      if (p) cars.push(p);
    } else if (paths && PATH_TYPES.has(r.type)) {
      const p = profile({ ...r, width: r.width || 2.5 });
      if (p) minor.push(p);
    }
  }
  const sumW = new Float32Array(cols * rows), sumY = new Float32Array(cols * rows), maxW = new Float32Array(cols * rows);
  // 芯: 幅の半分 + 1 m まで重み 1、そこから fr m かけて 0。重なる道は、幅の広い道と中心に近い道を強く
  // （平均で横に急なうねりができないように）
  const core = (list, fr) => {
    for (const { S, ys, width } of list) {
      const inner = width / 2 + 1, outer = inner + fr, wid2 = width ** 2;
      for (let i = 0; i + 1 < S.length; i++) {
        const a = S[i], b = S[i + 1];
        const c0 = Math.max(0, Math.ceil(g.ax * (Math.min(a.x, b.x) - outer) + g.bx)), c1 = Math.min(cols - 1, Math.floor(g.ax * (Math.max(a.x, b.x) + outer) + g.bx));
        const r0 = Math.max(0, Math.ceil(g.az * (Math.min(a.z, b.z) - outer) + g.bz)), r1 = Math.min(rows - 1, Math.floor(g.az * (Math.max(a.z, b.z) + outer) + g.bz));
        for (let rr = r0; rr <= r1; rr++) {
          const z = nodeZ(g, rr);
          for (let cc = c0; cc <= c1; cc++) {
            const c = closestOnSegment(nodeX(g, cc), z, a.x, a.z, b.x, b.z);
            const d = Math.sqrt(c.d2);
            if (d >= outer) continue;
            const k = rr * cols + cc;
            if (blocked && blocked(k, nodeX(g, cc), z, c.x, c.z)) continue;
            const w = d <= inner ? 1 : (1 - smooth01((d - inner) / fr)) * (hold ? hold[k] : 1);
            if (w <= 0) continue;
            const pw = w * w * wid2;
            sumW[k] += pw;
            sumY[k] += pw * (ys[i] + (ys[i + 1] - ys[i]) * c.t);
            if (w > maxW[k]) maxW[k] = w;
          }
        }
      }
    }
  };
  const apply = () => {
    for (let k = 0; k < D.length; k++) {
      if (maxW[k] <= 0 || Number.isNaN(D[k])) continue;
      D[k] += (sumY[k] / sumW[k] + DAT - D[k]) * maxW[k];
    }
  };
  // いちばん近い道の高さ（sumW: 道の縁 + 1 m からの距離の最小、sumY: その道の高さ）。reach: 調べる距離
  const nearest = (list, reach) => {
    sumW.fill(Infinity);
    for (const { S, ys, width } of list) {
      const half = width / 2 + 1, outer = half + reach;
      for (let i = 0; i + 1 < S.length; i++) {
        const a = S[i], b = S[i + 1];
        const c0 = Math.max(0, Math.ceil(g.ax * (Math.min(a.x, b.x) - outer) + g.bx)), c1 = Math.min(cols - 1, Math.floor(g.ax * (Math.max(a.x, b.x) + outer) + g.bx));
        const r0 = Math.max(0, Math.ceil(g.az * (Math.min(a.z, b.z) - outer) + g.bz)), r1 = Math.min(rows - 1, Math.floor(g.az * (Math.max(a.z, b.z) + outer) + g.bz));
        for (let rr = r0; rr <= r1; rr++) {
          const z = nodeZ(g, rr);
          for (let cc = c0; cc <= c1; cc++) {
            const c = closestOnSegment(nodeX(g, cc), z, a.x, a.z, b.x, b.z);
            const d = Math.sqrt(c.d2) - half, k = rr * cols + cc;
            if (d >= reach || d >= sumW[k]) continue;
            if (blocked && blocked(k, nodeX(g, cc), z, c.x, c.z)) continue;
            sumW[k] = d;
            sumY[k] = ys[i] + (ys[i + 1] - ys[i]) * c.t;
          }
        }
      }
    }
  };
  // 1. 小道: 細い道は芯（幅の半分 + 1 m）の中に格子点がほとんどないので、縁から pathShoulder m までの格子点を、いちばん近い
  //    小道の高さにそろえる（その先 pathFringe m かけて元の地面へ）。maxW に小道の芯の重み（縁 + 1 m まで 1、その先 2 m で 0）を残す
  if (minor.length) {
    nearest(minor, pathShoulder + pathFringe);
    for (let k = 0; k < D.length; k++) {
      const d = sumW[k];
      if (d === Infinity || Number.isNaN(D[k])) continue;
      D[k] += (sumY[k] + DAT - D[k]) * (d <= pathShoulder ? 1 : 1 - smooth01((d - pathShoulder) / pathFringe)) * (hold && d > 0 ? hold[k] : 1);
      maxW[k] = d <= 0 ? 1 : d < 2 ? 1 - d / 2 : 0;
    }
  }
  // 2. 車道の路肩（maxW は小道の芯の重み）
  if (shoulder > 0 && cars.length) {
    nearest(cars, shoulder + fringe);
    for (let k = 0; k < D.length; k++) {
      const d = sumW[k];
      if (d === Infinity || Number.isNaN(D[k])) continue;
      const w = (d <= shoulder ? 1 : 1 - smooth01((d - shoulder) / fringe)) * (1 - maxW[k]) * (hold && d > 0 ? hold[k] : 1);
      D[k] += (sumY[k] + DAT - D[k]) * w;
    }
  }
  // 3. 車道の芯
  sumW.fill(0);
  sumY.fill(0);
  maxW.fill(0);
  core(cars, fringe);
  apply();
  terrain.roadW = maxW; // 車道の重み（1: 車道の上、0: 関係なし）。sharpenQuays・despike が車道を避けるのに使う
  return cars.length;
}
// 橋につながる道の端（S: 橋の端からの順の点 { s, h }）。地形モデルは橋を取り除いた面なので、橋台のきわの 5〜8 m は橋の下の低い
// 地面へなまっている（Pont Montaudran: 端から 0・3・6・9 m で 3.0・3.4・5.1・5.4 m。通りも橋も 5.4 m なのに、端で 2 m 沈んでいた）。
// 端から 9 m までの点が、9〜20 m の点の勾配を延ばした高さより 0.4 m 以上低ければ、その高さにする（短い道は長さの 6 割の所から:
// Port Saint-Sauveur の角の 8 m の道）
export function levelBridgeEnd(S, of = (p) => p, { from = 9, to = 19, drop = 0.4, slope = 0.1 } = {}) {
  const near = Math.min(from, S[S.length - 1].s * 0.6), i = S.findIndex((p) => p.s >= near);
  if (i < 1) return 0;
  const j = Math.max(i, S.findIndex((p) => p.s >= to) < 0 ? S.length - 1 : S.findIndex((p) => p.s >= to));
  const A = S[i], B = S[j], g = B.s - A.s > 4 ? Math.max(-slope, Math.min(slope, (of(A).h - of(B).h) / (B.s - A.s))) : 0;
  let n = 0;
  for (let k = 0; k < i; k++) {
    const y = of(A).h + g * (A.s - S[k].s);
    if (of(S[k]).h > y - drop) continue;
    of(S[k]).h = y;
    n++;
  }
  return n;
}
// 高速道路とそのランプもならす（走れないが、盛り土の上の路面が 5 m の格子のままだと波打って見える）
const MOTOR_TYPES = new Set(['motorway', 'motorway_link']);
// ならす小道の種類（階段 steps は段のままにする）
const PATH_TYPES = new Set(['cycleway', 'pedestrian', 'living_street', 'service', 'footway', 'path', 'track']);

// 岸壁を立て直す。centre, radius: レンガの岸壁がある範囲（旧市街のまわりのガロンヌ川・ブリエンヌ運河）。
// inWater(x, z): 水の上か（水の上の格子点は使わない。水辺から near m より遠い点も使わない）。
// roadW: 格子点ごとの車道の重み（conditionRoads。roadMax より大きい点＝車道の上は触らない＝車道を横切る壁は作らない。
// 車道の脇のならした帯は触る: 河岸の道は岸壁のすぐ上を走るので、帯を避けると岸壁が途切れて斜面が残る）。
// ±win m の中で高さの差が drop m より大きく、低い側が水面 + lowAbove m 以下（水辺の遊歩道）の格子点を、上の段か下の段に
// 分け（真ん中の高さより上か下か）、上の段の点は近くの最大へ、下の段の点は近くの最小へ寄せて、なまった斜面を 1 マスの段差にする。
// paths: 車道でない道（歩道・小道・自転車道・階段・サービス道路など。parse.js の道路）。遊歩道へ下りる坂・階段（中心線の ±rampSpan m で
// 高さが rampMin m 以上違う所）のまわりの格子点は触らず（元の坂のまま）、残った壁の線も道を横切るものは捨てる（自転車で通れるように）。
// 斜面に沿って走る遊歩道（道に沿った勾配が地面の勾配の半分未満）のまわりは下の段にする（岸壁の下の船着き場。上の段の縁の近くは除く）。
// 下の段は水面 + lowMin m より下げない。
// 返り値: 壁の線分 [{ ax, az, at, ab, bx, bz, bt, bb, nx, nz, wa, wb }]（at/ab: 壁の上端・下端の y。n: 下の段に向く水平の向き。
// wa/wb: 壁の上の歩道の板の幅 walkWidths）
export function sharpenQuays(terrain, centre, radius, { win = 15, drop = 3, lowAbove = 4, near = 45, inWater = () => false, roadW = terrain?.roadW, roadMax = 0.99, paths = [], rampSpan = 8, rampMin = 0.6, crossLook = 3, crossDrop = 1.2, alongHigh = 4, terraceGrad = 0.12, edgeKeep = 0.6, lowMin = 0.9, roadNear = 2, curb = 0.15 } = {}) {
  if (!terrain || terrain.flat || !centre) return [];
  const g = terrain.near, D = g.data, cols = g.cols, rows = g.rows, DAT = terrain.datum;
  const c0 = Math.max(0, Math.floor(g.ax * (centre[0] - radius) + g.bx)), c1 = Math.min(cols - 1, Math.ceil(g.ax * (centre[0] + radius) + g.bx));
  const r0 = Math.max(0, Math.floor(g.az * (centre[1] - radius) + g.bz)), r1 = Math.min(rows - 1, Math.ceil(g.az * (centre[1] + radius) + g.bz));
  if (c1 - c0 < 2 || r1 - r0 < 2) return [];
  const W = c1 - c0 + 1, Hn = r1 - r0 + 1;
  const orig = new Float32Array(W * Hn);
  for (let r = 0; r < Hn; r++) for (let c = 0; c < W; c++) orig[r * W + c] = D[(r + r0) * cols + c + c0];
  // 水の上の点（岸から延ばした面。橋の脇などに台地が残る）と、水辺からの距離（マス。8 近傍の 2 回の走査）
  const wet = new Uint8Array(W * Hn), dist = new Float32Array(W * Hn).fill(1e9);
  for (let r = 0; r < Hn; r++) {
    for (let c = 0; c < W; c++) {
      if (!inWater(nodeX(g, c + c0), nodeZ(g, r + r0))) continue;
      wet[r * W + c] = 1;
      dist[r * W + c] = 0;
    }
  }
  const relax = (r, c, dr, dc, w) => {
    const rr = r + dr, cc = c + dc;
    if (rr < 0 || cc < 0 || rr >= Hn || cc >= W) return;
    const v = dist[rr * W + cc] + w;
    if (v < dist[r * W + c]) dist[r * W + c] = v;
  };
  for (let r = 0; r < Hn; r++) for (let c = 0; c < W; c++) for (const [dr, dc, w] of CHAMFER_A) relax(r, c, dr, dc, w);
  for (let r = Hn - 1; r >= 0; r--) for (let c = W - 1; c >= 0; c--) for (const [dr, dc, w] of CHAMFER_A) relax(r, c, -dr, -dc, w);
  const nearCells = near * g.ax;
  // 車道でない道の坂・階段のまわり（道の幅の半分 + 1 m、少なくとも 3/4 マス: 道が通るマスの角のどれかは必ず入る）
  const ramp = new Uint8Array(W * Hn), lowPath = new Uint8Array(W * Hn);
  const lines = [], steep = [], halfW = []; // steep[i]: 線分 i が坂・階段の所（壁を横切ってよい）、halfW[i]: 道の幅の半分
  const bx0 = centre[0] - radius - 50, bx1 = centre[0] + radius + 50, bz0 = centre[1] - radius - 50, bz1 = centre[1] + radius + 50;
  for (const p of paths) {
    if (CAR_ROADS.has(p.type) || p.bridge || p.tunnel || (p.layer || 0) < 0 || !p.pts || p.pts.length < 2) continue;
    if (!p.pts.some(([x, z]) => x > bx0 && x < bx1 && z > bz0 && z < bz1)) continue;
    const base = lines.length / 4, segS = [0];
    for (let i = 0; i + 1 < p.pts.length; i++) {
      lines.push(p.pts[i][0], p.pts[i][1], p.pts[i + 1][0], p.pts[i + 1][1]);
      steep.push(p.type === 'steps');
      halfW.push((p.width || 2.5) / 2);
      segS.push(segS[i] + Math.hypot(p.pts[i + 1][0] - p.pts[i][0], p.pts[i + 1][1] - p.pts[i][1]));
    }
    const S = samplePolyline(p.pts, 2);
    for (const q of S) q.h = terrain.h(q.x, q.z);
    const rr = Math.max((p.width || 2.5) / 2 + 1, 0.75 * Math.max(1 / g.ax, 1 / g.az));
    // 斜面に沿う遊歩道は、道の両側の格子点が必ず下の段に入る幅（1 マス + α。壁が道を横切らないように）
    const rrLow = Math.max(rr, 1.15 * Math.max(1 / g.ax, 1 / g.az));
    for (let i = 0, a = 0, b = 0; i < S.length; i++) {
      while (S[i].s - S[a].s > rampSpan) a++;
      while (b + 1 < S.length && S[b + 1].s - S[i].s <= rampSpan) b++;
      let lo = Infinity, hi = -Infinity;
      for (let j = a; j <= b; j++) {
        lo = Math.min(lo, S[j].h);
        hi = Math.max(hi, S[j].h);
      }
      const q = S[i];
      // 道に沿った勾配（窓の中の高さの回帰の傾き）が地面の勾配の半分より小さい斜面の上の道は、斜面に沿って走る遊歩道
      // （なまった斜面に載っているだけ）: 坂ではなく下の段の道として扱う（岸壁の下の船着き場の遊歩道が斜面に貼り付いて傾かないように）
      let ms = 0, mh = 0;
      for (let j = a; j <= b; j++) {
        ms += S[j].s;
        mh += S[j].h;
      }
      ms /= b - a + 1;
      mh /= b - a + 1;
      let sxy = 0, sxx = 0;
      for (let j = a; j <= b; j++) {
        sxy += (S[j].s - ms) * (S[j].h - mh);
        sxx += (S[j].s - ms) ** 2;
      }
      const along = sxx > 0 ? Math.abs(sxy / sxx) : 0;
      const grad = Math.hypot(terrain.h(q.x + 2.5, q.z) - terrain.h(q.x - 2.5, q.z), terrain.h(q.x, q.z + 2.5) - terrain.h(q.x, q.z - 2.5)) / 5;
      const terraceRun = grad > terraceGrad && along < 0.5 * grad;
      if (!terraceRun && !(hi - lo >= rampMin)) continue;
      if (!terraceRun) for (let j = 0; j + 1 < segS.length; j++) if (q.s >= segS[j] - 1e-6 && q.s <= segS[j + 1] + 1e-6) steep[base + j] = true;
      const R = terraceRun ? rrLow : rr;
      const cc0 = Math.max(0, Math.ceil(g.ax * (q.x - R) + g.bx) - c0), cc1 = Math.min(W - 1, Math.floor(g.ax * (q.x + R) + g.bx) - c0);
      const rw0 = Math.max(0, Math.ceil(g.az * (q.z - R) + g.bz) - r0), rw1 = Math.min(Hn - 1, Math.floor(g.az * (q.z + R) + g.bz) - r0);
      for (let r = rw0; r <= rw1; r++) {
        for (let c = cc0; c <= cc1; c++) {
          const dn = Math.hypot(nodeX(g, c + c0) - q.x, nodeZ(g, r + r0) - q.z);
          if (terraceRun) {
            if (dn <= rrLow) lowPath[r * W + c] = 1;
          } else if (dn <= rr) ramp[r * W + c] = 1;
        }
      }
    }
  }
  const used = (k, r, c) => !wet[k] && !ramp[k] && dist[k] <= nearCells && !(roadW && roadW[(r + r0) * cols + c + c0] > roadMax);
  const wc = Math.max(1, Math.round(win * g.ax)), wr = Math.max(1, Math.round(win * g.az));
  // 窓の最小・最大（行ごと → 列ごとの 2 回）
  const rowMin = new Float32Array(W * Hn), rowMax = new Float32Array(W * Hn);
  for (let r = 0; r < Hn; r++) {
    for (let c = 0; c < W; c++) {
      let lo = Infinity, hi = -Infinity;
      for (let k = Math.max(0, c - wc); k <= Math.min(W - 1, c + wc); k++) {
        const v = orig[r * W + k];
        if (Number.isNaN(v) || wet[r * W + k]) continue;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
      rowMin[r * W + c] = lo;
      rowMax[r * W + c] = hi;
    }
  }
  const cls = new Int8Array(W * Hn).fill(-1); // 1: 上の段、0: 下の段、-1: 岸壁の近くではない
  const inside = (c, r) => Math.hypot(nodeX(g, c + c0) - centre[0], nodeZ(g, r + r0) - centre[1]) < radius;
  for (let r = 0; r < Hn; r++) {
    for (let c = 0; c < W; c++) {
      const v = orig[r * W + c];
      if (Number.isNaN(v) || !used(r * W + c, r, c) || !inside(c, r)) continue;
      let lo = Infinity, hi = -Infinity;
      for (let k = Math.max(0, r - wr); k <= Math.min(Hn - 1, r + wr); k++) {
        lo = Math.min(lo, rowMin[k * W + c]);
        hi = Math.max(hi, rowMax[k * W + c]);
      }
      if (hi - lo < drop || lo - DAT > terrain.waterLevel(nodeX(g, c + c0), nodeZ(g, r + r0)) + lowAbove) continue;
      // 斜面に沿う遊歩道の上は下の段（坂の印が付いた所と、上の段の縁の近く（上の段の歩道）は除く）
      const low = lowPath[r * W + c] && !ramp[r * W + c] && v < hi - edgeKeep;
      cls[r * W + c] = v > (hi + lo) / 2 && !low ? 1 : 0;
    }
  }
  // 上の段は 8 近傍の最大へ、下の段は最小へ（3 回。斜面が 1 マスの段差になる）。分けた段の中だけを見る
  const cur = orig.slice();
  for (let it = 0; it < 3; it++) {
    const prev = cur.slice();
    for (let r = 0; r < Hn; r++) {
      for (let c = 0; c < W; c++) {
        const k = r * W + c, cl = cls[k];
        if (cl < 0) continue;
        let v = prev[k];
        for (let dr = -1; dr <= 1; dr++) {
          for (let dc = -1; dc <= 1; dc++) {
            const rr = r + dr, cc = c + dc;
            if (rr < 0 || cc < 0 || rr >= Hn || cc >= W) continue;
            const j = rr * W + cc;
            if (Number.isNaN(prev[j])) continue;
            // 上の段は、隣の車道の上（触らない点）の高さにもそろえる（岸壁の上の歩道を河岸の道と同じ高さに。
            // ドラード河岸: 道路のならしで道の脇が低く残り、手すり壁が道より 1〜2 m 下に立っていた）
            if (cls[j] !== cl && !(cl === 1 && cls[j] < 0 && roadW && roadW[(rr + r0) * cols + cc + c0] > roadMax)) continue;
            v = cl ? Math.max(v, prev[j]) : Math.min(v, prev[j]);
          }
        }
        cur[k] = v;
      }
    }
  }
  // 車道の近く（roadNear マス以内に車道の芯の点がある）の上の段は、近くの車道の芯の高さ + curb m より上げない（地形モデルに
  // 岸の手すり壁そのものが写っていて、近くの最大へ寄せると上の歩道が車道より 0.5〜1 m 高い台になっていた。ドラード河岸）
  if (roadW) {
    for (let r = 0; r < Hn; r++) {
      for (let c = 0; c < W; c++) {
        const k = r * W + c;
        if (cls[k] !== 1) continue;
        let rmax = -Infinity;
        for (let dr = -roadNear; dr <= roadNear; dr++) {
          for (let dc = -roadNear; dc <= roadNear; dc++) {
            const rr = r + dr, cc = c + dc;
            if (rr < 0 || cc < 0 || rr >= Hn || cc >= W || cls[rr * W + cc] >= 0) continue;
            if (roadW[(rr + r0) * cols + cc + c0] > roadMax && !Number.isNaN(cur[rr * W + cc])) rmax = Math.max(rmax, cur[rr * W + cc]);
          }
        }
        if (rmax > -Infinity) cur[k] = Math.min(cur[k], rmax + curb);
      }
    }
  }
  // 下の段は水面 + lowMin m より下げない（最小へ寄せると水辺の点の高さまで下がり、遊歩道が水面すれすれになる）。
  // 水面の格子がないときは水面の高さが分からないので何もしない
  for (let r = 0; r < (terrain.level ? Hn : 0); r++) {
    for (let c = 0; c < W; c++) {
      const k = r * W + c;
      if (cls[k] !== 0) continue;
      const floor = terrain.waterLevel(nodeX(g, c + c0), nodeZ(g, r + r0)) + DAT + lowMin;
      if (orig[k] >= floor) cur[k] = Math.max(cur[k], floor);
    }
  }
  if (!terrain.quayMask) terrain.quayMask = new Uint8Array(cols * rows);
  for (let r = 0; r < Hn; r++) {
    for (let c = 0; c < W; c++) {
      if (cls[r * W + c] < 0) continue;
      D[(r + r0) * cols + c + c0] = cur[r * W + c];
      terrain.quayMask[(r + r0) * cols + c + c0] = 1;
    }
  }
  // 壁の線のための段の分け: 段に入らなかった点（車道の芯など）でも、隣の下の段の点より drop m 以上高ければ上の段とみなす
  // （河岸の道が岸壁のすぐ上を走る所。車道の芯の点に接するマスで壁の線が切れて、手すり壁が点線のように途切れていた）
  const wcls = cls.slice();
  for (let r = 0; r < Hn; r++) {
    for (let c = 0; c < W; c++) {
      const k = r * W + c;
      if (cls[k] >= 0 || wet[k] || ramp[k] || Number.isNaN(cur[k]) || !inside(c, r)) continue;
      for (let dr = -1; dr <= 1 && wcls[k] < 0; dr++) {
        for (let dc = -1; dc <= 1; dc++) {
          const rr = r + dr, cc = c + dc;
          if (rr < 0 || cc < 0 || rr >= Hn || cc >= W || cls[rr * W + cc] !== 0) continue;
          if (cur[k] - cur[rr * W + cc] > drop) {
            wcls[k] = 1;
            break;
          }
        }
      }
    }
  }
  // 壁の線: 地面の三角形（格子のマスを (c, r)–(c+1, r+1) の対角線で分けたもの。terrain.js の planar と同じ）の辺のうち、
  // 両端が下の段で、片側の三角形の残りの頂点が上の段・反対側の三角形の残りの頂点が下の段のもの。壁は下の段の格子点を結ぶ
  // 三角形の辺の上に立つので、壁の前の地面は必ず下の段の高さで平ら（壁の裏の 1 マスの斜面は、壁の上の歩道の板で隠す）。
  // 壁の上端は、端の格子点と三角形を共にする上の段の点の高さの最大
  const N6 = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1]];
  const topOf = new Map();
  const top = (c, r) => {
    const k = r * W + c;
    if (topOf.has(k)) return topOf.get(k);
    let t = -Infinity;
    for (const [dc, dr] of N6) {
      const cc = c + dc, rr = r + dr;
      if (cc >= 0 && rr >= 0 && cc < W && rr < Hn && wcls[rr * W + cc] === 1) t = Math.max(t, cur[rr * W + cc]);
    }
    topOf.set(k, t);
    return t;
  };
  const cl = (c, r) => (c >= 0 && r >= 0 && c < W && r < Hn ? wcls[r * W + c] : -1);
  // 辺の向き (dc, dr) と、辺の両側の三角形の残りの頂点（辺の始点からのずれ）
  const EDGES = [[1, 0, [1, 1], [0, -1]], [0, 1, [1, 1], [-1, 0]], [1, 1, [1, 0], [0, 1]]];
  const walls = [];
  for (let r = 0; r < Hn; r++) {
    for (let c = 0; c < W; c++) {
      if (wcls[r * W + c] !== 0) continue;
      for (const [dc, dr, o1, o2] of EDGES) {
        if (cl(c + dc, r + dr) !== 0) continue;
        const k1 = cl(c + o1[0], r + o1[1]), k2 = cl(c + o2[0], r + o2[1]);
        if (!((k1 === 1 && k2 === 0) || (k1 === 0 && k2 === 1))) continue;
        const lo = k1 === 0 ? o1 : o2; // 下の段（壁の前）の側の頂点
        const ax = nodeX(g, c + c0), az = nodeZ(g, r + r0), bx = nodeX(g, c + dc + c0), bz = nodeZ(g, r + dr + r0);
        let nx = -(bz - az), nz = bx - ax;
        const l = Math.hypot(nx, nz);
        nx /= l;
        nz /= l;
        if ((nodeX(g, c + lo[0] + c0) - ax) * nx + (nodeZ(g, r + lo[1] + r0) - az) * nz < 0) {
          nx = -nx;
          nz = -nz;
        }
        walls.push({ ax, az, at: top(c, r) - DAT, ab: cur[r * W + c] - DAT, bx, bz, bt: top(c + dc, r + dr) - DAT, bb: cur[(r + dr) * W + c + dc] - DAT, nx, nz });
      }
    }
  }
  // 車道でない道を横切る壁と、道の幅の中（中心線から幅の半分 + 0.6 m）に入る壁は捨てる（壁にはぶつかる判定があるので、
  // 坂の判定から漏れた道もふさがない）。ただし道が壁の線に沿って走る所（ドラード河岸の下の遊歩道 Promenade Henri Martin は
  // 岸壁の足元を通り、格子の階段状の壁の線と何度も交わる）は捨てない（捨てると手すり壁が点線のように途切れる）。
  // 壁にいちばん近い道の上の点の前後 crossLook m の地面の高さが crossDrop m 以上違えば段を横切る道、違わなければ壁に沿う道と
  // みなす（坂・階段の印の付いた道は必ず段を横切る道）。壁に沿う道でも、壁が alongHigh m より低ければ捨てる（公園の中の
  // ゆるい段の低い壁が遊歩道をふさがないように。高い岸壁は本物で、道の線のほうが 1〜2 m ずれている）
  const kept = !lines.length ? walls : walls.filter((w) => {
    for (let i = 0; i < lines.length; i += 4) {
      const cx = lines[i], cz = lines[i + 1], ex = lines[i + 2], ez = lines[i + 3], hw = halfW[i / 4] + 0.6;
      if (Math.max(w.ax, w.bx) < Math.min(cx, ex) - hw || Math.min(w.ax, w.bx) > Math.max(cx, ex) + hw || Math.max(w.az, w.bz) < Math.min(cz, ez) - hw || Math.min(w.az, w.bz) > Math.max(cz, ez) + hw) continue;
      // 壁と道の線のいちばん近い所（交われば交点）。P: 道の上の点
      let d2 = Infinity, P = null;
      if (segmentsCross(w.ax, w.az, w.bx, w.bz, cx, cz, ex, ez)) {
        const wx = w.bx - w.ax, wz = w.bz - w.az, dx = ex - cx, dz = ez - cz, den = wx * dz - wz * dx;
        const t = Math.abs(den) < 1e-9 ? 0 : ((cx - w.ax) * dz - (cz - w.az) * dx) / den;
        d2 = 0;
        P = [w.ax + wx * t, w.az + wz * t];
      } else {
        for (const [x, z] of [[w.ax, w.az], [w.bx, w.bz]]) {
          const c = closestOnSegment(x, z, cx, cz, ex, ez);
          if (c.d2 < d2) [d2, P] = [c.d2, [c.x, c.z]];
        }
        for (const [x, z] of [[cx, cz], [ex, ez]]) {
          const c = closestOnSegment(x, z, w.ax, w.az, w.bx, w.bz);
          if (c.d2 < d2) [d2, P] = [c.d2, [x, z]];
        }
      }
      if (d2 > hw * hw) continue;
      if (steep[i / 4] || Math.min(w.at - w.ab, w.bt - w.bb) < alongHigh) return false;
      const dl = Math.hypot(ex - cx, ez - cz);
      if (dl < 1e-6) continue;
      const ux = ((ex - cx) / dl) * crossLook, uz = ((ez - cz) / dl) * crossLook;
      if (Math.abs(terrain.h(P[0] + ux, P[1] + uz) - terrain.h(P[0] - ux, P[1] - uz)) > crossDrop) return false;
    }
    return true;
  });
  walkWidths(kept, paths);
  return kept;
}

// 岸壁の上の歩道の板の幅: 手すり壁の内側から河岸の車道の縁まで（少なくとも WALK_MIN m、多くても WALK_MAX m。近くに車道が
// なければ WALK_DEF m）。壁の端の点ごとに決め、壁に { wa, wb } として付ける（板の絵と、板の上を走る高さ terrain.js の h で使う）
export const WALK_MIN = 6, WALK_MAX = 14, WALK_DEF = 7.5;
export function walkWidths(walls, roads = []) {
  const roadGrid = new Grid(30), segs = [];
  for (const r of roads) {
    if (!CAR_ROADS.has(r.type) || r.bridge || r.tunnel || !r.pts) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      roadGrid.insertSegment(r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1], segs.length);
      segs.push([r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1], r.width / 2]);
    }
  }
  const memo = new Map();
  const widthAt = (x, z, nx, nz) => {
    const key = `${Math.round(x * 100)},${Math.round(z * 100)}`;
    if (memo.has(key)) return memo.get(key);
    let d = Infinity;
    roadGrid.queryPoint(x, z, WALK_MAX + 10, (i) => {
      const [ax, az, bx, bz, hw] = segs[i], c = closestOnSegment(x, z, ax, az, bx, bz);
      if ((c.x - x) * nx + (c.z - z) * nz > 0) return; // 下の段の側（下の遊歩道・川の上の道）
      d = Math.min(d, Math.sqrt(c.d2) - hw - 0.3);
    });
    const k = d === Infinity || d > WALK_MAX + 5 ? WALK_DEF : Math.min(WALK_MAX, Math.max(WALK_MIN, d));
    memo.set(key, k);
    return k;
  };
  for (const w of walls) {
    w.wa = widthAt(w.ax, w.az, w.nx, w.nz);
    w.wb = widthAt(w.bx, w.bz, w.nx, w.nz);
  }
  return walls;
}

// 線分 AB と CD が交わるか（端が触れるだけも交わるとみなす）
export function segmentsCross(ax, az, bx, bz, cx, cz, dx, dz) {
  if (Math.max(ax, bx) < Math.min(cx, dx) || Math.max(cx, dx) < Math.min(ax, bx) || Math.max(az, bz) < Math.min(cz, dz) || Math.max(cz, dz) < Math.min(az, bz)) return false;
  const o = (px, pz, qx, qz, rx, rz) => Math.sign((qx - px) * (rz - pz) - (qz - pz) * (rx - px));
  const o1 = o(ax, az, bx, bz, cx, cz), o2 = o(ax, az, bx, bz, dx, dz), o3 = o(cx, cz, dx, dz, ax, az), o4 = o(cx, cz, dx, dz, bx, bz);
  return o1 !== o2 && o3 !== o4;
}

// 距離の走査（前向き）の近傍 [dr, dc, 重み]。後ろ向きは符号を反対に
const CHAMFER_A = [[0, -1, 1], [-1, -1, Math.SQRT2], [-1, 0, 1], [-1, 1, Math.SQRT2]];

// 川・運河・池の底: 地形モデルの水面の格子点は「岸から延ばした」高さ（data/terrainbake.js）で、岸のこぶ（堤防の坂道・橋の端）が
// 水の中まで尾根のように延びる。尾根は水の穴（ground.js の water-mask: 地面 + 0.5 m を辺 4〜15 m の三角形で張る）を突き抜け、
// 水面に芝の細い三角形が並んで見えた（Boulevard Richard Wagner の前のガロンヌ川。幅 6 m・高さ 3.5 m の尾根が岸から川の中まで）。
// 水の中の地面は穴の下で見えないので、岸（水の外の格子点）から keep マスより内側の格子点を水面 + lift m まで下げる（上げはしない）。
// 岸の際の点は残す（岸壁の上端を延ばした高さ。岸の格子のマスの中で地面が岸の高さのまま水の縁まで届くように）。
// areas: 水域（outer・holes は [x, z] の輪）、levelAt(x, z): 水面の y。戻り値: 下げた格子点の数
export function sinkRiverBeds(terrain, areas, { keep = 1.5, lift = 0.3, levelAt = (x, z) => terrain.waterLevel(x, z) } = {}) {
  if (!terrain || terrain.flat || !areas?.length) return 0;
  const g = terrain.near, D = g.data, cols = g.cols, rows = g.rows, DAT = terrain.datum;
  let minX = Infinity, minZ = Infinity, maxX = -Infinity, maxZ = -Infinity;
  for (const a of areas) {
    for (const [x, z] of a.outer) {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minZ = Math.min(minZ, z); maxZ = Math.max(maxZ, z);
    }
  }
  const c0 = Math.max(0, Math.floor(g.ax * minX + g.bx) - 2), c1 = Math.min(cols - 1, Math.ceil(g.ax * maxX + g.bx) + 2);
  const r0 = Math.max(0, Math.floor(g.az * minZ + g.bz) - 2), r1 = Math.min(rows - 1, Math.ceil(g.az * maxZ + g.bz) + 2);
  if (c1 - c0 < 2 || r1 - r0 < 2) return 0;
  const W = c1 - c0 + 1, H = r1 - r0 + 1;
  const wet = new Uint8Array(W * H);
  // 水域ごとに偶奇の規則で塗る（橋の下を埋めたパッチなど、重なる水域どうしで打ち消さないように）。行ごとに輪の辺と横線の交点
  for (const a of areas) {
    const cross = new Map();
    for (const ring of [a.outer, ...(a.holes || [])]) {
      for (let i = 0; i < ring.length; i++) {
        const p = ring[i], q = ring[(i + 1) % ring.length];
        const pc = g.ax * p[0] + g.bx - c0, pr = g.az * p[1] + g.bz - r0, qc = g.ax * q[0] + g.bx - c0, qr = g.az * q[1] + g.bz - r0;
        if (pr === qr) continue;
        for (let r = Math.max(0, Math.ceil(Math.min(pr, qr))); r <= Math.min(H - 1, Math.floor(Math.max(pr, qr))); r++) {
          if ((pr <= r) === (qr <= r)) continue; // 半開区間（頂点を 2 度数えない）
          const c = pc + ((r - pr) * (qc - pc)) / (qr - pr);
          if (!cross.has(r)) cross.set(r, []);
          cross.get(r).push(c);
        }
      }
    }
    for (const [r, xs] of cross) {
      xs.sort((u, v) => u - v);
      for (let i = 0; i + 1 < xs.length; i += 2) {
        for (let c = Math.max(0, Math.ceil(xs[i])); c <= Math.min(W - 1, Math.floor(xs[i + 1])); c++) wet[r * W + c] = 1;
      }
    }
  }
  // 岸（乾いた格子点）からの距離（マス。8 近傍の 2 回の走査）
  const dist = new Float32Array(W * H);
  for (let k = 0; k < W * H; k++) dist[k] = wet[k] ? 1e9 : 0;
  const relax = (r, c, dr, dc, w) => {
    const rr = r + dr, cc = c + dc;
    if (rr < 0 || cc < 0 || rr >= H || cc >= W) return;
    const v = dist[rr * W + cc] + w;
    if (v < dist[r * W + c]) dist[r * W + c] = v;
  };
  for (let r = 0; r < H; r++) for (let c = 0; c < W; c++) if (wet[r * W + c]) for (const [dr, dc, w] of CHAMFER_A) relax(r, c, dr, dc, w);
  for (let r = H - 1; r >= 0; r--) for (let c = W - 1; c >= 0; c--) if (wet[r * W + c]) for (const [dr, dc, w] of CHAMFER_A) relax(r, c, -dr, -dc, w);
  let n = 0;
  for (let r = 0; r < H; r++) {
    for (let c = 0; c < W; c++) {
      if (dist[r * W + c] < keep) continue;
      const k = (r + r0) * cols + c + c0, v = D[k];
      if (Number.isNaN(v)) continue;
      const y = levelAt(nodeX(g, c + c0), nodeZ(g, r + r0)) + DAT + lift;
      if (Number.isFinite(y) && v > y) {
        D[k] = y;
        n++;
      }
    }
  }
  return n;
}

// 1 点だけの穴・とげ: 4 近傍のどれよりも min m 以上低い（高い）格子点を 8 近傍の中央値に戻す。車道（roadW）と岸壁（quayMask）は触らない。
// 戻り値: 直した点の数
export function despike(terrain, { min = 1, roadMax = 0.3 } = {}) {
  if (!terrain || terrain.flat) return 0;
  const g = terrain.near, D = g.data, cols = g.cols, rows = g.rows, R = terrain.roadW, Q = terrain.quayMask;
  const src = D.slice();
  let n = 0;
  for (let r = 1; r + 1 < rows; r++) {
    for (let c = 1; c + 1 < cols; c++) {
      const k = r * cols + c, v = src[k];
      if (Number.isNaN(v) || (R && R[k] > roadMax) || (Q && Q[k])) continue;
      const n4 = [src[k - 1], src[k + 1], src[k - cols], src[k + cols]];
      if (n4.some(Number.isNaN)) continue;
      if (!(n4.every((u) => u - v > min) || n4.every((u) => v - u > min))) continue;
      const n8 = [...n4, src[k - cols - 1], src[k - cols + 1], src[k + cols - 1], src[k + cols + 1]].filter((u) => !Number.isNaN(u)).sort((a, b) => a - b);
      D[k] = (n8[(n8.length - 1) >> 1] + n8[n8.length >> 1]) / 2;
      n++;
    }
  }
  return n;
}

// 地形モデルの細かいでこぼこをならす所。LiDAR HD は 2021〜22 年の測りで、工事中の所が写っている: ジャン・ジョレス通りの
// 遊歩道（2019〜23 年の工事）の植え穴と盛り土が、5 m の格子に 0.5 m ほどの穴と山の列になって残り、遊歩道と車道が波打っていた
// （利用者の指摘「道がぼこぼこ」）。Place Wilson の庭（木の下の測りの乱れ）・Allées Roosevelt・Jean-Jaurès の駅前も同じ。
// line: 軸の線 [[緯度, 経度]…] と半分の幅 half m、または中心 c と半径 r m
export const SMOOTH_ZONES = [
  { line: [[43.605571, 1.448741], [43.609102, 1.453765]], half: 32 }, // Allées Jean-Jaurès（ランブラ）
  { line: [[43.60512, 1.44766], [43.60567, 1.44862]], half: 17 }, // Allées Roosevelt
  { c: [43.604854, 1.44738], r: 47 }, // Place Wilson（庭と環状の車道）
  { c: [43.60585, 1.44900], r: 36 }, // Jean-Jaurès の交差点と駅前
  { c: [43.60935, 1.45448], r: 24 }, // Boulevard de la Gare の Pont Pompidou の手前（メディアテークの前。車道に 25 cm のこぶ）
];

// zones の中の格子点を、まわり ±2 点（±10 m）の中央値（坂の面はそのまま残る）の 3 × 3 の平均に置き換える。
// 縁の fade m で元の高さへ戻す。動かした格子点の数を返す
export function smoothZones(terrain, zones, proj, { fade = 10 } = {}) {
  if (!terrain || terrain.flat || !proj) return 0;
  const g = terrain.near, D = g.data, cols = g.cols, rows = g.rows;
  let n = 0;
  for (const zn of zones) {
    let weight, x0, x1, z0, z1;
    if (zn.c) {
      const [cx, cz] = proj.project(zn.c[0], zn.c[1]);
      weight = (x, z) => Math.min(1, Math.max(0, (zn.r - Math.hypot(x - cx, z - cz)) / fade));
      [x0, x1, z0, z1] = [cx - zn.r, cx + zn.r, cz - zn.r, cz + zn.r];
    } else {
      const pts = zn.line.map((ll) => proj.project(ll[0], ll[1]));
      weight = (x, z) => {
        let d2 = Infinity;
        for (let i = 0; i + 1 < pts.length; i++) d2 = Math.min(d2, closestOnSegment(x, z, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]).d2);
        return Math.min(1, Math.max(0, (zn.half - Math.sqrt(d2)) / fade));
      };
      x0 = Math.min(...pts.map((p) => p[0])) - zn.half; x1 = Math.max(...pts.map((p) => p[0])) + zn.half;
      z0 = Math.min(...pts.map((p) => p[1])) - zn.half; z1 = Math.max(...pts.map((p) => p[1])) + zn.half;
    }
    const c0 = Math.max(3, Math.floor(g.ax * x0 + g.bx)), c1 = Math.min(cols - 4, Math.ceil(g.ax * x1 + g.bx));
    const r0 = Math.max(3, Math.floor(g.az * z0 + g.bz)), r1 = Math.min(rows - 4, Math.ceil(g.az * z1 + g.bz));
    const med = new Map(), buf = [];
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const k = r * cols + c;
        if (Number.isNaN(D[k])) continue;
        const w = weight((c - g.bx) / g.ax, (r - g.bz) / g.az);
        if (!w) continue;
        buf.length = 0;
        for (let dr = -2; dr <= 2; dr++) for (let dc = -2; dc <= 2; dc++) {
          const v = D[k + dr * cols + dc];
          if (!Number.isNaN(v)) buf.push(v);
        }
        if (buf.length < 13) continue;
        buf.sort((a, b) => a - b);
        med.set(k, [(buf[(buf.length - 1) >> 1] + buf[buf.length >> 1]) / 2, w]);
      }
    }
    const next = [];
    for (const [k, [, w]] of med) {
      let sum = 0, cnt = 0;
      for (const dk of [-cols - 1, -cols, -cols + 1, -1, 0, 1, cols - 1, cols, cols + 1]) {
        const q = med.get(k + dk), v = q ? q[0] : D[k + dk];
        if (!Number.isNaN(v)) {
          sum += v;
          cnt++;
        }
      }
      next.push([k, sum / cnt, w]);
    }
    for (const [k, v, w] of next) {
      D[k] += (v - D[k]) * w;
      n++;
    }
  }
  return n;
}

// 3 元の連立一次方程式（ガウスの消去法）
function solve3(M, v) {
  const a = M.map((row, i) => [...row, v[i]]);
  for (let i = 0; i < 3; i++) {
    let p = i;
    for (let k = i + 1; k < 3; k++) if (Math.abs(a[k][i]) > Math.abs(a[p][i])) p = k;
    [a[i], a[p]] = [a[p], a[i]];
    if (Math.abs(a[i][i]) < 1e-9) return null;
    for (let k = 0; k < 3; k++) {
      if (k === i) continue;
      const f = a[k][i] / a[i][i];
      for (let j = i; j < 4; j++) a[k][j] -= f * a[i][j];
    }
  }
  return [a[0][3] / a[0][0], a[1][3] / a[1][1], a[2][3] / a[2][2]];
}

// 測った橋の縦断面 ys（等間隔）を「両端を結ぶ直線 + 放物線のアーチ」に当てはめ（最小二乗）、tol m 以上外れた点を捨てて
// 当てはめ直す（3 回。アーチは上向きだけ、下へ外れた点は 0.5 m で捨てる）。捨てた点は当てはめの値に置き換え、当てはめより下のくぼみは持ち上げ、[1 2 1] で軽くならす。捨てた点が半分を超えたら null（測り直しは
// 信用しない。呼び出し側は両端の地面を結ぶ縦断面を使う）
export function cleanProfile(ys, tol = 1.5) {
  const n = ys.length;
  if (n < 4) return ys.slice();
  const basis = (k) => {
    const t = k / (n - 1);
    return [1, t, 4 * t * (1 - t)];
  };
  let keep = ys.map((v) => Number.isFinite(v));
  let coef = null;
  for (let it = 0; it < 3; it++) {
    const M = [[0, 0, 0], [0, 0, 0], [0, 0, 0]], v = [0, 0, 0];
    for (let k = 0; k < n; k++) {
      if (!keep[k]) continue;
      const b = basis(k);
      for (let i = 0; i < 3; i++) {
        v[i] += b[i] * ys[k];
        for (let j = 0; j < 3; j++) M[i][j] += b[i] * b[j];
      }
    }
    coef = solve3(M, v);
    if (!coef) return null;
    // 橋は下にたわまない: アーチが下向きなら直線だけで当てはめる（水面・切り通しが透けて見えた測りのくぼみ）
    if (coef[2] < 0) {
      const d = M[0][0] * M[1][1] - M[0][1] * M[1][0];
      if (Math.abs(d) < 1e-9) return null;
      coef = [(v[0] * M[1][1] - v[1] * M[0][1]) / d, (M[0][0] * v[1] - M[1][0] * v[0]) / d, 0];
    }
    // 上へは tol m（車・街灯・木）、下へは 0.5 m（水面・切り通しが透けた所）まで
    keep = ys.map((y, k) => {
      const r = y - basis(k).reduce((s, b, i) => s + b * coef[i], 0);
      return Number.isFinite(y) && r < tol && r > -0.5;
    });
  }
  if (keep.filter(Boolean).length < n * 0.5) return null;
  const fit = (k) => basis(k).reduce((s, b, i) => s + b * coef[i], 0);
  // 当てはめより 0.3 m 以上低い所は持ち上げる（たわみを残さない）
  const y = ys.map((v, k) => Math.max(keep[k] ? v : fit(k), fit(k) - 0.3));
  return y.map((v, k) => (k === 0 || k === n - 1 ? v : (y[k - 1] + 2 * v + y[k + 1]) / 4));
}

// 縦断面 y（step m ごと、長さ L）の両端を目標の高さ t0, t1（null なら合わせない）に合わせる。端からの坂の長さは
// 差 |e| / grade（最短 minLen m）で、両端の坂が橋の 9 割を超えるなら縮める。坂の区間は、目標から坂の終わりの高さまで
// なめらか（smoothstep）に単調に変える（端の近くの測りのでこぼこも消える）
export function fitDeckEnds(y, step, L, t0, t1, { grade = 0.045, minLen = 20 } = {}) {
  const n = y.length, out = y.slice();
  if (n < 2) return out;
  const at = (s) => {
    const f = Math.min(Math.max(s / step, 0), n - 1), i = Math.min(Math.floor(f), n - 2);
    return y[i] + (y[i + 1] - y[i]) * (f - i);
  };
  let R0 = t0 == null ? 0 : Math.max(minLen, Math.abs(t0 - y[0]) / grade);
  let R1 = t1 == null ? 0 : Math.max(minLen, Math.abs(t1 - y[n - 1]) / grade);
  if (R0 + R1 > L * 0.9) {
    const f = (L * 0.9) / (R0 + R1);
    R0 *= f;
    R1 *= f;
  }
  const y0 = at(R0), y1 = at(L - R1);
  for (let k = 0; k < n; k++) {
    const s = Math.min(L, k * step);
    if (t0 != null && s < R0) out[k] = t0 + (y0 - t0) * smooth01(s / R0);
    if (t1 != null && L - s < R1) out[k] = t1 + (y1 - t1) * smooth01((L - s) / R1);
  }
  if (t0 != null) out[0] = t0;
  if (t1 != null) out[n - 1] = t1;
  return out;
}

// 測った範囲の外の高さを埋める。ys: nx × nz の格子（step m 間隔、左上 (x0, z0)）の高さ（y。測っていない所は NaN）を書き換える。
// 一番近い測った点の高さから、ease m かけて地方の平均（縁の高さの平均を lo..hi に収めた値）へ移し、遠いほど大きいゆるやかな
// うねり（波長 1.6 km と 0.6 km、最大 amp m。hash01 で決まる）を足す: 測った範囲の縁で平らな台地が切れて、海辺のように見えないように
export function extendHeights(ys, nx, nz, step, x0 = 0, z0 = 0, { ease = 2500, lo = 15, hi = 55, amp = 12 } = {}) {
  const N = nx * nz, src = new Int32Array(N).fill(-1), dist = new Float32Array(N).fill(Infinity);
  let sum = 0, n = 0, any = false;
  for (let k = 0; k < N; k++) {
    if (!Number.isFinite(ys[k])) continue;
    any = true;
    src[k] = k;
    dist[k] = 0;
    const i = k % nx, j = (k - i) / nx;
    // 縁（隣に NaN がある測った点）の平均
    if ((i > 0 && !Number.isFinite(ys[k - 1])) || (i + 1 < nx && !Number.isFinite(ys[k + 1])) || (j > 0 && !Number.isFinite(ys[k - nx])) || (j + 1 < nz && !Number.isFinite(ys[k + nx]))) {
      sum += ys[k];
      n++;
    }
  }
  if (!any) {
    ys.fill(0);
    return ys;
  }
  const mean = Math.min(hi, Math.max(lo, n ? sum / n : 0));
  // 一番近い測った点（8 近傍の 2 回の走査。距離は本当の距離で比べる）
  const relax = (k, kk) => {
    const s = src[kk];
    if (s < 0) return;
    const dx = (k % nx) - (s % nx), dz = Math.floor(k / nx) - Math.floor(s / nx), d = Math.hypot(dx, dz);
    if (d < dist[k]) {
      dist[k] = d;
      src[k] = s;
    }
  };
  for (let j = 0; j < nz; j++) {
    for (let i = 0; i < nx; i++) {
      const k = j * nx + i;
      if (i > 0) relax(k, k - 1);
      if (j > 0) {
        relax(k, k - nx);
        if (i > 0) relax(k, k - nx - 1);
        if (i + 1 < nx) relax(k, k - nx + 1);
      }
    }
  }
  for (let j = nz - 1; j >= 0; j--) {
    for (let i = nx - 1; i >= 0; i--) {
      const k = j * nx + i;
      if (i + 1 < nx) relax(k, k + 1);
      if (j + 1 < nz) {
        relax(k, k + nx);
        if (i + 1 < nx) relax(k, k + nx + 1);
        if (i > 0) relax(k, k + nx - 1);
      }
    }
  }
  // 値のノイズ（格子 L m の点ごとに hash01、間はなめらかに）
  const vnoise = (x, z, L, salt) => {
    const u = x / L, v = z / L, iu = Math.floor(u), iv = Math.floor(v), fu = smooth01(u - iu), fv = smooth01(v - iv);
    const at = (a, b) => hash01(Math.imul(a, 73856093) ^ Math.imul(b, 19349663), salt);
    const top = at(iu, iv) + (at(iu + 1, iv) - at(iu, iv)) * fu, bot = at(iu, iv + 1) + (at(iu + 1, iv + 1) - at(iu, iv + 1)) * fu;
    return top + (bot - top) * fv - 0.5;
  };
  for (let k = 0; k < N; k++) {
    if (dist[k] === 0) continue;
    const d = dist[k] * step, t = smooth01(d / ease);
    const x = x0 + (k % nx) * step, z = z0 + Math.floor(k / nx) * step;
    const wave = (vnoise(x, z, 1600, 31) * 1.4 + vnoise(x, z, 600, 32) * 0.6) * amp * Math.min(1, d / 1000);
    ys[k] = ys[src[k]] + (mean - ys[src[k]]) * t + wave;
  }
  return ys;
}
