// 1 升ぶんのファイルを読む。中身は、ふつうの WebP（先頭）＋ RIFF の追加のかたまり「TLSE」（ほかの絵や、縮めた形のデータ）。作るのは pipeline/site.py の bundle
export const unbox = b => {
  const v = new DataView(b); if (b.byteLength < 20 || v.getUint32(0) !== 0x52494646) return null; const end = Math.min(b.byteLength, 8 + v.getUint32(4, true)); let o = 12;
  while (o < end - 8 && v.getUint32(o, true) !== 0x45534c54) { const n = v.getUint32(o + 4, true); o += 8 + n + (n & 1); } if (o >= end - 8) return null;
  const n = v.getUint32(o + 8, true); return { b, at: o + 12 + n, ix: JSON.parse(new TextDecoder().decode(new Uint8Array(b, o + 12, n))) };
};
// 1 つを取り出す。始まりが -1 の物は先頭の WebP（長さの欄を直して返す）
export const take = (q, f) => { if (!q.ix[f]) throw new Error('no ' + f); const [o, n] = q.ix[f]; if (o >= 0) return q.b.slice(q.at + o, q.at + o + n); const a = q.b.slice(0, n); new DataView(a).setUint32(4, n - 8, true); return a; };
// 「番地#名前」: 何升かをまとめたファイルの中の 1 つ。「番地#始まり-長さ」: 大きなまとめ（約 30 MB）の一部分だけを取りよせる（Range がきかない所では、全体を取って切り出す）
const packs = new Map();
export const bytes = async (u, get) => {
  const [a, n] = u.split('#'), z = n && /^(\d+)-(\d+)$/.exec(n); if (!n) return (await get(a)).arrayBuffer(); let p = packs.get(a);
  if (z) {
    const o = +z[1], l = +z[2]; if (!p) { const r = await get(a, { headers: { Range: `bytes=${o}-${o + l - 1}` } }), b = await r.arrayBuffer(); if (r.status === 206 && b.byteLength === l) return b; if (b.byteLength < o + l) throw new Error('range ' + r.status + ' ' + b.byteLength); packs.clear(); p = Promise.resolve(b); packs.set(a, p); setTimeout(() => packs.delete(a), 60000); }
    return (await p).slice(o, o + l);
  }
  if (!p) { p = get(a).then(r => r.arrayBuffer()).then(unbox); packs.set(a, p); p.catch(() => packs.delete(a)); while (packs.size > 3) packs.delete(packs.keys().next().value); setTimeout(() => packs.delete(a), 15000); }
  return take(await p, n);
};
// 縮めた JSON（deflate-raw）
export const json = async (q, f) => new Response(new Blob([take(q, f)]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).json();
