// 街: 125 m のタイルを読み、近い所だけ細かい形、遠くは簡単な形で出す
import * as T from 'three';
import { U, matMur, matFer, matSol, matTrait, matEau, matFeuille, matTronc, ombMur, ombFer, ombFeuille } from './rendu.js';
export const TS = 125;
const geo = (q, t) => { if (!q) return null; const g = new T.BufferGeometry(), at = (n, a, c, z = false) => a && g.setAttribute(n, new T.BufferAttribute(a, c, z)); at('position', q.p, t ? 3 : 4); at('normal', q.n, 4, true); at('aU', q.u, 2); at('aC', q.c, 4, true); g.setIndex(new T.BufferAttribute(q.i, 1)); return g; };
const SPH = y => new T.Sphere(new T.Vector3(6250, y, -6250), 9600);
const maille = (g, m, par, sh, sm, y) => { if (!g) return null; g.boundingSphere = SPH(y); const o = new T.Mesh(g, m); o.matrixAutoUpdate = false; par.add(o); if (sh) { const q = new T.Mesh(g, sm); q.matrixAutoUpdate = false; sh.add(q); o.omb = q; } return o; };
const CARD = new T.BufferAttribute(new Float32Array([-1, -1, 1, -1, 1, 1, -1, 1]), 2);
// 建物のかげに隠れた区画を省く: 区画を包む箱が 1 画素でも見えるかを GPU に聞き、見えない間は描かない
const BOITE = new T.BoxGeometry(1, 1, 1), mBoite = new T.MeshBasicMaterial({ colorWrite: false, depthWrite: false, side: T.DoubleSide });
export class Ville {
  constructor(scene, ombre, base, liste, o) { this.scene = scene; this.omb = ombre; this.base = base; this.t = new Map(); this.onTile = []; this.L = liste.map(k => k.split('_').map(Number)); this.R = o.R; this.near = o.near; this.busy = 0; this.file = []; this.att = new Map(); this.nw = 0; this.w = Array.from({ length: Math.min(3, Math.max(1, (navigator.hardwareConcurrency || 4) >> 1)) }, () => { const w = new Worker(new URL('./atelier.js', import.meta.url), { type: 'module' }); w.onmessage = e => { const { k, R, err } = e.data, a = this.att.get(k); this.att.delete(k); if (err) a[1](new Error(err)); else a[0](R); }; return w; }); this.at = new T.Vector3(1e9, 0, 0); }
  dist(i, j, p) { const x = Math.max(i * TS - p.x, 0, p.x - (i + 1) * TS), y = Math.max(j * TS + p.z, 0, -p.z - (j + 1) * TS); return Math.hypot(x, y); }
  height(x, z) { const i = Math.floor(x / TS), j = Math.floor(-z / TS), t = this.t.get(i + '_' + j); if (!t || !t.h) return null; const n = t.n, a = Math.max(0, Math.min(n - 1.001, x - i * TS)), b = Math.max(0, Math.min(n - 1.001, -z - j * TS)), p = a | 0, q = b | 0, u = a - p, v = b - q, h = t.h, k = q * n + p; return ((h[k] * (1 - u) + h[k + 1] * u) * (1 - v) + (h[k + n] * (1 - u) + h[k + n + 1] * u) * v) / 100; }
  async load(i, j) {
    const k = i + '_' + j, t = { i, j, k, st: 1, g: {} }; this.t.set(k, t); this.busy++;
    try { const R = await this.demande(k, `${this.base}/t${k}.json`); this.file.push([t, R]); } catch (e) { t.st = 3; this.busy--; console.warn(k, e.message); }
  }
  demande(k, url) { const w = this.w[this.nw++ % this.w.length]; return new Promise((ok, no) => { this.att.set(k, [ok, no]); w.postMessage({ k, url }); }); }
  build(t, R) {
    const O = R.o, G = t.grp = new T.Group(), S = t.sgr = new T.Group(), hy = R.h[(R.n * R.n) >> 1]; for (const g of [G, S]) { g.position.set(O[0], 0, -O[1]); g.updateMatrix(); g.matrixAutoUpdate = false; } this.scene.add(G); this.omb.scene.add(S); t.h = R.h; t.n = R.n;
    t.pres = new T.Group(); t.loin = new T.Group(); t.spres = new T.Group(); G.add(t.pres, t.loin); S.add(t.spres);
    maille(geo(R.near), matMur, t.pres, null, null, hy); maille(geo(R.fer), matFer, t.pres, t.spres, ombFer, hy); maille(geo(R.bord), matMur, t.pres, null, null, hy);
    { const g = geo(R.loin); if (g) { t.toit = g; t.nt = R.loin.t; const o = maille(g, matMur, G, null, null, hy), g2 = new T.BufferGeometry(); void o; for (const a in g.attributes) g2.setAttribute(a, g.attributes[a]); g2.setIndex(g.index); maille(g2, ombMur, S, null, null, hy); } }
    t.ms = matSol.clone(); for (const u in U) t.ms.uniforms[u] = U[u]; if (R.img) { const x = new T.Texture(R.img); x.flipY = false; x.magFilter = x.minFilter = T.NearestFilter; x.generateMipmaps = false; x.colorSpace = T.NoColorSpace; x.needsUpdate = true; t.ms.uniforms.uG.value = x; t.tex = x; } else t.ms.uniforms.uGon.value = 0;
    maille(geo(R.sol, 1), t.ms, t.pres, null, null, hy); maille(geo(R.sol2, 1), t.ms, t.loin, null, null, hy); if (R.dk) maille(geo(R.dk, 1), t.ms, G, null, null, hy);
    if (R.eau) { maille(geo(R.eau, 1), matEau, G, null, null, hy); t.eau = R.eau.p[1]; }
    if (R.trait) { const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(R.trait.p, 3)); g.setAttribute('aC', new T.BufferAttribute(R.trait.c, 3)); g.setIndex(new T.BufferAttribute(R.trait.i, 1)); g.boundingSphere = new T.Sphere(new T.Vector3(62.5, hy / 100, -62.5), 100); const m = new T.Mesh(g, matTrait); m.matrixAutoUpdate = false; t.pres.add(m); }
    if (R.arb) { const { leaf: f, bark: b } = R.arb, g = new T.InstancedBufferGeometry(); g.setAttribute('position', CARD); g.setIndex([0, 1, 2, 0, 2, 3]); g.setAttribute('iP', new T.InstancedBufferAttribute(f.p, 4)); g.setAttribute('iG', new T.InstancedBufferAttribute(f.g, 4, true)); g.setAttribute('iC', new T.InstancedBufferAttribute(f.c, 4, true)); g.instanceCount = f.n; t.nf = f.n; t.fm = matFeuille.clone(); for (const u in U) t.fm.uniforms[u] = U[u]; t.feu = maille(g, t.fm, G, null, null, hy + 900);
      const sm = ombFeuille.clone(); sm.uniforms.uT0 = U.uT0; const g2 = new T.InstancedBufferGeometry(); for (const a of ['position', 'iP']) g2.setAttribute(a, g.attributes[a]); g2.setIndex(g.index); g2.instanceCount = Math.ceil(f.n * .3); sm.uniforms.uLk.value = 1.7; maille(g2, sm, S, null, null, hy + 900);
      const w = geo(b); t.b = b; t.tronc = maille(w, matTronc, G, S, ombMur, hy); w.setDrawRange(b.loin, b.main - b.loin); }
    t.g = { o: O, pr: R.pr && R.pr.c ? R.pr : null, c: R.c.map(a => { const f = new Float32Array(a.length); for (let i = 0; i < a.length; i += 2) { f[i] = a[i] / 100 + O[0]; f[i + 1] = -(a[i + 1] / 100 + O[1]); } return f; }), gd: R.gd.map(q => [q[0] / 100 + O[0], -(q[1] / 100 + O[1]), q[2] / 100 + O[0], -(q[3] / 100 + O[1]), q[4] / 100]), dk: R.dkw || null };
    { let lo = 1e9, hi = -1e9; for (let i = 0; i < R.h.length; i += 7) { lo = Math.min(lo, R.h[i]); hi = Math.max(hi, R.h[i]); } for (const q of [R.loin, R.near]) if (q) for (let i = 1; i < q.p.length; i += 4) hi = Math.max(hi, q.p[i]); if (R.arb) hi = Math.max(hi, R.arb.leaf.hi + 150); lo = lo / 100 - 3; hi = hi / 100 + 1; const b = t.bo = new T.Mesh(BOITE, mBoite); b.scale.set(TS + 8, hi - lo, TS + 8); b.position.set(O[0] + TS / 2, (lo + hi) / 2, -O[1] - TS / 2); b.updateMatrix(); b.matrixAutoUpdate = false; b.renderOrder = 2000; t.vu = true; t.att = 0;
      b.onBeforeRender = g => { const gl = g.getContext(); if (t.att) return; t.q ||= gl.createQuery(); gl.beginQuery(gl.ANY_SAMPLES_PASSED_CONSERVATIVE, t.q); t.att = 1; }; b.onAfterRender = g => { const gl = g.getContext(); if (t.att === 1) { gl.endQuery(gl.ANY_SAMPLES_PASSED_CONSERVATIVE); t.att = 2; } }; this.scene.add(b); }
    t.lod = -1;
  }
  // 毎コマ: 前に聞いた答えを受け取り、見える区画だけを出す
  cache(gl, p) { for (const t of this.t.values()) { if (t.st !== 2) continue; if (this.dist(t.i, t.j, p) < 25 || this.sans) { t.vu = true; t.bo.visible = false; } else { t.bo.visible = true; if (t.att === 2 && gl.getQueryParameter(t.q, gl.QUERY_RESULT_AVAILABLE)) { const v = gl.getQueryParameter(t.q, gl.QUERY_RESULT) > 0; t.att = 0; t.non = v ? 0 : (t.non || 0) + 1; t.vu = t.non < 3; } } t.grp.visible = t.vu; } }
  drop(t) { for (const f of this.onTile) f(t, false); this.scene.remove(t.grp, t.bo); if (t.q) this.gl?.deleteQuery(t.q); this.omb.scene.remove(t.sgr); for (const g of [t.grp, t.sgr]) g?.traverse(o => o.geometry?.dispose()); t.tex?.dispose(); t.ms?.dispose(); this.t.delete(t.k); }
  update(p) {
    if (this.file.length) { const [t, R] = this.file.shift(); this.build(t, R); t.st = 2; for (const f of this.onTile) f(t, true); this.at.x = 1e9; this.omb.dirty = true; this.busy--; }      // 1 コマに 1 枚だけ組み込む
    if (Math.hypot(p.x - this.at.x, p.z - this.at.z) < 6 && !this.force) return; this.force = false; this.at.copy(p);
    const W = this.L.map(([i, j]) => [this.dist(i, j, p), i, j]).filter(q => q[0] < this.R).sort((a, b) => a[0] - b[0]); for (const [, i, j] of W) { if (this.busy >= 6) { this.at.x = 1e9; break; } if (!this.t.has(i + '_' + j)) this.load(i, j); }
    for (const t of [...this.t.values()]) { const d = this.dist(t.i, t.j, p); if (d > this.R + 90 && t.st > 1) { if (t.st === 2) this.drop(t); else this.t.delete(t.k); continue; } if (t.st !== 2) continue; const c = d < this.near ? 1 : 0; if (c !== t.lod) { if (t.lod >= 0) this.omb.dirty = true; t.lod = c; t.pres.visible = !!c; t.loin.visible = !c; t.spres.visible = !!c; t.toit?.setDrawRange(0, c ? t.nt : Infinity); } if (t.feu) { const k = d < 15 ? .62 : d < 70 ? .40 : d < 180 ? .22 : .10; t.feu.geometry.instanceCount = Math.ceil(t.nf * k); t.fm.uniforms.uLk.value = Math.min(2.5, Math.pow(1 / k, .42)) * 1.05; const b = t.b; t.tronc.visible = d < 240; t.tronc.geometry.setDrawRange(d < 110 ? b.loin : 0, d < 35 ? b.i.length - b.loin : d < 110 ? b.main - b.loin : b.loin); } }
  }
  ready(p, r = 60) { let ok = true; for (const [i, j] of this.L) if (this.dist(i, j, p) < r && !(this.t.get(i + '_' + j)?.st >= 2)) ok = false; return ok; }
}
