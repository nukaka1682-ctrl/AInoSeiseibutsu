// 泉・像・記念碑（mons.json）。形は 1 種類につき 1 つ、置き場所ごとに並べる
import * as T from 'three';
import { mk, U, matDepth } from './mats.js';

const VS = /* glsl */`in vec4 position, nrm; in float kind; out vec3 vW, vN, vL; out vec2 vT; out float vA; flat out int vK;
void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vL = position.xyz * length(modelMatrix[1].xyz); vec3 n = floor(nrm.xyz * 255. + .5); n -= step(127.5, n) * 256.; vN = mat3(modelMatrix) * n; vT = abs(n.y) > 100. ? vL.xz : vec2(dot(vL.xz, normalize(vec2(-n.z, n.x) + 1e-5)), vL.y); vA = nrm.w; vK = int(kind + .5); gl_Position = projectionMatrix * viewMatrix * w; }`, mat = () => mk(VS, /* glsl */`in vec3 vW, vN, vL; in vec2 vT; in float vA; flat in int vK;
// 色: 0 石灰岩 1 灰色の石 2 黄土色の石 3 れんが 4 大理石 5 青銅 6 緑の鋳物 7 黒い鉄 8 金 9 水 10 赤 11 コンクリート 12 黄色い砂岩 13 桃色の石 14 古びた青銅 15 薄茶の石 16 暗い穴 17 青 18 白 19 灰緑の鋳物 22 明るい水 23 ベージュの花こう岩 24 灰色の小さい石 25 鋼 26 橙（標柱） 27 黄（標柱） 28 紺 29 暗い金属
const vec3 C[30] = vec3[](vec3(.77, .73, .66), vec3(.63, .61, .57), vec3(.67, .53, .35), vec3(.63, .39, .30), vec3(.84, .83, .80), vec3(.20, .18, .15), vec3(.08, .20, .17), vec3(.10, .10, .11), vec3(.80, .60, .24), vec3(.20, .27, .22), vec3(.68, .15, .12), vec3(.68, .67, .64), vec3(.80, .69, .49), vec3(.80, .64, .55), vec3(.38, .36, .27), vec3(.70, .61, .51), vec3(.012), vec3(.05, .22, .60), vec3(.92), vec3(.17, .22, .21), vec3(1.), vec3(1.), vec3(1.), vec3(.61, .54, .485), vec3(.62, .61, .59), vec3(.50, .49, .48), vec3(.98, .64, .12), vec3(.98, .80, .13), vec3(.105, .10, .165), vec3(.25, .25, .26));
const float S[30] = float[](.0, .0, .02, .0, .05, .45, .30, .22, .85, 1., .16, .0, .0, .0, .30, .02, .0, .25, .2, .22, 0., 0., 0., .03, .02, .42, .12, .12, .12, .30);
void main() {
  vec3 n = normalize(vN), v = normalize(vW - uCam); if (dot(n, v) > 0.) n = -n; float d = distance(vW, uCam), ao = vA; vec3 c = C[vK]; vec2 h = normalize(vec2(-n.z, n.x) + 1e-5), t = abs(n.y) > .8 ? vL.xz : vec2(dot(vL.xz, h), vL.y); float g = vn(t * 3.1) * .5 + vn(t * 11.) * .3 + vn(t * 41.) * .2, up = max(n.y, 0.);
  if (vK == 9 || vK == 22) {                                           // 泉の水
    vec2 q = vL.xz * 5.; float e = .035; vec2 r = vec2(vn(q + uTime * vec2(.9, .5)) - vn(q + 1.7 - uTime * vec2(.4, .8)), vn(q.yx + uTime * .7) - vn(q.yx + 3.1 - uTime * .6)); n = normalize(vec3(r.x * e, 1., r.y * e)); vec3 f = reflect(v, n); float k = .04 + .96 * pow(1. - max(dot(n, -v), 0.), 5.); float s = shadowAt(vW, n);
    vec3 L = uSunCol * max(uSunDir.y, 0.) * s + ambient(vec3(0., 1., 0.), ao); c = toLin((vK == 9 ? vec3(.30, .36, .30) : vec3(.50, .70, .66)) * (.8 + .4 * g)) * L * (1. - k) + mix(uSkyHor, uSkyUp, clamp(f.y, 0., 1.)) * k * mix(.35, 1., ao) + uSunCol * pow(max(dot(f, uSunDir), 0.), 500.) * 6. * s; oC = done(c, vW); return; }
  if (vK == 3) { vec2 b = t / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.); c *= .86 + .28 * h21(floor(b)); c = mix(c, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); }
  if (vK == 23 || vK == 24) {                                          // 花こう岩の板: 粒と、たての目地（灰色は 3 段の小さい石）
    vec2 b = vK == 23 ? vec2(.75, 90.) : vec2(.60, .43), q = vT / b; vec2 e = (.5 - abs(fract(q) - .5)) * b; float f = d * .0011, w = clamp(1.4 - d / 30., 0., 1.), j = min(vK == 23 ? 9. : e.y, e.x); c *= .95 + .10 * h21(floor(q)); c *= 1. + (vn(vT * 190.) * .6 + vn(vT * 83. + 7.) * .4 - .5) * .34 * clamp(1.2 - d / 9., 0., 1.); if (abs(n.y) < .6 || vK == 24) c *= 1. - .42 * w * (1. - smoothstep(.0025, .0045 + f, j));
  }
  // 石は上の面とくぼみに汚れ、雨のすじ。青銅は上の面が緑がかる
  float st = vn(vec2(t.x * 7., t.y * .7)); if (vK < 5 || vK > 10 && vK < 14 || vK == 15 || vK == 23 || vK == 24) { c *= vK > 22 ? .90 + .18 * g : .76 + .42 * g; c = mix(c, c * vec3(.62, .61, .58), smoothstep(.45, .9, st) * (vK > 22 ? .22 : .45) * (1. - up)); c = mix(c, vec3(.42, .41, .36), (1. - ao) * .35 + smoothstep(.75, 1., up) * .18 * g); } else if (vK == 5 || vK == 14) c = mix(c, vec3(.33, .43, .37), smoothstep(.15, .95, up * .8 + st * .45 - .1) * .55) * (.8 + .4 * g); else c *= .85 + .3 * g;
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 a = ambient(n, ao); vec3 l = toLin(c) * (uSunCol * nl * s + a + vec3(1., .69, .37) * uNight * .10 * exp(-max(vL.y - 1.5, 0.) * .2)); float gl = S[vK]; if (gl > 0.) { vec3 f = reflect(v, n); float k = gl * (.12 + .5 * pow(1. - max(dot(n, -v), 0.), 4.)); vec3 tint = vK == 8 ? toLin(C[8]) * 1.6 : vec3(1.); l += (mix(uBounce * .8, mix(uSkyHor, uSkyUp, clamp(f.y, 0., 1.)), smoothstep(-.2, .2, f.y)) * k * ao + uSunCol * s * nl * gl * pow(max(dot(f, uSunDir), 0.), 28.) * .55) * tint; }
  if (vK == 26 || vK == 27) l += toLin(c) * uNight * .75;                // 標柱は夜に光る
  oC = done(l, vW); }`, {});

// ふき上がる水（20）と、落ちてくるしぶき（21）: 粒のもようが上・下へ流れる半とうめいの白
const jets = () => mk(VS, /* glsl */`in vec3 vW, vN, vL; in float vA; flat in int vK;
void main() {
  vec3 n = normalize(vN), v = normalize(vW - uCam); float d = distance(vW, uCam), e = abs(dot(n, v)), up = vK == 20 ? 1. : -1., f = 1. / max(1., d / 9.), y = vL.y * f; vec2 a = vL.xz * f; float t = uTime * f;
  float g = vn(vec2(a.x * 31. + a.y * 17., y * 7. - up * t * 26.)) * .5 + vn(vec2(a.y * 37. - a.x * 13. + 9., y * 13. - up * t * 41.)) * .35 + vn(vec2((a.x - a.y) * 71., y * 29. - up * t * 77.)) * .25;
  float k = vK == 20 ? smoothstep(.24, .60, g) * .92 : smoothstep(.46, .82, g) * .62; k *= smoothstep(.02, vK == 20 ? .45 : .75, e); if (k < .01) discard;
  float s = shadowAt(vW, vec3(0., 1., 0.)), back = pow(max(dot(v, uSunDir), 0.), 6.); vec3 c = toLin(vec3(.93, .95, .96)) * (uSunCol * s * (.42 + .5 * back) + ambient(vec3(0., 1., 0.), 1.) * .85 + vec3(1., .86, .62) * uNight * .16); oC = vec4(done(c, vW).rgb, k); }`, {}, { transparent: true, depthWrite: false, forceSinglePass: true });

const b64 = s => { const b = atob(s), a = new Uint8Array(b.length); for (let i = 0; i < a.length; i++) a[i] = b.charCodeAt(i); return a; };
// 水の音の大きさ
const SON = { trinite: .5, olivier: .5, rouaix: .2, griffoul: .3, dupuy: .7, boulbonne: .4, bassin: .3, evasion: .5, ronde: 1, horloge: .9, gaulle: 1, roland: .5, soir: .5, salengro: .15, isaure: .1 };
export class Mons {
  constructor(scene, sh, world, d) {
    const M = [mat(), jets()], G = {}; this.L = [];
    for (const [k, g] of Object.entries(d.g)) {
      const p = new Int16Array(b64(g.p).buffer), a = b64(g.a), n = g.n, P = new Int16Array(n * 4), A = new Uint8Array(n * 4); for (let i = 0; i < n; i++) { P[i * 4] = p[i * 3]; P[i * 4 + 1] = p[i * 3 + 2]; P[i * 4 + 2] = -p[i * 3 + 1]; A[i * 4] = a[i * 4]; A[i * 4 + 1] = a[i * 4 + 2]; A[i * 4 + 2] = -a[i * 4 + 1]; A[i * 4 + 3] = a[i * 4 + 3]; }
      const q = new T.BufferGeometry(), at = new T.BufferAttribute(P, 4), ix = new T.BufferAttribute(new Uint16Array(b64(g.i).buffer), 1); q.setAttribute('position', at); q.setAttribute('nrm', new T.BufferAttribute(A, 4, true)); q.setAttribute('kind', new T.BufferAttribute(b64(g.k), 1)); q.setIndex(ix); const s = new T.BufferGeometry(), nj = g.j ?? ix.count; s.setAttribute('position', at); s.setIndex(ix); s.setDrawRange(0, nj); q.addGroup(0, nj, 0); if (nj < ix.count) q.addGroup(nj, ix.count - nj, 1); q.boundingSphere = s.boundingSphere = new T.Sphere(new T.Vector3(0, g.h / 2 * g.u, 0), Math.hypot(g.r, g.h / 2 + .4) * g.u); G[k] = [q, s, g];
    }
    for (const [k, x, y, z, r, a = 0] of d.m) { const [q, s, g] = G[k], A = new T.Mesh(q, M), B = new T.Mesh(s, matDepth); for (const o of [A, B]) { o.position.set(x, z, -y); o.scale.setScalar(1 / g.u); o.rotation.y = a * Math.PI / 180; o.matrixAutoUpdate = false; o.updateMatrix(); o.updateMatrixWorld(true); } scene.add(A); sh.scene.add(B); this.L.push([x, -y, 170 + g.h * 32, A, B, SON[k] || 0]); if (r) world.round(x, -y, r); }
    sh.dirty();
  }
  son(x, z) { let s = 0; for (const l of this.L) if (l[5]) s += l[5] * Math.max(0, 1 - Math.hypot(x - l[0], z - l[1]) / 36) ** 2; return Math.min(1, s) * .09; }
  update(p) { for (const [x, z, R, A, B] of this.L) { const d = Math.hypot(p.x - x, p.z - z); A.visible = d < R; B.visible = d < Math.min(R, 330); } }
}
