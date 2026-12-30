import { lzma } from './lzma.js';
// 1 升ぶんのファイルを読む。中身は、ふつうの WebP（先頭）＋ RIFF の追加のかたまり「TLSE」（ほかの絵や、縮めた形のデータ）。作るのは pipeline/site.py の bundle
export const unbox = b => {
  const v = new DataView(b); if (b.byteLength < 20 || v.getUint32(0) !== 0x52494646) return null; const end = Math.min(b.byteLength, 8 + v.getUint32(4, true)); let o = 12;
  while (o < end - 8 && v.getUint32(o, true) !== 0x45534c54) { const n = v.getUint32(o + 4, true); o += 8 + n + (n & 1); } if (o >= end - 8) return null;
  const n = v.getUint32(o + 8, true); return { b, at: o + 12 + n, ix: JSON.parse(new TextDecoder().decode(new Uint8Array(b, o + 12, n))) };
};
// 1 つを取り出す。始まりが -1 の物は先頭の WebP（長さの欄を直して返す）
export const take = (q, f) => { if (!q.ix[f]) throw new Error('no ' + f); const [o, n] = q.ix[f]; if (o >= 0) return q.b.slice(q.at + o, q.at + o + n); const a = q.b.slice(0, n); new DataView(a).setUint32(4, n - 8, true); return a; };
// 「番地#名前」: 何升かをまとめたファイルの中の 1 つ。「番地#始まり-長さ」: 大きなまとめ（約 30 MB）の一部分だけを取りよせる（Range）。
// Range がきくかは、最初の 1 回で確かめる。きかない所では、まとめを丸ごと取って切り出す（遅いが動く。同じまとめは 1 回だけ取り、30 秒ほど覚えておく）
const packs = new Map(), whole = new Map(); let ranged = null;
const all = (a, get) => { let p = whole.get(a); if (!p) { p = get(a).then(r => r.arrayBuffer()); whole.clear(); whole.set(a, p); const f = () => { if (whole.get(a) === p) whole.delete(a); }; p.then(() => setTimeout(f, 30000), f); } return p; };
const part = async (a, o, l, get) => {
  let ok = null; if (!ranged) ranged = new Promise(r => { ok = r; }); else if (!await ranged) return (await all(a, get)).slice(o, o + l);
  try { const r = await get(a, { headers: { Range: `bytes=${o}-${o + l - 1}` } }), b = await r.arrayBuffer(), g = r.status === 206 && b.byteLength === l; ok?.(g); if (g) return b; if (b.byteLength >= o + l) { if (!whole.has(a)) all(a, async () => ({ arrayBuffer: () => b })); return b.slice(o, o + l); } }
  catch (e) { if (!/ 416$/.test(e.message)) { if (ok) { ranged = null; ok(true); } throw e; } ok?.(false); }
  return (await all(a, get)).slice(o, o + l);
};
export const bytes = async (u, get) => {
  const [a, n] = u.split('#'), z = n && /^(\d+)-(\d+)$/.exec(n); if (!n) return (await get(a)).arrayBuffer(); if (z) return part(a, +z[1], +z[2], get);
  let p = packs.get(a); if (!p) { p = get(a).then(r => r.arrayBuffer()).then(unbox); packs.set(a, p); p.catch(() => packs.delete(a)); while (packs.size > 3) packs.delete(packs.keys().next().value); setTimeout(() => packs.delete(a), 15000); }
  return take(await p, n);
};
// 街のデータの置き場の表（index.json）。名前 → 番地: 大きなまとめの一部分（at）・何升かのまとめ（pk）・アップロード領域の番号（id）・なければ page の隣の city フォルダ
export const dir = { ix: {}, base: '' };
export const url = (n, ext = '.webp') => { const { ix, base } = dir, z = ix.at?.[n]; if (z) return url('z' + z[0]) + `#${z[1]}-${z[2]}`; const q = ix.pk?.[n]; if (q) return url(q) + '#' + n; const k = ix.id?.[n]; return k ? new URL('/_blob/' + k, import.meta.url).href : `${base}/${n}${ext}`; };
// 絵を 1 枚、画像の要素に入れる（地図・見比べの写真）
export const pic = (im, n) => { const u = url(n); if (!u.includes('#')) { im.src = u; return; } bytes(u, (a, o) => fetch(a, o)).then(b => { const s = URL.createObjectURL(new Blob([b], { type: 'image/webp' })); im.addEventListener('load', () => URL.revokeObjectURL(s), { once: true }); im.src = s; }).catch(e => console.warn(n, e.message)); };
// 縮めた JSON（l = LZMA、なければ deflate-raw）
export const json = async (q, f) => q.ix.l ? JSON.parse(new TextDecoder().decode(lzma(take(q, 'l')))) : new Response(new Blob([take(q, f)]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).json();
