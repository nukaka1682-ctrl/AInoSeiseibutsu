// 街の読み込み: 125 m のタイルを、近い順に、裏方（worker）に頼んで少しずつ出す
import * as T from 'three';
import { matWall, matGen, matTop, matTex, matDepth, matDepthGen } from './mats.js';
import { matWater } from './water.js';
export const TS = 125;
export class Pool {
  constructor(n, url) { this.w = []; this.q = []; this.cb = new Map(); this.id = 0; for (let i = 0; i < n; i++) { const w = new Worker(url, { type: 'module' }); w.busy = 0; w.onmessage = e => { const { id, r, err } = e.data, c = this.cb.get(id); this.cb.delete(id); w.busy--; this.pump(); err ? c[1](new Error(err)) : c[0](r); }; this.w.push(w); } }
  run(job, a, pri = 0) { return new Promise((ok, ng) => { this.q.push({ job, a, pri, ok, ng }); this.pump(); }); }
  pump() { for (const w of this.w) if (w.busy < 1 && this.q.length) { let b = 0; for (let i = 1; i < this.q.length; i++) if (this.pri(this.q[i]) < this.pri(this.q[b])) b = i; const t = this.q.splice(b, 1)[0]; if (t.a.live && !t.a.live()) { t.ng(new Error('stale')); this.pump(); return; } const id = ++this.id; this.cb.set(id, [t.ok, t.ng]); w.busy++; const { live, ...a } = t.a; w.postMessage({ id, job: t.job, a }); } }
  pri(t) { return typeof t.pri === 'function' ? t.pri() : t.pri; }
}
const grey = (() => { const t = new T.DataTexture(new Uint8Array([150, 125, 108, 255]), 1, 1); t.needsUpdate = true; return t; })();

// 頂点を包む球（升目をはみ出す大きな建物の壁のため）
const ball = p => { let a = 1e9, b = 1e9, c = 1e9, A = -1e9, B = -1e9, C = -1e9; for (let i = 0; i < p.length; i += 4) { a = Math.min(a, p[i]); A = Math.max(A, p[i]); b = Math.min(b, p[i + 1]); B = Math.max(B, p[i + 1]); c = Math.min(c, p[i + 2]); C = Math.max(C, p[i + 2]); } return new T.Sphere(new T.Vector3((a + A) / 2, (b + B) / 2, (c + C) / 2), Math.hypot(A - a, B - b, C - c) / 2 + 1); };

export class City {
  constructor(gl, scene, shadows, base, index, o = {}) {
    this.gl = gl; this.scene = scene; this.sh = shadows; this.base = base; this.ix = index; this.t = new Map(); this.R0 = o.R0 ?? 115; this.R1 = o.R1 ?? 340; this.size = o.size ?? 2048; this.aniso = o.aniso ?? 8; this.pool = new Pool(o.workers ?? Math.max(2, Math.min(4, (navigator.hardwareConcurrency || 4) - 1)), new URL('./worker.js', import.meta.url)); this.pos = new T.Vector3(); this.onTile = [];
    const x = gl.getContext(); const e = k => x.getExtension(k); this.fmt = e('EXT_texture_compression_bptc') ? 'bc7' : e('WEBGL_compressed_texture_astc') ? o.touch ? 'astc5' : 'astc4' : e('WEBGL_compressed_texture_s3tc') ? 'bc1' : e('WEBGL_compressed_texture_etc') ? 'etc1' : 'rgba'; if (o.fmt) this.fmt = o.fmt;
  }
  tex(M) { const F = { bc7: T.RGBA_BPTC_Format, astc4: T.RGBA_ASTC_4x4_Format, astc5: T.RGBA_ASTC_5x5_Format, bc1: T.RGB_S3TC_DXT1_Format, etc1: T.RGB_ETC2_Format }[this.fmt]; let t; if (F) { t = new T.CompressedTexture(M, M[0].width, M[0].height, F); } else { t = new T.DataTexture(M[0].data, M[0].width, M[0].height, T.RGBAFormat); t.mipmaps = M; } t.minFilter = T.LinearMipmapLinearFilter; t.magFilter = T.LinearFilter; t.generateMipmaps = false; t.anisotropy = this.aniso; t.flipY = false; t.needsUpdate = true; return t; }
  dist(i, j, p = this.pos) { const x = Math.max(i * TS - p.x, 0, p.x - (i + 1) * TS), y = Math.max(j * TS + p.z, 0, -p.z - (j + 1) * TS); return Math.hypot(x, y); }
  update(p, vel) {
    this.pos.copy(p); if (vel) this.pos.addScaledVector(vel, 2.5); const c = this.pos, n = Math.ceil(this.R1 / TS), i0 = Math.floor(c.x / TS), j0 = Math.floor(-c.z / TS);
    for (let i = i0 - n; i <= i0 + n; i++) for (let j = j0 - n; j <= j0 + n; j++) { const k = i + '_' + j; if (!(k in this.ix.tiles)) continue; const d = this.dist(i, j); if (d > this.R1) continue; let t = this.t.get(k); if (!t) { t = { k, i, j, st: 0, l0: 0 }; this.t.set(k, t); this.load(t); } if (d < this.R0 && t.st === 2 && t.l0 === 0) this.fine(t); }
    for (const t of this.t.values()) { const d = this.dist(t.i, t.j); if (d > this.R1 + 90) this.drop(t); else if (d > this.R0 + 70 && t.l0 === 2) this.coarse(t); }
  }
  async load(t) {
    const b = `${this.base}/c${t.i >> 1}_${t.j >> 1}`, live = () => this.t.get(t.k) === t, pri = () => this.dist(t.i, t.j); t.st = 1;
    try {
      const g = await this.pool.run('geo', { url: b + '.json', k: t.k, live }, pri); if (!live()) return; const S = await this.pool.run('sheets', { url: b + (this.ix.one ? '.json' : '.webp'), L: g.l.slice(1).map((q, k) => [k, g.l[0], ...q]), fmt: this.fmt, live }, pri); if (!live()) return; t.g = g; t.S = S.map(m => this.tex(m[1])); this.build(t); t.st = 2; this.sh.dirty(); for (const f of this.onTile) f(t, true); if (this.dist(t.i, t.j) < this.R0) this.fine(t);
    } catch (e) { if (e.message !== 'stale') console.warn('tile', t.k, e.message); if (live()) { t.st = -1; setTimeout(() => { if (live()) this.t.delete(t.k); }, 5000); } }
  }
  build(t) {
    const { g } = t, G = t.grp = new T.Group(), Q = t.shg = new T.Group(); G.position.set(g.o[0], 0, -g.o[1]); G.scale.setScalar(.01); Q.position.copy(G.position); Q.scale.copy(G.scale); t.geo = []; t.mats = []; const aux = t.aux = new T.DataTexture(g.aux.d, g.aux.w, g.aux.h, T.RGBAFormat); aux.magFilter = aux.minFilter = T.LinearFilter; aux.needsUpdate = true; t.auxd = g.aux; let hi = 0; for (let i = 1; i < g.top.p.length; i += 4) hi = Math.max(hi, g.top.p[i]);
    const bs0 = new T.Sphere(new T.Vector3(6250, hi / 2, -6250), Math.hypot(6600, 6600, hi / 2)), add = (a, attr, m, cast = true, start = 0, far = false, dm = matDepth) => { const q = new T.BufferGeometry(); for (const [k, v, s, nz] of attr) q.setAttribute(k, new T.BufferAttribute(v, s, nz)); q.setIndex(new T.BufferAttribute(a.i, 1)); const bs = far ? ball(a.p) : bs0; q.boundingSphere = bs; const o = new T.Mesh(q, m); o.matrixAutoUpdate = false; G.add(o); t.geo.push(q); t.mats.push(m); if (cast) { const s = new T.BufferGeometry(); s.setAttribute('position', q.attributes.position); s.setIndex(q.index); s.boundingSphere = bs; s.setDrawRange(start, a.i.length - start); if (dm !== matDepth) s.setAttribute('uv', q.attributes.uv); const h = new T.Mesh(s, dm); h.matrixAutoUpdate = false; h.layers.enable(4); Q.add(h); t.geo.push(s); } return o; };
    t.W = g.walls.map((w, k) => w && add(w, [['position', w.p, 4], ['uv', w.u, 2, true]], matWall(null, t.S[k] || grey, aux, g.o), true, 0, true)); g.lib.forEach((w, k) => { if (w) { const m = matWall(null, grey, aux, g.o); add(w, [['position', w.p, 4], ['uv', w.u, 2, true]], m, true, 0, true); this.lib(k, m); } }); if (g.gen) add(g.gen, [['position', g.gen.p, 4], ['uv', g.gen.u, 4]], matGen(aux, g.o), true, 0, true, matDepthGen); t.top = add(g.top, [['position', g.top.p, 4], ['uv', g.top.u, 2], ['normal', g.top.n, 4, true]], matTop(null, t.S[g.sh] || grey, aux, g.o, t.mat = matTex(g.M)), true, g.top.nt); if (g.wa) { const m = add(g.wa, [['position', g.wa.p, 4]], matWater, false), b = new T.Box3().setFromBufferAttribute(new T.BufferAttribute(g.wa.w, 3)); t.mats.pop(); m.userData.s = b.getBoundingSphere(new T.Sphere()); let y = []; for (let i = 1; i < g.wa.w.length; i += 3) y.push(g.wa.w[i]); y.sort((a, b) => a - b); m.userData.y = y[y.length >> 1]; t.wm = m; this.water?.L.add(m); }
    this.scene.add(G); this.sh.scene.add(Q); G.updateMatrixWorld(true); Q.updateMatrixWorld(true);
  }
  // 写真のない壁に貸す、本物の壁の写真集（faclib.py）。全部のタイルで同じ絵を使い、はじめて要る時に読む
  lib(k, m) {
    const e = (this.LB ||= [])[k] ||= { w: new Set() }; if (e.t) { m.uniforms.uMap2.value = e.t; return; } e.w.add(m); if (e.p) return;
    e.p = this.pool.run('sheets', { url: `${this.base}/lib_${k}.webp`, L: [[0, 2048, 0, 0]], size: this.size, fmt: this.fmt }, 60).then(R => { e.t = this.tex(R[0][1]); this.gl.initTexture(e.t); for (const q of e.w) q.uniforms.uMap2.value = e.t; e.w.clear(); }).catch(() => { e.p = null; });
  }
  // 1 升ぶんの絵をまとめたファイル（site.py の bundle）から、1 枚を取り出す。最近の 5 個は取っておく
  async part(t, f) {
    const u = `${this.base}/w${t.i >> 1}_${t.j >> 1}.webp`, M = this.bx ||= new Map(); let p = M.get(u);
    if (!p) { p = fetch(u).then(r => { if (!r.ok) throw new Error(u + ' ' + r.status); return r.arrayBuffer(); }).then(b => { const v = new DataView(b), end = Math.min(b.byteLength, 8 + v.getUint32(4, true)); let o = 12; while (o < end - 8 && v.getUint32(o, true) !== 0x45534c54) { const n = v.getUint32(o + 4, true); o += 8 + n + (n & 1); } const n = v.getUint32(o + 8, true); return { b, at: o + 12 + n, ix: JSON.parse(new TextDecoder().decode(new Uint8Array(b, o + 12, n))) }; }); p.catch(() => M.delete(u)); } else M.delete(u);
    M.set(u, p); while (M.size > 5) M.delete(M.keys().next().value); const { b, at, ix } = await p, [o, n] = ix[f]; if (o >= 0) return b.slice(at + o, at + o + n); const a = b.slice(0, n); new DataView(a).setUint32(4, n - 8, true); return a;
  }
  async fine(t) {
    t.l0 = 1; const live = () => this.t.get(t.k) === t && this.dist(t.i, t.j) < this.R0 + 70, pri = () => this.dist(t.i, t.j) + 40; t.F = []; const one = async ([f, L]) => { const buf = this.ix.box ? await this.part(t, f) : null; if (!live()) throw new Error('stale'); const R = await this.pool.run('sheets', { url: `${this.base}/${f}.webp`, buf, L, size: this.size, fmt: this.fmt, live }, pri); for (const [k, M] of R) { if (!live()) throw new Error('stale'); const m = k === t.g.sh ? t.top : t.W[k]; if (!m) continue; const x = this.tex(M); this.gl.initTexture(x); t.F.push(x); m.material.uniforms.uMap.value = x; (this.fd ||= new Set()).add(m); await new Promise(r => setTimeout(r, 12)); } };
    try { await Promise.all(t.g.f.map(one)); if (this.t.get(t.k) === t) t.l0 = 2; } catch (e) { if (this.t.get(t.k) === t) { this.coarse(t); if (e.message !== 'stale') { t.l0 = -1; console.warn('fine', t.k, e.message); } } }
  }
  coarse(t) { for (const m of [t.top, ...t.W]) if (m) { m.material.uniforms.uMix.value = 0; m.material.uniforms.uMap.value = null; this.fd?.delete(m); } for (const x of t.F || []) x.dispose(); t.F = []; t.l0 = 0; }
  drop(t) { this.t.delete(t.k); if (t.st !== 2) return; for (const f of this.onTile) f(t, false); this.coarse(t); this.scene.remove(t.grp); this.sh.scene.remove(t.shg); if (t.wm) this.water?.L.delete(t.wm); for (const g of t.geo) g.dispose(); for (const m of t.mats) m.dispose(); for (const x of t.S) x.dispose(); t.aux.dispose(); if (t.mat) t.mat.dispose(); }
  tick(dt) { if (this.fd) for (const m of this.fd) { const u = m.material.uniforms.uMix; u.value = Math.min(1, u.value + dt * 2.5); if (u.value >= 1) this.fd.delete(m); } }
  // 地面の高さ（m）。タイルがまだなければ null
  height(x, z) { const i = Math.floor(x / TS), j = Math.floor(-z / TS), t = this.t.get(i + '_' + j); if (!t || !t.g) return null; const { n, d } = t.g.h, u = Math.max(0, Math.min(n - 1.001, x - i * TS)), v = Math.max(0, Math.min(n - 1.001, -z - j * TS)), a = u | 0, b = v | 0, p = u - a, q = v - b; return (d[b * n + a] * (1 - p) + d[b * n + a + 1] * p) * (1 - q) + (d[b * n + n + a] * (1 - p) + d[b * n + n + a + 1] * p) * q; }
  // まわりのタイルが出そろったか（fine: 細かい絵まで）
  near(p, r, fine) { const n = Math.ceil(r / TS), i0 = Math.floor(p.x / TS), j0 = Math.floor(-p.z / TS); for (let i = i0 - n; i <= i0 + n; i++) for (let j = j0 - n; j <= j0 + n; j++) { const k = i + '_' + j; if (!(k in this.ix.tiles) || this.dist(i, j, p) > r) continue; const t = this.t.get(k); if (!t || t.st !== 2 || fine && this.dist(i, j, p) < Math.min(r, this.R0) && t.l0 !== 2 && t.l0 !== -1) return false; } return true; }
  // 路面の種類（0 不明 1 車道 2 歩道・広場 3 土・草）
  cls(x, z) { const i = Math.floor(x / TS), j = Math.floor(-z / TS), t = this.t.get(i + '_' + j); if (!t?.g?.mk) return 0; const n = t.g.aux.w, a = Math.min(n - 1, (x - i * TS) / TS * n | 0), b = Math.min(n - 1, (TS - (-z - j * TS)) / TS * n | 0); return t.g.mk[b * n + a] >> 3 & 3; }
  // 舗装の種類（mater.py の表: 0 アスファルト 1 でこぼこの石 2 大きな石板 3 平らな小さい石 4 コンクリート 5 砂 6 芝 7 丸石。分からなければ -1）
  pave(x, z) { const i = Math.floor(x / TS), j = Math.floor(-z / TS), M = this.t.get(i + '_' + j)?.g?.M; if (!M) return -1; const n = M.n, a = Math.min(n - 1, (x - i * TS) / TS * n | 0), b = Math.min(n - 1, (TS - (-z - j * TS)) / TS * n | 0), v = M.d[b * n + a]; return v === 1 ? 3 : v >> 5; }
  get busy() { let n = 0; for (const t of this.t.values()) if (t.st === 1 || t.l0 === 1) n++; return n; }
}
