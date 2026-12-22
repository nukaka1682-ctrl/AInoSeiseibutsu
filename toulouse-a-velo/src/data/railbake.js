// 鉄道の擁壁と橋の形を、LiDAR HD の 0.5 m の地形モデル（MNT）と表面モデル（MNS）から見つける（地図データの事前取得のときに使う）。
// 5 m の地形の格子では、切り通し・盛り土の垂直の壁と、通りの上の橋の橋台がなまった斜面になる。隣を走る道の高さをその斜面に
// 広げていたので、Matabiau 駅の南の切り通し（深さ 10 m）が道の側から埋まり、盛り土は道の高さまで崩れていた。
//
// - railWalls: 線路に直角な断面で、線路の外側の垂直な段（擁壁）を探し、線路に沿ってつないで折れ線にする
// - railDecks: 通りの上を渡る鉄道の橋: 桁の左右の縁と高さ（表面モデル）、両端の橋台と翼壁の線（地形モデル）
// - bakeRail:  線路のまわりの標高だけを取得して、上の 2 つを作る（<エリア>-rail.json。world/railbridges.js が読む）
//
// 座標はローカル座標（x = 東、z = 南、m）、高さは標高（m）。dtm(x, z)・dsm(x, z) は標高を返す関数（なければ NaN）
import { LIDAR_LAYERS, fetchElevation } from './lidar.js';
import { Grid, closestOnSegment, pointInRing } from '../geo.js';

const STEP = 0.5; // 断面を読む間隔（m）
const REACH = 16; // 線路の中心から外側へ調べる距離（m）
const WALL_JUMP = 1.7; // 1.5 m の幅でこれより大きく変わる所が壁（m。45° の法面は 1.5）
const median = (a) => {
  const s = a.filter((v) => !Number.isNaN(v)).sort((p, q) => p - q);
  return s.length ? s[s.length >> 1] : NaN;
};
const quantile = (a, q) => {
  const s = a.filter((v) => !Number.isNaN(v)).sort((p, r) => p - r);
  return s.length ? s[Math.min(s.length - 1, Math.floor(s.length * q))] : NaN;
};

// 断面 P（線路の中心から外へ STEP m ごとの高さ）の中のいちばん大きな垂直の段。なければ null
// 返り値: { d: 段の位置（中心からの距離）, top, bot, rise: 外側が高い（切り通し）か }
export function wallInProfile(P, { jump = WALL_JUMP, from = 1.5 } = {}) {
  const w = Math.round(1.5 / STEP);
  let best = -1, bj = 0;
  for (let i = Math.round(from / STEP); i + w < P.length; i++) {
    const j = P[i + w] - P[i];
    if (Math.abs(j) > Math.abs(bj)) {
      bj = j;
      best = i;
    }
  }
  if (best < 0 || !(Math.abs(bj) >= jump)) return null;
  // 段の上と下: 急な所（1 m に 0.9 m より急）が続く限り両側へたどる（1 マスだけゆるい所は続きとみなす）
  const sg = Math.sign(bj), steep = 0.9 * STEP, up = (i) => (P[i + 1] - P[i]) * sg;
  let a = best, b = best + w;
  while (b + 1 < P.length && (up(b) > steep || (b + 2 < P.length && up(b + 1) > steep && up(b) > -0.1))) b++;
  while (a > 0 && (up(a - 1) > steep || (a > 1 && up(a - 2) > steep && up(a - 1) > -0.1))) a--;
  const inner = P[a], outer = median(P.slice(b, b + 3)), mid = (inner + outer) / 2;
  let d = (a + b) / 2;
  for (let i = a; i < b; i++) {
    if ((P[i] - mid) * (P[i + 1] - mid) <= 0 && P[i] !== P[i + 1]) {
      d = i + (mid - P[i]) / (P[i + 1] - P[i]);
      break;
    }
  }
  return { d: d * STEP, top: Math.max(inner, outer), bot: Math.min(inner, outer), rise: sg > 0 };
}

// 点 (x, z) から向き (nx, nz) へ出した光線が、線分の集まりに min〜max m で当たる距離（[t…]）
function rayHits(grid, segs, x, z, nx, nz, min, max) {
  const out = [];
  grid.query(Math.min(x, x + nx * max), Math.min(z, z + nz * max), Math.max(x, x + nx * max), Math.max(z, z + nz * max), (k) => {
    const [ax, az, bx, bz] = segs[k], ex = bx - ax, ez = bz - az, den = nx * ez - nz * ex;
    if (Math.abs(den) < 1e-9) return;
    const t = ((ax - x) * ez - (az - z) * ex) / den, u = ((ax - x) * nz - (az - z) * nx) / den;
    if (t > min && t < max && u >= -1e-6 && u <= 1 + 1e-6) out.push(t);
  });
  return out;
}

// 線路 rails（[{ pts }]。複線は 1 本ずつ）に沿う擁壁の線。
// nearRoad(x, z): 道のそばか（道から見えない裏庭の段は使わない。なければ全部残す）
// taken: 先に決めた線（橋台。[{ pts }]）。3 m 以内の部分は使わない。
// rise: true なら外側が高い段だけ（道の掘割り）、from: 断面を調べ始める距離（線ごとの r.from が優先）
// 返り値: [{ pts: [{ x, z, top, bot }]（上の段を左に見る向き）, cut: 切り通し（線路が下の段）か }]
export function railWalls(rails, dtm, { step = 2.5, nearRoad = null, minLen = 9, taken = [], rise: only = false } = {}) {
  const segs = [], grid = new Grid(20);
  for (const r of rails) for (let i = 0; i + 1 < r.pts.length; i++) {
    grid.insertSegment(...r.pts[i], ...r.pts[i + 1], segs.length);
    segs.push([...r.pts[i], ...r.pts[i + 1]]);
  }
  const runs = [];
  for (const r of rails) {
    // step m ごとの点（線路の向き付き）
    const S = [];
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az);
      if (L < 1e-6) continue;
      const n = Math.max(1, Math.round(L / step));
      for (let k = i ? 1 : 0; k <= n; k++) S.push({ x: ax + ((bx - ax) * k) / n, z: az + ((bz - az) * k) / n, ux: (bx - ax) / L, uz: (bz - az) / L });
    }
    for (const sd of [1, -1]) {
      const W = S.map((p) => {
        const nx = -p.uz * sd, nz = p.ux * sd;
        // 外側の同じ高さにまだ線路（掘割りでは、並ぶ車道）がある所は調べない（上の側道は数えない）
        const y0 = dtm(p.x, p.z);
        if (rayHits(grid, segs, p.x, p.z, nx, nz, 1.2, 13).some((t) => !(Math.abs(dtm(p.x + nx * t, p.z + nz * t) - y0) > 1.5))) return null;
        const P = [];
        for (let d = 0; d <= REACH + 1e-6; d += STEP) P.push((dtm(p.x + nx * d - p.ux * 0.75, p.z + nz * d - p.uz * 0.75) + dtm(p.x + nx * d, p.z + nz * d) + dtm(p.x + nx * d + p.ux * 0.75, p.z + nz * d + p.uz * 0.75)) / 3);
        if (P.some(Number.isNaN)) return null;
        const w = wallInProfile(P, { from: r.from || 1.5 });
        return w && (!only || w.rise) ? w : null;
      });
      // 外れた点（まわりの中央値から 1.5 m 以上ずれた段・向きの違う段）を捨て、5 点までの抜けを埋める
      const ok = W.map((w, i) => {
        if (!w) return null;
        const near = W.slice(Math.max(0, i - 5), i + 6).filter(Boolean);
        const same = near.filter((q) => q.rise === w.rise);
        if (same.length < 4 || same.length * 2 <= near.length) return null;
        return Math.abs(w.d - median(same.map((q) => q.d))) < 1.5 ? w : null;
      });
      for (let i = 0; i < ok.length; i++) {
        if (!ok[i]) continue;
        const run = [i];
        let j = i;
        for (;;) {
          let k = j + 1;
          while (k < ok.length && k - j <= 6 && !ok[k]) k++;
          if (k >= ok.length || k - j > 6 || !ok[k] || ok[k].rise !== ok[i].rise || Math.abs(ok[k].d - ok[j].d) > 1.6) break;
          run.push(k);
          j = k;
        }
        // 抜けた点を埋めて、前後 3 点でならす
        const Q = [];
        for (let m = 0; m < run.length; m++) {
          const a = run[m], b = run[m + 1];
          Q.push({ i: a, d: ok[a].d, top: ok[a].top, bot: ok[a].bot });
          for (let k = a + 1; b != null && k < b; k++) {
            const t = (k - a) / (b - a);
            Q.push({ i: k, d: ok[a].d + (ok[b].d - ok[a].d) * t, top: ok[a].top + (ok[b].top - ok[a].top) * t, bot: ok[a].bot + (ok[b].bot - ok[a].bot) * t });
          }
        }
        const pts = Q.map((q, m) => {
          const win = Q.slice(Math.max(0, m - 3), m + 4), av = (f) => win.reduce((s, v) => s + f(v), 0) / win.length;
          const p = S[q.i], d = av((v) => v.d);
          return { x: p.x - p.uz * sd * d, z: p.z + p.ux * sd * d, top: av((v) => v.top), bot: av((v) => v.bot) };
        });
        // 上の段を左に見る向き: 線路の右（sd = 1）で外側が高い → 線路の向きに進むと上は右なので逆にする
        const rise = ok[i].rise;
        if ((sd > 0) === rise) pts.reverse();
        runs.push({ pts, cut: rise });
        i = j;
      }
    }
  }
  return mergeRuns(runs, { nearRoad, minLen, taken });
}

const lengthOf = (pts) => pts.reduce((s, p, i) => (i ? s + Math.hypot(p.x - pts[i - 1].x, p.z - pts[i - 1].z) : 0), 0);

// 重なる線（並んだ線路から見た同じ壁）を 1 本にし、端の近い線をつなぎ、道のそばの部分だけ残して間引く
function mergeRuns(runs, { nearRoad, minLen, taken }) {
  runs.sort((a, b) => lengthOf(b.pts) - lengthOf(a.pts));
  const kept = [], grid = new Grid(10), segs = [];
  const add = (pts) => {
    for (let i = 0; i + 1 < pts.length; i++) {
      grid.insertSegment(pts[i].x, pts[i].z, pts[i + 1].x, pts[i + 1].z, segs.length);
      segs.push([pts[i].x, pts[i].z, pts[i + 1].x, pts[i + 1].z]);
    }
  };
  for (const w of taken) add(w.pts);
  const near3 = (p) => {
    let hit = false;
    grid.queryPoint(p.x, p.z, 3, (k) => {
      if (!hit && closestOnSegment(p.x, p.z, ...segs[k]).d2 < 9) hit = true;
    });
    return hit;
  };
  for (const r of runs) {
    let cur = [];
    const parts = [];
    for (const p of r.pts) {
      if (near3(p)) {
        if (cur.length > 1) parts.push(cur);
        cur = [];
      } else cur.push(p);
    }
    if (cur.length > 1) parts.push(cur);
    for (const pts of parts) {
      if (lengthOf(pts) < 5) continue;
      kept.push({ pts, cut: r.cut });
      add(pts);
    }
  }
  // 端どうしが 8 m 以内で、向きがそろう線をつなぐ
  const dir = (pts, end) => {
    const a = end ? pts[Math.max(0, pts.length - 4)] : pts[0], b = end ? pts[pts.length - 1] : pts[Math.min(pts.length - 1, 3)], l = Math.hypot(b.x - a.x, b.z - a.z) || 1;
    return [(b.x - a.x) / l, (b.z - a.z) / l];
  };
  for (let again = true; again;) {
    again = false;
    for (let i = 0; i < kept.length && !again; i++) {
      for (let j = 0; j < kept.length && !again; j++) {
        if (i === j || kept[i].cut !== kept[j].cut) continue;
        const A = kept[i].pts, B = kept[j].pts, a = A[A.length - 1], b = B[0];
        if (Math.hypot(a.x - b.x, a.z - b.z) > 8) continue;
        const [ux, uz] = dir(A, true), [vx, vz] = dir(B, false);
        if (ux * vx + uz * vz < 0.7) continue;
        kept[i] = { pts: A.concat(B), cut: kept[i].cut };
        kept.splice(j, 1);
        again = true;
      }
    }
  }
  const out = [];
  for (const r of kept) {
    // 道のそばの点が続く部分（前後 12 m まで延ばす）
    let mask = r.pts.map(() => true);
    if (nearRoad) {
      const near = r.pts.map((p) => nearRoad(p.x, p.z));
      mask = r.pts.map((p) => r.pts.some((q, j) => near[j] && Math.hypot(q.x - p.x, q.z - p.z) < 12));
    }
    let cur = [];
    const flush = () => {
      if (cur.length > 1 && lengthOf(cur) >= minLen) out.push({ pts: thin(cur), cut: r.cut });
      cur = [];
    };
    r.pts.forEach((p, i) => {
      if (mask[i]) cur.push(p);
      else flush();
    });
    flush();
  }
  return out;
}

// 折れ線の点を間引く（線からのずれ 0.3 m・高さのずれ 0.3 m まで。点の間隔は maxGap m まで）
function thin(pts, tol = 0.3, maxGap = 12) {
  const keep = new Uint8Array(pts.length);
  keep[0] = keep[pts.length - 1] = 1;
  const stack = [[0, pts.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    if (b - a < 2) continue;
    const A = pts[a], B = pts[b], L = Math.hypot(B.x - A.x, B.z - A.z);
    let worst = -1, wd = L > maxGap ? 0 : 1;
    for (let i = a + 1; i < b; i++) {
      const p = pts[i], c = closestOnSegment(p.x, p.z, A.x, A.z, B.x, B.z);
      const e = Math.max(Math.sqrt(c.d2) / tol, Math.abs(p.top - A.top - (B.top - A.top) * c.t) / tol, Math.abs(p.bot - A.bot - (B.bot - A.bot) * c.t) / tol);
      if (e > wd) {
        wd = e;
        worst = i;
      }
    }
    if (worst < 0 && L > maxGap) worst = (a + b) >> 1;
    if (worst < 0) continue;
    keep[worst] = 1;
    stack.push([a, worst], [worst, b]);
  }
  return pts.filter((_, i) => keep[i]);
}

// 続きの橋の線（端が同じ点）を 1 本につなぐ。lines: [{ pts, tracks }]
export function chainAxes(lines) {
  const out = lines.map((l) => ({ ...l, pts: l.pts.map((p) => [...p]) }));
  const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.6;
  for (let again = true; again;) {
    again = false;
    for (let i = 0; i < out.length && !again; i++) {
      for (let j = 0; j < out.length && !again; j++) {
        if (i === j || out[i].tracks !== out[j].tracks) continue;
        const A = out[i].pts, B = out[j].pts;
        let P = null;
        if (near(A[A.length - 1], B[0])) P = [...A, ...B.slice(1)];
        else if (near(A[A.length - 1], B[B.length - 1])) P = [...A, ...B.slice(0, -1).reverse()];
        else if (near(A[0], B[0])) P = [...A.slice().reverse(), ...B.slice(1)];
        if (!P) continue;
        // 折り返す（スイッチの反対側の）線はつながない
        const k = A.length - 1, d = (p, q) => {
          const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
          return [(q[0] - p[0]) / l, (q[1] - p[1]) / l];
        };
        const [ux, uz] = d(P[k - 1], P[k]), [vx, vz] = d(P[k], P[k + 1]);
        if (ux * vx + uz * vz < 0.8) continue;
        out[i] = { ...out[i], pts: P };
        out.splice(j, 1);
        again = true;
      }
    }
  }
  return out;
}

// 橋の線 1 本の上の座標: s は線の始点からの距離（両端の外は端の向きに延ばす）、e は右（進む向きの右 = (-uz, ux)）への距離
function axisFrame(pts) {
  const cum = [0];
  for (let i = 0; i + 1 < pts.length; i++) cum.push(cum[i] + Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]));
  const length = cum[cum.length - 1];
  const at = (s, e = 0) => {
    let i = 0;
    while (i + 2 < pts.length && s > cum[i + 1]) i++;
    const [ax, az] = pts[i], [bx, bz] = pts[i + 1], L = cum[i + 1] - cum[i] || 1, t = (s - cum[i]) / L, ux = (bx - ax) / L, uz = (bz - az) / L;
    return [ax + (bx - ax) * t - uz * e, az + (bz - az) * t + ux * e];
  };
  return { length, at };
}

// 直線 y = a + b·s（外れ値に強い: gap m より離れた 2 点の傾きの中央値）
function robustLine(ss, ys, gap = 3) {
  const sl = [];
  for (let i = 0; i < ss.length; i++) for (let j = i + 1; j < ss.length; j++) if (Math.abs(ss[j] - ss[i]) > gap) sl.push((ys[j] - ys[i]) / (ss[j] - ss[i]));
  const b = sl.length ? median(sl) : 0, a = median(ys.map((y, i) => y - b * ss[i]));
  return (s) => a + b * s;
}

// 桁の縁（線からの距離）の線: 隣の木・建物で外へ広がった所を避けるため、0.4 m 以内に乗る点のいちばん多い直線
// （傾きはなるべく 0。長い橋は一定の幅）
function edgeLine(ss, vs, len) {
  let best = null;
  const n = ss.length;
  for (const m of len < 90 ? [0, 0.025, -0.025, 0.05, -0.05, 0.075, -0.075, 0.1, -0.1, 0.15, -0.15, 0.2, -0.2] : [0]) {
    for (let i = 0; i < n; i++) {
      const a = vs[i] - m * ss[i];
      let c = 0;
      for (let j = 0; j < n; j++) if (Math.abs(vs[j] - a - m * ss[j]) < 0.4) c++;
      const score = c / n - Math.abs(m) * 1.5 - vs[i] * 0.004;
      if (!best || score > best.score) best = { score, a, m };
    }
  }
  return (s) => Math.max(1.8, Math.min(26, best.a + best.m * Math.max(-4, Math.min(len + 4, s))));
}

// 通りの上を渡る鉄道の橋の桁と橋台。axes: 橋の線（chainAxes の結果）。
// 返り値: { decks: [{ L, R: [[x, z, y]…]（始めの端から終わりの端まで、左右の縁を同じ数の点で。y: 桁の上のバラストの標高）, low: 下の地面の標高, s0, s1 }],
//           walls: [{ pts: [{ x, z, top, bot, on: 桁の下か }], deck: 桁の番号 }]（橋台と翼壁。上の段を左に見る向き） }
export function railDecks(axes, dtm, dsm) {
  const decks = [], walls = [];
  const inside = (x, z) => decks.some((d) => pointInRing(x, z, [...d.L, ...d.R.slice().reverse()]));
  for (const ax of [...axes].sort((a, b) => b.tracks - a.tracks || lengthOfPts(b.pts) - lengthOfPts(a.pts))) {
    const fr = axisFrame(ax.pts), L = fr.length;
    if (inside(...fr.at(L / 2))) continue; // 隣の線の桁の中（何本も並ぶ線路の広い桁）
    const EXT = 16, ss = [];
    for (let s = -EXT; s <= L + EXT + 1e-6; s += 1) ss.push(s);
    // 桁の上の高さ: 線路の上の表面モデル（架線柱・信号・列車は外れ値）
    const ys = ss.map((s) => median([-1, -0.5, 0, 0.5, 1].map((e) => dsm(...fr.at(s, e)))));
    let yAt;
    if (L < 90) yAt = robustLine(ss, ys);
    else {
      const sm = ss.map((s, i) => median(ys.slice(Math.max(0, i - 12), i + 13)));
      yAt = (s) => sm[Math.max(0, Math.min(sm.length - 1, Math.round(s + EXT)))];
    }
    const drop = (s, e) => yAt(s) - dtm(...fr.at(s, e));
    // 桁の下の地面: 線の下で 1.8 m 以上低い所の低い方
    const gap = ss.filter((s) => s >= -4 && s <= L + 4 && drop(s, 0) > 1.8);
    if (gap.length < 4) continue; // 下に何もない（盛り土・平らな所を橋にした線）
    const low = quantile(gap.map((s) => dtm(...fr.at(s, 0))), 0.25);
    // 左右の縁: 表面モデルが桁の高さのまま続く所まで
    const edge = (s, sd) => {
      let last = 0, miss = 0;
      for (let e = 0.5; e <= 26; e += 0.5) {
        const v = dsm(...fr.at(s, e * sd)) - yAt(s);
        if (v > -1.2 && v < 2.2) {
          last = e;
          miss = 0;
        } else if (++miss > 1) break;
      }
      return last + 0.25;
    };
    const inner = gap.filter((s) => s > 1 && s < L - 1), es = inner.length >= 4 ? inner : gap;
    const eR = edgeLine(es, es.map((s) => edge(s, 1)), L), eL = edgeLine(es, es.map((s) => edge(s, -1)), L);
    // 両端: 桁の幅の中の 0.5 m ごとの線の上で、橋の下から外へたどって、地面が桁と下の地面の真ん中より高くなる所。
    // 橋台はまっすぐなので、その点に直線を当てる（盛り土の角が丸く崩れた所は外れ値になる）
    const high = (s, e) => dtm(...fr.at(s, e)) > (yAt(s) + low) / 2;
    const reachEnd = (e, mid, dirn) => {
      for (let k = 0; k <= 2 * (L + 2 * EXT); k++) {
        const s = mid + dirn * k * 0.5;
        if (high(s, e) && high(s + dirn * 0.5, e) && high(s + dirn, e)) return s;
      }
      return NaN;
    };
    const mid0 = median(gap), wL = eL(L / 2) - 0.8, wR = eR(L / 2) - 0.8;
    const E = [], S0 = [], S1 = [];
    for (const sd of [1, -1]) {
      let mid = mid0;
      for (let e = sd > 0 ? 0 : -0.5; Math.abs(e) <= (sd > 0 ? wR : wL); e += 0.5 * sd) {
        const a = reachEnd(e, mid, -1), b = reachEnd(e, mid, 1);
        if (Number.isNaN(a) || Number.isNaN(b) || b - a < 3) continue;
        E.push(e);
        S0.push(a);
        S1.push(b);
        mid = (a + b) / 2;
      }
    }
    if (E.length < 5) continue;
    const span = Math.max(...E) - Math.min(...E), f0 = robustLine(E, S0, span / 3), f1 = robustLine(E, S1, span / 3);
    const end = (f, s, e) => Math.max(s - 1.7 * Math.abs(e) - 1, Math.min(s + 1.7 * Math.abs(e) + 1, f(e)));
    const c0 = f0(0), c1 = f1(0);
    const sL = [end(f0, c0, -eL(c0)), end(f1, c1, -eL(c1))], sR = [end(f0, c0, eR(c0)), end(f1, c1, eR(c1))];
    if (sL[1] - sL[0] < 3 || sR[1] - sR[0] < 3) continue;
    const Lp = [], Rp = [];
    const put = (a, b) => {
      Lp.push([...fr.at(a, -eL(a)), yAt(a)]);
      Rp.push([...fr.at(b, eR(b)), yAt(b)]);
    };
    put(sL[0], sR[0]);
    const m0 = Math.max(sL[0], sR[0]), m1 = Math.min(sL[1], sR[1]), n = Math.floor((m1 - m0) / 8);
    for (let k = 1; k < n; k++) put(m0 + ((m1 - m0) * k) / n, m0 + ((m1 - m0) * k) / n);
    put(sL[1], sR[1]);
    const id = decks.length;
    decks.push({ L: Lp, R: Rp, low, tracks: ax.tracks, len: L });
    // 橋台: 両端で左右の縁の端を結ぶ線。その先は、裏が高い間だけ延ばす（翼壁）
    for (const end of [0, 1]) {
      const A = Lp[end ? Lp.length - 1 : 0], B = Rp[end ? Rp.length - 1 : 0], W = Math.hypot(B[0] - A[0], B[1] - A[1]);
      const ux = (B[0] - A[0]) / W, uz = (B[1] - A[1]) / W;
      // 桁の中へ向く向き f
      const c = fr.at(L / 2), sx = c[0] - (A[0] + B[0]) / 2, sz = c[1] - (A[1] + B[1]) / 2;
      let fx = -uz, fz = ux;
      if (fx * sx + fz * sz < 0) [fx, fz] = [-fx, -fz];
      const level = (t, from, to) => {
        const v = [];
        for (let d = from; d <= to + 1e-6; d += 0.5) v.push(dtm(A[0] + ux * t + fx * d, A[1] + uz * t + fz * d));
        return median(v);
      };
      const pts = [];
      const add = (t) => {
        const on = t >= -0.01 && t <= W + 0.01, k = Math.max(0, Math.min(1, t / W)), y = A[2] + (B[2] - A[2]) * k;
        const back = level(t, -4, -1.5), bot = level(t, 1.5, 4);
        const top = on ? y : Math.min(y, back);
        pts.push({ t, on, x: A[0] + ux * t, z: A[1] + uz * t, top, bot: Math.min(bot, top) });
        return top - bot;
      };
      for (let t = 0; t < W; t += 3) add(t);
      add(W);
      for (const sd of [-1, 1]) {
        for (let k = 1; k <= 16; k++) {
          const t = sd < 0 ? -k * 1.5 : W + k * 1.5;
          const jump = level(t, -2, -1) - level(t, 1, 2);
          const h = add(t);
          if (h < 0.8 || (k > 5 && jump < WALL_JUMP * 0.8)) {
            pts.pop();
            break;
          }
        }
      }
      pts.sort((p, q) => p.t - q.t);
      // 上の段（桁の外側）を左に見る向き: 進む向き (ux, uz) の右が (-uz, ux)。f が右ならそのまま
      if (-uz * fx + ux * fz < 0) pts.reverse();
      walls.push({ pts: pts.map(({ x, z, top, bot, on }) => ({ x, z, top, bot, on })), deck: id });
    }
  }
  return { decks, walls };
}
const lengthOfPts = (pts) => pts.reduce((s, p, i) => (i ? s + Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) : 0), 0);

// 線路のまわりだけの標高（size m 四方の区画ごとに取得）
export class ElevationPatches {
  constructor(proj, { size = 200, cell = 0.5 } = {}) {
    Object.assign(this, { proj, size, cell, n: Math.round(size / cell), tiles: new Map() });
  }

  need(x, z, r) {
    const s = this.size;
    for (let i = Math.floor((x - r) / s); i <= Math.floor((x + r) / s); i++) for (let j = Math.floor((z - r) / s); j <= Math.floor((z + r) / s); j++) {
      const k = `${i},${j}`;
      if (!this.tiles.has(k)) this.tiles.set(k, { i, j });
    }
  }

  async fetch({ concurrency = 6, onStatus = () => {} } = {}) {
    const queue = [...this.tiles.values()].filter((t) => !t.dtm), total = queue.length;
    let done = 0;
    const worker = async () => {
      while (queue.length) {
        const t = queue.shift(), s = this.size;
        const [n, w] = this.proj.unproject(t.i * s, t.j * s), [so, e] = this.proj.unproject((t.i + 1) * s, (t.j + 1) * s);
        const bb = { n, w, s: so, e };
        const [a, b] = await Promise.all([fetchElevation(LIDAR_LAYERS.dtm, bb, this.n, this.n, { concurrency: 1 }), fetchElevation(LIDAR_LAYERS.dsm, bb, this.n, this.n, { concurrency: 1 })]);
        t.dtm = a.data;
        t.dsm = b.data;
        onStatus(`鉄道: 標高 ${++done}/${total}`);
      }
    };
    await Promise.all(Array.from({ length: Math.min(concurrency, total) }, worker));
  }

  read(layer) {
    const { size, cell, n, tiles } = this;
    return (x, z) => {
      const i = Math.floor(x / size), j = Math.floor(z / size), t = tiles.get(`${i},${j}`);
      if (!t || !t[layer]) return NaN;
      const c = Math.min(n - 1, Math.floor((x - i * size) / cell)), r = Math.min(n - 1, Math.floor((z - j * size) / cell));
      return t[layer][r * n + c];
    };
  }
}

// エリアの鉄道（トンネルを除く）の擁壁と橋。parsed/proj: そのエリアの地図。返り値は <エリア>-rail.json の中身（緯度経度・標高）
export async function bakeRail({ parsed, proj, patches = null, onStatus = () => {} }) {
  const rails = parsed.rails.filter((r) => r.type === 'rail');
  const P = patches || new ElevationPatches(proj);
  for (const r of rails) for (let i = 0; i + 1 < r.pts.length; i++) {
    const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az) / 20));
    for (let k = 0; k <= n; k++) P.need(ax + ((bx - ax) * k) / n, az + ((bz - az) * k) / n, r.bridge ? 45 : 22);
  }
  await P.fetch({ onStatus });
  const dtm = P.read('dtm'), dsm = P.read('dsm'), bridges = railDecks(railAxes(rails), dtm, dsm);
  // 橋の下をくぐる道のまわりの標高も取得する
  const under = underRoads(parsed.roads, bridges.decks);
  for (const { pts } of under) for (let i = 0; i + 1 < pts.length; i++) {
    const [ax, az] = pts[i], [bx, bz] = pts[i + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az) / 20));
    for (let k = 0; k <= n; k++) P.need(ax + ((bx - ax) * k) / n, az + ((bz - az) * k) / n, 22);
  }
  await P.fetch({ onStatus });
  return railFromElevation({ rails, roads: parsed.roads, proj, dtm, dsm, bridges, under });
}

// 橋の下をくぐる車道の線を、橋から reach m までつないで返す（[{ pts, from: 断面を調べ始める距離 }]。同じ点で終わる道を続ける）。
// decks: 鉄道の桁。道の橋（運河沿いの大通りが、橋の下を掘割りでくぐる Port Saint-Étienne・Port Saint-Sauveur）は地図の橋の線から。
// 高速道路（A620）の高架の下は、利用者のストリートビューで決めた擁壁（bridges.js の conditionUnderpasses）のまま
const DRIVE = /^(primary|secondary|tertiary|unclassified|residential|living_street|service)(_link)?$/;
export function underRoads(roads, decks, reach = 130) {
  const ends = new Map(), key = (p) => `${Math.round(p[0] * 2)},${Math.round(p[1] * 2)}`;
  const cars = roads.filter((r) => DRIVE.test(r.type) && !r.bridge && !r.tunnel);
  for (const r of cars) for (const p of [r.pts[0], r.pts[r.pts.length - 1]]) ends.set(key(p), (ends.get(key(p)) || []).concat(r));
  // hits: 橋の下をくぐる道 → くぐる所の、道の始点からの距離 [最小, 最大]
  const hits = new Map(), cross = (r, s) => {
    const h = hits.get(r);
    if (!h) hits.set(r, [s, s]);
    else [h[0], h[1]] = [Math.min(h[0], s), Math.max(h[1], s)];
  };
  const over = new Grid(30), os = [];
  for (const b of roads) {
    if (!b.bridge || b.tunnel || b.type === 'steps' || /^motorway/.test(b.type)) continue;
    for (let i = 0; i + 1 < b.pts.length; i++) {
      over.insertSegment(...b.pts[i], ...b.pts[i + 1], os.length);
      os.push([...b.pts[i], ...b.pts[i + 1]]);
    }
  }
  for (const r of cars) for (let i = 0, s = 0; i + 1 < r.pts.length; i++) {
    const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az);
    // 端の点だけで触れる（橋につながる）道は、くぐっていない
    if (L > 1e-6) for (const t of rayHits(over, os, ax, az, (bx - ax) / L, (bz - az) / L, i ? -1e-6 : 1, i + 2 < r.pts.length ? L : L - 1)) cross(r, s + t);
    s += L;
  }
  for (const d of decks) {
    const ring = [...d.L, ...d.R.slice().reverse()];
    for (const r of cars) for (let i = 0, s = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az), n = Math.max(1, Math.ceil(L / 2));
      for (let k = 0; k <= n; k++) if (pointInRing(ax + ((bx - ax) * k) / n, az + ((bz - az) * k) / n, ring)) cross(r, s + (L * k) / n);
      s += L;
    }
  }
  // 道の端ごとの、橋からの道のり（近い順に広げる）。reach m までの端につながる道を足す
  const far = new Map(), queue = [];
  const reachEnd = (p, d) => {
    const k = key(p);
    if (d > reach || far.get(k) <= d) return;
    far.set(k, d);
    queue.push([d, k]);
  };
  const out = new Set(hits.keys());
  for (const [r, [s0, s1]] of hits) {
    reachEnd(r.pts[0], s0);
    reachEnd(r.pts[r.pts.length - 1], lengthOfPts(r.pts) - s1);
  }
  while (queue.length) {
    queue.sort((a, b) => b[0] - a[0]);
    const [d, k] = queue.pop();
    if (far.get(k) < d) continue;
    for (const r of ends.get(k) || []) {
      out.add(r);
      if (hits.has(r)) continue;
      const L = lengthOfPts(r.pts);
      reachEnd(key(r.pts[0]) === k ? r.pts[r.pts.length - 1] : r.pts[0], d + L);
    }
  }
  return [...out].map((r) => ({ pts: r.pts, from: (r.width || 4) / 2 }));
}

// 線路の橋の線（複線は元の 1 本に戻し、続きの橋をつなぐ）
function railAxes(rails) {
  const seen = new Set(), axes = [];
  for (const r of rails) {
    if (!r.bridge || seen.has(r.axis)) continue;
    seen.add(r.axis);
    axes.push({ pts: r.axis, tracks: r.tracks || 1 });
  }
  return chainAxes(axes);
}

// 標高の関数から（取得と分けて試せるように）
export function railFromElevation({ rails, roads, proj, dtm, dsm, bridges = railDecks(railAxes(rails), dtm, dsm), under: low = underRoads(roads, bridges.decks) }) {
  const { decks, walls: abut } = bridges;
  // 道（橋・トンネルを除く）のそば: 道の縁から 12 m
  const rg = new Grid(30), rs = [];
  for (const r of roads) {
    if (r.bridge || r.tunnel) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      rg.insertSegment(...r.pts[i], ...r.pts[i + 1], rs.length);
      rs.push([...r.pts[i], ...r.pts[i + 1], (r.width || 3) / 2 + 12]);
    }
  }
  const nearRoad = (x, z) => {
    let hit = false;
    rg.queryPoint(x, z, 24, (k) => {
      const [a, b, c, d, lim] = rs[k];
      if (!hit && closestOnSegment(x, z, a, b, c, d).d2 < lim * lim) hit = true;
    });
    return hit;
  };
  // 線路に沿う壁（橋の区間は橋台で決めるので調べない）
  const side = railWalls(rails.filter((r) => !r.bridge), dtm, { nearRoad, taken: abut });
  // 橋の下をくぐる道の掘割りの壁: 桁の下を通る車道を、桁から 130 m までたどって、道の両側の断面から同じように探す
  const under = railWalls(low, dtm, { minLen: 6, taken: abut.concat(side), rise: true });
  const r7 = (v) => Math.round(v * 1e7) / 1e7, r2 = (v) => Math.round(v * 100) / 100;
  const ll = (x, z) => proj.unproject(x, z).map(r7);
  return {
    version: 1,
    // 点は [緯度, 経度, 上の標高, 下の標高]。橋台（abut）は 5 つ目に、桁の下なら 1（翼壁は 0）
    walls: [
      ...side.map((w) => ({ kind: w.cut ? 'cut' : 'fill', pts: w.pts.map((p) => [...ll(p.x, p.z), r2(p.top), r2(p.bot)]) })),
      ...under.map((w) => ({ kind: 'road', pts: w.pts.map((p) => [...ll(p.x, p.z), r2(p.top), r2(p.bot)]) })),
      ...abut.map((w) => ({ kind: 'abut', deck: w.deck, pts: w.pts.map((p) => [...ll(p.x, p.z), r2(p.top), r2(p.bot), p.on ? 1 : 0]) })),
    ],
    decks: decks.map((d) => ({ low: r2(d.low), tracks: d.tracks, L: d.L.map(([x, z, y]) => [...ll(x, z), r2(y)]), R: d.R.map(([x, z, y]) => [...ll(x, z), r2(y)]) })),
  };
}
