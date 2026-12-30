// 市庁舎（キャピトル）の正面。写真から消した街灯・旗・時計の針は、立体で作り直してある
import * as T from 'three';
import { mk, matDepth } from './mats.js';

const VERT = /* glsl */`in vec3 position; in vec4 nrm; in vec2 uv; in float kind; uniform vec3 uPiv; uniform vec2 uHand; out vec3 vW, vN; out vec2 vU; flat out int vK, vI;
vec3 nm(vec4 q) { vec3 n = floor(q.xyz * 255. + .5); return n - step(127.5, n) * 256.; }
void main() { vec3 p = position, n = nm(nrm); int k = int(kind + .5); float m = length(modelMatrix[0].xyz);
  if (k >= 10 && k <= 13) { float a = uv.x, w = uTime * 1.9 + floor(p.z * m * 3.) * .0; p.xz += vec2(sin(w + a * 6. + uv.y * 1.7 + p.y * m * .3), cos(w * .83 + a * 5.)) * vec2(.10, .055) * a / m; p.y += sin(w * .7 + a * 3.) * .04 * a / m; }
  if (k == 16) { float t = uv.x < .5 ? uHand.x : uHand.y, c = cos(t), s = sin(t); vec2 q = p.zy - uPiv.zy / m; p.zy = uPiv.zy / m + vec2(q.x * c + q.y * s, -q.x * s + q.y * c); }
  vec4 w = modelMatrix * vec4(p, 1.); vW = w.xyz; vN = mat3(modelMatrix) * n; vU = uv; vI = k; vK = k >= 32 ? 1 : k; gl_Position = projectionMatrix * viewMatrix * w; }`;
const FRAG = /* glsl */`in vec3 vW, vN; in vec2 vU; flat in int vK, vI; uniform sampler2D uMap; uniform vec4 uLs[18]; uniform vec3 uGain;
float ln(vec2 p, vec2 a, vec2 b, float w) { vec2 d = b - a, q = p - a; float t = clamp(dot(q, d) / dot(d, d), 0., 1.); return smoothstep(w, w * .6, length(q - d * t)); }
float star(vec2 p, float r) { float a = atan(p.x, p.y), k = 6.2831853 / 5.; a = mod(a + k * .5, k) - k * .5; vec2 q = length(p) * vec2(sin(abs(a)), cos(a)); vec2 e = r * .38 * vec2(sin(k * .5), cos(k * .5)) - vec2(0., r); vec2 n = normalize(vec2(-e.y, e.x)); return smoothstep(.006, -.006, dot(q - vec2(0., r), n) * sign(dot(-vec2(0., r), -n))); }
vec3 cloth(int k, vec2 u) {
  if (k == 11) return u.x < .333 ? vec3(.05, .13, .42) : u.x < .667 ? vec3(.86, .86, .87) : vec3(.72, .06, .12);
  if (k == 10) { vec2 p = (u - .5) * vec2(1.5, 1.); vec3 c = vec3(.02, .17, .52); float a = atan(p.x, -p.y), s = 6.2831853 / 12., i = floor(a / s + .5) * s; return mix(c, vec3(.98, .80, .05), smoothstep(.062, .045, length(p - .33 * vec2(sin(i), -cos(i))))); }
  if (k == 12) { vec2 p = abs((u - .5) * vec2(1.5, 1.)); vec3 y = vec3(.95, .74, .14), c = vec3(.74, .05, .08); float a = max(p.x, p.y), b = min(p.x, p.y), arm = b - (.022 + a * .30) * step(a, .27) - (.105 - (a - .27) * 1.5) * step(.27, a), inn = b - (.022 + a * .30 - .028) * step(a, .25) - (.07 - (a - .25) * 1.5) * step(.25, a); float o = step(arm, 0.) * step(a, .345) * (1. - step(inn, 0.) * step(.035, b) * step(a, .30)); return mix(c, y, max(o, step(length(vec2(a - .355, b)), .024))); }
  return u.y < .5 ? vec3(.16, .42, .76) : vec3(.95, .76, .12); }
// 文字盤: 白い地に黒い枠と、ローマ数字（I〜XII を線の束で）
vec3 face(vec2 u) { vec2 p = (u - .5) * 2.; p.x = -p.x; float r = length(p), a = atan(p.x, p.y), h = 6.2831853 / 12., e = fwidth(r) * 1.2; float i = mod(floor(a / h + .5), 12.), d = (a - floor(a / h + .5) * h) * r; vec3 c = vec3(.90, .89, .85); float k = 0.;
  float nb[12] = float[](4., 1., 2., 3., 4., 2., 3., 4., 5., 3., 2., 3.); float n = nb[int(i)], w = .056, x = d / w + (n - 1.) * .5; float s = abs(fract(x + .5) - .5) * w, in_ = step(-.5, x) * step(x, n - .5); k = in_ * smoothstep(.0135 + e, .0135 - e * .3, s) * smoothstep(.56 - e, .56 + e, r) * smoothstep(.86 + e, .86 - e, r);
  k = max(k, smoothstep(.012 + e, .012, abs(r - .53)) * .8); k = max(k, smoothstep(.010 + e, .010, abs(r - .90)) * .8); float mn = abs(fract(a / 6.2831853 * 60. + .5) - .5) / 60. * 6.2831853 * r; k = max(k, smoothstep(.012 + e, .008, mn) * step(.90, r) * step(r, .97)); return mix(c, vec3(.05), clamp(k, 0., 1.)); }
void main() {
  vec3 n = normalize(vN), v = normalize(vW - uCam); if (dot(n, v) > 0.) n = -n; vec3 c, em = vec3(0.); float gl = 0., ao = 1.;
  if (vK < 2) { c = toLin(texture(uMap, vU).rgb) * uGain; float hi = max(c.r, max(c.g, c.b)), sa = (hi - min(c.r, min(c.g, c.b))) / max(hi, .002);
    if (vK == 1) { gl = smoothstep(.62, .34, sa); c *= mix(vec3(1.05), vec3(.30), gl); }                    // 灰色の所はガラス（暗く、空を映す）、青い所は木の枠
    else { float br = smoothstep(1.7, 2.5, c.r / max(c.g, .002)) * smoothstep(.02, .06, c.r), w = clamp(1.25 - distance(vW, uCam) / 20., 0., 1.); c *= mix(vec3(1.), vec3(1.05, .97, .84), br);
      if (w > 0.) { vec2 h = normalize(vec2(-n.z, n.x) + 1e-5), t = abs(n.y) > .75 ? vW.xz : vec2(dot(vW.xz, h), vW.y); vec2 b = t / vec2(.30, .066); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float j = 1. - smoothstep(.5, .485, e.x) * smoothstep(.5, .39, e.y); c *= 1. + w * ((vn(t * 47.) - .5) * .16 + (vn(t * 13.) - .5) * .14); c *= mix(1., .90 + .20 * h21(floor(b)), br * w); c = mix(c, vec3(.36, .27, .20), j * br * w * .42); } } }
  else if (vK == 2) c = toLin(vec3(.43, .44, .46) * (.86 + .28 * vn(vW.xz * 2.3) * vn(vW.xz * 11.)));
  else if (vK == 3) c = toLin(vec3(.70, .66, .59) * (.82 + .30 * vn(vW.xz * 5.)));
  else if (vK == 4) { c = toLin(vec3(.13, .14, .15)); gl = .15; }
  else if (vK == 5) { c = toLin(vec3(.80, .60, .24)); gl = .5; }
  else if (vK == 6) { c = toLin(vec3(.55, .57, .56)); gl = .6; em = vec3(1., .66, .33) * uNight * 5.5; }
  else if (vK == 14) { c = toLin(vU.x < .333 ? vec3(.05, .16, .50) : vU.x < .667 ? vec3(.88) : vec3(.74, .10, .15)); gl = .25; }
  else if (vK == 15) { c = toLin(face(vU)); em = c * vec3(1., .9, .7) * uNight * .8; }
  else if (vK == 16) c = vec3(.01);
  else c = toLin(cloth(vK, vU)) * .9;
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW + n * .02, n) : 0.; if (vK >= 10 && vK <= 13) nl = mix(nl, abs(dot(n, uSunDir)), .4);
  vec3 L = uSunCol * nl * s + ambient(n, ao);
  if (uNight > .01) {                                       // 夜: 壁の街灯と、下からの照明
    float z = vW.y; vec3 g = vec3(0.); for (int i = 0; i < 18; i++) { vec3 q = uLs[i].xyz - vW; float d2 = dot(q, q); if (d2 < 90.) g += (max(dot(n, q) / sqrt(d2 + .01), 0.) * .85 + .15) / (d2 + .7); }
    L += uNight * (vec3(1., .62, .30) * g * 1.5 + vec3(1., .74, .46) * (.16 + .55 * exp(-max(z - 19.4, 0.) * .16) * step(19.4, z) + .10 * exp(-max(z - 13., 0.) * .3)) * (.45 + .55 * max(-n.y * .5 + .5, 0.))); }
  c = c * L + em; if (gl > 0.) { vec3 f = reflect(v, n); float k = gl * (.05 + .95 * pow(1. - max(dot(n, -v), 0.), 5.)); vec3 sk = mix(uBounce * .8, mix(uSkyHor, uSkyUp, clamp(f.y, 0., 1.)), smoothstep(-.05, .22, f.y)); c = c * (1. - k) + sk * k + uSunCol * s * pow(max(dot(f, uSunDir), 0.), 260.) * gl * .45; if (vK == 1 && uNight > .3) c += vec3(1., .62, .28) * gl * step(.52, h21(vec2(float(vI) * 1.7, 3.1))) * step(32., float(vI)) * (.10 + .10 * h21(vec2(float(vI), 9.3))) * uNight; }
  oC = done(c, vW); }`;

const b64 = s => { const b = atob(s), a = new Uint8Array(b.length); for (let i = 0; i < a.length; i++) a[i] = b.charCodeAt(i); return a; };
export class Capi {
  constructor(scene, sh, d, map) {
    const n = d.n, p = new Int16Array(b64(d.p).buffer), P = new Int16Array(n * 4), a = b64(d.a), K = new Uint8Array(n), A = new Uint8Array(n * 4); for (let i = 0; i < n; i++) { P[i * 4] = p[i * 3]; P[i * 4 + 1] = p[i * 3 + 2]; P[i * 4 + 2] = -p[i * 3 + 1]; A[i * 4] = a[i * 4]; A[i * 4 + 1] = a[i * 4 + 2]; A[i * 4 + 2] = -a[i * 4 + 1]; K[i] = a[i * 4 + 3]; }
    const g = new T.BufferGeometry(), at = new T.BufferAttribute(P, 4), ib = b64(d.i).buffer, ix = new T.BufferAttribute(n > 65535 ? new Uint32Array(ib) : new Uint16Array(ib), 1); g.setAttribute('position', at); g.setAttribute('nrm', new T.BufferAttribute(A, 4, true)); g.setAttribute('uv', new T.BufferAttribute(new Uint16Array(b64(d.t).buffer), 2, true)); g.setAttribute('kind', new T.BufferAttribute(K, 1)); g.setIndex(ix);
    const q = new T.BufferGeometry(); q.setAttribute('position', at); q.setIndex(ix); g.boundingSphere = q.boundingSphere = new T.Sphere(new T.Vector3(0, 12 * d.u, 0), 58 * d.u);
    const c = Math.cos(d.r), s = Math.sin(d.r), W = (u, z, v) => new T.Vector4(d.o[0] + u * c - v * s, d.o[2] + z, -(d.o[1] + u * s + v * c), 0), Ls = d.l.map(([u, v]) => W(u, 5.5, v)); this.L = Ls;
    this.un = { uMap: { value: map }, uGain: { value: new T.Vector3(1.04, 1.02, 1.0) }, uPiv: { value: new T.Vector3(d.c[0], d.c[1], -d.c[2]) }, uHand: { value: new T.Vector2() }, uLs: { value: Ls } };
    this.m = new T.Mesh(g, mk('uniform float uTime;' + VERT, FRAG, this.un)); this.s = new T.Mesh(q, matDepth); for (const o of [this.m, this.s]) { o.position.set(d.o[0], d.o[2], -d.o[1]); o.rotation.y = d.r; o.scale.setScalar(1 / d.u); o.matrixAutoUpdate = false; o.updateMatrix(); o.updateMatrixWorld(true); } scene.add(this.m); sh.scene.add(this.s); sh.dirty(); this.x = d.o[0]; this.z = -d.o[1];
  }
  update(p, h) { const d = Math.hypot(p.x - this.x, p.z - this.z); this.m.visible = d < 900; this.s.visible = d < 330; if (h !== undefined) { const m = h % 1; this.un.uHand.value.set((h % 12) / 12 * Math.PI * 2, m * Math.PI * 2); } }
}
