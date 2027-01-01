// 書式を読む: まとめファイル → タイルの列 → 頂点。作る側は pipeline/emballer.py と code_.py
const TY = { i1: Int8Array, u1: Uint8Array, i2: Int16Array, u2: Uint16Array, i4: Int32Array, u4: Uint32Array, f4: Float32Array };
export const boite = b => { const v = new DataView(b), end = Math.min(b.byteLength, 8 + v.getUint32(4, true)); let o = 12; while (o < end - 8 && v.getUint32(o, true) !== 0x45534c54) { const n = v.getUint32(o + 4, true); o += 8 + n + (n & 1); } if (o >= end - 8) throw new Error('TLSE'); const n = v.getUint32(o + 8, true); return { b, at: o + 12 + n, ix: JSON.parse(new TextDecoder().decode(new Uint8Array(b, o + 12, n))) }; };
export async function ouvre(B, k) {
  const q = B.ix[k]; if (!q) throw new Error('no ' + k); const b = await new Response(new Blob([new Uint8Array(B.b, B.at + q[0], q[1])]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(), n = new DataView(b).getUint32(0, true), J = JSON.parse(new TextDecoder().decode(new Uint8Array(b, 4, n))), A = J.A = {};
  for (const [k, [o, c, t]] of Object.entries(J.a)) {
    const C = TY[t.slice(0, 2)], m = t[2], w = C.BYTES_PER_ELEMENT, u = new Uint8Array(b, 4 + n + o, c * w); if (m === 'r') { A[k] = new C(u.slice().buffer); continue; } const x = new C(c); let v = 0;
    if (w === 1) for (let i = 0; i < c; i++) x[i] = v = v + u[i] & 255;
    else if (m === 'd') for (let i = 0; i < c; i++) x[i] = v = v + (u[i] | u[c + i] << 8) & 65535;
    else if (m === 'p') for (let i = 0; i < c; i++) x[i] = u[i] | u[c + i] << 8;
    else if (m === 'z') for (let i = 0; i < c; i++) { const z = u[i] | u[c + i] << 8; x[i] = v = v + (z >> 1 ^ -(z & 1)); }
    else if (m === 'h') for (let i = 0; i < c; i++) { const z = u[i] | u[c + i] << 8; const e = x[i] = v - (z >> 1 ^ -(z & 1)) & 65535; if (e >= v) v = e + 1; }
    else { const s = Math.sqrt(c) | 0; for (let i = 0; i < c; i++) { const z = u[i] | u[c + i] << 8; x[i] = (z >> 1 ^ -(z & 1)) + (i % s ? x[i - 1] : 0) + (i >= s ? x[i - s] : 0) - (i % s && i >= s ? x[i - s - 1] : 0); } }
    A[k] = x; }
  return J;
}
// 別々の列（x だけ、y だけ …）を 1 つの頂点の列に編む
export const tisse = (a, k, K, C, last) => { const n = a.length / k, o = new C(n * K); for (let j = 0; j < k; j++) for (let i = 0, s = j * n; i < n; i++) o[i * K + j] = a[s + i]; if (last) for (let i = 0; i < n; i++) o[i * K + K - 1] = last[i]; return o; };
// そのままの三角形。模様の座標は、面の向きから: 横 = 水平な向き、縦 = 坂の上向き
export function brut(A, k) {
  if (!A[k + '.p']) return null; const p = tisse(A[k + '.p'], 3, 4, Int16Array, A[k + '.m']), n = tisse(A[k + '.n'], 3, 4, Int8Array), N = p.length / 4, u = new Int16Array(N * 2), i = A[k + '.i'];
  for (let a = 0; a < N; a++) { const x = n[a * 4], y = n[a * 4 + 1], z = n[a * 4 + 2], h = Math.hypot(x, z), l = Math.hypot(h, y) || 1, e = h > 6, hx = e ? z / h : 1, hz = e ? -x / h : 0, px = p[a * 4] / 100, py = p[a * 4 + 1] / 100, pz = p[a * 4 + 2] / 100, ux = y * hz / l, uy = (z * hx - x * hz) / l, uz = -y * hx / l; u[a * 2] = Math.max(-32768, Math.min(32767, (px * hx + pz * hz) * 256)); u[a * 2 + 1] = Math.max(-32768, Math.min(32767, (px * ux + py * uy + pz * uz) * 256)); }
  return { p, n, u, c: tisse(A[k + '.c'], 4, 4, Uint8Array), i: i.slice() };
}
// 命令 → 頂点
export function murs(A, k) {
  const F = A[k + '.F']; if (!F) return null; const g = n => A[k + '.' + n], K = g('k') || [], X = g('X'), Y = g('Y'), S = g('S'), P = g('pal'), E = (g('e')?.[0] || 1) / 2, np = P.length / 4, pf = g('pf') || [], pn = g('pn') || [], pi = g('pi') || []; let nv = 0, ni = 0;
  for (let j = 0; j < K.length; j++) { const t = K[j] & 3, q = t === 1 ? 3 + (K[j] >> 2 & 1) + (K[j] >> 3 & 1) : t === 2 ? 3 + (K[j] >> 2 & 1) : 1; nv += q * 4; ni += q * 6; } for (let j = 0; j < pn.length; j++) { nv += pn[j]; ni += pi[j]; }
  const p = new Int16Array(nv * 4), n = new Int8Array(nv * 4), u = new Int16Array(nv * 2), c = new Uint8Array(nv * 4), I = new (nv > 65535 ? Uint32Array : Uint16Array)(ni); let v = 0, e = 0, dx, dy, ox, oy, sb, m, cr, cg, cb;
  const face = f => { const a = F[f] / 65536 * 6.283185307179586; dx = Math.cos(a); dy = Math.sin(a); ox = X[f] * E; oy = Y[f] * E; sb = S[f]; }, coul = j => { m = P[j]; cr = P[j + np]; cg = P[j + np * 2]; cb = P[j + np * 3]; };
  // n = (dy, -dx)。x = 東、z = -北
  const pt = (t, z, o, nx, ny, nz, a, U, V) => { const q = v * 4; p[q] = Math.round(ox + dx * t + dy * o); p[q + 1] = z; p[q + 2] = -Math.round(oy + dy * t - dx * o); p[q + 3] = m; n[q] = nx; n[q + 1] = ny; n[q + 2] = nz; c[q] = cr; c[q + 1] = cg; c[q + 2] = cb; c[q + 3] = a; u[v * 2] = U; u[v * 2 + 1] = V; v++; };
  const tri = () => { const b = v - 4; I[e++] = b; I[e++] = b + 1; I[e++] = b + 2; I[e++] = b; I[e++] = b + 2; I[e++] = b + 3; }, M = t => t * 2.56;
  // 正面の四角（uv: 左下と右上の模様の座標。× 256）
  const quad = (t0, z0, t1, z1, o, a, r) => { const nx = Math.round(dy * 127), nz = Math.round(dx * 127); let u0, v0, u1, v1; if (r) [u0, v0, u1, v1] = r; else { const su = Math.floor((sb * 100 + t0) / 2400) * 2400 - sb * 100, sv = Math.floor(z0 / 2400) * 2400; u0 = M(t0 - su); u1 = M(t1 - su); v0 = M(z0 - sv); v1 = M(z1 - sv); } pt(t0, z0, o, nx, 0, nz, a, u0, v0); pt(t1, z0, o, nx, 0, nz, a, u1, v0); pt(t1, z1, o, nx, 0, nz, a, u1, v1); pt(t0, z1, o, nx, 0, nz, a, u0, v1); tri(); };
  // 横向きの面（s = +1 で右向き）
  const cote = (t, z0, z1, o0, o1, s, a, r) => { const nx = Math.round(dx * s * 127), nz = Math.round(-dy * s * 127), A0 = s < 0 ? o0 : o1, A1 = s < 0 ? o1 : o0, d = M(Math.abs(o1 - o0)), h = Math.min(32767, M(z1 - z0)), q = r || [0, 0, d, h]; pt(t, z0, A0, nx, 0, nz, a, q[0], q[1]); pt(t, z0, A1, nx, 0, nz, a, q[2], q[1]); pt(t, z1, A1, nx, 0, nz, a, q[2], q[3]); pt(t, z1, A0, nx, 0, nz, a, q[0], q[3]); tri(); };
  const plat = (t0, t1, z, o0, o1, up, a) => { const w = Math.min(32767, M(t1 - t0)), d = M(o1 - o0), A0 = up ? o1 : o0, A1 = up ? o0 : o1; pt(t0, z, A0, 0, up ? 127 : -127, 0, a, 0, 0); pt(t1, z, A0, 0, up ? 127 : -127, 0, a, w, 0); pt(t1, z, A1, 0, up ? 127 : -127, 0, a, w, d); pt(t0, z, A1, 0, up ? 127 : -127, 0, a, 0, d); tri(); };
  { const pc = g('pc'), T = g('pt'), Z = g('pz'), a = g('pa'), x = g('px'); for (let j = 0, s = 0, w = 0; j < pn.length; j++) { face(pf[j]); coul(pc[j]); const b = v, nx = Math.round(dy * 127), nz = Math.round(dx * 127); let lo = 1e9, lz = 1e9; for (let i = 0; i < pn[j]; i++) { lo = Math.min(lo, T[s + i]); lz = Math.min(lz, Z[s + i]); } const su = Math.floor((sb * 100 + lo) / 2400) * 2400 - sb * 100, sv = Math.floor(lz / 2400) * 2400; for (let i = 0; i < pn[j]; i++) pt(T[s + i], Z[s + i], 0, nx, 0, nz, a[s + i], Math.min(32767, M(T[s + i] - su)), Math.min(32767, M(Z[s + i] - sv))); for (let i = 0; i < pi[j]; i++) I[e++] = b + x[w + i]; s += pn[j]; w += pi[j]; } }
  const C = g('c'), f_ = g('f'), a_ = g('a'), t_ = g('t'), z_ = g('z'), w_ = g('w'), h_ = g('h'), o_ = g('o'), q_ = g('q'), uv = g('uv'), nu = (uv?.length || 0) / 4; let y = 0;
  for (let j = 0; j < K.length; j++) { const k = K[j], t = k & 3, a = a_[j], t0 = t_[j], z0 = z_[j], t1 = t0 + w_[j], z1 = z0 + h_[j], o0 = o_[j], o1 = q_[j], r = k & 16 ? [uv[y], uv[y + nu], uv[y + nu * 2], uv[y++ + nu * 3]] : null; face(f_[j]); coul(C[j]);
    if (t === 0) quad(t0, z0, t1, z1, o1, a, r); else if (t === 3) cote(t0, z0, z1, o0, o1, k & 4 ? 1 : -1, a, r);
    else if (t === 1) { quad(t0, z0, t1, z1, o1, a, r); cote(t0, z0, z1, o0, o1, -1, a * .92, null); cote(t1, z0, z1, o0, o1, 1, a * .92, null); if (k & 8) plat(t0, t1, z1, o0, o1, true, a); if (k & 4) plat(t0, t1, z0, o0, o1, false, a * .7); }
    else { cote(t0, z0, z1, o0, 0, 1, a * .75, null); cote(t1, z0, z1, o0, 0, -1, a * .75, null); plat(t0, t1, z1, o0, 0, false, a * .55); if (k & 4) plat(t0, t1, z0, o0, 0, true, a); } }
  return { p, n, u, c, i: I };
}
export function joint(...L) { L = L.filter(Boolean); if (L.length < 2) return L[0] || null; let N = 0, M = 0; for (const a of L) { N += a.p.length / 4; M += a.i.length; } const o = { i: new (N > 65535 ? Uint32Array : Uint16Array)(M) }; for (const k of ['p', 'n', 'u', 'c']) { o[k] = new L[0][k].constructor(N * (k === 'u' ? 2 : 4)); let s = 0; for (const a of L) { o[k].set(a[k], s); s += a[k].length; } } let b = 0, s = 0; for (const a of L) { for (let i = 0; i < a.i.length; i++) o.i[s + i] = a.i[i] + b; s += a.i.length; b += a.p.length / 4; } return o; }
