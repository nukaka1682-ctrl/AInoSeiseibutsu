// 泉・像・記念碑（mons.json）。形は 1 種類につき 1 つ、置き場所ごとに並べる
import * as T from 'three';
import { mk, U, matDepth } from './mats.js';

const mat = () => mk(/* glsl */`in vec4 position, nrm; in float kind; out vec3 vW, vN, vL; out float vA; flat out int vK;
void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vL = position.xyz * length(modelMatrix[1].xyz); vec3 n = floor(nrm.xyz * 255. + .5); n -= step(127.5, n) * 256.; vN = mat3(modelMatrix) * n; vA = nrm.w; vK = int(kind + .5); gl_Position = projectionMatrix * viewMatrix * w; }`,
/* glsl */`in vec3 vW, vN, vL; in float vA; flat in int vK;
// 色: 0 石灰岩 1 灰色の石 2 黄土色の石 3 れんが 4 大理石 5 青銅 6 緑の鋳物 7 黒い鉄 8 金 9 水 10 赤 11 コンクリート 12 黄色い砂岩 13 桃色の石 14 古びた青銅 15 薄茶の石 16 暗い穴 17 青 18 白 19 灰緑の鋳物
const vec3 C[20] = vec3[](vec3(.77, .73, .66), vec3(.63, .61, .57), vec3(.67, .53, .35), vec3(.63, .39, .30), vec3(.84, .83, .80), vec3(.20, .18, .15), vec3(.08, .20, .17), vec3(.10, .10, .11), vec3(.80, .60, .24), vec3(.20, .27, .22), vec3(.68, .15, .12), vec3(.68, .67, .64), vec3(.80, .69, .49), vec3(.80, .64, .55), vec3(.38, .36, .27), vec3(.70, .61, .51), vec3(.012), vec3(.05, .22, .60), vec3(.92), vec3(.17, .22, .21));
const float S[20] = float[](.0, .0, .02, .0, .05, .45, .30, .22, .85, 1., .16, .0, .0, .0, .30, .02, .0, .25, .2, .22);
void main() {
  vec3 n = normalize(vN), v = normalize(vW - uCam); if (dot(n, v) > 0.) n = -n; float d = distance(vW, uCam), ao = vA; vec3 c = C[vK]; vec2 h = normalize(vec2(-n.z, n.x) + 1e-5), t = abs(n.y) > .8 ? vL.xz : vec2(dot(vL.xz, h), vL.y); float g = vn(t * 3.1) * .5 + vn(t * 11.) * .3 + vn(t * 41.) * .2, up = max(n.y, 0.);
  if (vK == 9) {                                           // 泉の水
    vec2 q = vL.xz * 5.; float e = .035; vec2 r = vec2(vn(q + uTime * vec2(.9, .5)) - vn(q + 1.7 - uTime * vec2(.4, .8)), vn(q.yx + uTime * .7) - vn(q.yx + 3.1 - uTime * .6)); n = normalize(vec3(r.x * e, 1., r.y * e)); vec3 f = reflect(v, n); float k = .04 + .96 * pow(1. - max(dot(n, -v), 0.), 5.); float s = shadowAt(vW, n);
    vec3 L = uSunCol * max(uSunDir.y, 0.) * s + ambient(vec3(0., 1., 0.), ao); c = toLin(vec3(.30, .36, .30) * (.8 + .4 * g)) * L * (1. - k) + mix(uSkyHor, uSkyUp, clamp(f.y, 0., 1.)) * k * mix(.35, 1., ao) + uSunCol * pow(max(dot(f, uSunDir), 0.), 500.) * 6. * s; oC = done(c, vW); return; }
  if (vK == 3) { vec2 b = t / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.); c *= .86 + .28 * h21(floor(b)); c = mix(c, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); }
  // 石は上の面とくぼみに汚れ、雨のすじ。青銅は上の面が緑がかる
  float st = vn(vec2(t.x * 7., t.y * .7)); if (vK < 5 || vK > 10 && vK < 14 || vK == 15) { c *= .76 + .42 * g; c = mix(c, c * vec3(.62, .61, .58), smoothstep(.45, .9, st) * .45 * (1. - up)); c = mix(c, vec3(.42, .41, .36), (1. - ao) * .35 + smoothstep(.75, 1., up) * .18 * g); } else if (vK == 5 || vK == 14) c = mix(c, vec3(.33, .43, .37), smoothstep(.15, .95, up * .8 + st * .45 - .1) * .55) * (.8 + .4 * g); else c *= .85 + .3 * g;
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 a = ambient(n, ao); vec3 l = toLin(c) * (uSunCol * nl * s + a + vec3(1., .69, .37) * uNight * .10 * exp(-max(vL.y - 1.5, 0.) * .2)); float gl = S[vK]; if (gl > 0.) { vec3 f = reflect(v, n); float k = gl * (.12 + .5 * pow(1. - max(dot(n, -v), 0.), 4.)); vec3 tint = vK == 8 ? toLin(C[8]) * 1.6 : vec3(1.); l += (mix(uBounce * .8, mix(uSkyHor, uSkyUp, clamp(f.y, 0., 1.)), smoothstep(-.2, .2, f.y)) * k * ao + uSunCol * s * nl * gl * pow(max(dot(f, uSunDir), 0.), 28.) * .55) * tint; }
  oC = done(l, vW); }`, {});

const b64 = s => { const b = atob(s), a = new Uint8Array(b.length); for (let i = 0; i < a.length; i++) a[i] = b.charCodeAt(i); return a; };
export class Mons {
  constructor(scene, sh, world, d) {
    const M = mat(), G = {}; this.L = [];
    for (const [k, g] of Object.entries(d.g)) {
      const p = new Int16Array(b64(g.p).buffer), a = b64(g.a), n = g.n, P = new Int16Array(n * 4), A = new Uint8Array(n * 4); for (let i = 0; i < n; i++) { P[i * 4] = p[i * 3]; P[i * 4 + 1] = p[i * 3 + 2]; P[i * 4 + 2] = -p[i * 3 + 1]; A[i * 4] = a[i * 4]; A[i * 4 + 1] = a[i * 4 + 2]; A[i * 4 + 2] = -a[i * 4 + 1]; A[i * 4 + 3] = a[i * 4 + 3]; }
      const q = new T.BufferGeometry(), at = new T.BufferAttribute(P, 4), ix = new T.BufferAttribute(new Uint16Array(b64(g.i).buffer), 1); q.setAttribute('position', at); q.setAttribute('nrm', new T.BufferAttribute(A, 4, true)); q.setAttribute('kind', new T.BufferAttribute(b64(g.k), 1)); q.setIndex(ix); const s = new T.BufferGeometry(); s.setAttribute('position', at); s.setIndex(ix); q.boundingSphere = s.boundingSphere = new T.Sphere(new T.Vector3(0, g.h / 2 * g.u, 0), Math.hypot(g.r, g.h / 2 + .4) * g.u); G[k] = [q, s, g];
    }
    for (const [k, x, y, z, r] of d.m) { const [q, s, g] = G[k], A = new T.Mesh(q, M), B = new T.Mesh(s, matDepth); for (const o of [A, B]) { o.position.set(x, z, -y); o.scale.setScalar(1 / g.u); o.matrixAutoUpdate = false; o.updateMatrix(); o.updateMatrixWorld(true); } scene.add(A); sh.scene.add(B); this.L.push([x, -y, 170 + g.h * 32, A, B]); if (r) world.round(x, -y, r); }
    sh.dirty();
  }
  update(p) { for (const [x, z, R, A, B] of this.L) { const d = Math.hypot(p.x - x, p.z - z); A.visible = d < R; B.visible = d < Math.min(R, 330); } }
}
