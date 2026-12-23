// 多角形（外周と穴）を、真上から見た升目の線で切り分ける（ground.js の水の穴・水面）。
// 川の多角形をそのまま三角形に分けると、両岸を結ぶ長さ 200 m・幅数 m の細い三角形ばかりになり、地面に合わせて分け直すと
// 数十万枚に増えた。先に升目で切れば、川の中は四角形 1 つずつ、岸の升目だけが岸の形の小さな多角形になる。
// 線は全体で共通なので、隣り合う升目の境の頂点は必ずそろう（すき間ができない）。three.js を使わない（単体テストできる）
import { pointInRing, signedArea } from '../geo.js';

const EPS = 1e-9;

// 輪（外周 rings[0] は正の向き、穴は負の向き）を、座標 ax（0: x、1: z）が X の線で切る。
// 返り値: 切り口をふさいだ輪の組の配列。向きのそろわない（自分と交わる）輪では null
function cutRings(rings, ax, X) {
  const nodes = [], chains = [[], []], whole = [[], []]; // [X より小さい側, 大きい側]
  for (const r of rings) {
    const n = r.length, side = r.map((p) => (p[ax] < X ? 0 : 1));
    const first = side.findIndex((s, i) => s !== side[(i + n - 1) % n]);
    if (first < 0) {
      whole[side[0]].push(r);
      continue;
    }
    let c = null;
    const start = [];
    for (let k = 0; k <= n; k++) {
      const i = (first + k) % n, s = side[i], p = r[i], o = r[(i + n - 1) % n];
      if (side[(i + n - 1) % n] !== s) {
        const t = (X - o[ax]) / (p[ax] - o[ax]), q = [0, 0];
        q[ax] = X;
        q[1 - ax] = o[1 - ax] + (p[1 - ax] - o[1 - ax]) * t;
        if (k === n) { // 1 周した: 最初の切り口に戻る
          c.pts.push(start[0].p);
          c.to = start[0];
          break;
        }
        const node = { v: q[1 - ax], p: q, from: [null, null] };
        nodes.push(node);
        if (c) {
          c.pts.push(q);
          c.to = node;
        } else start.push(node);
        c = { pts: [q], to: null, used: false };
        node.from[s] = c;
        chains[s].push(c);
      } else if (k === n) return null;
      c.pts.push(p);
    }
  }
  if (!nodes.length) return [rings];
  nodes.sort((a, b) => a.v - b.v);
  nodes.forEach((d, i) => (d.mate = nodes[i ^ 1]));
  const out = [];
  for (const s of [0, 1]) {
    const pieces = [];
    for (const c0 of chains[s]) {
      if (c0.used) continue;
      const loop = [];
      let c = c0;
      do {
        if (!c || c.used) return null;
        c.used = true;
        for (const p of c.pts) {
          const l = loop[loop.length - 1];
          if (!l || l[0] !== p[0] || l[1] !== p[1]) loop.push(p);
        }
        c = c.to.mate?.from[s];
      } while (c !== c0);
      const l = loop[loop.length - 1];
      if (loop.length > 1 && l[0] === loop[0][0] && l[1] === loop[0][1]) loop.pop();
      if (loop.length > 2) pieces.push([loop]);
    }
    for (const w of whole[s]) {
      const p = pieces.find((q) => pointInRing(w[0][0], w[0][1], q[0]));
      if (p) p.push(w); // 切り口にかからない穴（島）
    }
    out.push(...pieces);
  }
  return out;
}

// size: 升目の大きさ（m）。返り値: [{ outer, holes }]（どれも 1 つの升目の中）。形が壊れていて切れない所は、切らずに返す
export function gridPieces(outer, holes = [], size = 15, off = 0.0137) {
  const turn = (r, s) => (signedArea(r) * s < 0 ? r.slice().reverse() : r);
  const out = [], stack = [[turn(outer, 1), ...holes.map((h) => turn(h, -1))]];
  while (stack.length) {
    const rings = stack.pop();
    const lo = [Infinity, Infinity], hi = [-Infinity, -Infinity];
    for (const p of rings[0]) for (const a of [0, 1]) {
      lo[a] = Math.min(lo[a], p[a]);
      hi[a] = Math.max(hi[a], p[a]);
    }
    const k0 = lo.map((v) => Math.floor((v - off) / size + EPS)), k1 = hi.map((v) => Math.ceil((v - off) / size - EPS) - 1);
    const ax = k1[0] - k0[0] >= k1[1] - k0[1] ? 0 : 1;
    const cut = k1[ax] > k0[ax] ? cutRings(rings, ax, Math.floor((k0[ax] + k1[ax] + 1) / 2) * size + off) : null;
    if (cut) stack.push(...cut);
    else out.push({ outer: rings[0], holes: rings.slice(1) });
  }
  return out;
}
