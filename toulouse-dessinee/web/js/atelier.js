// 裏方（worker）: タイルの読み込み・解凍・頂点の組み立て・木の形。画面の動きを止めないために、別の所で行う
import { trees } from './trees.js';
const TY = { i1: Int8Array, u1: Uint8Array, i2: Int16Array, u2: Uint16Array, i4: Int32Array, u4: Uint32Array, f4: Float32Array };
async function lire(url) {
  const r = await fetch(url); if (!r.ok) throw new Error(url + ' ' + r.status); const s = atob((await r.json()).z), u = new Uint8Array(s.length); for (let i = 0; i < u.length; i++) u[i] = s.charCodeAt(i);
  const b = await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(), n = new DataView(b).getUint32(0, true), J = JSON.parse(new TextDecoder().decode(new Uint8Array(b, 4, n))), A = {};
  // 差にして上下のバイトを分けた列（印 d）を、元の数に戻す
  for (const [k, [o, c, t]] of Object.entries(J.a)) { const C = TY[t.slice(0, 2)], w = C.BYTES_PER_ELEMENT, q = new Uint8Array(b, 4 + n + o, c * w); if (t[2] !== 'd') { A[k] = new C(q.slice().buffer); continue; } const x = new C(c); let v = 0; if (w === 2) for (let i = 0; i < c; i++) x[i] = v = v + (q[i] | q[c + i] << 8) & 65535; else for (let i = 0; i < c; i++) { const z = (q[i] | q[c + i] << 8 | q[2 * c + i] << 16 | q[3 * c + i] << 24) >>> 0; v += z & 1 ? -((z + 1) / 2) : z / 2; x[i] = v; } A[k] = x; }
  J.A = A; return J;
}
// 別々の列（x だけ、y だけ …）を 1 つの頂点の列に編む
const tisse = (a, k, K, C, last) => { const n = a.length / k, o = new C(n * K); for (let j = 0; j < k; j++) for (let i = 0, s = j * n; i < n; i++) o[i * K + j] = a[s + i]; if (last) for (let i = 0; i < n; i++) o[i * K + K - 1] = last[i]; return o; };
function geo(A, k) { return A[k + '.p'] ? { p: tisse(A[k + '.p'], 3, 4, Int16Array, A[k + '.m']), n: tisse(A[k + '.n'], 3, 4, Int8Array), u: tisse(A[k + '.u'], 2, 2, Int16Array), c: tisse(A[k + '.c'], 4, 4, Uint8Array), i: A[k + '.i'].slice() } : null; }
// 遠くの壁と屋根を 1 つにまとめる（前半 = 屋根、後半 = 遠く用の壁）
function joint(a, b) { if (!a || !b) return a ? { ...a, t: a.i.length } : b ? { ...b, t: 0 } : null; const o = { t: a.i.length }, n = a.p.length / 4, N = n + b.p.length / 4; for (const k of ['p', 'n', 'u', 'c']) { o[k] = new a[k].constructor(a[k].length + b[k].length); o[k].set(a[k]); o[k].set(b[k], a[k].length); } o.i = new (N > 65535 ? Uint32Array : Uint16Array)(a.i.length + b.i.length); o.i.set(a.i); for (let i = 0; i < b.i.length; i++) o.i[a.i.length + i] = b.i[i] + n; return o; }
// 縁石: 御影石の角（車道側の面と上の面）
function bordures(L) { const P = [], N = [], I = [], UV = []; for (const a of L) { const n = a.length / 4; let d = 0; for (let i = 0; i < n; i++) { const p = Math.max(0, i - 1), q = Math.min(n - 1, i + 1), tx = a[q * 4] - a[p * 4], ty = a[q * 4 + 1] - a[p * 4 + 1], l = Math.hypot(tx, ty) || 1, nx = -ty / l, ny = tx / l, x = a[i * 4], y = a[i * 4 + 1], lo = a[i * 4 + 2], hi = a[i * 4 + 3], b = P.length / 4; if (i) d += Math.hypot(x - a[i * 4 - 4], y - a[i * 4 - 3]); for (const [e, z, up] of [[0, lo - 5, 0], [0, hi, 0], [0, hi + .6, 1], [17, hi + .6, 1]]) { P.push(x + nx * e, z, -(y + ny * e), 33); N.push(up ? 0 : -nx * 127, up ? 127 : 20, up ? 0 : ny * 127, 0); UV.push(d / 100 * 256 % 6144, (up ? e : z) / 100 * 256 % 6144); } if (i) for (const k of [0, 2]) { const f = b - 4 + k, g = b + k; I.push(f, g, f + 1, g, g + 1, f + 1); } } }
  if (!I.length) return null; const n = P.length / 4, C = new Uint8Array(n * 4); for (let i = 0; i < n; i++) { C[i * 4] = 158; C[i * 4 + 1] = 150; C[i * 4 + 2] = 140; C[i * 4 + 3] = 205; } return { p: new Int16Array(P), n: new Int8Array(N), u: new Int16Array(UV), c: C, i: new (n > 65535 ? Uint32Array : Uint16Array)(I) }; }
onmessage = async e => { const { k, url } = e.data; try {
  const J = await lire(url), A = J.A, n = J.n, h = A['h.h'].slice(), R = { o: J.o, n, h, pr: J.pr, c: J.c, gd: J.gd };
  R.near = geo(A, 'near'); R.fer = geo(A, 'fer'); R.loin = joint(geo(A, 'toit'), geo(A, 'far')); R.bord = bordures(J.kb);
  const nor = (x, y) => { const X = Math.max(1, Math.min(n - 2, Math.round(x / 100))), Y = Math.max(1, Math.min(n - 2, Math.round(y / 100))), k = Y * n + X, a = -(h[k + 1] - h[k - 1]) / 200, b = -(h[k + n] - h[k - n]) / 200, l = 127 / Math.hypot(a, 1, b); return [a * l, l, -b * l]; };
  const sol = (P, I, dk) => { const c = P.length / 3, N = new Int8Array(c * 4); for (let i = 0; i < c; i++) { const q = dk ? [0, 127, 0] : nor(P[i * 3], -P[i * 3 + 2]); N[i * 4] = q[0]; N[i * 4 + 1] = q[1]; N[i * 4 + 2] = q[2]; } return { p: P, n: N, i: I }; };
  R.sol = sol(tisse(A['sol.p'], 3, 3, Int16Array), A['sol.i'].slice()); { const P = [], I = [], s = 5, m = (n - 1) / s; for (let y = 0; y <= m; y++) for (let x = 0; x <= m; x++) P.push(x * s * 100, h[y * s * n + x * s], -y * s * 100); for (let y = 0; y < m; y++) for (let x = 0; x < m; x++) { const a = y * (m + 1) + x, b = a + m + 1; I.push(a, a + 1, b, a + 1, b + 1, b); } R.sol2 = sol(new Int16Array(P), new Uint16Array(I)); }
  if (A['dk.p']) { R.dk = sol(tisse(A['dk.p'], 3, 3, Int16Array), A['dk.i'].slice(), true); R.dkw = { w: Float32Array.from(R.dk.p, (v, i) => v / 100 + [J.o[0], 0, -J.o[1]][i % 3]), i: R.dk.i.slice() }; }
  if (A['eau.p']) R.eau = { p: tisse(A['eau.p'], 3, 3, Int16Array), i: A['eau.i'].slice() };
  if (A['trait.p']) R.trait = { p: Float32Array.from(tisse(A['trait.p'], 3, 3, Int16Array), v => v / 100), c: Float32Array.from(tisse(A['trait.c'], 3, 3, Uint8Array), v => (v / 255) ** 2.2), i: A['trait.i'].slice() };
  if (A['png.d']) R.img = await createImageBitmap(new Blob([A['png.d']], { type: 'image/png' }), { premultiplyAlpha: 'none', colorSpaceConversion: 'none', imageOrientation: 'flipY' });
  if (J.tr.length) R.arb = trees(J.tr, J.o);
  const L = new Set(); const voir = o => { if (!o || typeof o !== 'object') return; if (ArrayBuffer.isView(o)) { L.add(o.buffer); return; } if (o instanceof ImageBitmap) { L.add(o); return; } if (Array.isArray(o) && typeof o[0] !== 'object') return; for (const v of Object.values(o)) voir(v); }; for (const q of ['h', 'near', 'fer', 'loin', 'bord', 'sol', 'sol2', 'dk', 'dkw', 'eau', 'trait', 'img', 'arb']) voir(R[q]); postMessage({ k, R }, [...L]);
} catch (x) { postMessage({ k, err: String(x?.message || x) }); } };
