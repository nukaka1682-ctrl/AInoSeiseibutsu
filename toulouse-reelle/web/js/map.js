// 地図: 絵のタイル（1024 m = 1024 px）と、その上に描く通りの名前・名所・道案内
const M = 1024;
import { pic } from './box.js';
export class MapView {
  constructor(geo, base) { this.g = geo; this.base = base; this.c = new Map(); this.b = geo.d.map; this.o = null; const im = new Image(); im.onload = () => { this.o = im; this.dirty = true; }; pic(im, 'map/o'); this.dirty = true; this.lab = null; }
  tile(i, j) { const [a, b, c, d] = this.b; if (i < a || i > b || j < c || j > d) return null; const k = i + '_' + j; let t = this.c.get(k); if (!t) { t = { im: new Image(), ok: false, u: 0 }; t.im.onload = () => { t.ok = true; this.dirty = true; }; pic(t.im, 'map/' + k); this.c.set(k, t); if (this.c.size > 40) { let o = null; for (const [q, v] of this.c) if (v !== t && (!o || v.u < o[1].u)) o = [q, v]; this.c.delete(o[0]); } } t.u = performance.now(); return t.ok ? t.im : null; }
  // 中心 (x, y)、縮尺 s (px/m)、回転 r（ラジアン。進む向きを上にするとき = 方位）
  draw(ctx, w, h, x, y, s, r = 0) {
    ctx.save(); ctx.fillStyle = '#e9dfcd'; ctx.fillRect(0, 0, w, h); ctx.translate(w / 2, h / 2); ctx.rotate(-r); ctx.scale(s, s); ctx.translate(-x, y); const R = Math.hypot(w, h) / 2 / s, [a, b, c, d] = this.b; if (this.o) ctx.drawImage(this.o, a * M, -(d + 1) * M, (b - a + 1) * M, (d - c + 1) * M); if (s > .22) for (let i = Math.floor((x - R) / M); i <= Math.floor((x + R) / M); i++) for (let j = Math.floor((y - R) / M); j <= Math.floor((y + R) / M); j++) { const t = this.tile(i, j); if (t) ctx.drawImage(t, i * M, -(j + 1) * M, M + .5, M + .5); }
    const q = this.g.d.c, rr = this.g.d.R; ctx.beginPath(); ctx.rect(-9e4, -9e4, 18e4, 18e4); ctx.arc(q[0] / 10, -q[1] / 10, rr, 0, 6.3, true); ctx.fillStyle = 'rgba(92,72,60,.42)'; ctx.fill('evenodd'); ctx.restore();
    this.P = (px, py) => { const X = (px - x) * s, Y = -(py - y) * s, c = Math.cos(-r), n = Math.sin(-r); return [w / 2 + X * c - Y * n, h / 2 + X * n + Y * c]; };
  }
  line(ctx, P, col, w, dash) { if (!P || P.length < 4) return; ctx.beginPath(); for (let i = 0; i < P.length; i += 2) { const p = this.P(P[i], P[i + 1]); i ? ctx.lineTo(...p) : ctx.moveTo(...p); } ctx.lineJoin = ctx.lineCap = 'round'; ctx.setLineDash(dash || []); ctx.strokeStyle = col; ctx.lineWidth = w; ctx.stroke(); ctx.setLineDash([]); }
  // 通りの名前。広い通りから順に、重ならないように
  names(ctx, w, h, x, y, s) {
    if (s < .55) return; const R = Math.hypot(w, h) / 2 / s, g = this.g; if (!this.nl) { const N = new Map(); for (const e of g.e) if (e.nm && e.k < 5) { let l = N.get(e.nm); if (!l) N.set(e.nm, l = []); l.push(e); } this.nl = [...N].map(([n, l]) => ({ t: g.names[n], l: l.sort((a, b) => b.len - a.len).slice(0, 14), pr: Math.min(...l.map(e => e.k)) * 1e3 - l.reduce((a, e) => a + e.len, 0) })).sort((a, b) => a.pr - b.pr); }
    const B = [], fs = Math.max(9, Math.min(14, 7 + s * 2.6)); ctx.font = `500 ${fs}px system-ui, sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineWidth = 3.2; ctx.lineJoin = 'round'; ctx.strokeStyle = 'rgba(255,252,244,.95)'; let n = 0;
    for (const { t, l } of this.nl) { if (n > 90) break; for (const e of l) { const m = g.at(e, e.len / 2); if (Math.abs(m[0] - x) > R || Math.abs(m[1] - y) > R) continue; const W = ctx.measureText(t).width; if (e.len * s < W * .8) continue; const p = this.P(m[0], m[1]); if (p[0] < 0 || p[1] < 0 || p[0] > w || p[1] > h) continue; let a = Math.atan2(-m[3], m[2]); if (a > Math.PI / 2) a -= Math.PI; if (a < -Math.PI / 2) a += Math.PI; const bw = Math.abs(Math.cos(a)) * W / 2 + fs * .7, bh = Math.abs(Math.sin(a)) * W / 2 + fs * .7; if (B.some(b => Math.abs(b[0] - p[0]) < b[2] + bw && Math.abs(b[1] - p[1]) < b[3] + bh)) continue; B.push([p[0], p[1], bw, bh]); ctx.save(); ctx.translate(...p); ctx.rotate(a); ctx.strokeText(t, 0, 0); ctx.fillStyle = '#5b4336'; ctx.fillText(t, 0, 0); ctx.restore(); n++; break; } }
  }
}
