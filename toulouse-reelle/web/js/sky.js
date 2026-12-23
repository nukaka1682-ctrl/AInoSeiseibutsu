// 空: 大気の散乱を計算して表にし、空の色・太陽の色・環境光をそこから決める
import * as T from 'three';
import { U, mk } from './mats.js';
const BR = [5.8e-6, 13.5e-6, 33.1e-6], BM = 9e-6, OZ = [.65e-6, 1.881e-6, .085e-6], RE = 6360e3, RA = 6420e3, HR = 8000, HM = 1200, SUN = 20;
const hit = (y, m, R) => { const b = y * m, d = b * b - y * y + R * R; return -b + Math.sqrt(Math.max(d, 0)); };      // 高さ y（中心から）、上向きの余弦 m
function depth(y, m, n = 8) { if (y * y * (1 - m * m) < RE * RE && m < 0) return null; const L = hit(y, m, RA), s = L / n; let r = 0, a = 0, o = 0; for (let i = 0; i < n; i++) { const t = (i + .5) * s, h = Math.max(0, Math.sqrt(y * y + t * t + 2 * y * m * t) - RE); r += Math.exp(-h / HR); a += Math.exp(-h / HM); o += Math.max(0, 1 - Math.abs(h - 25e3) / 15e3); } return [r * s, a * s, o * s]; }
const trans = (d, h = 1) => [0, 1, 2].map(j => Math.exp(-(BR[j] * d[0] + BM * h * 1.1 * d[1] + OZ[j] * d[2])));
export function sunLight(el, haze = 1) { const d = depth(RE + 200, Math.sin(el)); return d ? trans(d, haze).map(v => v * SUN) : [0, 0, 0]; }
export function skyRad(vy, cosg, sy, haze = 1, n = 12) {      // 視線の上向き vy、太陽との角の余弦、太陽の上向き sy
  const y0 = RE + 200, L = hit(y0, vy, RA), s = L / n, o = [0, 0, 0], pr = 3 / (16 * Math.PI) * (1 + cosg * cosg), g = .78, pm = 3 / (8 * Math.PI) * (1 - g * g) * (1 + cosg * cosg) / ((2 + g * g) * Math.pow(1 + g * g - 2 * g * cosg, 1.5)); let dr = 0, dm = 0, dz = 0;
  for (let i = 0; i < n; i++) { const t = (i + .5) * s, r = Math.sqrt(y0 * y0 + t * t + 2 * y0 * vy * t), h = Math.max(0, r - RE), a = Math.exp(-h / HR) * s, b = Math.exp(-h / HM) * s; dr += a; dm += b; dz += Math.max(0, 1 - Math.abs(h - 25e3) / 15e3) * s; const q = depth(r, (y0 * sy + t * (cosg)) / r, 5), ms = .05; for (let j = 0; j < 3; j++) { const ex = Math.exp(-(BR[j] * dr + BM * haze * 1.1 * dm + OZ[j] * dz)), l = q ? Math.exp(-(BR[j] * q[0] + BM * haze * 1.1 * q[1] + OZ[j] * q[2])) : 0; o[j] += ex * l * (BR[j] * a * pr + BM * haze * b * pm) + Math.pow(ex, .3) * ms * Math.max(0, Math.min(1, sy * 3 + .38)) * (BR[j] * a + BM * haze * b * .6); } }
  return o.map(v => v * SUN * Math.PI);
}
export class Sky {
  constructor(scene) {
    const W = 64, H = 32; this.W = W; this.H = H; this.d = new Float32Array(W * H * 4); this.tex = new T.DataTexture(this.d, W, H, T.RGBAFormat, T.FloatType); this.tex.wrapS = T.ClampToEdgeWrapping; this.tex.magFilter = this.tex.minFilter = T.LinearFilter; this.noise = noiseTex();
    this.un = { uLut: { value: this.tex }, uNs: { value: this.noise }, uCloud: { value: .45 } };
    const m = mk(/* glsl */`in vec3 position; out vec3 vD; void main() { vD = position; vec4 p = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.); gl_Position = p.xyww; }`, /* glsl */`in vec3 vD; uniform sampler2D uLut, uNs; uniform float uCloud;
vec3 sky(vec3 d) { float y = max(d.y, 0.); vec2 a = normalize(d.xz + 1e-5), b = normalize(uSunDir.xz + 1e-5); float az = acos(clamp(dot(a, b), -1., 1.)) / 3.14159265; return texture(uLut, vec2(az * 63. / 64. + .5 / 64., sqrt(y) * 31. / 32. + .5 / 32.)).rgb; }
void main() { vec3 d = normalize(vD), c = sky(d); float g = dot(d, uSunDir);
  if (d.y > .015) {                                       // 雲
    vec2 p = d.xz / (d.y + .06) * .11 + uTime * .0006; float n = texture(uNs, p).r * .55 + texture(uNs, p * 2.3 + .31).g * .28 + texture(uNs, p * 5.1 + .7).b * .17, m = texture(uNs, p * .31 + .13).r; float k = smoothstep(.62 - uCloud * .3, .86 - uCloud * .2, n * .75 + m * .35), n2 = texture(uNs, p + uSunDir.xz * .012).r * .55 + texture(uNs, (p + uSunDir.xz * .012) * 2.3 + .31).g * .28; float lit = clamp(.75 + (n * .8 - n2) * 2.2, .35, 1.25); vec3 cc = (uSunCol * .20 * lit + uSkyUp * .55 + uSkyHor * .35) * (1. + pow(max(g, 0.), 12.) * .8); k *= smoothstep(.015, .16, d.y); c = mix(c, cc, k * .9); }
  if (uSunDir.y > -.06) { float s = smoothstep(.99985, .99996, g); c += uSunCol * 60. * s + uSunCol * .25 * pow(max(g, 0.), 350.); }
  c += vec3(.02, .028, .055) * uNight; if (uNight > .4 && d.y > .05) { vec3 q = floor(d * 220.); float st = step(.9985, h21(q.xy + q.z * 17.)); c += st * .25 * (uNight - .4); }
  oC = vec4(toSrgb(tone(c)), 1.); }`, this.un, { side: T.BackSide, depthWrite: false, depthFunc: T.LessEqualDepth });
    this.mesh = new T.Mesh(new T.IcosahedronGeometry(1, 3), m); this.mesh.frustumCulled = false; this.mesh.renderOrder = 1000; scene.add(this.mesh);
  }
  // az: 太陽の方位（北 0、時計回り）、el: 高さ（度）
  set(az, el, cloud = .4, haze = 1) {
    const a = az * Math.PI / 180, e = el * Math.PI / 180, sy = Math.sin(e), { W, H, d } = this; U.uSunDir.value.set(Math.sin(a) * Math.cos(e), sy, -Math.cos(a) * Math.cos(e)); const up = [0, 0, 0], hor = [0, 0, 0], fs = [0, 0, 0]; let wu = 0, wh = 0;
    for (let j = 0; j < H; j++) { const y = (j / (H - 1)) ** 2, r = Math.sqrt(1 - y * y); for (let i = 0; i < W; i++) { const c = Math.cos(i / (W - 1) * Math.PI) * r * Math.cos(e) + y * sy, v = skyRad(Math.max(y, .002), c, sy, haze), k = (j * W + i) * 4; for (let q = 0; q < 3; q++) d[k + q] = v[q]; d[k + 3] = 1; const w = (j ? 2 * j - 1 : 0) / (H - 1) ** 2, wz = w * y; wu += wz; for (let q = 0; q < 3; q++) up[q] += Math.min(v[q], 14) * wz; if (y < .35) { wh += w; for (let q = 0; q < 3; q++) hor[q] += Math.min(v[q], 12) * w; } } }
    this.tex.needsUpdate = true; const S = sunLight(Math.max(e, -.02), haze), vis = Math.max(0, Math.min(1, (el + .8) / 2)); const night = Math.max(0, Math.min(1, (3 - el) / 9)); U.uNight.value = night; U.uSunCol.value.set(...S).multiplyScalar(vis); const nb = night * .035;
    U.uSkyUp.value.set(...up.map(v => v / wu)).add(new T.Vector3(.5, .7, 1.2).multiplyScalar(nb)); U.uSkyHor.value.set(...hor.map(v => v / wh)).add(new T.Vector3(.7, .7, 1).multiplyScalar(nb)); const sh = Math.max(0, sy);
    U.uBounce.value.set(.30, .25, .20).multiply(U.uSunCol.value.clone().multiplyScalar(sh * .55).add(U.uSkyUp.value)); const h0 = j => [0, 1, 2].map(q => d[(2 * W + j) * 4 + q]), f0 = h0(W * .6 | 0), f1 = h0(3); U.uFogCol.value.set(...f0); U.uFogSun.value.set(...f1); const E = (U.uSunCol.value.y * sh * .75 + U.uSkyUp.value.y); this.E = E; U.uExpo.value = 1.55 / Math.max(.11, Math.pow(E, .93)); this.un.uCloud.value = cloud;
  }
}
function noiseTex() { const S = 256, o = new Uint8Array(S * S * 4), R = (() => { let s = 1234567; return () => (s = Math.imul(s ^ s >>> 15, 2246822519) + 1013904223 | 0, (s >>> 0) / 4294967296); })(); for (let c = 0; c < 4; c++) { const F = new Float32Array(S * S); let amp = 1, tot = 0; for (let f = 4; f <= 128; f *= 2) { const g = new Float32Array(f * f).map(() => R()); for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) { const u = x / S * f, v = y / S * f, i = u | 0, j = v | 0; let a = u - i, b = v - j; a = a * a * (3 - 2 * a); b = b * b * (3 - 2 * b); const p = (m, n) => g[(n % f) * f + m % f]; F[y * S + x] += amp * ((p(i, j) * (1 - a) + p(i + 1, j) * a) * (1 - b) + (p(i, j + 1) * (1 - a) + p(i + 1, j + 1) * a) * b); } tot += amp; amp *= .52; } for (let i = 0; i < S * S; i++) o[i * 4 + c] = Math.max(0, Math.min(255, (F[i] / tot - .5) * 1.9 * 255 + 127)); } const t = new T.DataTexture(o, S, S, T.RGBAFormat); t.wrapS = t.wrapT = T.RepeatWrapping; t.magFilter = T.LinearFilter; t.minFilter = T.LinearMipmapLinearFilter; t.generateMipmaps = true; t.needsUpdate = true; return t; }
// トゥールーズ（北緯 43.6°、東経 1.44°）の太陽の位置。day = 年の通し日、h = 現地の太陽時
export function sunAt(day, h) { const la = 43.6 * Math.PI / 180, dc = -23.44 * Math.PI / 180 * Math.cos(2 * Math.PI * (day + 10) / 365), H = (h - 12) * 15 * Math.PI / 180, se = Math.sin(la) * Math.sin(dc) + Math.cos(la) * Math.cos(dc) * Math.cos(H), el = Math.asin(se), az = Math.atan2(-Math.sin(H) * Math.cos(dc), Math.sin(dc) * Math.cos(la) - Math.cos(dc) * Math.sin(la) * Math.cos(H)); return [(az * 180 / Math.PI + 360) % 360, el * 180 / Math.PI]; }
