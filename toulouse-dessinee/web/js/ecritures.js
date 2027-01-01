// 看板の文字: 写真から読み取った文字（言葉・位置・大きさ・色）を、その場で描く。文字の図はタイルごとに 1 枚だけ作り、1 回で描く
import * as T from 'three';
import { matTexte } from './rendu.js';
const SANS = '"Helvetica Neue", Helvetica, Arial, "Liberation Sans", sans-serif', SERIF = 'Georgia, "Times New Roman", "Liberation Serif", serif';
const h32 = s => { let h = 7; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return h >>> 0; };
// L = [[x, 高さ, z, 向き, 幅, 高さ, [r, g, b], 明るさ, 文字], …]
export function ecrire(L) {
  const W = 1024, PX = 44, c = new OffscreenCanvas(W, 16); let g = c.getContext('2d', { willReadFrequently: true }); const B = []; let x = 2, y = 2, lh = 0;
  const police = (t, h) => { const k = h32(t) % 100, up = t === t.toUpperCase(); return `${up ? (k < 70 ? 700 : 500) : k < 60 ? 600 : 500} ${(h / (up ? .72 : .92)).toFixed(1)}px ${k % 9 < 2 ? SERIF : SANS}`; };
  for (const q of L) { const t = q[8], r = q[4] / q[5], h = PX, f = police(t, h); g.font = f; const m = g.measureText(t), w0 = Math.max(8, m.width), w = Math.min(W - 6, Math.max(12, r * h)), s = Math.max(.55, Math.min(1.5, w / w0)), bw = Math.min(W - 6, Math.ceil(w)) + 4, bh = Math.ceil(h * 1.34); if (x + bw > W - 2) { x = 2; y += lh + 2; lh = 0; } B.push([x, y, bw, bh, f, s, w0, w, t, q]); x += bw + 2; lh = Math.max(lh, bh); }
  const H = Math.max(16, Math.min(4096, 2 ** Math.ceil(Math.log2(y + lh + 2)))); c.height = H; g = c.getContext('2d', { willReadFrequently: true }); g.fillStyle = '#fff'; g.textAlign = 'left'; g.textBaseline = 'alphabetic'; const P = [], U = [], C = [], N = [], I = [];
  for (const [X, Y, bw, bh, f, s, w0, w, t, q] of B) {
    if (Y + bh > H) continue; g.save(); g.beginPath(); g.rect(X, Y, bw, bh); g.clip(); g.font = f; const up = t === t.toUpperCase(), base = Y + PX * (up ? 1.12 : .98), n = [...t].length, jeu = w - w0 * s; if (jeu > 3 && n > 1) { let u = X + 2; for (const k of t) { g.setTransform(s, 0, 0, 1, u, base); g.fillText(k, 0, 0); u += g.measureText(k).width * s + jeu / (n - 1); } } else { g.setTransform(s, 0, 0, 1, X + 2 + Math.max(0, jeu) / 2, base); g.fillText(t, 0, 0); } g.restore();
    const [x0, h0, z0, a, ww, hh, col, al] = q, e = hh / PX, dx = Math.cos(a), dz = -Math.sin(a), k = P.length / 3, l = -ww / 2 - 2 * e, r_ = l + bw * e, b = -hh / 2 - (bh - PX * 1.12) * e, t_ = b + bh * e;
    for (const [u, v] of [[l, b], [r_, b], [r_, t_], [l, t_]]) { P.push(x0 + dx * u, h0 + v, z0 + dz * u); N.push(Math.sin(a), 0, Math.cos(a)); C.push((col[0] / 255) ** 2.2, (col[1] / 255) ** 2.2, (col[2] / 255) ** 2.2, al); } U.push(X / W, (Y + bh) / H, (X + bw) / W, (Y + bh) / H, (X + bw) / W, Y / H, X / W, Y / H); I.push(k, k + 1, k + 2, k, k + 2, k + 3);
  }
  const d = g.getImageData(0, 0, W, H).data, r = new Uint8Array(W * H); for (let i = 0; i < r.length; i++) r[i] = d[i * 4 + 3];
  const x_ = new T.DataTexture(r, W, H, T.RedFormat); x_.generateMipmaps = true; x_.minFilter = T.LinearMipmapLinearFilter; x_.magFilter = T.LinearFilter; x_.anisotropy = 4; x_.needsUpdate = true;
  const o = new T.BufferGeometry(); o.setAttribute('position', new T.BufferAttribute(new Float32Array(P), 3)); o.setAttribute('normal', new T.BufferAttribute(new Float32Array(N), 3)); o.setAttribute('aC', new T.BufferAttribute(new Float32Array(C), 4)); o.setAttribute('aU', new T.BufferAttribute(new Float32Array(U), 2)); o.setIndex(I); o.computeBoundingSphere();
  const m = matTexte.clone(); for (const k in matTexte.uniforms) if (k !== 'uX') m.uniforms[k] = matTexte.uniforms[k]; m.uniforms.uX = { value: x_ }; const e = new T.Mesh(o, m); e.renderOrder = 5; e.matrixAutoUpdate = false; e.fin = () => { x_.dispose(); m.dispose(); }; return e;
}
