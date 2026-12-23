// 街の材質（写真の壁・写真のない壁・地面と屋根）と、影だけを描く材質
import * as T from 'three';
import { LIGHT, LAMP } from './shaders.js';

const v3 = (r = 0, g = 0, b = 0) => ({ value: new T.Vector3(r, g, b) }), f = v => ({ value: v });
// すべての材質で共有する値
export const U = {
  uSunDir: v3(.4, .7, .3), uSunCol: v3(3, 2.8, 2.5), uSkyUp: v3(.25, .45, .9), uSkyHor: v3(.6, .7, .85), uBounce: v3(.25, .2, .16), uFogCol: v3(.6, .7, .85), uFogSun: v3(1, .9, .7), uCam: v3(), uExpo: f(1), uFogK: f(.00035), uHaze: f(1), uNight: f(0), uTime: f(0),
  uSh0: f(null), uSh1: f(null), uSh2: f(null), uShM: { value: [new T.Matrix4(), new T.Matrix4(), new T.Matrix4()] }, uShT: v3(.03, .1, .5)
};
const VS = /* glsl */`precision highp float; precision highp int; uniform mat4 modelMatrix, viewMatrix, projectionMatrix;`;
const FS = /* glsl */`precision highp float; precision highp int; precision highp sampler2D; out vec4 oC;`;
const mk = (vs, fs, un, o = {}) => new T.RawShaderMaterial({ glslVersion: T.GLSL3, vertexShader: VS + vs, fragmentShader: FS + LIGHT + fs, uniforms: { ...U, ...un }, side: T.DoubleSide, ...o });

const FLATN = /* glsl */`vec3 flatN(vec3 w) { vec3 n = normalize(cross(dFdx(w), dFdy(w))); return dot(n, uCam - w) < 0. ? -n : n; }
float wallAO(vec4 a, float hg) { float rh = max(a.b * 51., 3.), g = .30 + .70 * a.r; return mix(g, 1., smoothstep(0., rh * 1.1, hg)) * mix(.72, 1., smoothstep(-.1, 1.1, hg)); }
vec3 lampOn(vec4 a, float hg) { return vec3(1., .72, .42) * a.g * 1.6 * uNight * exp(-max(hg - 1.5, 0.) * .16); }`;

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
  c = toLin(c); vec3 n = flatN(vW); vec4 a = auxAt(vW + n * 1.2); float ao = wallAO(a, vH), nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; oC = done(c * (uSunCol * nl * s + ambient(n, ao) + lampOn(a, vH)), vW); }`, { uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

export const matTop = (map, map2, aux, o) => mk(/* glsl */`in vec4 position, normal; in vec2 uv; out vec3 vW, vN; out vec2 vU; flat out int vK; void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vU = uv / 12500.; vK = int(position.w + .5); vN = normal.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
  LAMP + FLATN + /* glsl */`in vec3 vW, vN; in vec2 vU; flat in int vK; uniform sampler2D uMap, uMap2; uniform float uMix;
void main() {
  vec3 n = vK == 0 ? normalize(vN) : flatN(vW); vec4 a = auxAt(vW); float d = distance(vW, uCam); vec3 c;
  if (vK >= 3) c = vK == 3 ? vec3(.62, .56, .50) : vec3(.42, .33, .27); else { vec2 u = vec2(vU.x, 1. - vU.y); vec3 t = uMix <= 0. ? texture(uMap2, u).rgb : uMix >= 1. ? texture(uMap, u).rgb : mix(texture(uMap2, u).rgb, texture(uMap, u).rgb, uMix); c = t; }
  c = toLin(c); float ao = 1.;
  if (vK == 0) {                                          // 地面: 近くでは舗装の粒を足す
    float w = clamp(1.15 - d / 22., 0., 1.); if (w > 0.) { vec2 p = vW.xz; float g = vn(p * 170.) * .5 + vn(p * 61.) * .3 + vn(p * 23.) * .2, fine = clamp(1.5 - d / 5., 0., 1.); c *= 1. + w * (g - .5) * mix(.35, .75, fine); }
    ao = .18 + .82 * a.r; }
  else if (vK == 4) ao = .55; else ao = .95;
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 L = uSunCol * nl * s + ambient(n, ao); if (vK == 0) L += vec3(1., .72, .42) * a.g * 2.2 * uNight; oC = done(c * L, vW); }`,
  { uMap: f(map), uMap2: f(map2), uMix: f(map ? 1 : 0), uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

export const matDepth = new T.RawShaderMaterial({ glslVersion: T.GLSL3, side: T.DoubleSide, vertexShader: VS + `in vec4 position; void main() { gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position.xyz, 1.); }`, fragmentShader: `precision mediump float; out vec4 o; void main() { o = vec4(1.); }`, colorWrite: false });
export { mk, VS, FS, FLATN };
