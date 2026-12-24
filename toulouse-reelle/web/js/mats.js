// 街の材質（写真の壁・写真のない壁・地面と屋根）と、影だけを描く材質
import * as T from 'three';
import { LIGHT, LAMP } from './shaders.js';

const v3 = (r = 0, g = 0, b = 0) => ({ value: new T.Vector3(r, g, b) }), f = v => ({ value: v });
// すべての材質で共有する値
export const U = {
  uSunDir: v3(.4, .7, .3), uSunCol: v3(3, 2.8, 2.5), uSkyUp: v3(.25, .45, .9), uSkyHor: v3(.6, .7, .85), uBounce: v3(.25, .2, .16), uFogCol: v3(.6, .7, .85), uFogSun: v3(1, .9, .7), uCam: v3(), uExpo: f(1), uFogK: f(.00035), uHaze: f(1), uNight: f(0), uTime: f(0), uLut: f(null), uNs: f(null), uDet: f(null),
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
  float dk = 0.; if (k > 99.) {                           // 120〜 建物の下の通り抜け（dk = 口からの深さ）。橋: 100 コンクリート 101 れんがと石の胸壁 102 柵 103 鉄 104 れんがの天井 105 切り石
    float g = vn(vU.xy * 2.) * .5 + vn(vU.xy * 9.) * .3 + vn(vU.xy * 33.) * .2; if (k > 119.) { float z = vU.z - 120., m = floor(z / 20. + .02); dk = clamp((z - 20. * m) / 10., 0., 1.); c = m < .5 ? vec3(.70, .66, .60) * (.80 + .3 * g) : (m < 1.5 ? vec3(.42, .42, .42) : m < 2.5 ? vec3(.56, .42, .36) : vec3(.68, .64, .57)) * (.74 + .46 * g); }
    else if (k < 100.5) c = vec3(.66, .64, .60) * (.82 + .3 * g); else if (k > 101.5 && k < 102.5) { float h = vU.y, b = abs(fract(vU.x / .115) - .5) * .115, pst = abs(fract(vU.x / 2.) - .5) * 2.; if (!(h > .96 || h < .10 && h > .05 || b < .011 + d * .0004 || pst < .03)) discard; c = vec3(.17, .20, .20); } else if (k > 102.5 && k < 103.5) c = vec3(.20, .27, .28) * (.8 + .4 * g);
    else if (k > 111.5) { float t = vU.y, b = abs(fract(vU.x / .12) - .5) * .12, p = abs(fract(vU.x / 2.4) - .5) * 2.4; if (!(t < .045 || t > .16 && t < .20 || b < .010 + d * .0004 && t > .04 || p < .03)) discard; c = mix(vec3(.14, .17, .16), vec3(.30, .31, .32), step(.6, h21(floor(vW.xz / 40.)))); }   // 壁の上の柵
    else if (k > 110.5) c = vec3(.40, .41, .42) * (.86 + .2 * g);                 // 標識の裏
    else if (k > 109.5) { float t = vU.y, b = abs(fract(vU.x / .12) - .5) * .12, p = abs(fract(vU.x / 2.4) - .5) * 2.4; if (vH > .5) { if (!(t < .045 || t > .16 && t < .20 || b < .010 + d * .0004 && t > .04 || p < .03)) discard; c = mix(vec3(.14, .17, .16), vec3(.30, .31, .32), step(.6, h21(floor(vW.xz / 40.)))); } else c = mix(vec3(.66, .58, .49), vec3(.62, .42, .32), step(.55, h21(floor(vW.xz / 40.)))) * (.78 + .4 * g); }
    else if (k > 107.5) { vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.), ed = vU.y - 1.75 - .5 * (vn(vU.xx * .9) - .5); vec3 br = mix(vec3(.60, .33, .23), vec3(.68, .43, .32), h21(floor(b))) * (.74 + .46 * g); br = mix(br, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); vec2 t = vU.xy / vec2(.9, .45); t.x += .5 * mod(floor(t.y), 2.); vec2 f = abs(fract(t) - .5); vec3 st = vec3(.72, .64, .51) * (.72 + .4 * g) * (.88 + .2 * h21(floor(t))) * mix(1., .74, max(smoothstep(.47, .5, f.x), smoothstep(.45, .5, f.y))); c = mix(st, br, smoothstep(-.03, .03, ed)); if (vU.y > 7.86) c = vec3(.72, .62, .52) * (.8 + .3 * g); c *= mix(vec3(.52, .50, .42), vec3(1.), smoothstep(-.1, .55, vU.y)); }
    else if (k > 106.5) { vec2 b = vU.xy / vec2(.8, .5); float dp = min(vU.y, 21.4 - vU.y); c = vec3(.60, .52, .44) * (.62 + .5 * g) * mix(1., .16, smoothstep(.2, 7., dp)); }
    else if (k > 105.5) { float st = step(abs(fract(vU.y / 3.55) - .5), .055 + .05 * step(.5, fract(vU.x / .62))); vec2 b = vU.yx / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); c = mix(mix(vec3(.55, .37, .29), vec3(.62, .45, .36), h21(floor(b))), vec3(.68, .63, .55), st) * (.70 + .42 * g); float wt = smoothstep(4.5, 1.5, vW.y); c = mix(c, vec3(.42, .39, .33) * (.7 + .5 * g), wt * .8); }
    else if (k > 104.5) { vec2 b = vU.xy / vec2(.95, .42); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); c = vec3(.74, .69, .60) * (.74 + .36 * g) * (.9 + .16 * h21(floor(b))) * mix(1., .72, max(smoothstep(.478, .5, e.x), smoothstep(.46, .5, e.y))); }
    else { bool cop = k < 101.5 && (vU.y > .70); vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.); c = cop ? vec3(.74, .69, .61) * (.8 + .34 * g) : mix(vec3(.64, .38, .28), vec3(.70, .46, .35), h21(floor(b))) * (.78 + .4 * g); if (!cop) c = mix(c, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); } }
  c = toLin(c); vec3 n = flatN(vW); vec4 a = auxAt(vW + n * 1.2); float ao = k > 119. ? mix(.72, .16, dk) : wallAO(a, vH), nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; oC = done(c * (uSunCol * nl * s + ambient(n, ao) + lampOn(a, vH)), vW); }`, { uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

const noMat = (() => { const t = new T.DataTexture(new Uint8Array([0]), 1, 1, T.RedFormat); t.needsUpdate = true; return t; })();
// 舗装の種類と向き（0.25 m）
export const matTex = M => { if (!M) return null; const t = new T.DataTexture(M.d, M.n, M.n, T.RedFormat); t.unpackAlignment = 1; t.minFilter = t.magFilter = T.NearestFilter; t.needsUpdate = true; return t; };
export const matTop = (map, map2, aux, o, mt) => mk(/* glsl */`uniform vec3 uCam; in vec4 position, normal; in vec2 uv; out vec3 vW, vN; out vec2 vU; flat out int vK; void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; vU = uv / 12500.; vK = int(position.w + .5); vN = normal.xyz; if (vK > 6 && distance(vW, uCam) > 60.) w.y -= .4; gl_Position = projectionMatrix * viewMatrix * w; }`,
  LAMP + FLATN + /* glsl */`in vec3 vW, vN; in vec2 vU; flat in int vK; uniform sampler2D uMap, uMap2, uMat; uniform float uMix; uniform highp sampler2DArray uDet;
vec3 pic(vec2 u) { return uMix <= 0. ? texture(uMap2, u).rgb : uMix >= 1. ? texture(uMap, u).rgb : mix(texture(uMap2, u).rgb, texture(uMap, u).rgb, uMix); }
// 近くの地面: 画素より細かい所を見る時、なめらかに引きのばしたうえで、線や標示のふちだけをくっきりさせる。圧縮でできた小さな色むらは消す
vec3 crisp(vec2 u, vec3 t, float mg) {
  vec2 S = vec2(textureSize(uMap, 0)), p = u * S - .5, f = fract(p); p -= f; vec4 xc = vec4(p.x - 1., p.x, p.x + 1., p.x + 2.), yc = vec4(p.y - 1., p.y, p.y + 1., p.y + 2.);
  vec2 a = f * f, b = a * f, w0 = (1. - 3. * f + 3. * a - b) / 6., w1 = (4. - 6. * a + 3. * b) / 6., w2 = (1. + 3. * f + 3. * a - 3. * b) / 6., w3 = b / 6., s0 = w0 + w1, s1 = w2 + w3, o0 = (p - 1. + w1 / s0 + .5) / S, o1 = (p + 1. + w3 / s1 + .5) / S;
  vec3 c = (textureLod(uMap, o0, 0.).rgb * s0.x + textureLod(uMap, vec2(o1.x, o0.y), 0.).rgb * s1.x) * s0.y + (textureLod(uMap, vec2(o0.x, o1.y), 0.).rgb * s0.x + textureLod(uMap, o1, 0.).rgb * s1.x) * s1.y, lo = vec3(9.), hi = vec3(-9.); float l0 = 9., l1 = -9.; const vec3 Y = vec3(.35, .45, .2);
  for (int i = 0; i < 8; i++) { float q = float(i) * .7853982; vec3 v = textureLod(uMap, u + vec2(cos(q), sin(q)) * 1.9 / S, 0.).rgb; float l = dot(v, Y); if (l < l0) { l0 = l; lo = v; } if (l > l1) { l1 = l; hi = v; } }
  vec3 dv = hi - lo; float k = clamp(dot(c - lo, dv) / max(dot(dv, dv), 1e-5), 0., 1.), sh = smoothstep(.07, .16, l1 - l0), w = clamp(.45 * mg, .06, .5); vec3 e = mix(lo, hi, smoothstep(.5 - w, .5 + w, k)); return mix(t, mix(c, e, sh * .92), smoothstep(1.1, .55, mg)); }
// 舗装の模様: x = 明るさの倍率、yz = 傾き（東・北）
vec3 paving(vec2 p, float d) {
  vec2 j = (vec2(vn(p * 9.), vn(p * 9. + 41.)) - .5) * .22, g = p + j; ivec2 sz = textureSize(uMat, 0); float v = texelFetch(uMat, clamp(ivec2(vec2(g.x, 125. - g.y) / 125. * float(sz.x)), ivec2(0), sz - 1), 0).r * 255. + .5, id = floor(v / 32.), a = floor(mod(v, 32.)) * .09817477, c = cos(a), s = sin(a);
  vec2 q = vec2(p.x * c + p.y * s, -p.x * s + p.y * c) * .25, dx = dFdx(p) * .25, dy = dFdy(p) * .25; vec4 t = textureGrad(uDet, vec3(q, id), vec2(dx.x * c + dx.y * s, -dx.x * s + dx.y * c), vec2(dy.x * c + dy.y * s, -dy.x * s + dy.y * c)); vec2 m = (t.yz - .5) * 2.; return vec3(t.x * 2., m.x * c - m.y * s, m.x * s + m.y * c); }
void main() {
  vec3 n = vK == 0 || vK == 6 ? normalize(vN) : flatN(vW); vec4 a = auxAt(vW); float d = distance(vW, uCam), un = vK == 0 ? smoothstep(.62, .38, a.a) : 0.; vec3 c;
  if (vK == 3 || vK == 4) c = vK == 3 ? vec3(.62, .56, .50) : vec3(.42, .33, .27); else if (vK == 6) {                                     // 縁石: みかげ石。1 m ごとの継ぎ目
    vec2 u = vU * 125., w = vec2(vW.x - uO.x, vW.z + uO.y + 125.) / 125.; float st = floor(u.x), e = abs(fract(u.x) - .5), f = fwidth(u.x), g = vn(vW.xz * 160.) * .5 + vn(vec2(u.x * 60., u.y * 60.)) * .3 + vn(u * 7.) * .2; c = vec3(.665, .645, .615) * (.86 + .22 * g) * (.90 + .18 * h21(vec2(st, uO.x + uO.y))); c = mix(c, pic(w), .30); c *= 1. - .45 * smoothstep(.5 - .006 - f, .5, e) * clamp(.03 / max(f, .001), 0., 1.); }
  else if (vK > 6) {                                      // 石だたみの帯石（7）・自転車の印（8）・はめ込みの丸い石（9）・縁の帯（10）: まわりの石の色との比は写真で測った値
    vec2 u = vU * 125., w = vec2(vW.x - uO.x, vW.z + uO.y + 125.) / 125.; vec3 b = uMix > 0. ? textureLod(uMap, w, 4.6).rgb : texture(uMap2, w).rgb; float g = vn(vW.xz * 150.) * .45 + vn(vW.xz * 37.) * .35 + vn(vW.xz * 3.) * .2, r = length(u), f = fwidth(r); b = mix(vec3(dot(b, vec3(.33))), b, .4);
    if (vK == 7) c = b * mix(vec3(1.22, 1.08, 1.02), vec3(1.52, 1.18, 1.04), h21(floor(vW.xz * .7)) * .5 + g * .5); else if (vK == 8) c = min(b * vec3(2.25, 1.13, .70), vec3(.93, .47, .28)) * (.88 + .2 * g); else if (vK == 9) c = b * vec3(1.60, 1.56, 1.50) * (.9 + .16 * g) * (1. - .30 * smoothstep(1.045 - f, 1.06, r)) * (1. - .22 * smoothstep(.02 + f, .0, abs(r - .42)));
    else { float e = abs(fract(u.x) - .5), q = fwidth(u.x); c = b * vec3(1.63, 1.60, 1.52) * (.88 + .2 * g) * (1. - .4 * smoothstep(.5 - .006 - q, .5, e) * clamp(.03 / max(q, .001), 0., 1.)); } }
  else { vec2 u = vec2(vU.x, 1. - vU.y); vec3 t = pic(u); if (vK == 0 && d < 45. && uMix > 0.) {
      float mg = max(length(dFdx(u)), length(dFdy(u))) * float(textureSize(uMap, 0).x); vec3 q = mg < 1.1 ? crisp(u, t, mg) : t, b = textureLod(uMap, u, max(log2(mg + 1e-6), 0.) + 2.4).rgb, e = q - b; float a = max(abs(e.r), max(abs(e.g), abs(e.b))); t = mix(t, clamp(b + e * smoothstep(.02, .085, a) * 1.25, 0., 1.), uMix * smoothstep(45., 20., d)); } c = t; }
  c = toLin(c); float ao = 1.;
  c = mix(c, vec3(.135, .125, .11) * (.75 + .5 * vn(vW.xz * 1.7)), un);
  if (vK == 0 || vK == 5) {                               // 地面・橋の床: 近くでは舗装の粒を足す
    c *= vec3(.86, .84, .87);
    if (d < 70.) { vec3 p = paving(vK == 0 ? vU * 125. : vec2(vW.x - uO.x, -vW.z - uO.y), d); float k = smoothstep(70., 40., d); c *= mix(1., p.x, k); n = normalize(n + vec3(p.y, 0., -p.z) * k); }
    ao = vK == 5 ? .95 : (.34 + .66 * a.r) * (1. - .62 * un); }
  else if (vK == 4) ao = .55; else if (vK == 6) ao = .34 + .66 * a.r; else if (vK > 6) { c *= vec3(.86, .84, .87); ao = .34 + .66 * a.r; } else { ao = .95; if (vK < 3) c = max(mix(vec3(dot(c, vec3(.3, .59, .11))), c, 1.34), 0.) * vec3(1.07, .97, .93); }
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 L = uSunCol * nl * s + ambient(n, ao); if (vK == 0 || vK > 4) L += vec3(1., .69, .37) * a.g * 1.15 * uNight * (1. - .5 * un); oC = done(c * L, vW); }`,
  { uMap: f(map), uMap2: f(map2), uMix: f(map ? 1 : 0), uMat: f(mt || noMat), uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

export const matDepth = new T.RawShaderMaterial({ glslVersion: T.GLSL3, side: T.DoubleSide, vertexShader: VS + `in vec4 position; void main() { gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position.xyz, 1.); }`, fragmentShader: `precision mediump float; out vec4 o; void main() { o = vec4(1.); }`, colorWrite: false });
export { mk, VS, FS, FLATN };
