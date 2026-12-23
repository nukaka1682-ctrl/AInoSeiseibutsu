// 遠景: 近くのタイルの外側を、500 m のかたまりで描く。近くのタイルが出た所は、三角形を隠す
import * as T from 'three';
import { U, mk, FLATN } from './mats.js';
const BS = 500;

// 木の遠景の絵（丸い木 3 種・細長い針葉樹 1 種）。R = 明るさ、G = 上向きの度合い、A = 形
function crowns() {
  const S = 128, cv = document.createElement('canvas'); cv.width = S * 4; cv.height = S; const g = cv.getContext('2d', { willReadFrequently: true }); let sd = 11; const R = () => (sd = Math.imul(sd ^ sd >>> 15, 2246822519) + 1013904223 | 0, (sd >>> 0) / 4294967296);
  for (let k = 0; k < 4; k++) { g.save(); g.beginPath(); g.rect(k * S, 0, S, S); g.clip(); const n = 260; for (let i = 0; i < n; i++) { const a = R() * 6.283, d = Math.pow(R(), .55), f = i / n; let x, y, r; if (k < 3) { x = Math.cos(a) * d * .45; y = Math.sin(a) * d * (.40 + .04 * k); r = .035 + .055 * R(); } else { y = R() * .92 - .46; x = (R() - .5) * (.12 + .62 * (y + .5)); r = .03 + .03 * R(); } const up = .5 - y, l = (.42 + .5 * up) * (.72 + .5 * f) * (.85 + .3 * R()), v = Math.min(255, l * 215) | 0; g.fillStyle = `rgb(${v},${Math.min(255, up * 255) | 0},0)`; g.beginPath(); g.ellipse((k + .5 + x) * S, (.5 + y) * S, r * S, r * S * .8, a, 0, 6.3); g.fill(); } g.restore(); }
  const t = new T.CanvasTexture(cv); t.minFilter = T.LinearMipmapLinearFilter; t.magFilter = T.LinearFilter; t.flipY = false; t.premultiplyAlpha = false; return t;
}
const matFar = () => mk(/* glsl */`in vec4 position; in vec2 uv; uniform int uHide; uniform vec3 uO; out vec3 vW; out vec2 vU; flat out int vK;
void main() { int q = int(position.w + .5), t = q & 15; vK = q >> 4; vU = uv; vW = position.xyz * .02 + uO; if ((uHide >> t & 1) == 1) { gl_Position = vec4(2., 2., 2., 1.); return; } gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.); }`,
  FLATN + /* glsl */`in vec3 vW; in vec2 vU; flat in int vK; uniform sampler2D uMap;
void main() {
  vec3 v = normalize(vW - uCam), c; if (vK == 6) { vec3 n = normalize(vec3(sin(vW.x * .21 + uTime * .9 + vW.z * .13), 26., cos(vW.z * .24 - uTime * .7 + vW.x * .11))), r = reflect(v, n); r.y = abs(r.y); float f = .03 + .97 * pow(1. - max(-dot(v, n), 0.), 5.); vec3 sk = mix(uFogCol, uSkyUp * 1.4, smoothstep(0., .55, r.y)); c = mix(vec3(.060, .072, .050) * (uSunCol * max(uSunDir.y, 0.) * .5 + uSkyUp), sk, f * .92) + uSunCol * 2.2 * pow(max(dot(r, uSunDir), 0.), 260.); oC = done(c, vW); return; }
  c = toLin(texture(uMap, vU).rgb); vec3 n = vK == 0 ? vec3(0., 1., 0.) : flatN(vW); float nl = max(dot(n, uSunDir), 0.); vec3 L; if (vK == 0) { c *= vec3(.80, .77, .77); L = uSunCol * nl * .62 + ambient(n, .62); } else if (vK == 1) { c = max(mix(vec3(dot(c, vec3(.3, .59, .11))), c, 1.3), 0.) * vec3(.94, .85, .82); L = uSunCol * nl + ambient(n, .95); } else L = uSunCol * nl * .92 + ambient(n, .74);
  vec3 o = c * L; if (vK == 2) o += c * vec3(1.4, 1., .6) * uNight * .10; oC = done(o, vW); }`, { uMap: { value: null }, uHide: { value: 0 }, uO: { value: new T.Vector3() } }, { side: T.FrontSide });
const matTree = map => mk(/* glsl */`in vec3 position; in vec4 iA, iB; uniform int uHide; uniform vec3 uO, uCam, uSunDir; out vec3 vW, vC; out vec2 vU; out float vL;
void main() { int q = int(iB.w + .5), t = q & 15, k = q >> 4; if ((uHide >> t & 1) == 1) { gl_Position = vec4(2., 2., 2., 1.); return; } float w = iA.w, h = iB.x; vec3 c = vec3(iA.x, iA.y, iA.z) + uO, d = c - uCam; d.y = 0.; d = normalize(d); vec3 r = vec3(-d.z, 0., d.x); float s = k == 3 ? 1.15 : 1.12; vW = c + r * position.x * w * s + vec3(0., (position.y + .5) * h * 1.06 - h * .03, 0.) - d * w * .28; vU = vec2((float(k) + .5 + position.x * .985) / 4., .5 - position.y * .985); vC = vec3(iB.y, iB.z, fract(iB.y * 37. + iB.z * 11.)); vL = clamp(dot(normalize(-d + r * position.x * 1.6 + vec3(0., position.y * 1.4 + .25, 0.)), uSunDir), -.2, 1.); gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.); }`,
  /* glsl */`in vec3 vW, vC; in vec2 vU; in float vL; uniform sampler2D uMap; void main() { vec4 t = texture(uMap, vU); if (t.a < .45) discard; vec3 b = vec3(.082, .118, .040) * .46 * mix(vec3(.75, .8, .8), vec3(1.35, 1.25, 1.1), vC.z) * (vC.x * 1.6 + .2); vec3 L = uSunCol * vec3(1.24, 1.10, .60) * (vL * .5 + .42) * .98 + ambient(vec3(0., t.g, 0.), .7) * vec3(1.02, 1., .80); oC = done(b * pow(t.r * 1.5, 1.4) * L, vW); }`, { uMap: { value: map }, uHide: { value: 0 }, uO: { value: new T.Vector3() } }, { alphaToCoverage: false });

export class Far {
  constructor(city, scene, sh, base, ix, o = {}) {
    this.city = city; this.scene = scene; this.base = base; this.ix = ix.far || {}; this.R = o.R ?? 1700; this.b = new Map(); this.on = new Set(); this.w = 0; this.map = crowns(); this.quad = new T.BufferAttribute(new Float32Array([-.5, -.5, 0, .5, -.5, 0, -.5, .5, 0, .5, .5, 0]), 3); this.qi = new T.BufferAttribute(new Uint16Array([0, 1, 2, 2, 1, 3]), 1);
    city.onTile.push((t, on) => { const k = t.i + '_' + t.j; on ? this.on.add(k) : this.on.delete(k); this.hide(Math.floor(t.i / 4), Math.floor(t.j / 4)); });
    if (o.horizon !== false && ix.hz) this.horizon(ix.hz);
  }
  get busy() { return this.w > 0; }
  dist(i, j, p) { return Math.hypot(Math.max(i * BS - p.x, 0, p.x - (i + 1) * BS), Math.max(j * BS + p.z, 0, -p.z - (j + 1) * BS)); }
  hide(i, j) { const b = this.b.get(i + '_' + j); if (!b || !b.m) return; let h = 0; for (let t = 0; t < 16; t++) if (this.on.has((i * 4 + (t & 3)) + '_' + (j * 4 + (t >> 2)))) h |= 1 << t; for (const m of [b.m, b.t]) if (m) { m.material.uniforms.uHide.value = h; m.visible = h !== 65535; } }
  update(p) {
    this.p = p; const n = Math.ceil(this.R / BS), i0 = Math.floor(p.x / BS), j0 = Math.floor(-p.z / BS); if (i0 === this.i0 && j0 === this.j0 && this.R === this.r0 && this.n++ < 40) return; this.i0 = i0; this.j0 = j0; this.r0 = this.R; this.n = 0;
    for (let i = i0 - n; i <= i0 + n; i++) for (let j = j0 - n; j <= j0 + n; j++) { const k = i + '_' + j; if (k in this.ix && !this.b.has(k) && this.dist(i, j, p) < this.R) { const b = { i, j }; this.b.set(k, b); this.load(k, b); } }
    for (const [k, b] of this.b) if (this.dist(b.i, b.j, p) > this.R + 300) this.drop(k, b);
  }
  async load(k, b) {
    this.w++; const live = () => this.b.get(k) === b; try { const r = await this.city.pool.run('far', { base: `${this.base}/f_${k}`, fmt: this.city.fmt, live }, () => 60 + this.dist(b.i, b.j, this.p) * .5); if (live()) this.build(b, r); } catch (e) { if (e.message !== 'stale') { console.warn('far', k, e.message); if (live()) setTimeout(() => this.b.get(k) === b && this.b.delete(k), 8000); } } finally { this.w--; }
  }
  build(b, r) {
    const O = new T.Vector3(r.o[0], 0, -r.o[1]), g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(r.p, 4)); g.setAttribute('uv', new T.BufferAttribute(r.u, 2, true)); g.setIndex(new T.BufferAttribute(r.i, 1)); g.boundingSphere = new T.Sphere(O.clone().setY(10), 380); const m = matFar(), x = b.x = this.city.tex(r.M); x.anisotropy = 4; m.uniforms.uMap.value = x; m.uniforms.uO.value = O; b.m = new T.Mesh(g, m); b.m.matrixAutoUpdate = false; this.scene.add(b.m);
    if (r.n) { const q = new T.InstancedBufferGeometry(); q.setAttribute('position', this.quad); q.setIndex(this.qi); q.setAttribute('iA', new T.InstancedBufferAttribute(r.a, 4)); q.setAttribute('iB', new T.InstancedBufferAttribute(r.b, 4)); q.instanceCount = r.n; q.boundingSphere = g.boundingSphere; const mt = matTree(this.map); mt.uniforms.uO.value = O; b.t = new T.Mesh(q, mt); b.t.matrixAutoUpdate = false; this.scene.add(b.t); }
    this.hide(b.i, b.j);
  }
  drop(k, b) { this.b.delete(k); for (const m of [b.m, b.t]) if (m) { this.scene.remove(m); m.geometry.dispose(); m.material.dispose(); } b.x?.dispose(); }
  // 地平線: 街の外の丘。粗い地形と低い解像度の航空写真
  async horizon(h) {
    try { const [d, t] = await Promise.all([fetch(`${this.base}/${h.f}.json`).then(r => r.json()), new T.TextureLoader().loadAsync(`${this.base}/${h.f}.webp`)]); const { n, s, x0, y0, z } = d, P = new Float32Array(n * n * 3), V = new Float32Array(n * n * 2), N = new Float32Array(n * n * 3), I = [], Z = (a, b) => z[Math.max(0, Math.min(n - 1, b)) * n + Math.max(0, Math.min(n - 1, a))]; for (let b = 0; b < n; b++) for (let a = 0; a < n; a++) { const k = b * n + a, r = Math.hypot(x0 + a * s + 114, y0 + b * s - 52), low = r < h.r ? 6 : r < h.r + 400 ? 6 * (1 - (r - h.r) / 400) : 0; P.set([x0 + a * s, Z(a, b) - low, -(y0 + b * s)], k * 3); V.set([(a + .5) / n, 1 - (b + .5) / n], k * 2); const gx = (Z(a + 1, b) - Z(a - 1, b)) / (2 * s), gy = (Z(a, b + 1) - Z(a, b - 1)) / (2 * s), l = Math.hypot(gx, 1, gy); N.set([-gx / l, 1 / l, gy / l], k * 3); if (a < n - 1 && b < n - 1) I.push(k, k + 1, k + n, k + n, k + 1, k + n + 1); }
      const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(P, 3)); g.setAttribute('uv', new T.BufferAttribute(V, 2)); g.setAttribute('normal', new T.BufferAttribute(N, 3)); g.setIndex(I); t.colorSpace = T.NoColorSpace; t.flipY = false; t.anisotropy = 4; const m = mk(`in vec3 position, normal; in vec2 uv; out vec3 vW, vN; out vec2 vU; void main() { vW = position; vN = normal; vU = uv; gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.); }`, `in vec3 vW, vN; in vec2 vU; uniform sampler2D uMap; void main() { vec3 n = normalize(vN); vec3 c = toLin(texture(uMap, vU).rgb) * vec3(.80, .78, .74); oC = done(c * (uSunCol * max(dot(n, uSunDir), 0.) * .8 + ambient(n, .8)), vW); }`, { uMap: { value: t } }); const o = new T.Mesh(g, m); o.frustumCulled = false; o.renderOrder = 900; this.scene.add(o); this.hz = o; } catch (e) { console.warn('horizon', e.message); }
  }
}
