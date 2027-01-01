// 遠くの街（かんたんな形）: 500 m 四方ごとに 1 回で描く。1.5 km より遠い所は大きい建物だけ。要る所だけを作る
import * as T from 'three';
import { matFond } from './rendu.js';
import { Sonde } from './ville.js';
const GROS = .3;
export class Fond {
  constructor(scene, ville, url, R) {
    this.scene = scene; this.ville = ville; this.R = R; this.url = url; this.L = []; this.n = 0; const d = this.d = new Uint8Array(96 * 96 * 4), x = this.x = new T.DataTexture(d, 96, 96, T.RGBAFormat); x.magFilter = x.minFilter = T.NearestFilter; x.needsUpdate = true; matFond.uniforms.uPl.value = x;
    ville.onTile.push((t, on) => { const i = ((t.j + 48) * 96 + t.i + 48) * 4; if (i >= 0 && i < d.length) { d[i] = on ? 255 : 0; x.needsUpdate = true; } });
    const w = this.w = new Worker(new URL('./atelier.js', import.meta.url), { type: 'module' }); this.file = []; w.onmessage = ({ data: e }) => { if (e.cles) this.L = e.cles.map(k => { const [i, j] = k.split('_').map(Number); return { k, x: i * 500, y: j * 500, part: 0, dem: 0, on: false, d: 1e9 }; }); else { this.n--; if (e.err) console.warn('fond', e.k, e.err); else this.file.push(e); } this.at = null; }; w.postMessage({ fond: url });
  }
  get busy() { return !this.L.length || this.n > 0 || this.file.length > 0; }
  jette(q) { if (!q.m) return; this.scene.remove(q.m); q.m.geometry.dispose(); q.so.fin(this.scene, this.ville.gl); q.m = q.so = null; q.part = 0; }
  pose(e) { const R = e.R, q = this.L.find(a => a.k === e.k); this.jette(q); const g = new T.BufferGeometry(), at = (n, a, c, z) => g.setAttribute(n, new T.BufferAttribute(a, c, z)); at('position', R.p, 4); at('normal', R.nn, 4, true); at('aC', R.c, 4, true); at('aU', R.u, 2); g.setIndex(new T.BufferAttribute(R.I, 1)); const m = q.m = new T.Mesh(g, matFond); m.position.set(q.x, 0, -q.y); m.updateMatrix(); m.matrixAutoUpdate = false; m.visible = false; g.boundingSphere = new T.Sphere(new T.Vector3(250, (R.lo + R.hi) / 2, -250), 356 + (R.hi - R.lo) / 2); m.renderOrder = 5; this.scene.add(m); q.n = R.n; q.sol = R.sol; q.part = e.part; q.so = new Sonde(this.scene, q.x + 250, (R.lo + R.hi) / 2, -q.y - 250, 512, R.hi - R.lo + 4, 512); }
  cache(gl) { for (const q of this.L) if (q.m) { const v = q.so.lis(gl, q.on && q.d > 60); q.m.visible = q.on && v; } }
  update(p) {
    if (this.file.length) { this.pose(this.file.shift()); this.at = null; } if (this.at && Math.hypot(p.x - this.at[0], p.z - this.at[1]) < 40 && this.r === this.R) return; this.at = [p.x, p.z]; this.r = this.R; const A = [];
    for (const q of this.L) { const d = q.d = Math.hypot(Math.max(q.x - p.x, 0, p.x - q.x - 500), Math.max(q.y + p.z, 0, -p.z - q.y - 500)); q.on = d < this.R; if (d > this.R + 400) { this.jette(q); q.dem = 0; continue; } const veut = d < 1500 ? 1 : d > 1900 || !q.part ? GROS : q.part; if (q.on && veut !== q.dem && (veut > q.part || d > 1900)) A.push([d, q, veut]); if (q.m) { const k = q.part === 1 ? (d < 900 ? 1 : .6) : d < 2600 ? 1 : .6; q.m.geometry.setDrawRange(0, q.sol + Math.floor((q.n - q.sol) * k / 3) * 3); } }
    A.sort((a, b) => a[0] - b[0]); for (const [, q, v] of A) { if (this.n >= 4) { this.at = null; break; } q.dem = v; this.n++; this.w.postMessage({ fond: this.url, k: q.k, part: v }); }
  }
}
