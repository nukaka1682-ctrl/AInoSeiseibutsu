// 街のタイルを読む裏方: JSON → 頂点の列、WebP → GPU 用の圧縮テクスチャ（BC7 / ASTC、なければ BC1 / ETC1）
import { trees } from './trees.js';
import { unbox, take, json, bytes } from './box.js';
// 座標の入れ物。升目を 320 m 以上はみ出す大きな建物だけ、小数の配列にする
const posArr = (p, n) => { let m = 0; for (let i = 0; i < p.length; i++) m = Math.max(m, Math.abs(p[i])); return m > 32700 ? new Float32Array(n * 4) : new Int16Array(n * 4); };
// 整数の列（VLQ の文字列）を読む
const AL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_', IV = new Uint8Array(128); for (let i = 0; i < 64; i++) IV[AL.charCodeAt(i)] = i;
const ints = s => { if (typeof s !== 'string') return s; const o = new Int32Array(s.length); let n = 0, v = 0, h = 0; for (let i = 0; i < s.length; i++) { const c = IV[s.charCodeAt(i)]; v |= (c & 31) << h; if (c & 32) h += 5; else { o[n++] = v & 1 ? -(v >> 1) : v >> 1; v = h = 0; } } return o.subarray(0, n); };
const undelta = (a, k) => { a = ints(a); const o = new Int32Array(a.length); for (let i = 0; i < a.length; i++) o[i] = a[i] + (i >= k ? o[i - k] : 0); return o; };
const unhwm = a => { a = ints(a); const o = new Uint32Array(a.length); let h = 0; for (let i = 0; i < a.length; i++) { const v = h - a[i]; o[i] = v; if (v >= h) h = v + 1; } return o; };

// ---------------------------------------------------------------- 形
function geoWalls(g, H) {                                   // 壁: 位置 cm、紙の上の位置（1/4 px）、地面からの高さ
  const p = undelta(g.p, 3), u = undelta(g.u, 2), n = p.length / 3, P = posArr(p, n), U = new Uint16Array(n * 2);
  for (let i = 0; i < n; i++) { P[i * 4] = p[i * 3]; P[i * 4 + 1] = p[i * 3 + 2]; P[i * 4 + 2] = -p[i * 3 + 1]; P[i * 4 + 3] = Math.max(-300, Math.min(32000, p[i * 3 + 2] - H(p[i * 3], p[i * 3 + 1]))); U[i * 2] = u[i * 2] * 8; U[i * 2 + 1] = u[i * 2 + 1] * 8; }
  return { p: P, u: U, i: idx(unhwm(g.i), n) };
}
const idx = (i, n) => n < 65536 ? new Uint16Array(i) : i;
function geoGeneric(g, H) {
  const p = undelta(g.p, 3), u = undelta(g.u, 2), k = undelta(g.k, 1), n = p.length / 3, P = posArr(p, n), U = new Int16Array(n * 4);
  for (let i = 0; i < n; i++) { P[i * 4] = p[i * 3]; P[i * 4 + 1] = p[i * 3 + 2]; P[i * 4 + 2] = -p[i * 3 + 1]; P[i * 4 + 3] = Math.max(-300, Math.min(32000, p[i * 3 + 2] - H(p[i * 3], p[i * 3 + 1]))); U[i * 4] = Math.min(32000, u[i * 2]); U[i * 4 + 1] = u[i * 2 + 1]; U[i * 4 + 2] = k[i]; }
  return { p: P, u: U, i: idx(unhwm(g.i), n) };
}
// 縁石: 線（点の列）から、車道側の面・角の丸み・上の面を作る。高い側は進む向きの左
function kerbs(L) {
  const P = [], N = [], U = [], I = [];
  for (const s of L) {
    const a = undelta(s, 4), n = a.length / 4; let d = 0;
    for (let i = 0; i < n; i++) {
      const p = Math.max(0, i - 1), q = Math.min(n - 1, i + 1), tx = a[q * 4] - a[p * 4], ty = a[q * 4 + 1] - a[p * 4 + 1], l = Math.hypot(tx, ty) || 1, nx = -ty / l, ny = tx / l, x = a[i * 4], y = a[i * 4 + 1], lo = a[i * 4 + 2], hi = a[i * 4 + 3], b = P.length / 3; if (i) d += Math.hypot(x - a[i * 4 - 4], y - a[i * 4 - 3]);
      for (const [e, z, u, v] of [[0, lo - 5, 0, 1], [0, Math.max(lo, hi - 1), hi - lo + 4, 1], [2, hi + 1, hi - lo + 6, .45], [15, hi, hi - lo + 19, 0]]) { P.push(x + nx * e, y + ny * e, z); U.push(d % 32000, u); N.push(-nx * v, 1 - v * .9, ny * v); }
      if (i) for (let k = 0; k < 3; k++) { const f = b - 4 + k, g = b + k; I.push(f, g, f + 1, g, g + 1, f + 1); }
    }
  }
  return { t: 6, p: P, u: U, n: N, k: null, i: I };
}
function geoTop(J, h, n) {                                  // 地面 + 屋根 + 軒 を 1 つにまとめる。w = 種類。地面は滑らかな法線つき
  const parts = [['t', 0], ['r', 1], ['e', 2], ['d', 5], ['mk', 7]].filter(q => J[q[0]]).map(([k, t]) => { const g = J[k]; return { t, p: undelta(g.p, 3), u: g.u ? undelta(g.u, 2) : null, k: g.k ? undelta(g.k, 1) : null, i: unhwm(g.i) }; }); if (J.kb && J.kb.length) parts.push(kerbs(J.kb));
  let N = 0, m = 0; for (const q of parts) { N += q.p.length / 3; m += q.i.length; }
  const P = new Int16Array(N * 4), U = new Int16Array(N * 2), G = new Int8Array(N * 4), I = N < 65536 ? new Uint16Array(m) : new Uint32Array(m); let a = 0, b = 0; const at = { t: 0 }, z = (x, y) => h[Math.max(0, Math.min(n - 1, y)) * n + Math.max(0, Math.min(n - 1, x))];
  for (const q of parts) {
    const c = q.p.length / 3;
    for (let i = 0; i < c; i++) { const j = a + i; P[j * 4] = q.p[i * 3]; P[j * 4 + 1] = q.p[i * 3 + 2]; P[j * 4 + 2] = -q.p[i * 3 + 1]; P[j * 4 + 3] = q.t + (q.k ? q.k[i] : 0); U[j * 2] = q.u ? q.u[i * 2] : q.p[i * 3]; U[j * 2 + 1] = q.u ? q.u[i * 2 + 1] : q.p[i * 3 + 1]; if (q.n) { const l = 127 / Math.hypot(q.n[i * 3], q.n[i * 3 + 1], q.n[i * 3 + 2]); for (let k = 0; k < 3; k++) G[j * 4 + k] = q.n[i * 3 + k] * l; } if (q.t === 0) { const x = Math.round(q.p[i * 3] / 100), y = Math.round(q.p[i * 3 + 1] / 100), s = (Math.min(n - 1, x + 1) - Math.max(0, x - 1)) * 100, t = (Math.min(n - 1, y + 1) - Math.max(0, y - 1)) * 100, gx = -(z(x + 1, y) - z(x - 1, y)) / s, gz = (z(x, y + 1) - z(x, y - 1)) / t, l = 127 / Math.hypot(gx, 1, gz); G[j * 4] = gx * l; G[j * 4 + 1] = l; G[j * 4 + 2] = gz * l; } }
    for (let i = 0; i < q.i.length; i++) I[b + i] = q.i[i] + a;
    if (q.t === 0) at.t = q.i.length; a += c; b += q.i.length;
  }
  return { p: P, u: U, n: G, i: I, nt: at.t };
}

// ---------------------------------------------------------------- 絵の圧縮
// BC1: 4×4 の升目ごとに両端の 2 色と 2 bit の番号
function bc1(s, w, h) {
  const bw = Math.max(1, w + 3 >> 2), bh = Math.max(1, h + 3 >> 2), out = new Uint8Array(bw * bh * 8), o16 = new Uint16Array(out.buffer), o32 = new Uint32Array(out.buffer); let q = 0;
  for (let by = 0; by < bh; by++) for (let bx = 0; bx < bw; bx++, q++) {
    let r0 = 255, g0 = 255, b0 = 255, r1 = 0, g1 = 0, b1 = 0, sr = 0, sg = 0, sb = 0; const x0 = bx * 4, y0 = by * 4;
    for (let y = 0; y < 4; y++) { const yy = y0 + y < h ? y0 + y : h - 1; for (let x = 0; x < 4; x++) { const k = (yy * w + (x0 + x < w ? x0 + x : w - 1)) * 4, r = s[k], g = s[k + 1], b = s[k + 2]; if (r < r0) r0 = r; if (r > r1) r1 = r; if (g < g0) g0 = g; if (g > g1) g1 = g; if (b < b0) b0 = b; if (b > b1) b1 = b; sr += r; sg += g; sb += b; } }
    // 緑と赤・青の向きの関係で対角線を選ぶ
    let crg = 0, cbg = 0; const mr = sr / 16, mg = sg / 16, mb = sb / 16;
    if (r1 - r0 + b1 - b0 > 12) for (let y = 0; y < 4; y++) { const yy = y0 + y < h ? y0 + y : h - 1; for (let x = 0; x < 4; x++) { const k = (yy * w + (x0 + x < w ? x0 + x : w - 1)) * 4, dg = s[k + 1] - mg; crg += (s[k] - mr) * dg; cbg += (s[k + 2] - mb) * dg; } }
    const ir = r1 - r0 >> 4, ig = g1 - g0 >> 4, ib = b1 - b0 >> 4; r0 += ir; g0 += ig; b0 += ib; r1 -= ir; g1 -= ig; b1 -= ib; if (crg < 0) { const t = r0; r0 = r1; r1 = t; } if (cbg < 0) { const t = b0; b0 = b1; b1 = t; }
    let c1 = (r1 * 31 + 127) / 255 << 11 | (g1 * 63 + 127) / 255 << 5 | (b1 * 31 + 127) / 255, c0 = (r0 * 31 + 127) / 255 << 11 | (g0 * 63 + 127) / 255 << 5 | (b0 * 31 + 127) / 255, a = c1, b = c0, fl = false;
    if (a < b) { a = c0; b = c1; fl = true; }
    if (a === b) { o16[q * 4] = a; o16[q * 4 + 1] = b; o32[q * 2 + 1] = 0; continue; }
    const ar = (a >> 11) * 255 / 31, ag = (a >> 5 & 63) * 255 / 63, ab = (a & 31) * 255 / 31, er = (b >> 11) * 255 / 31, eg = (b >> 5 & 63) * 255 / 63, eb = (b & 31) * 255 / 31, dr = ar - er, dg = ag - eg, db = ab - eb, inv = 3 / (dr * dr + dg * dg + db * db + 1e-6), base = er * dr + eg * dg + eb * db; let bits = 0;
    for (let y = 3; y >= 0; y--) { const yy = y0 + y < h ? y0 + y : h - 1; for (let x = 3; x >= 0; x--) { const k = (yy * w + (x0 + x < w ? x0 + x : w - 1)) * 4; let t = ((s[k] * dr + s[k + 1] * dg + s[k + 2] * db - base) * inv + .5) | 0; t = t < 0 ? 0 : t > 3 ? 3 : t; bits = bits << 2 | (t === 3 ? 0 : t === 0 ? 1 : t === 2 ? 2 : 3); } }
    o16[q * 4] = a; o16[q * 4 + 1] = b; o32[q * 2 + 1] = bits >>> 0;
  }
  return out;
}
// ETC1: 携帯向け。升目を 2 つに分け、平均の色と明るさの表
const ETAB = [[2, 8], [5, 17], [9, 29], [13, 42], [18, 60], [24, 80], [33, 106], [47, 183]];
function etc1(s, w, h) {
  const bw = Math.max(1, w + 3 >> 2), bh = Math.max(1, h + 3 >> 2), out = new Uint8Array(bw * bh * 8), L = new Float32Array(16), px = new Uint8Array(48); let q = 0;
  for (let by = 0; by < bh; by++) for (let bx = 0; bx < bw; bx++, q += 8) {
    for (let x = 0; x < 4; x++) for (let y = 0; y < 4; y++) { const yy = Math.min(h - 1, by * 4 + y), xx = Math.min(w - 1, bx * 4 + x), k = (yy * w + xx) * 4, i = x * 4 + y; px[i * 3] = s[k]; px[i * 3 + 1] = s[k + 1]; px[i * 3 + 2] = s[k + 2]; L[i] = s[k] * .3 + s[k + 1] * .59 + s[k + 2] * .11; }
    // 縦割り / 横割りの、ばらつきの小さい方
    const vr = (f) => { let e = 0; for (let g = 0; g < 2; g++) { let m = 0, v = 0; for (let i = 0; i < 16; i++) if (f(i) === g) { m += L[i]; v += L[i] * L[i]; } e += v - m * m / 8; } return e; }, fa = i => i >> 3, fb = i => i >> 1 & 1, flip = vr(fb) < vr(fa), sub = flip ? fb : fa; const C = [0, 1].map(g => { let r = 0, gg = 0, b = 0; for (let i = 0; i < 16; i++) if (sub(i) === g) { r += px[i * 3]; gg += px[i * 3 + 1]; b += px[i * 3 + 2]; } return [r / 8, gg / 8, b / 8]; });
    const q5 = C.map(c => c.map(v => Math.min(31, Math.round(v * 31 / 255)))), d = [0, 1, 2].map(j => q5[1][j] - q5[0][j]), diff = d.every(v => v >= -4 && v <= 3), base = diff ? q5.map(c => c.map(v => v << 3 | v >> 2)) : C.map(c => c.map(v => Math.min(15, Math.round(v * 15 / 255)) * 17)), T = [0, 0]; let msb = 0, lsb = 0;
    for (let g = 0; g < 2; g++) { const bl = base[g][0] * .3 + base[g][1] * .59 + base[g][2] * .11; let mx = 0; for (let i = 0; i < 16; i++) if (sub(i) === g) mx = Math.max(mx, Math.abs(L[i] - bl)); let t = 0; while (t < 7 && ETAB[t][1] < mx * .92) t++; T[g] = t; const mid = (ETAB[t][0] + ETAB[t][1]) / 2; for (let i = 0; i < 16; i++) if (sub(i) === g) { const e = L[i] - bl; if (Math.abs(e) > mid) lsb |= 1 << i; if (e < 0) msb |= 1 << i; } }
    for (let j = 0; j < 3; j++) out[q + j] = diff ? q5[0][j] << 3 | (d[j] & 7) : (base[0][j] / 17) << 4 | (base[1][j] / 17); out[q + 3] = T[0] << 5 | T[1] << 2 | (diff ? 2 : 0) | (flip ? 1 : 0); out[q + 4] = msb >> 8 & 255; out[q + 5] = msb & 255; out[q + 6] = lsb >> 8 & 255; out[q + 7] = lsb & 255;
  }
  return out;
}
// 高画質の圧縮（1 画素 1 バイト前後）。升目の色を、いちばん色の変わる向きの線の上に並べ、両端の 2 色と、線の上の位置を持つ
const FT = new Float32Array(75), FE = new Float32Array(6), FI = new Uint8Array(25);
function fit(s, w, h, x0, y0, n, lv) {
  let mr = 0, mg = 0, mb = 0, k = 0; const N = n * n;
  for (let y = 0; y < n; y++) { const r = (y0 + y < h ? y0 + y : h - 1) * w; for (let x = 0; x < n; x++, k += 3) { const q = (r + (x0 + x < w ? x0 + x : w - 1)) * 4, a = s[q], b = s[q + 1], c = s[q + 2]; FT[k] = a; FT[k + 1] = b; FT[k + 2] = c; mr += a; mg += b; mb += c; } }
  mr /= N; mg /= N; mb /= N; let rr = 0, rg = 0, rb = 0, gg = 0, gb = 0, bb = 0;
  for (k = 0; k < N * 3; k += 3) { const a = FT[k] - mr, b = FT[k + 1] - mg, c = FT[k + 2] - mb; rr += a * a; rg += a * b; rb += a * c; gg += b * b; gb += b * c; bb += c * c; }
  let x = .55, y = .65, z = .52; for (let i = 0; i < 4; i++) { const a = rr * x + rg * y + rb * z, b = rg * x + gg * y + gb * z, c = rb * x + gb * y + bb * z, m = Math.max(Math.abs(a), Math.abs(b), Math.abs(c)); if (m < 1e-6) break; x = a / m; y = b / m; z = c / m; }
  const l = Math.hypot(x, y, z) || 1; x /= l; y /= l; z /= l; if (x + y + z < 0) { x = -x; y = -y; z = -z; } let t0 = 1e9, t1 = -1e9;
  for (k = 0; k < N * 3; k += 3) { const t = (FT[k] - mr) * x + (FT[k + 1] - mg) * y + (FT[k + 2] - mb) * z; if (t < t0) t0 = t; if (t > t1) t1 = t; }
  // 両端を仮に決めて番号をふり、その番号に最もよく合う両端を計算し直す（最小二乗）
  let ar = mr + x * t0, ag = mg + y * t0, ab = mb + z * t0, br = mr + x * t1, bg = mg + y * t1, b_ = mb + z * t1;
  if (t1 - t0 > 1.5) { const q = lv / (t1 - t0); let aa = 0, ab2 = 0, bb2 = 0, r0 = 0, g0 = 0, b0 = 0, r1 = 0, g1 = 0, b1 = 0; for (k = 0; k < N * 3; k += 3) { const t = Math.round(((FT[k] - mr) * x + (FT[k + 1] - mg) * y + (FT[k + 2] - mb) * z - t0) * q) / lv, u = 1 - t; aa += u * u; ab2 += u * t; bb2 += t * t; r0 += u * FT[k]; g0 += u * FT[k + 1]; b0 += u * FT[k + 2]; r1 += t * FT[k]; g1 += t * FT[k + 1]; b1 += t * FT[k + 2]; } const D = aa * bb2 - ab2 * ab2; if (D > 1e-3) { const i = 1 / D; ar = (r0 * bb2 - r1 * ab2) * i; ag = (g0 * bb2 - g1 * ab2) * i; ab = (b0 * bb2 - b1 * ab2) * i; br = (r1 * aa - r0 * ab2) * i; bg = (g1 * aa - g0 * ab2) * i; b_ = (b1 * aa - b0 * ab2) * i; } }
  const c = v => v < 0 ? 0 : v > 255 ? 255 : v; FE[0] = c(ar); FE[1] = c(ag); FE[2] = c(ab); FE[3] = c(br); FE[4] = c(bg); FE[5] = c(b_);
}
// 量子化した後の両端に合わせて、番号を付け直す
function index(n, lv, r0, g0, b0, r1, g1, b1) { const x = r1 - r0, y = g1 - g0, z = b1 - b0, d = x * x + y * y + z * z; if (!d) { FI.fill(0); return; } const q = lv / d, o = r0 * x + g0 * y + b0 * z; for (let i = 0, k = 0; i < n * n; i++, k += 3) { const t = ((FT[k] * x + FT[k + 1] * y + FT[k + 2] * z) - o) * q + .5; FI[i] = t < 0 ? 0 : t > lv ? lv : t; } }
// BC7（モード 6）: 両端 7 bit + 1、16 段。パソコン用
function bc7(s, w, h) {
  const bw = Math.max(1, w + 3 >> 2), bh = Math.max(1, h + 3 >> 2), o = new Uint32Array(bw * bh * 4), e = v => { const q = Math.round((v - 1) / 2); return q < 0 ? 0 : q > 127 ? 127 : q; }; let p = 0;
  for (let y = 0; y < bh; y++) for (let x = 0; x < bw; x++, p += 4) {
    fit(s, w, h, x * 4, y * 4, 4, 15); let a = e(FE[0]), b = e(FE[1]), c = e(FE[2]), d = e(FE[3]), f = e(FE[4]), g = e(FE[5]); index(4, 15, a * 2 + 1, b * 2 + 1, c * 2 + 1, d * 2 + 1, f * 2 + 1, g * 2 + 1);
    let v = 0; if (FI[0] > 7) { let t = a; a = d; d = t; t = b; b = f; f = t; t = c; c = g; g = t; v = 15; }
    o[p] = (0x40 | a << 7 | d << 14 | b << 21 | f << 28) >>> 0; o[p + 1] = (f >>> 4 | c << 3 | g << 10 | 127 << 17 | 127 << 24 | 1 << 31) >>> 0; let q = 1 | (FI[0] ^ v) << 1; for (let i = 1; i < 8; i++) q |= (FI[i] ^ v) << 4 * i; o[p + 2] = q >>> 0; q = 0; for (let i = 8; i < 16; i++) q |= (FI[i] ^ v) << 4 * (i - 8); o[p + 3] = q >>> 0;
  }
  return new Uint8Array(o.buffer);
}
// ASTC: 8 段。n = 4: 両端 8 bit（1 画素 1 バイト）、n = 5: 両端 6 bit（1 画素 0.64 バイト）。携帯用
const RV = [0, 4, 2, 6, 1, 5, 3, 7];
function astc(s, w, h, n) {
  const bw = Math.max(1, Math.ceil(w / n)), bh = Math.max(1, Math.ceil(h / n)), o = new Uint32Array(bw * bh * 4), N = n * n, hi = n === 4, m = hi ? 255 : 63, W = hi ? 8 : 6, e = v => Math.round(v * m / 255), u = hi ? v => v : v => v << 2 | v >> 4, B = [0, 0, 0, 0], put = (v, b) => { const i = b >> 5, k = b & 31; B[i] |= v << k; if (k > 24) B[i + 1] |= v >>> 32 - k; }; let p = 0;
  for (let y = 0; y < bh; y++) for (let x = 0; x < bw; x++, p += 4) {
    fit(s, w, h, x * n, y * n, n, 7); let a = e(FE[0]), b = e(FE[1]), c = e(FE[2]), d = e(FE[3]), f = e(FE[4]), g = e(FE[5]); if (u(a) + u(b) + u(c) > u(d) + u(f) + u(g)) { let t = a; a = d; d = t; t = b; b = f; f = t; t = c; c = g; g = t; } index(n, 7, u(a), u(b), u(c), u(d), u(f), u(g));
    B[0] = hi ? 0x10053 : 0x100f3; B[1] = B[2] = B[3] = 0; put(a, 17); put(d, 17 + W); put(b, 17 + 2 * W); put(f, 17 + 3 * W); put(c, 17 + 4 * W); put(g, 17 + 5 * W); for (let i = 0; i < N; i++) put(RV[FI[i]], 125 - 3 * i);
    o[p] = B[0] >>> 0; o[p + 1] = B[1] >>> 0; o[p + 2] = B[2] >>> 0; o[p + 3] = B[3] >>> 0;
  }
  return new Uint8Array(o.buffer);
}
let cv = null, cx = null;
function pixels(bm, w, h, sx = 0, sy = 0, sw = bm.width, sh = bm.height) { if (!cv || cv.width < w || cv.height < h) { cv = new OffscreenCanvas(Math.max(w, cv ? cv.width : 0), Math.max(h, cv ? cv.height : 0)); cx = cv.getContext('2d', { willReadFrequently: true, alpha: false }); cx.imageSmoothingQuality = 'medium'; } cx.drawImage(bm, sx, sy, sw, sh, 0, 0, w, h); return cx.getImageData(0, 0, w, h).data; }
function half(s, w, h) { const W = w >> 1, H = h >> 1, o = new Uint8ClampedArray(W * H * 4); for (let y = 0, k = 0; y < H; y++) { let a = y * 2 * w * 4, b = a + w * 4; for (let x = 0; x < W; x++, k += 4, a += 8, b += 8) { o[k] = s[a] + s[a + 4] + s[b] + s[b + 4] + 2 >> 2; o[k + 1] = s[a + 1] + s[a + 5] + s[b + 1] + s[b + 5] + 2 >> 2; o[k + 2] = s[a + 2] + s[a + 6] + s[b + 2] + s[b + 6] + 2 >> 2; o[k + 3] = 255; } } return o; }
function pack(d, w, h, fmt) {                               // 縮小版（ミップ）も作る
  const f = { bc7, bc1, etc1, astc4: (s, w, h) => astc(s, w, h, 4), astc5: (s, w, h) => astc(s, w, h, 5) }[fmt] || (s => new Uint8Array(s.buffer, s.byteOffset, s.byteLength)), M = []; for (;;) { M.push({ data: f(d, w, h), width: w, height: h }); if (w === 1 && h === 1) break; if (w >= 2 && h >= 2) { d = half(d, w, h); w >>= 1; h >>= 1; } else break; }
  return M;
}
const BO = { premultiplyAlpha: 'none', colorSpaceConversion: 'none' }, get = async (u, o) => { const r = await fetch(u, o); if (!r.ok) throw new Error(u + ' ' + r.status); return r; }, bitmap = async u => createImageBitmap(await (await get(u)).blob(), BO);
const avif = s => s.byteLength > 12 && new DataView(s).getUint32(4) === 0x66747970, b64 = (s, type) => createImageBitmap(new Blob([typeof s === 'string' ? Uint8Array.from(atob(s), c => c.charCodeAt(0)) : s], { type: typeof s === 'string' ? s.startsWith('UklGR') ? 'image/webp' : type : avif(s) ? 'image/avif' : type }), BO);
// 形の JSON と小さい絵。公開用は 1 つの入れ物（j = 形、c = 絵）、作業用は JSON だけ
const load = async u => { const b = await bytes(u, get), q = unbox(b); if (!q) return JSON.parse(new TextDecoder().decode(b)); const J = await json(q, 'j'); J.w = take(q, 'c'); return J; };
// 升目の形は 4 タイルで 1 つ。すこしの間だけ覚えておく
const memo = new Map(), cell = u => { let p = memo.get(u); if (!p) { p = load(u); memo.set(u, p); p.catch(() => memo.delete(u)); if (memo.size > 2) memo.delete(memo.keys().next().value); setTimeout(() => memo.delete(u), 8000); } return p; };

const JOB = {
  // 形（と、まわりの高さ・環境光の表）
  async geo({ url, k }) {
    const J = (await cell(url)).t[k], bm = await b64(J.A, 'image/png'), n = J.h.n, h = undelta(J.h.d, 1), H = (x, y) => { x = Math.max(0, Math.min(n - 1.001, x / 100)); y = Math.max(0, Math.min(n - 1.001, y / 100)); const i = x | 0, j = y | 0, a = x - i, b = y - j; return (h[j * n + i] * (1 - a) + h[j * n + i + 1] * a) * (1 - b) + (h[j * n + n + i] * (1 - a) + h[j * n + n + i + 1] * a) * b; };
    const flat = g => { if (!g) return null; const p = undelta(g.p, 3), n = p.length / 3, P = new Int16Array(n * 4), W = new Float32Array(n * 3); for (let i = 0; i < n; i++) { P[i * 4] = p[i * 3]; P[i * 4 + 1] = p[i * 3 + 2]; P[i * 4 + 2] = -p[i * 3 + 1]; W[i * 3] = p[i * 3] / 100 + J.o[0]; W[i * 3 + 1] = p[i * 3 + 2] / 100; W[i * 3 + 2] = -(p[i * 3 + 1] / 100 + J.o[1]); } return { p: P, w: W, i: idx(unhwm(g.i), n) }; };
    let M = null; if (J.M) { const b = await b64(J.M, 'image/png'), q = pixels(b, b.width, b.height); M = { n: b.width, d: new Uint8Array(b.width * b.height) }; for (let i = 0; i < M.d.length; i++) M.d[i] = q[i * 4]; b.close(); } const hf = new Float32Array(h.length); for (let i = 0; i < h.length; i++) hf[i] = h[i] / 100; const aux = new Uint8Array(pixels(bm, bm.width, bm.height)), mk = new Uint8Array(bm.width * bm.height); for (let i = 0; i < mk.length; i++) { mk[i] = aux[i * 4 + 1]; aux[i * 4 + 3] = mk[i] > 100 ? 0 : 255; aux[i * 4 + 1] = 0; } if (J.pr) { const W = bm.width, Q = W / 125, F = new Float32Array(W * W); for (const l of J.pr.l) { const w = l[6] === 1 || l[6] === 5, ra = l[7] * Math.PI / 180, x = (l[0] + (w ? l[4] * Math.cos(ra) : l[4])) / 100 * Q, y = (12500 - l[1] - (w ? l[4] * Math.sin(ra) : l[5])) / 100 * Q, hh = Math.max(3, l[3] / 100 * (l[6] === 13 ? .69 : 1)), R = Math.ceil(hh * 4.5 * Q), pw = Math.min(1.4, 26 * (l[6] === 2 && l[7] > 1 && l[7] < 9 ? .4 + .6 * l[7] : 1) / (hh * hh + 4)); for (let b = Math.max(0, y - R | 0); b < Math.min(W, y + R); b++) for (let a = Math.max(0, x - R | 0); a < Math.min(W, x + R); a++) { const d2 = ((a + .5 - x) ** 2 + (b + .5 - y) ** 2) / (Q * Q); F[b * W + a] += pw * Math.pow(1 + d2 / (hh * hh), -1.45); } } for (let i = 0; i < W * W; i++) aux[i * 4 + 1] = Math.min(255, F[i] * 170); }
    const r = { M, o: J.o, sh: J.sh, f: J.f, l: J.l, walls: J.w.map(g => g && geoWalls(g, H)), lib: (J.L || []).map(g => g && geoWalls(g, H)), gen: J.g && geoGeneric(J.g, H), top: geoTop(J, h, n), c: (J.c || []).map(a => { const q = undelta(a, 2), f = new Float32Array(q.length); for (let i = 0; i < q.length; i += 2) { f[i] = q[i] / 100 + J.o[0]; f[i + 1] = -(q[i + 1] / 100 + J.o[1]); } return f; }), h: { n, d: hf }, aux: { w: bm.width, h: bm.height, d: aux }, dk: flat(J.d), wa: flat(J.wa), mk, gd: (J.gd || []).map(q => [q[0] / 100 + J.o[0], -(q[1] / 100 + J.o[1]), q[2] / 100 + J.o[0], -(q[3] / 100 + J.o[1]), q[4] / 100]), x: J.x || null, pr: J.pr || null, T: J.tr && J.tr.length ? trees(J.tr, J.o) : null };
    const tr = [hf.buffer, aux.buffer, mk.buffer, ...(M ? [M.d.buffer] : []), ...[r.dk, r.wa].filter(Boolean).flatMap(g => [g.p.buffer, g.w.buffer, g.i.buffer]), ...r.c.map(f => f.buffer)]; for (const g of [...r.walls, ...r.lib, r.gen, r.top]) if (g) { tr.push(g.p.buffer, g.u.buffer, g.i.buffer); if (g.n) tr.push(g.n.buffer); } if (r.T) tr.push(r.T.leaf.p.buffer, r.T.leaf.g.buffer, r.T.leaf.c.buffer, r.T.bark.p.buffer, r.T.bark.n.buffer, r.T.bark.u.buffer, r.T.bark.i.buffer); return [r, tr];
  },
  // 遠景のかたまり
  async far({ url, fmt }) {
    const J = await load(url), bm = await b64(J.w || J.im, 'image/webp'), p = undelta(J.g.p, 3), u = undelta(J.g.u, 2), k = undelta(J.g.k, 1), n = k.length, P = new Int16Array(n * 4), V = new Uint16Array(n * 2), c = v => Math.max(-32767, Math.min(32767, v)); for (let i = 0; i < n; i++) { P[i * 4] = c(p[i * 3]); P[i * 4 + 1] = c(p[i * 3 + 2]); P[i * 4 + 2] = c(-p[i * 3 + 1]); P[i * 4 + 3] = k[i]; V[i * 2] = u[i * 2]; V[i * 2 + 1] = u[i * 2 + 1]; }
    const m = J.tr.length, A = new Float32Array(m * 4), B = new Float32Array(m * 4), I = idx(unhwm(J.g.i), n); J.tr.forEach((t, i) => { const [x, y, zb, zt, w, kd, ti, r, g, b] = t; A.set([x, zb, -y, w], i * 4); B.set([zt - zb, Math.min(1, (r * .3 + g * .55 + b * .15) / 140), Math.min(1, r / Math.max(g, 1) * .7), ti + 16 * (kd === 4 || kd === 5 ? 3 : (i * 7 + (x | 0)) % 3 < 0 ? 0 : Math.abs(i * 7 + (x | 0)) % 3)], i * 4); }); const w = bm.width, h = bm.height, M = pack(pixels(bm, w, h), w, h, fmt); bm.close();
    return [{ o: J.o, p: P, u: V, i: I, n: m, a: A, b: B, M }, [P.buffer, V.buffer, I.buffer, A.buffer, B.buffer, ...M.map(q => q.data.buffer)]];
  },
  // 1 枚の絵をそのまま
  async pic({ url, fmt }) { const bm = await bitmap(url), M = pack(pixels(bm, bm.width, bm.height), bm.width, bm.height, fmt); bm.close(); return [M, M.map(m => m.data.buffer)]; },
  // 1 つの絵の中の、決まった場所の四角（紙）を切り分ける。L = [[番号, 大きさ, x, y]…]
  async sheets({ url, one, buf, L, size, fmt }) { const bm = buf ? await b64(buf, 'image/webp') : one ? await b64((await cell(url)).w, 'image/webp') : await bitmap(url), R = L.map(([k, s, x, y]) => { const w = Math.min(size || s, s); return [k, pack(pixels(bm, w, w, x, y, s, s), w, w, fmt)]; }); bm.close(); return [R, R.flatMap(r => r[1]).map(m => m.data.buffer)]; }
};
onmessage = async e => { const { id, job, a } = e.data; try { const [r, t] = await JOB[job](a); postMessage({ id, r }, t); } catch (x) { postMessage({ id, err: String(x) }); } };
