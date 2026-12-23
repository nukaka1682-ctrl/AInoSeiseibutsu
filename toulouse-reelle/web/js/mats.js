// 街の材質（写真の壁・写真のない壁・地面と屋根）と、影だけを描く材質
import * as T from 'three';
import { LIGHT, LAMP } from './shaders.js';

const v3 = (r = 0, g = 0, b = 0) => ({ value: new T.Vector3(r, g, b) }), f = v => ({ value: v });
// すべての材質で共有する値
export const U = {
  uSunDir: v3(.4, .7, .3), uSunCol: v3(3, 2.8, 2.5), uSkyUp: v3(.25, .45, .9), uSkyHor: v3(.6, .7, .85), uBounce: v3(.25, .2, .16), uFogCol: v3(.6, .7, .85), uFogSun: v3(1, .9, .7), uCam: v3(), uExpo: f(1), uFogK: f(.00035), uHaze: f(1), uNight: f(0), uTime: f(0), uLut: f(null), uNs: f(null),
  uSh0: f(null), uSh1: f(null), uSh2: f(null), uShM: { value: [new T.Matrix4(), new T.Matrix4(), new T.Matrix4()] }, uShT: v3(.03, .1, .5)
};
const VS = /* glsl */`precision highp float; precision highp int; uniform mat4 modelMatrix, viewMatrix, projectionMatrix;`;
const FS = /* glsl */`precision highp float; precision highp int; precision highp sampler2D; out vec4 oC;`;
const mk = (vs, fs, un, o = {}) => new T.RawShaderMaterial({ glslVersion: T.GLSL3, vertexShader: VS + vs, fragmentShader: FS + LIGHT + fs, uniforms: { ...U, ...un }, side: T.DoubleSide, ...o });

const FLATN = /* glsl */`vec3 flatN(vec3 w) { vec3 n = normalize(cross(dFdx(w), dFdy(w))); return dot(n, uCam - w) < 0. ? -n : n; }
float wallAO(vec4 a, float hg) { float rh = max(a.b * 51., 3.), g = .30 + .70 * a.r; return mix(g, 1., smoothstep(0., rh * 1.1, hg)) * mix(.72, 1., smoothstep(-.1, 1.1, hg)); }
vec3 lampOn(vec4 a, float hg) { return vec3(1., .69, .37) * a.g * .85 * uNight * exp(-max(hg - 1.5, 0.) * .16); }`;

export const matWall = (map, map2, aux, o) => mk(/* glsl */`in vec4 position; in vec2 uv; out vec3 vW; out vec2 vU; out float vH; void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vU = uv; vH = position.w * .01; gl_Position = projectionMatrix * viewMatrix * w; }`,
  LAMP + FLATN + /* glsl */`in vec3 vW; in vec2 vU; in float vH; uniform sampler2D uMap, uMap2; uniform float uMix;
void main() {
  vec3 t = uMix <= 0. ? texture(uMap2, vU).rgb : uMix >= 1. ? texture(uMap, vU).rgb : mix(texture(uMap2, vU).rgb, texture(uMap, vU).rgb, uMix); vec3 c = toLin(t); vec3 n = flatN(vW); vec4 a = auxAt(vW + n * 1.2); float ao = wallAO(a, vH);
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 L = uSunCol * nl * s + ambient(n, ao) + lampOn(a, vH);
  // 夜は、窓やショーウィンドウの明るい所がともる
  float lit = smoothstep(.45, .9, dot(t, vec3(.33))) * step(vH, 5.) * smoothstep(.1, .5, t.r - t.b + .25); c *= L; c += toLin(t) * vec3(1.4, 1., .6) * lit * uNight * .5; oC = done(c, vW); }`,
  { uMap: f(map), uMap2: f(map2), uMix: f(map ? 1 : 0), uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

// 写真のない壁: しっくい・れんが
export const matGen = (aux, o) => mk(/* glsl */`in vec4 position, uv; out vec3 vW; out vec3 vU; out float vH; void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vU = vec3(uv.xy * .01, uv.z); vH = position.w * .01; gl_Position = projectionMatrix * viewMatrix * w; }`,
  LAMP + FLATN + /* glsl */`in vec3 vW; in vec3 vU; in float vH;
void main() {
  float k = floor(vU.z + .5), r = h21(vec2(k, 3.7)), q = h21(vec2(k, 9.1)); vec3 c = r < .45 ? mix(vec3(.66, .40, .29), vec3(.72, .47, .35), q) : r < .8 ? mix(vec3(.80, .70, .57), vec3(.76, .62, .50), q) : mix(vec3(.72, .70, .66), vec3(.62, .52, .46), q); float d = distance(vW, uCam), nz = vn(vU.xy * 1.3) * .5 + vn(vU.xy * 5.) * .3 + vn(vU.xy * 21.) * .2; c *= .86 + .26 * nz;
  // 近くでは、れんがの目地
  if (r < .45) { vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 g = abs(fract(b) - .5); float m = smoothstep(.5, .46, g.x) * smoothstep(.5, .36, g.y), w = clamp(1.4 - d / 14., 0., 1.); c = mix(c, mix(vec3(.72, .64, .54), c * (.86 + .3 * h21(floor(b))), m), w * .8); }
  if (k > 99.) {                                          // 橋: 100 コンクリート 101 れんがと石の胸壁 102 柵 103 鉄 104 れんがの天井 105 切り石
    float g = vn(vU.xy * 2.) * .5 + vn(vU.xy * 9.) * .3 + vn(vU.xy * 33.) * .2; if (k < 100.5) c = vec3(.66, .64, .60) * (.82 + .3 * g); else if (k > 101.5 && k < 102.5) { float h = vU.y, b = abs(fract(vU.x / .115) - .5) * .115, pst = abs(fract(vU.x / 2.) - .5) * 2.; if (!(h > .96 || h < .10 && h > .05 || b < .011 + d * .0004 || pst < .03)) discard; c = vec3(.17, .20, .20); } else if (k > 102.5 && k < 103.5) c = vec3(.20, .27, .28) * (.8 + .4 * g);
    else if (k > 110.5) c = vec3(.40, .41, .42) * (.86 + .2 * g);                 // 標識の裏
    else if (k > 109.5) { float t = vU.y, b = abs(fract(vU.x / .12) - .5) * .12, p = abs(fract(vU.x / 2.4) - .5) * 2.4; if (vH > .5) { if (!(t < .045 || t > .16 && t < .20 || b < .010 + d * .0004 && t > .04 || p < .03)) discard; c = mix(vec3(.14, .17, .16), vec3(.30, .31, .32), step(.6, h21(floor(vW.xz / 40.)))); } else c = mix(vec3(.66, .58, .49), vec3(.62, .42, .32), step(.55, h21(floor(vW.xz / 40.)))) * (.78 + .4 * g); }
    else if (k > 107.5) { vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.), ed = vU.y - 1.75 - .5 * (vn(vU.xx * .9) - .5); vec3 br = mix(vec3(.60, .33, .23), vec3(.68, .43, .32), h21(floor(b))) * (.74 + .46 * g); br = mix(br, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); vec2 t = vU.xy / vec2(.9, .45); t.x += .5 * mod(floor(t.y), 2.); vec2 f = abs(fract(t) - .5); vec3 st = vec3(.72, .64, .51) * (.72 + .4 * g) * (.88 + .2 * h21(floor(t))) * mix(1., .74, max(smoothstep(.47, .5, f.x), smoothstep(.45, .5, f.y))); c = mix(st, br, smoothstep(-.03, .03, ed)); if (vU.y > 7.86) c = vec3(.72, .62, .52) * (.8 + .3 * g); c *= mix(vec3(.52, .50, .42), vec3(1.), smoothstep(-.1, .55, vU.y)); }
    else if (k > 106.5) { vec2 b = vU.xy / vec2(.8, .5); float dp = min(vU.y, 21.4 - vU.y); c = vec3(.60, .52, .44) * (.62 + .5 * g) * mix(1., .16, smoothstep(.2, 7., dp)); }
    else if (k > 105.5) { float st = step(abs(fract(vU.y / 3.55) - .5), .055 + .05 * step(.5, fract(vU.x / .62))); vec2 b = vU.yx / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); c = mix(mix(vec3(.55, .37, .29), vec3(.62, .45, .36), h21(floor(b))), vec3(.68, .63, .55), st) * (.70 + .42 * g); float wt = smoothstep(4.5, 1.5, vW.y); c = mix(c, vec3(.42, .39, .33) * (.7 + .5 * g), wt * .8); }
    else if (k > 104.5) { vec2 b = vU.xy / vec2(.95, .42); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); c = vec3(.74, .69, .60) * (.74 + .36 * g) * (.9 + .16 * h21(floor(b))) * mix(1., .72, max(smoothstep(.478, .5, e.x), smoothstep(.46, .5, e.y))); }
    else { bool cop = k < 101.5 && (vU.y > .70); vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.); c = cop ? vec3(.74, .69, .61) * (.8 + .34 * g) : mix(vec3(.64, .38, .28), vec3(.70, .46, .35), h21(floor(b))) * (.78 + .4 * g); if (!cop) c = mix(c, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); } }
  c = toLin(c); vec3 n = flatN(vW); vec4 a = auxAt(vW + n * 1.2); float ao = wallAO(a, vH), nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; oC = done(c * (uSunCol * nl * s + ambient(n, ao) + lampOn(a, vH)), vW); }`, { uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

export const matTop = (map, map2, aux, o) => mk(/* glsl */`in vec4 position, normal; in vec2 uv; out vec3 vW, vN; out vec2 vU; flat out int vK; void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vU = uv / 12500.; vK = int(position.w + .5); vN = normal.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
  LAMP + FLATN + /* glsl */`in vec3 vW, vN; in vec2 vU; flat in int vK; uniform sampler2D uMap, uMap2; uniform float uMix;
void main() {
  vec3 n = vK == 0 ? normalize(vN) : flatN(vW); vec4 a = auxAt(vW); float d = distance(vW, uCam), un = vK == 0 ? smoothstep(.62, .38, a.a) : 0.; vec3 c;
  if (vK == 3 || vK == 4) c = vK == 3 ? vec3(.62, .56, .50) : vec3(.42, .33, .27); else { vec2 u = vec2(vU.x, 1. - vU.y); vec3 t = uMix <= 0. ? texture(uMap2, u).rgb : uMix >= 1. ? texture(uMap, u).rgb : mix(texture(uMap2, u).rgb, texture(uMap, u).rgb, uMix); c = t; }
  c = toLin(c); float ao = 1.;
  c = mix(c, vec3(.135, .125, .11) * (.75 + .5 * vn(vW.xz * 1.7)), un);
  if (vK == 0 || vK == 5) {                               // 地面・橋の床: 近くでは舗装の粒を足す
    c *= vec3(.86, .84, .87);
    if (d < 40.) { vec2 p = vW.xz; float px = max(length(dFdx(p)), length(dFdy(p))), g = 0.; vec3 fd = 1. - smoothstep(vec3(.35), vec3(.9), px * vec3(150., 57., 21.)); if (fd.x > 0.) g += (vn(p * 150.) - .5) * .52 * fd.x; if (fd.y > 0.) g += (vn(p * 57.) - .5) * .30 * fd.y; if (fd.z > 0.) g += (vn(p * 21.) - .5) * .16 * fd.z; c *= 1. + g; }
    ao = vK == 5 ? .95 : (.34 + .66 * a.r) * (1. - .62 * un); }
  else if (vK == 4) ao = .55; else { ao = .95; if (vK < 3) c = max(mix(vec3(dot(c, vec3(.3, .59, .11))), c, 1.34), 0.) * vec3(1.07, .97, .93); }
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 L = uSunCol * nl * s + ambient(n, ao); if (vK == 0 || vK == 5) L += vec3(1., .69, .37) * a.g * 1.15 * uNight * (1. - .5 * un); oC = done(c * L, vW); }`,
  { uMap: f(map), uMap2: f(map2), uMix: f(map ? 1 : 0), uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

export const matDepth = new T.RawShaderMaterial({ glslVersion: T.GLSL3, side: T.DoubleSide, vertexShader: VS + `in vec4 position; void main() { gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position.xyz, 1.); }`, fragmentShader: `precision mediump float; out vec4 o; void main() { o = vec4(1.); }`, colorWrite: false });
export { mk, VS, FS, FLATN };
