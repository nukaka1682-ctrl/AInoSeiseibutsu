// 1 升ぶんのファイルを読む。中身は、ふつうの WebP（先頭）＋ RIFF の追加のかたまり「TLSE」（ほかの絵や、縮めた形のデータ）。作るのは pipeline/site.py の bundle
export const unbox = b => {
  const v = new DataView(b); if (b.byteLength < 20 || v.getUint32(0) !== 0x52494646) return null; const end = Math.min(b.byteLength, 8 + v.getUint32(4, true)); let o = 12;
  while (o < end - 8 && v.getUint32(o, true) !== 0x45534c54) { const n = v.getUint32(o + 4, true); o += 8 + n + (n & 1); } if (o >= end - 8) return null;
  const n = v.getUint32(o + 8, true); return { b, at: o + 12 + n, ix: JSON.parse(new TextDecoder().decode(new Uint8Array(b, o + 12, n))) };
};
// 1 つを取り出す。始まりが -1 の物は先頭の WebP（長さの欄を直して返す）
export const take = (q, f) => { if (!q.ix[f]) throw new Error('no ' + f); const [o, n] = q.ix[f]; if (o >= 0) return q.b.slice(q.at + o, q.at + o + n); const a = q.b.slice(0, n); new DataView(a).setUint32(4, n - 8, true); return a; };
// 縮めた JSON（deflate-raw）
export const json = async (q, f) => new Response(new Blob([take(q, f)]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).json();
