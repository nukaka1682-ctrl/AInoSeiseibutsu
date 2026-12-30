// LZMA（.lzma の形。長さつき）をほどく。形のデータは、ブラウザに入っている deflate より 15 % ほど小さくなる
export function lzma(b) {
  const d = new Uint8Array(b), lc = d[0] % 9, r0 = d[0] / 9 | 0, lp = r0 % 5, pb = r0 / 5 | 0; let n = 0; for (let i = 0; i < 6; i++) n += d[5 + i] * 2 ** (8 * i);
  const o = new Uint8Array(n), P = k => new Uint16Array(k).fill(1024), M = P(192), R = P(12), G0 = P(12), G1 = P(12), G2 = P(12), L0 = P(192), lit = P(0x300 << lc + lp), slot = P(256), spec = P(115), al = P(16), len = [0, 1].map(() => ({ c: P(2), l: P(128), m: P(128), h: P(256) }));
  let q = 14, range = 4294967295, code = 0, z = 0, s = 0, a0 = 0, a1 = 0, a2 = 0, a3 = 0; for (let i = 0; i < 4; i++) code = (code << 8 | d[q++]) >>> 0;
  const bit = (p, i) => { const v = p[i], e = (range >>> 11) * v; let r; if (code < e) { range = e; p[i] = v + (2048 - v >> 5); r = 0; } else { range -= e; code -= e; p[i] = v - (v >> 5); r = 1; } if (range < 16777216) { range = range << 8 >>> 0; code = (code << 8 | d[q++]) >>> 0; } return r; };
  const tree = (p, f, k) => { let m = 1; for (let i = 0; i < k; i++) m = m << 1 | bit(p, f + m); return m - (1 << k); };
  const rev = (p, f, k) => { let m = 1, v = 0; for (let i = 0; i < k; i++) { const c = bit(p, f + m); m = m << 1 | c; v |= c << i; } return v; };
  const long = (t, w) => !bit(t.c, 0) ? tree(t.l, w << 3, 3) : !bit(t.c, 1) ? 8 + tree(t.m, w << 3, 3) : 16 + tree(t.h, 0, 8);
  const mp = (1 << pb) - 1, ml = (1 << lp) - 1;
  while (z < n) {
    const w = z & mp;
    if (!bit(M, (s << 4) + w)) {
      const f = 0x300 * (((z & ml) << lc) + (z ? o[z - 1] >> 8 - lc : 0)); let y = 1;
      if (s >= 7) { let g = o[z - a0 - 1]; do { const t = g >> 7 & 1; g <<= 1; const c = bit(lit, f + (1 + t << 8) + y); y = y << 1 | c; if (t !== c) break; } while (y < 256); }
      while (y < 256) y = y << 1 | bit(lit, f + y); o[z++] = y; s = s < 4 ? 0 : s < 10 ? s - 3 : s - 6; continue;
    }
    let l;
    if (bit(R, s)) {
      if (!bit(G0, s)) { if (!bit(L0, (s << 4) + w)) { s = s < 7 ? 9 : 11; o[z] = o[z - a0 - 1]; z++; continue; } }
      else { let t; if (!bit(G1, s)) t = a1; else { if (!bit(G2, s)) t = a2; else { t = a3; a3 = a2; } a2 = a1; } a1 = a0; a0 = t; }
      l = long(len[1], w); s = s < 7 ? 8 : 11;
    } else {
      a3 = a2; a2 = a1; a1 = a0; l = long(len[0], w); s = s < 7 ? 7 : 10; const k = tree(slot, Math.min(l, 3) << 6, 6);
      if (k < 4) a0 = k; else { const c = (k >> 1) - 1; a0 = (2 | k & 1) << c; if (k < 14) a0 += rev(spec, a0 - k, c); else { let v = 0; for (let i = 4; i < c; i++) { range = range >>> 1; let t = 0; if (code >= range) { code -= range; t = 1; } v = v << 1 | t; if (range < 16777216) { range = range << 8 >>> 0; code = (code << 8 | d[q++]) >>> 0; } } a0 += v * 16 + rev(al, 0, 4); } }
      if (a0 >= z) throw new Error('lzma');
    }
    for (l += 2; l-- && z < n; z++) o[z] = o[z - a0 - 1];
  }
  return o;
}
