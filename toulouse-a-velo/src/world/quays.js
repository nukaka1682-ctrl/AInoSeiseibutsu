// 岸壁（河岸の垂直の壁）: 事前取得で 0.5 m の地形モデルから見つけた線（data/quaybake.js、地形のファイルの quays）を
// ローカル座標の壁の線分にして、道・橋の所で切る。three.js を使わない（単体テストできる）。
// 地形（terrain.js の setCliffs）は線の所で上の段と下の段に切れ、ground.js がその線にレンガの壁と手すり壁を立てる。
import { Grid, closestOnSegment } from '../geo.js';
import { CAR_ROADS } from './parse.js';
import { DATUM } from './terrain.js';

const median3 = (a, b, c) => Math.max(Math.min(a, b), Math.min(Math.max(a, b), c));

// 岸壁の線（緯度経度と標高）をローカル座標の折れ線にする。高さは前後の点との中央値でならし、step m 以下ごとに点を足す。
// 返り値: [{ pts: [{ x, z, top, bot, wet }]（上の段を左に見る向き。top・bot は y = 標高 − DATUM）}]
export function quayChains(lines, proj, step = 2.5) {
  const out = [];
  for (const line of lines || []) {
    const raw = line.pts.map(([lat, lon, top, bot, wet]) => {
      const [x, z] = proj.project(lat, lon);
      return { x, z, top: top - DATUM, bot: bot - DATUM, wet: !!wet };
    });
    if (raw.length < 2) continue;
    const sm = raw.map((p, i) => {
      const a = raw[Math.max(0, i - 1)], b = raw[Math.min(raw.length - 1, i + 1)];
      return { ...p, top: median3(a.top, p.top, b.top), bot: median3(a.bot, p.bot, b.bot) };
    });
    const pts = [sm[0]];
    for (let i = 0; i + 1 < sm.length; i++) {
      const a = sm[i], b = sm[i + 1], L = Math.hypot(b.x - a.x, b.z - a.z), n = Math.max(1, Math.ceil(L / step));
      for (let j = 1; j <= n; j++) {
        const t = j / n;
        pts.push({ x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t, top: a.top + (b.top - a.top) * t, bot: a.bot + (b.bot - a.bot) * t, wet: t < 0.5 ? a.wet : b.wet });
      }
    }
    out.push({ pts });
  }
  return out;
}

// 2 つの線分の交点（なければ null）。返り値 { x, z, t（AB の上の位置 0〜1）, sin（交わる角度の sin の絶対値）}
function crossing(ax, az, bx, bz, cx, cz, dx, dz) {
  const rx = bx - ax, rz = bz - az, sx = dx - cx, sz = dz - cz, den = rx * sz - rz * sx;
  if (Math.abs(den) < 1e-9) return null;
  const t = ((cx - ax) * sz - (cz - az) * sx) / den, u = ((cx - ax) * rz - (cz - az) * rx) / den;
  if (t < 0 || t > 1 || u < 0 || u > 1) return null;
  return { x: ax + rx * t, z: az + rz * t, t, sin: Math.abs(den) / (Math.hypot(rx, rz) * Math.hypot(sx, sz)) };
}

// 壁を切る所:
// - 橋の道の幅の中（橋の下を横切る壁は、当たり判定が橋の上の自転車を止めてしまう）
// - 地面の道・トンネルの道が壁の線を横切る所（車道は幅の半分 + 1 m、小道は幅の半分 + 0.6 m。坂や階段で段を下りる道が通れるように）。
//   小道が壁に沿って浅い角度（sin が crossSin 未満）で交わる所は切らない（河岸の縁の自転車道・壁の足元の遊歩道の線のずれ）
// 残った部分のうち minLen m より短いものは捨てる。端から taper m の間は端の重み（ea・eb）を 0 から 1 へ（段の高さがすぼむ）。
// skip(x, z): true の点を含む線分も捨てる（手で決めた岸壁の近くなど）
// 返り値: 壁の線分 [{ ax, az, bx, bz, nx, nz, at, bt, ab, bb, ea, eb, wet }]（n: 下の段へ向く向き）
export function quaySegments(chains, roads = [], { minLen = 6, taper = 6, crossSin = 0.2, skip = null } = {}) {
  const grid = new Grid(25), rsegs = [];
  for (const r of roads) {
    if (!r.pts || r.pts.length < 2) continue;
    const under = !!r.bridge; // 橋の下の壁は、橋の上の自転車の当たり判定になるので作らない
    for (let i = 0; i + 1 < r.pts.length; i++) {
      grid.insertSegment(r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1], rsegs.length);
      rsegs.push({ ax: r.pts[i][0], az: r.pts[i][1], bx: r.pts[i + 1][0], bz: r.pts[i + 1][1], half: (r.width || 2.5) / 2, ext: r.span ? Math.max(r.span.extL, r.span.extR) : 0, under, car: CAR_ROADS.has(r.type) || r.type === 'service' || r.type === 'living_street', steps: r.type === 'steps', tunnel: !!r.tunnel });
    }
  }
  const out = [];
  for (const { pts, solid, spec } of chains) {
    const n = pts.length - 1;
    if (n < 1) continue;
    const S = [0];
    for (let i = 0; i < n; i++) S.push(S[i] + Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].z - pts[i].z));
    const cut = new Uint8Array(n), deck = new Uint8Array(n);
    const cutAround = (s, half) => {
      for (let i = 0; i < n; i++) if (S[i + 1] > s - half && S[i] < s + half) cut[i] = 1;
    };
    for (let i = 0; i < n; i++) {
      const a = pts[i], b = pts[i + 1], mx = (a.x + b.x) / 2, mz = (a.z + b.z) / 2;
      if (skip && (skip(a.x, a.z) || skip(b.x, b.z))) cut[i] = 1;
      if (a.gap != null) continue; // トンネルの口: くぐる道はここで切れている（underpassdata.js）
      const seen = new Set();
      grid.query(Math.min(a.x, b.x) - 12, Math.min(a.z, b.z) - 12, Math.max(a.x, b.x) + 12, Math.max(a.z, b.z) + 12, (k) => {
        if (seen.has(k)) return;
        seen.add(k);
        const r = rsegs[k];
        if (r.under && spec?.bridge) { // 高架の下の擁壁: 切らない。橋面の幅の中では手すり壁だけなくす（高架の路面を横切っていた）
          const lim = Math.max(r.ext, r.half + (r.car ? 2 : 0.3)); // 測った橋（spandata.js）は橋面の本当の幅まで
          if (closestOnSegment(mx, mz, r.ax, r.az, r.bx, r.bz).d2 < lim * lim) deck[i] = 1;
          return;
        }
        if (r.tunnel) return; // 地下道は壁の下をくぐる（壁を切らない。Pont Saint-Pierre の取り付けの下の車の地下道）
        if (r.under) {
          const lim = r.half + 1;
          if (closestOnSegment(mx, mz, r.ax, r.az, r.bx, r.bz).d2 < lim * lim || closestOnSegment(a.x, a.z, r.ax, r.az, r.bx, r.bz).d2 < lim * lim) cut[i] = 1;
          return;
        }
        // 小道の幅の中に入る壁（寄せきれなかった所）は立てない（道筋どおりに走る自転車をふさがない）
        if (solid && !r.car) return; // 写真で決めた岸壁は、小道では切らない（横切る小道は snapPathsToQuays が切り離す）
        if (!r.car && !r.steps && closestOnSegment(mx, mz, r.ax, r.az, r.bx, r.bz).d2 < (r.half + 0.9) ** 2) cut[i] = 1;
        const c = crossing(a.x, a.z, b.x, b.z, r.ax, r.az, r.bx, r.bz);
        if (!c) return;
        // 小道がごく浅く交わる所（sin < crossSin）は切らない（線のずれの残り。ふつうは snapPathsToQuays が先に寄せてある）
        if (!r.car && !r.steps && !r.tunnel && c.sin < crossSin) return;
        cutAround(S[i] + c.t * (S[i + 1] - S[i]), Math.min(12, (r.half + (r.car ? 1 : 0.6)) / Math.max(0.3, c.sin)));
      });
    }
    for (let i = 0; i < n; i++) {
      if (cut[i]) continue;
      let j = i;
      while (j + 1 < n && !cut[j + 1]) j++;
      const s0 = S[i], s1 = S[j + 1];
      if (s1 - s0 >= minLen) {
        const e = (s) => (solid && !spec?.taper ? 1 : Math.min(1, (s - s0) / taper, (s1 - s) / taper));
        for (let k = i; k <= j; k++) {
          const a = pts[k], b = pts[k + 1], L = S[k + 1] - S[k];
          if (L < 1e-6) continue;
          out.push({
            ax: a.x, az: a.z, bx: b.x, bz: b.z, nx: -(b.z - a.z) / L, nz: (b.x - a.x) / L,
            at: a.top, bt: b.top, ab: a.bot, bb: b.bot, ea: Math.max(0, e(S[k])), eb: Math.max(0, e(S[k + 1])), wet: a.wet && b.wet, stone: !!spec?.stone, concrete: spec?.concrete || false, plain: !!spec?.plain, noParapet: spec?.parapet === false || !!deck[k] || !!a.open, deck: !!deck[k], gap: a.gap, railing: spec?.railing, coping: !!spec?.coping,
          });
        }
      }
      i = j;
    }
  }
  return out;
}

// 段のついたまま終わる壁の端（手で決めた岸壁の端。すぼめない）を、続く壁の線につなぐ。なぞった線は手で決めた岸壁の 1〜5 m 手前で
// 終わる（すぼむ）ので、そのあいだは、両側を上の段と下の段に切った地面が閉じず、地面に穴が開いていた。
// - reach m 以内に向かい合う端（終わり → はじまり）があれば、まっすぐな壁でつなぎ、相手の端のすぼみをなくす
// - なければ、壁の向きに taper m 延ばして段をすぼめる
// どちらも、地面の道が横切る所にはしない。segs（quaySegments の返り値）の重みを書き換え、足した線分も含む一覧を返す
export function linkQuayEnds(segs, roads = [], { reach = 6, taper = 6 } = {}) {
  const key = (x, z) => `${Math.round(x * 10)},${Math.round(z * 10)}`, starts = new Map(), ends = new Map(), tips = [];
  segs.forEach((q, i) => {
    starts.set(key(q.ax, q.az), i);
    ends.set(key(q.bx, q.bz), i);
  });
  segs.forEach((q, i) => {
    if (!ends.has(key(q.ax, q.az))) tips.push({ i, e: 0, x: q.ax, z: q.az, top: q.at, bot: q.ab, w: q.ea ?? 1 });
    if (!starts.has(key(q.bx, q.bz))) tips.push({ i, e: 1, x: q.bx, z: q.bz, top: q.bt, bot: q.bb, w: q.eb ?? 1 });
  });
  const crossed = (a, b) => roads.some((r) => !r.bridge && !r.tunnel && r.pts && r.pts.some((p, i) => i && crossing(a.x, a.z, b.x, b.z, ...r.pts[i - 1], ...p)));
  // 端 t のすぼみをなくす（線の反対の端のすぼみは残す）
  const unTaper = (t) => {
    const run = [];
    for (let i = t.i, d = 0; i != null && d < 2 * taper;) {
      const q = segs[i], L = Math.hypot(q.bx - q.ax, q.bz - q.az);
      run.push([q, d, d + L]);
      d += L;
      i = t.e ? ends.get(key(q.ax, q.az)) : starts.get(key(q.bx, q.bz));
      if (i == null) run.end = (t.e ? q.ea : q.eb) < 0.5 ? d : null; // 反対の端もすぼむ
    }
    const w = (d) => (run.end == null ? 1 : Math.max(0, Math.min(1, (run.end - d) / taper)));
    for (const [q, d0, d1] of run) {
      q[t.e ? 'eb' : 'ea'] = Math.max(q[t.e ? 'eb' : 'ea'], w(d0));
      q[t.e ? 'ea' : 'eb'] = Math.max(q[t.e ? 'ea' : 'eb'], w(d1));
    }
  };
  const piece = (q, a, b, ea, eb) => {
    const L = Math.hypot(b.x - a.x, b.z - a.z);
    return { ...q, ax: a.x, az: a.z, bx: b.x, bz: b.z, nx: -(b.z - a.z) / L, nz: (b.x - a.x) / L, at: a.top, bt: b.top, ab: a.bot, bb: b.bot, ea, eb };
  };
  const out = segs.slice(), used = new Set();
  for (const t of tips) {
    if (t.w < 0.5 || t.top - t.bot < 0.6 || used.has(t)) continue;
    let best = null;
    for (const o of tips) {
      if (o === t || o.e === t.e || used.has(o)) continue;
      const d = Math.hypot(o.x - t.x, o.z - t.z);
      if (d <= reach && d > 0.2 && (!best || d < best.d)) best = { o, d };
    }
    const q = segs[t.i];
    if (best && !crossed(t, best.o)) {
      used.add(t).add(best.o);
      if (best.o.w < 0.5) unTaper(best.o);
      out.push(t.e ? piece(q, t, best.o, 1, 1) : piece(q, best.o, t, 1, 1));
    } else {
      const L = Math.hypot(q.bx - q.ax, q.bz - q.az), k = (t.e ? taper : -taper) / L, far = { ...t, x: t.x + (q.bx - q.ax) * k, z: t.z + (q.bz - q.az) * k };
      if (!crossed(t, far)) out.push(t.e ? piece(q, t, far, 1, 0) : piece(q, far, t, 0, 1));
    }
  }
  return out;
}

// 岸壁に沿って走る小道（歩道・自転車道・遊歩道）を、壁のどちらか側へ寄せる。地図の小道の線は 1〜2 m ずれていて、
// 河岸の縁の自転車道・壁の足元の遊歩道が壁の線と浅い角度で何度も交わる（そのままだと道の面が壁の反対側の段に落ち、
// ナビの道筋が壁を突き抜ける）。壁から band m 以内を壁とほぼ平行（cos > 0.6）に minRun m 以上走る区間を見つけ、
// 区間の点の多い側（ほぼ壁の真上なら、区間の前後で道がいる側。分からなければ上の段）へ、壁から幅の半分 + gap m 以上
// 離す。区間には step m ごとに点を足す（足した点の nodeIds は新しい名前）。車道と共有する点は動かさない。
// roads をその場で書き換える。返り値: 寄せた区間の数
export function snapPathsToQuays(roads, chains, { band = 3.5, minRun = 6, step = 2.5, gap = 1.2 } = {}) {
  if (!chains.length) return 0;
  const grid = new Grid(20), segs = [];
  chains.forEach(({ pts }, chain) => {
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = pts[i], b = pts[i + 1], L = Math.hypot(b.x - a.x, b.z - a.z);
      if (L < 1e-6) continue;
      grid.insertSegment(a.x, a.z, b.x, b.z, segs.length);
      segs.push({ ax: a.x, az: a.z, bx: b.x, bz: b.z, tx: (b.x - a.x) / L, tz: (b.z - a.z) / L, chain, solid: !!chains[chain].solid });
    }
  });
  const DRIVE = (r) => CAR_ROADS.has(r.type) || r.type === 'service' || r.type === 'living_street' || r.type === 'motorway' || r.type === 'motorway_link';
  const carNodes = new Set();
  for (const r of roads) if (DRIVE(r) && r.nodeIds) for (const id of r.nodeIds) carNodes.add(id);
  // いちばん近い壁の線: { d（下の段の側が正）, cx, cz, nx, nz, tx, tz }
  const nearest = (x, z) => {
    let best = null;
    grid.queryPoint(x, z, band, (i) => {
      const q = segs[i], c = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz);
      if (c.d2 > band * band || (best && c.d2 >= best.d2)) return;
      const nx = -q.tz, nz = q.tx;
      best = { d2: c.d2, d: (x - c.x) * nx + (z - c.z) * nz, cx: c.x, cz: c.z, nx, nz, tx: q.tx, tz: q.tz };
    });
    return best;
  };
  const moved = new Map(); // 動かした元の点（nodeId → [x, z]）
  let count = 0;
  // 0. 同じ壁の線を 2 回横切る小道（壁の向こうへ出てまた戻る）: 2.2 m 以上の垂直の壁は通れないので、線のずれ。あいだの部分を
  //    元の側へ戻す（壁から幅の半分 + gap m）。1 回だけ横切る所は本当の出入り（壁の切れ目・坂）として残す
  for (const r of roads) {
    if (DRIVE(r) || r.bridge || r.tunnel || (r.layer || 0) !== 0 || r.type === 'steps' || !r.pts || r.pts.length < 2) continue;
    const S = [0];
    for (let i = 0; i + 1 < r.pts.length; i++) S.push(S[i] + Math.hypot(r.pts[i + 1][0] - r.pts[i][0], r.pts[i + 1][1] - r.pts[i][1]));
    const xs = [];
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], seen = new Set();
      grid.query(Math.min(ax, bx), Math.min(az, bz), Math.max(ax, bx), Math.max(az, bz), (k) => {
        if (seen.has(k)) return;
        seen.add(k);
        const q = segs[k], c = crossing(ax, az, bx, bz, q.ax, q.az, q.bx, q.bz);
        if (!c) return;
        // 横切る前にいた側（下の段の側が正）
        const side = Math.sign((ax - c.x) * -q.tz + (az - c.z) * q.tx) || 1;
        xs.push({ s: S[i] + c.t * (S[i + 1] - S[i]), chain: q.chain, side });
      });
    }
    if (xs.length < 2) continue;
    xs.sort((a, b) => a.s - b.s);
    const spans = [];
    for (let k = 0; k + 1 < xs.length; k++) {
      if (xs[k].chain !== xs[k + 1].chain || xs[k + 1].s - xs[k].s > 80) continue;
      spans.push([xs[k].s, xs[k + 1].s, xs[k].chain, xs[k].side]);
      k++;
    }
    if (!spans.length) continue;
    const keep = (r.width || 2.5) / 2 + gap;
    const onChain = (x, z, chain) => {
      let best = null;
      grid.queryPoint(x, z, 15, (k) => {
        const q = segs[k];
        if (q.chain !== chain) return;
        const c = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz);
        if (!best || c.d2 < best.d2) best = { d2: c.d2, x: c.x, z: c.z, nx: -q.tz, nz: q.tx };
      });
      return best;
    };
    const pts = [], ids = [];
    for (let i = 0; i < r.pts.length; i++) {
      const sp = spans.find(([a, b]) => S[i] > a && S[i] < b);
      let p = r.pts[i], id = r.nodeIds?.[i];
      if (sp && !(id != null && carNodes.has(id))) {
        const c = onChain(p[0], p[1], sp[2]);
        if (c) {
          p = [c.x + c.nx * sp[3] * keep, c.z + c.nz * sp[3] * keep];
          if (id != null && !moved.has(id)) moved.set(id, p);
        }
      }
      pts.push(p);
      ids.push(id);
      if (i + 1 === r.pts.length) break;
      // 区間にかかる辺には step m ごとに点を足す（壁の反対側へ戻した点）
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = S[i + 1] - S[i], n = Math.ceil(L / step);
      for (let j = 1; j < n; j++) {
        const sj = S[i] + (L * j) / n, sq = spans.find(([a, b]) => sj > a && sj < b);
        if (!sq) continue;
        const c = onChain(ax + ((bx - ax) * j) / n, az + ((bz - az) * j) / n, sq[2]);
        if (!c) continue;
        pts.push([c.x + c.nx * sq[3] * keep, c.z + c.nz * sq[3] * keep]);
        ids.push(`u${r.id}_${i}_${j}`);
      }
    }
    r.pts = pts;
    if (r.nodeIds) r.nodeIds = ids;
    count++;
  }
  for (const r of roads) {
    if (DRIVE(r) || r.bridge || r.tunnel || (r.layer || 0) !== 0 || r.type === 'steps' || !r.pts || r.pts.length < 2) continue;
    let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
    for (const [x, z] of r.pts) {
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (z < z0) z0 = z;
      if (z > z1) z1 = z;
    }
    let any = false;
    grid.query(x0 - band, z0 - band, x1 + band, z1 + band, () => (any = true));
    if (!any) continue;
    // step m ごとの点（orig: 元の点の番号）
    const S = [];
    for (let i = 0; i < r.pts.length; i++) {
      const [ax, az] = r.pts[i];
      S.push({ x: ax, z: az, orig: i });
      if (i + 1 === r.pts.length) break;
      const [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az), n = Math.ceil(L / step);
      for (let j = 1; j < n; j++) S.push({ x: ax + ((bx - ax) * j) / n, z: az + ((bz - az) * j) / n, orig: -1 });
    }
    let s = 0;
    S.forEach((p, i) => {
      if (i) s += Math.hypot(p.x - S[i - 1].x, p.z - S[i - 1].z);
      p.s = s;
      const a = S[Math.max(0, i - 1)], b = S[Math.min(S.length - 1, i + 1)], dl = Math.hypot(b.x - a.x, b.z - a.z) || 1;
      const w = nearest(p.x, p.z);
      p.w = w && Math.abs(((b.x - a.x) / dl) * w.tx + ((b.z - a.z) / dl) * w.tz) > 0.6 ? w : null;
    });
    const half = (r.width || 2.5) / 2, keep = half + gap;
    let changed = false;
    for (let i = 0; i < S.length; i++) {
      if (!S[i].w) continue;
      let j = i, last = i;
      while (j + 1 < S.length && (S[j + 1].w || (j + 2 < S.length && S[j + 2].w))) {
        j++;
        if (S[j].w) last = j;
      }
      j = last;
      if (S[j].s - S[i].s >= minRun) {
        let sum = 0, cnt = 0;
        for (let k = i; k <= j; k++) if (S[k].w) {
          sum += S[k].w.d;
          cnt++;
        }
        let side = sum / cnt > 0.6 ? 1 : sum / cnt < -0.6 ? -1 : 0;
        if (!side) {
          // 区間の前後の点がいる側（壁から 12 m 以内で分かれば）
          let ctx = 0;
          for (const k of [i - 1, i - 2, j + 1, j + 2]) {
            if (k < 0 || k >= S.length) continue;
            let best = null;
            grid.queryPoint(S[k].x, S[k].z, 12, (q) => {
              const g = segs[q], c = closestOnSegment(S[k].x, S[k].z, g.ax, g.az, g.bx, g.bz);
              if (!best || c.d2 < best.d2) best = { d2: c.d2, d: (S[k].x - c.x) * -g.tz + (S[k].z - c.z) * g.tx };
            });
            if (best) ctx += Math.sign(best.d);
          }
          side = ctx > 0 ? 1 : -1;
        }
        for (let k = i; k <= j; k++) {
          const p = S[k], w = p.w || nearest(p.x, p.z);
          if (!w) continue;
          const want = side * Math.max(side * w.d, keep);
          if (Math.abs(want - w.d) < 0.02) {
            p.keep = true;
            continue;
          }
          if (p.orig >= 0 && r.nodeIds && carNodes.has(r.nodeIds[p.orig])) continue; // 車道と共有する点
          p.x += w.nx * (want - w.d);
          p.z += w.nz * (want - w.d);
          p.keep = true;
          p.moved = true;
        }
        for (let k = i; k <= j; k++) if (S[k].moved || S[k].keep) changed = changed || !!S[k].moved;
        count++;
      }
      i = j;
    }
    if (!changed) continue;
    // 区間の中の足した点だけを残して、道の点を作り直す
    const pts = [], ids = [];
    S.forEach((p, i) => {
      if (p.orig < 0 && !p.keep) return;
      pts.push([p.x, p.z]);
      const id = p.orig >= 0 ? r.nodeIds?.[p.orig] : `q${r.id}_${i}`;
      ids.push(id);
      if (p.orig >= 0 && p.moved && id != null && !moved.has(id)) moved.set(id, [p.x, p.z]);
    });
    r.pts = pts;
    if (r.nodeIds) r.nodeIds = ids;
  }
  // 写真で決めた岸壁（solid）をまだ横切っている小道・階段は、横切る辺で 2 本に切り離す（垂直の壁は通れない。地図の線の
  // ずれか、モデルにない階段。道筋はほかの坂へ回る）
  const extra = [];
  for (const r of roads) {
    if (DRIVE(r) || r.bridge || r.tunnel || !r.pts || r.pts.length < 2) continue;
    const cutAt = [];
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1];
      let hit = false;
      grid.query(Math.min(ax, bx), Math.min(az, bz), Math.max(ax, bx), Math.max(az, bz), (k) => {
        if (!hit && segs[k].solid && crossing(ax, az, bx, bz, segs[k].ax, segs[k].az, segs[k].bx, segs[k].bz)) hit = true;
      });
      if (hit) cutAt.push(i);
    }
    if (!cutAt.length) continue;
    const parts = [];
    let from = 0;
    for (const i of cutAt) {
      parts.push([from, i]);
      from = i + 1;
    }
    parts.push([from, r.pts.length - 1]);
    const keepParts = parts.filter(([a, b]) => b - a >= 1);
    const all = r.pts, ids = r.nodeIds;
    if (!keepParts.length) {
      r.pts = [all[0], all[0]];
      r.dead = true;
      continue;
    }
    keepParts.forEach(([a, b], j) => {
      const t = j ? { ...r, id: `${r.id}_s${j}` } : r;
      t.pts = all.slice(a, b + 1);
      if (ids) t.nodeIds = ids.slice(a, b + 1);
      if (j) extra.push(t);
    });
    count++;
  }
  for (let i = roads.length - 1; i >= 0; i--) if (roads[i].dead) roads.splice(i, 1);
  roads.push(...extra);
  // 動かした点を共有するほかの小道の点も同じ所へ（交差点がずれないように）
  if (moved.size) {
    for (const r of roads) {
      if (!r.nodeIds || DRIVE(r)) continue;
      r.nodeIds.forEach((id, i) => {
        const m = moved.get(id);
        if (m) r.pts[i] = [m[0], m[1]];
      });
    }
  }
  return count;
}

// ---------------------------------------------------------------- 写真で決める岸壁
// 見た目を本物にするため、地形モデルより写真を優先して手で決めた岸壁（利用者の方針）。
// ドラード河岸（利用者の写真 NCM_0109: ポン・ヌフから北を見る）: ポン・ヌフのたもとからドラード広場の入り江の角まで、
// 高いレンガの岸壁がまっすぐ一続きに立ち、上の河岸の縁にプラタナスの並木と手すり壁、足元に平らな遊歩道（壁際は舗装、
// 水際は芝の帯）。地形モデルではポン・ヌフ寄りが坂と段の重なりで、壁が切れ切れ・地面が波打っていた。
// line: 壁の線 [緯度, 経度]（上の段を左に見る向き）。top: 両端の上の段の標高、bottom: 下の段の標高（m）。
// front: 壁の前、この距離まで下の段の高さに平らにする。back: 壁の裏、この距離まで上の段の高さにそろえる
export const MANUAL_QUAYS = [
  // lawn: 水際の芝の帯 [線の上の始まり・終わり（0〜1）, 壁からの距離の内側・外側 m]
  { id: 'daurade', line: [[43.600929, 1.4391], [43.599725, 1.440309]], top: [142.25, 144.4], bottom: 133.7, front: 30, back: 7, lawn: [0.3, 0.93, 6, 10.5] },
  // トゥニ河岸（ポン・ヌフの南。0.5 m の地形モデルの壁の線をまっすぐな折れ線で）: 川沿いの堤のレンガの壁と、水際の細い下の段。
  // 地形モデルからなぞった線は切れ切れで、壁の切れ端と波打つ斜面になっていた。top・bottom なし: 上は壁の裏の地面、
  // 下は水面 + low m（fillManualHeights）
  // Purpan の A620 の高架の下（利用者の指摘とストリートビュー 225619・航空写真・0.5 m の地形モデル）: Avenue de Grande-Bretagne は
  // 高速道路の盛り土を、両側が垂直のコンクリートの擁壁の切り通しで平らにくぐる。地形モデルは高架の下を補間するので、
  // 道が盛り土に埋まって波打ち、高架と地面がひと続きの丘になっていた。2 本の擁壁の線（向かい合う）のあいだを道の高さに平らにする。
  // low: 'ground' = 下の段は壁の前の地面のいちばん低い所の高さ。bridge: 橋の下でも壁を立てる。concrete: テラコッタの帯のあるコンクリートの壁。
  // taper: 両端は段の高さをすぼめる（盛り土の斜面へつながる）。plain: 壁の前を河岸の石の板の舗装にしない
  { id: 'a620-nord', line: [[43.605438, 1.403276], [43.604897, 1.404291]], low: 'ground', front: 21, back: 12, bridge: true, concrete: true, taper: true, plain: true },
  { id: 'a620-sud', line: [[43.604692, 1.404306], [43.605222, 1.402993]], low: 'ground', front: 21, back: 12, bridge: true, concrete: true, taper: true, plain: true },
  // 北の端はガロネットの口（昔の川の支流）: 河岸の道は橋（Pont du Halage de Tounis）で口を渡るが、地図では地面の道で、
  // 8 m 下の谷へ落ち込んでいた。壁を口の前もまっすぐ通し、壁の裏 13 m（道の幅）を河岸の高さまで埋める（raiseRoads: 車道の下も）。
  // topWin: 上の段の高さを前後 ±35 m の高い方（上から 1/4 の値）で決める（谷の所でも両側の河岸の高さ）
  { id: 'tounis', line: [[43.599452, 1.4404], [43.598966, 1.440368], [43.598734, 1.440304], [43.598224, 1.44016], [43.597714, 1.440096], [43.597251, 1.440144], [43.596556, 1.440224], [43.59586, 1.440304], [43.595513, 1.440352]], low: 1.0, front: 12, back: 13, raiseRoads: true, topWin: 14 },
  // Pont Saint-Pierre の左岸の取り付け（サン・シプリアン。表面モデル・0.5 m の地形モデル・OpenStreetMap）: 擁壁で囲んだ盛り土の
  // 斜路（地形モデルからなぞった壁、EMBANKMENT_ZONES）は 43.60089 で終わり、その先の橋のはじまりまでの 40 m は、
  // La Grave と Place Lange を結ぶ車の地下道（OSM の tunnel）と階段・エレベーターの上を渡る高架。地形モデルは高架の下の
  // 地面（標高 134.9 m）なので、道が斜路の上（140.5 m）から 5 m の穴へ落ちて、橋（142.4 m）へ登り直していた。
  // 道の両側（中心から 6.3 m。橋面の幅は約 13 m）に壁を立て、そのあいだを表面モデルの路面の高さまで埋める。
  // early: 道路をならす前（conditionRoads・raiseBridgeEnds の前）にも埋める（道の縦断面が穴をなぞらない・橋の端を盛り上げない）
  // 東の壁は斜路の壁（地形モデルからなぞった線）の端から。橋のはじまり（IGN 43.601243・OSM はその 2.7 m 先）の 4 m 先で、
  // 橋台の壁（psp-bout）が両側の壁をつなぐ: その先の橋の最初の径間の下は川沿いの地面（134.4 m）まで平らに（橋の端の盛り上げ
  // raiseBridgeEnds はしない）。壁が OSM の橋のはじまりより手前だと、橋面の端が下の地面に合わせて 2.4 m 下がっていた
  { id: 'psp-est', line: [[43.600838, 1.433902], [43.601249, 1.434212]], top: [140.5, 142.55], bottom: 134.9, front: 3, back: 12, raiseRoads: true, plain: true, early: true },
  { id: 'psp-ouest', line: [[43.601301, 1.434074], [43.600892, 1.43378]], top: [142.55, 140.5], bottom: 134.9, front: 3, back: 12, raiseRoads: true, plain: true, early: true },
  // parapet: false: 壁の上の手すり壁を立てない（橋台の壁は橋面の下。手すり壁が道をふさいでいた）
  { id: 'psp-bout', line: [[43.601249, 1.434212], [43.601301, 1.434074]], top: [142.55, 142.55], bottom: 134.4, front: 10, back: 6, raiseRoads: true, plain: true, early: true, bridge: true, parapet: false },
  // Pont des Catalans の両岸の橋台（Commons の写真・航空写真・LiDAR の点群）: 切石の橋台と、欄干の端から岸壁まで四分円に開く
  // 石の壁（上に 1 m の石の手すり壁）。足元の河岸は路面の 11 m 下。5 m の格子ではなまって、橋のたもとが舗装の色の丸い山に
  // なっていた
  { id: 'cat-rd', line: [[43.604368, 1.427833], [43.604359, 1.427859], [43.604337, 1.427882], [43.604306, 1.427894], [43.604278, 1.427897], [43.604268, 1.428187], [43.604294, 1.42819], [43.60432, 1.428198], [43.604339, 1.428217], [43.604347, 1.428258]], top: [140.95, 140.95], bottom: 129.6, front: 6, back: 12, raiseRoads: true, plain: true, early: true, bridge: true, stone: true },
  { id: 'cat-rg', line: [[43.602121, 1.428084], [43.602134, 1.428061], [43.602153, 1.42805], [43.602168, 1.428044], [43.602179, 1.427751], [43.60217, 1.42774], [43.60215, 1.427721], [43.602126, 1.427696]], top: [140.95, 140.95], bottom: 129.9, front: 6, back: 12, raiseRoads: true, plain: true, early: true, bridge: true, stone: true },
  // 橋のたもとの大通りの台（LiDAR の点群・航空写真・写真帖 J08-219・220・283・304・425・K08-306〜315）: 橋の先の大通りは、両側が
  // レンガの壁の台の上を平らに進み、下を川沿いの道がトンネルでくぐる（underpassdata.js）。地形モデルではトンネルの所が台を
  // 横切る溝になっていて、大通りが 5 m 落ち込んでいた。点ごとに [緯度, 経度, 上の段の標高, 下の段の標高]。壁の裏 16 m（台の半分）を
  // 上の段の高さまで埋める。mouths: [点の番号, まぐさの標高]（その点から次の点までがトンネルの口）、open: 階段の上の端（手すり壁の
  // 切れ目。その点から次の点まで）、coping: 手すり壁の上の淡い笠石
  { id: 'sejourne-ouest', line: [
    [43.60535, 1.427925, 136.4, 136.2], [43.60531, 1.427923, 136.7, 136.1], [43.60522, 1.42792, 137.6, 135.5], [43.6051, 1.427917, 138.1, 135.2], [43.60501, 1.427909, 138.5, 135], [43.6049, 1.4279, 138.9, 135.1], [43.60481, 1.427894, 139.2, 135], [43.604765, 1.427892, 139.4, 134.9], [43.60472, 1.427889, 139.6, 134.5],
    [43.604675, 1.427886, 139.8, 134], [43.604585, 1.42788, 140.1, 134], // 西の口
    [43.60454, 1.427876, 140.3, 134.8], [43.604503, 1.427873, 140.5, 135.4], [43.604455, 1.427871, 140.6, 136.2], [43.604416, 1.42787, 140.8, 136.8], [43.604414, 1.42785, 140.8, 136.9], [43.604389, 1.427845, 140.95, 137.3], [43.604368, 1.427833, 140.95, 137.4],
  ], mouths: [[9, 138.6]], open: [14], front: 4, back: 16, raiseRoads: true, plain: true, early: true, coping: true,
  pilasters: [[43.604518, 1.427874], [43.604742, 1.42789]], piers: [[43.604416, 1.42785]] },
  { id: 'sejourne-est', line: [
    [43.604347, 1.428258, 140.95, 135.5], [43.604385, 1.42826, 140.9, 135.4], [43.604402, 1.42826, 140.8, 135.3], [43.604403, 1.42824, 140.75, 135.2], [43.6045, 1.42824, 140.4, 134.8], [43.604501, 1.428253, 140.4, 134.7], [43.60454, 1.428254, 140.3, 134.5],
    [43.604572, 1.428256, 140.2, 134.2], [43.604668, 1.428263, 139.85, 134.2], // 東の口
    [43.604695, 1.428265, 139.7, 134.4], [43.604745, 1.428269, 139.5, 134.2], [43.60479, 1.428272, 139.3, 134.2], [43.60488, 1.42828, 139, 134.2], [43.604925, 1.428284, 138.8, 134.2], [43.605, 1.42829, 138.4, 134.4], [43.6051, 1.428275, 138, 134.9], [43.60519, 1.428272, 137.7, 135.3], [43.60525, 1.42827, 137.5, 135.8], [43.60534, 1.42827, 137, 136.7], [43.605385, 1.42827, 136.9, 136.8],
  ], mouths: [[7, 138.65]], open: [2], front: 4, back: 16, raiseRoads: true, plain: true, early: true, coping: true,
  pilasters: [[43.604513, 1.428253], [43.604735, 1.428268]], piers: [[43.604401, 1.42826]] },
  { id: 'fitte-est', line: [
    [43.6011, 1.4286, 136.7, 135.7], [43.6012, 1.428535, 137.2, 135.4], [43.6013, 1.42847, 137.6, 134.9], [43.6014, 1.4284, 138, 134.6], [43.601495, 1.428325, 138.4, 134.3], [43.601612, 1.42825, 139, 133.35],
    [43.601684, 1.4282, 139.2, 133.1], [43.6017577, 1.4281503, 139.5, 133.1], [43.601759, 1.4281494, 139.5, 135.4], [43.60181, 1.428115, 139.8, 135.4], // 東の口（南が車道、北が一段高い通路）
    [43.601869, 1.428078, 139.95, 135.7], [43.60193, 1.42808, 140.2, 136.2], [43.60197, 1.428081, 140.4, 136.8], [43.602083, 1.428083, 140.8, 137.9], [43.602085, 1.428103, 140.85, 137.9], [43.602105, 1.4281, 140.95, 137.9], [43.602121, 1.428084, 140.95, 137.9],
  ], mouths: [[6, 138.1], [7, 138.1], [8, 138.1]], open: [13], front: 4.5, back: 16, raiseRoads: true, plain: true, early: true, coping: true },
  { id: 'fitte-ouest', line: [
    [43.602126, 1.427696, 140.95, 137.4], [43.602115, 1.42768, 140.95, 137.4], [43.602073, 1.427677, 140.9, 137.3], [43.602072, 1.427698, 140.9, 137.3], [43.60202, 1.427698, 140.8, 137],
    [43.60197, 1.42769, 140.7, 136.6], [43.60193, 1.4276968, 140.6, 136.6], [43.6019285, 1.4276971, 140.6, 134.6], [43.60187, 1.427707, 140.5, 134.6], // 西の口（北が通路、南が車道）
    [43.6018687, 1.4277077, 140.5, 138.2], [43.601823, 1.427732, 140.4, 138.5], [43.60178, 1.42776, 140.2, 139.7], [43.60175, 1.42778, 140.1, 140.1],
  ], mouths: [[5, 139.25], [6, 139.25], [7, 139.25]], open: [2], front: 4.5, back: 16, raiseRoads: true, plain: true, early: true, coping: true },
  // 左岸のトンネルの西の切り通し（写真帖 K08-302・306・307）と、東の口の先の、車道より 2 m 高い歩行者の通路の壁（K08-313〜315）:
  // 打ち放しのコンクリートに、縦の棒の手すり（railing）
  { id: 'champeaux-sud', line: [[43.60187, 1.427707, 138.2, 134.6], [43.601892, 1.42763, 138.2, 134.7], [43.601903, 1.42757, 138.3, 134.9], [43.601898, 1.4275, 138.3, 135.2], [43.601885, 1.42742, 138.1, 135.6], [43.601862, 1.42738, 138.1, 135.8], [43.60182, 1.42734, 138.1, 136], [43.60178, 1.4273, 138.1, 136.1]], front: 4, back: 3, raiseRoads: true, plain: true, early: true, concrete: 'plain', railing: 'pale' },
  { id: 'champeaux-nord', line: [[43.60187, 1.42732, 136, 135.9], [43.60192, 1.4274, 136, 135.6], [43.601947, 1.42747, 136.2, 135.3], [43.601958, 1.42755, 136.5, 134.9], [43.601955, 1.42763, 136.6, 134.7], [43.6019285, 1.4276971, 136.6, 134.6]], front: 3.5, back: 3, raiseRoads: true, plain: true, early: true, concrete: 'plain', railing: 'pale' },
  { id: 'champeaux-est', line: [[43.6017577, 1.4281503, 135.4, 133.1], [43.601684, 1.428372, 135.4, 133], [43.601594, 1.428459, 135.4, 133.4], [43.601504, 1.428521, 135.5, 134], [43.601441, 1.428558, 135.5, 134.3], [43.601369, 1.428583, 135.4, 134.7], [43.6013, 1.42861, 135.2, 135]], front: 4, back: 3, raiseRoads: true, plain: true, early: true, concrete: 'plain', railing: 'pale' },
  // 口の東の、高い歩行者の通路と集合住宅の庭（3.6 m 高い）のあいだのレンガの擁壁（点群: 通路 135.5・庭 139.1。航空写真の橙のレンガ）
  { id: 'champeaux-jardin', line: [[43.601815, 1.42839], [43.601791, 1.428431], [43.601566, 1.428588]], top: [139.2, 139.1], bottom: 135.5, front: 3, back: 4, plain: true, early: true, taper: true },
];

// 手で決めた岸壁をローカル座標の折れ線にする（quayChains と同じ形。solid: 小道では切らない・端をすぼめない）。
// 点ごとの高さ（line の 3・4 番目）があれば、点から点へまっすぐに。gap: トンネルの口のまぐさの高さ（次の点まで）、open: 手すり壁なし
export function manualChains(proj, step = 2.5) {
  return MANUAL_QUAYS.map((m) => {
    const P = m.line.map((ll) => proj.project(ll[0], ll[1])), own = m.line[0].length > 2, mouth = new Map(m.mouths || []), open = new Set(m.open || []);
    let total = 0;
    for (let i = 0; i + 1 < P.length; i++) total += Math.hypot(P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]);
    const pts = [];
    let s = 0;
    for (let i = 0; i + 1 < P.length; i++) {
      const [ax, az] = P[i], [bx, bz] = P[i + 1], L = Math.hypot(bx - ax, bz - az), n = Math.max(1, Math.ceil(L / step));
      for (let j = i ? 1 : 0; j <= n; j++) {
        const t = (s + (L * j) / n) / total, f = j / n, h = (k) => m.line[i][k] + (m.line[i + 1][k] - m.line[i][k]) * f - DATUM;
        pts.push({ x: ax + (bx - ax) * f, z: az + (bz - az) * f, top: own ? h(2) : m.top ? m.top[0] + (m.top[1] - m.top[0]) * t - DATUM : NaN, bot: own ? h(3) : m.bottom != null ? m.bottom - DATUM : NaN, wet: false });
        const q = pts[pts.length - 1], k = j === n ? i + 1 : i; // この点から始まる区間
        if (mouth.has(k)) q.gap = mouth.get(k) - DATUM;
        if (open.has(k)) q.open = true;
      }
      s += L;
    }
    return { pts, solid: true, spec: m };
  });
}

// 高架の下の擁壁（A620。spec.bridge）の線 [[x, z, null]…]。地図の高架の端が壁より道の側にあると、続く道が壁を切り、橋の端が
// 斜面になるので、railbridges.js の extendRailBridges で橋を壁の外まで延ばす（橋のはじまりを写真で決めた early の壁は除く）
export const underBridgeLines = (chains) => chains.filter(({ spec }) => spec.bridge && !spec.early).map(({ pts }) => pts.map((p) => [p.x, p.z, null]));

// 点 (x, z) が、手で決めた岸壁の線のそば（線の両端より内側で、前 front + 2 m・裏 back m 以内）か。
// 地形モデルからなぞった線のうち、ここに入る部分は使わない。距離は折れ線のいちばん近い区間から測る（flattenManualQuays と同じ）。
// 両端を結ぶ直線から測ると、曲がった線（トゥニ河岸。中ほどで直線から 17 m 川の側）のそばの、なぞった線の切れ端が残り、
// その端のすぼみ（段の高さが 0 へ）が壁の足元の白い小山になっていた（写真帖 L10-135 には何もない）
export function nearManualQuay(chains, x, z) {
  for (const { pts, spec } of chains) {
    const a0 = pts[0], b0 = pts[pts.length - 1], dx = b0.x - a0.x, dz = b0.z - a0.z, t = ((x - a0.x) * dx + (z - a0.z) * dz) / (dx * dx + dz * dz);
    if (t < 0.01 || t > 0.99) continue;
    let best = null;
    for (let i = 0; i + 1 < pts.length; i++) {
      const cs = closestOnSegment(x, z, pts[i].x, pts[i].z, pts[i + 1].x, pts[i + 1].z);
      if (!best || cs.d2 < best.d2) best = { d2: cs.d2, i, x: cs.x, z: cs.z };
    }
    const a = pts[best.i], b = pts[best.i + 1], L = Math.hypot(b.x - a.x, b.z - a.z) || 1;
    const d = ((x - best.x) * -(b.z - a.z) + (z - best.z) * (b.x - a.x)) / L; // 下の段の側が正
    if (d < spec.front + 2 && d > -spec.back) return true;
  }
  return false;
}

// 高さを決めていない手書きの岸壁の点の高さを地形から決める: 上は壁の裏 6〜10 m の地面の中央値（線に沿って ±15 m でならす）、
// 下は水面 + low m。地形を書き直す前（flattenManualQuays の前）に呼ぶ
export function fillManualHeights(terrain, chains) {
  for (const { pts, spec } of chains) {
    if ((spec.top && spec.bottom != null) || spec.line[0].length > 2) continue;
    const raw = pts.map((p, i) => {
      const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)], L = Math.hypot(b.x - a.x, b.z - a.z) || 1;
      const nx = -(b.z - a.z) / L, nz = (b.x - a.x) / L; // 下の段へ
      const hs = [6, 8, 10].map((d) => terrain.h(p.x - nx * d, p.z - nz * d)).sort((u, v) => u - v);
      const bot = spec.low === 'ground' ? terrain.h(p.x + nx * spec.front * 0.5, p.z + nz * spec.front * 0.5) : terrain.waterLevel(p.x + nx * 8, p.z + nz * 8) + (spec.low ?? 1);
      return { top: hs[1], bot };
    });
    if (spec.low === 'ground') {
      // 壁の前の地面のいちばん低い所（下から 2 割の値）にそろえる（橋の下は地形モデルが盛り上がっている）
      const sorted = raw.map((r) => r.bot).sort((u, v) => u - v), flat = sorted[Math.floor(sorted.length * 0.2)];
      for (const r of raw) r.bot = flat;
    }
    const win = spec.topWin || 6; // ±6 点（約 15 m）
    const tops = pts.map((p, i) => {
      let st = 0, sb = 0, n = 0;
      const list = [];
      for (let j = Math.max(0, i - win); j <= Math.min(pts.length - 1, i + win); j++) {
        st += raw[j].top;
        sb += raw[j].bot;
        list.push(raw[j].top);
        n++;
      }
      list.sort((u, v) => u - v);
      if (spec.bottom == null) p.bot = sb / n;
      return spec.topWin ? list[Math.floor((list.length - 1) * 0.75)] : st / n;
    });
    // topWin のときは、選んだ高さをもう一度ならす（段にならないように）
    pts.forEach((p, i) => {
      if (spec.top) return;
      if (!spec.topWin) {
        p.top = tops[i];
        return;
      }
      let s2 = 0, n = 0;
      for (let j = Math.max(0, i - 6); j <= Math.min(pts.length - 1, i + 6); j++) {
        s2 += tops[j];
        n++;
      }
      p.top = s2 / n;
    });
  }
}

// 手で決めた岸壁のまわりの地形の格子を書き直す: 壁の前（水の上を除く）は下の段の高さに平らに、壁の裏は上の段の高さまで上げる
// （車道の芯 keep(k) = false の点は上げない）。terrain.setCliffs の前に呼ぶ
export function flattenManualQuays(terrain, chains, inWater = () => false, keep = null) {
  const g = terrain.near, D = g.data;
  for (const { pts, spec } of chains) {
    const R = Math.max(spec.front, spec.back) + 1;
    let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
    for (const p of pts) {
      x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x);
      z0 = Math.min(z0, p.z); z1 = Math.max(z1, p.z);
    }
    const c0 = Math.max(0, Math.floor(g.ax * (x0 - R) + g.bx)), c1 = Math.min(g.cols - 1, Math.ceil(g.ax * (x1 + R) + g.bx));
    const r0 = Math.max(0, Math.floor(g.az * (z0 - R) + g.bz)), r1 = Math.min(g.rows - 1, Math.ceil(g.az * (z1 + R) + g.bz));
    for (let r = r0; r <= r1; r++) {
      const z = (r - g.bz) / g.az;
      for (let c = c0; c <= c1; c++) {
        const x = (c - g.bx) / g.ax, k = r * g.cols + c;
        if (Number.isNaN(D[k])) continue;
        let best = null;
        for (let i = 0; i + 1 < pts.length; i++) {
          const a = pts[i], b = pts[i + 1], cs = closestOnSegment(x, z, a.x, a.z, b.x, b.z);
          if (!best || cs.d2 < best.d2) best = { d2: cs.d2, i, t: cs.t, x: cs.x, z: cs.z };
        }
        const a = pts[best.i], b = pts[best.i + 1], L = Math.hypot(b.x - a.x, b.z - a.z) || 1;
        // 線の両端の先は触らない
        if ((best.i === 0 && best.t <= 0) || (best.i === pts.length - 2 && best.t >= 1)) continue;
        const d = ((x - best.x) * -(b.z - a.z) + (z - best.z) * (b.x - a.x)) / L;
        const top = a.top + (b.top - a.top) * best.t + DATUM, bot = a.bot + (b.bot - a.bot) * best.t + DATUM;
        if (d > 0 && d < spec.front) {
          if (!inWater(x, z)) D[k] = bot;
        } else if (d <= 0 && d > -spec.back && (spec.raiseRoads || !keep || keep(k))) D[k] = Math.max(D[k], top);
      }
    }
  }
}

// 手で決めた岸壁の足元の芝の帯の外形（[[x, z]…] の輪の一覧）
export function manualLawns(proj) {
  const out = [];
  for (const { pts, spec } of manualChains(proj, 6)) {
    if (!spec.lawn) continue;
    const [t0, t1, d0, d1] = spec.lawn, a = pts[0], b = pts[pts.length - 1], dx = b.x - a.x, dz = b.z - a.z, L = Math.hypot(dx, dz);
    const nx = -dz / L, nz = dx / L, at = (t, d) => [a.x + dx * t + nx * d, a.z + dz * t + nz * d];
    const n = Math.max(1, Math.ceil(((t1 - t0) * L) / 8)), inner = [], outer = [];
    for (let i = 0; i <= n; i++) {
      const t = t0 + ((t1 - t0) * i) / n;
      inner.push(at(t, d0));
      outer.push(at(t, d1));
    }
    out.push([...inner, ...outer.reverse()]);
  }
  return out;
}
