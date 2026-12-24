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
  float k = floor(vU.z + .5); vec3 lc = vec3(0.); if (k > 18399.) { float v = k - 18400., t = floor(v / 4096.); v -= t * 4096.; lc = vec3(floor(v / 256.), mod(floor(v / 16.), 16.), mod(v, 16.)) / 15.; k = t < .5 ? 110. : 112.; } else if (k > 1999.) { float v = k - 2000.; lc = vec3(floor(v / 512.) / 31., mod(floor(v / 16.), 32.) / 31., (mod(v, 16.) + .5) / 16.); k = 101.; } float r = h21(vec2(k, 3.7)), q = h21(vec2(k, 9.1)); vec3 c = r < .45 ? mix(vec3(.66, .40, .29), vec3(.72, .47, .35), q) : r < .8 ? mix(vec3(.80, .70, .57), vec3(.76, .62, .50), q) : mix(vec3(.72, .70, .66), vec3(.62, .52, .46), q); if (k < -.5) { float v = -k - 1.; c = vec3(floor(v / 1024.), mod(floor(v / 32.), 32.), mod(v, 32.)) / 31.; r = c.r > c.b * 1.62 ? 0. : 1.; c *= 1.02; } float d = distance(vW, uCam), nz = vn(vU.xy * 1.3) * .5 + vn(vU.xy * 5.) * .3 + vn(vU.xy * 21.) * .2; c *= .86 + .26 * nz;
  // 近くでは、れんがの目地
  if (r < .45) { vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 g = abs(fract(b) - .5); float m = smoothstep(.5, .46, g.x) * smoothstep(.5, .36, g.y), w = clamp(1.4 - d / 14., 0., 1.); c = mix(c, mix(vec3(.72, .64, .54), c * (.86 + .3 * h21(floor(b))), m), w * .8); }
  float dk = 0.; if (k > 99.) {                           // 120〜 建物の下の通り抜け（dk = 口からの深さ）。橋: 100 コンクリート 101 れんがと石の胸壁 102 柵 103 鉄 104 れんがの天井 105 切り石
    float g = vn(vU.xy * 2.) * .5 + vn(vU.xy * 9.) * .3 + vn(vU.xy * 33.) * .2; if (k > 119.) { float z = vU.z - 120., m = floor(z / 20. + .02); dk = clamp((z - 20. * m) / 10., 0., 1.); c = m < .5 ? vec3(.70, .66, .60) * (.80 + .3 * g) : (m < 1.5 ? vec3(.42, .42, .42) : m < 2.5 ? vec3(.56, .42, .36) : vec3(.68, .64, .57)) * (.74 + .46 * g); }
    else if (k < 100.5) c = vec3(.66, .64, .60) * (.82 + .3 * g); else if (k > 101.5 && k < 102.5) { float h = vU.y, b = abs(fract(vU.x / .115) - .5) * .115, pst = abs(fract(vU.x / 2.) - .5) * 2.; if (!(h > .96 || h < .10 && h > .05 || b < .011 + d * .0004 || pst < .03)) discard; c = vec3(.17, .20, .20); } else if (k > 102.5 && k < 103.5) c = vec3(.20, .27, .28) * (.8 + .4 * g);
    else if (k > 111.5) { float t = vU.y, b = abs(fract(vU.x / .12) - .5) * .12, p = abs(fract(vU.x / 2.4) - .5) * 2.4; if (!(t < .045 || t > .16 && t < .20 || b < .0078 + d * .0004 && t > .04 || p < .025)) discard; c = lc.g > 0. ? lc : mix(vec3(.14, .17, .16), vec3(.30, .31, .32), step(.6, h21(floor(vW.xz / 40.)))); }   // 壁の上の柵
    else if (k > 110.5) c = vec3(.40, .41, .42) * (.86 + .2 * g);                 // 標識の裏
    else if (k > 109.5) { float t = vU.y, b = abs(fract(vU.x / .12) - .5) * .12, p = abs(fract(vU.x / 2.4) - .5) * 2.4; if (vH > .5) { if (!(t < .045 || t > .16 && t < .20 || b < .0078 + d * .0004 && t > .04 || p < .025)) discard; c = lc.g > 0. ? lc : mix(vec3(.14, .17, .16), vec3(.30, .31, .32), step(.6, h21(floor(vW.xz / 40.)))); } else c = mix(vec3(.66, .58, .49), vec3(.62, .42, .32), step(.55, h21(floor(vW.xz / 40.)))) * (.78 + .4 * g); }
    else if (k > 107.5) { vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.), ed = vU.y - 1.75 - .5 * (vn(vU.xx * .9) - .5); vec3 br = mix(vec3(.60, .33, .23), vec3(.68, .43, .32), h21(floor(b))) * (.74 + .46 * g); br = mix(br, vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .8); vec2 t = vU.xy / vec2(.9, .45); t.x += .5 * mod(floor(t.y), 2.); vec2 f = abs(fract(t) - .5); vec3 st = vec3(.72, .64, .51) * (.72 + .4 * g) * (.88 + .2 * h21(floor(t))) * mix(1., .74, max(smoothstep(.47, .5, f.x), smoothstep(.45, .5, f.y))); c = mix(st, br, smoothstep(-.03, .03, ed)); if (vU.y > 7.86) c = vec3(.72, .62, .52) * (.8 + .3 * g); c *= mix(vec3(.52, .50, .42), vec3(1.), smoothstep(-.1, .55, vU.y)); }
    else if (k > 106.5) { vec2 b = vU.xy / vec2(.8, .5); float dp = min(vU.y, 21.4 - vU.y); c = vec3(.60, .52, .44) * (.62 + .5 * g) * mix(1., .16, smoothstep(.2, 7., dp)); }
    else if (k > 105.5) { float st = step(abs(fract(vU.y / 3.55) - .5), .055 + .05 * step(.5, fract(vU.x / .62))); vec2 b = vU.yx / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); c = mix(mix(vec3(.55, .37, .29), vec3(.62, .45, .36), h21(floor(b))), vec3(.68, .63, .55), st) * (.70 + .42 * g); float wt = smoothstep(4.5, 1.5, vW.y); c = mix(c, vec3(.42, .39, .33) * (.7 + .5 * g), wt * .8); }
    else if (k > 104.5) { vec2 b = vU.xy / vec2(.95, .42); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); c = vec3(.74, .69, .60) * (.74 + .36 * g) * (.9 + .16 * h21(floor(b))) * mix(1., .72, max(smoothstep(.478, .5, e.x), smoothstep(.46, .5, e.y))); }
    else { bool cop = k < 101.5 && (vU.y > .64); vec2 b = vU.xy / vec2(.42, .065); b.x += .5 * mod(floor(b.y), 2.); vec2 e = abs(fract(b) - .5); float w = clamp(1.4 - d / 14., 0., 1.); bool own = lc.r > 0., red = !own || lc.r > lc.b * 1.3; c = cop ? (k < 101.5 ? vec3(.64, .61, .56) : vec3(.74, .69, .61)) * (.78 + .36 * g) : own ? lc * (red ? mix(.86, 1.12, h21(floor(b))) : 1.) * (.82 + .36 * g) : (k < 101.5 ? mix(vec3(.56, .39, .31), vec3(.62, .47, .38), h21(floor(b))) : mix(vec3(.64, .38, .28), vec3(.70, .46, .35), h21(floor(b)))) * (.78 + .4 * g); if (!cop && red) c = mix(c, own ? min(lc * 1.25 + .06, vec3(1.)) : vec3(.70, .62, .53), (1. - smoothstep(.5, .46, e.x) * smoothstep(.5, .36, e.y)) * w * .6); } }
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
float matAt(vec2 g) { ivec2 sz = textureSize(uMat, 0); return texelFetch(uMat, clamp(ivec2(vec2(g.x, 125. - g.y) / 125. * float(sz.x)), ivec2(0), sz - 1), 0).r * 255. + .5; }
// カピトール広場の敷石（capitole.py の pattern と同じ式）。w = 原点からの（東, 北）。戻り値 = 色、nr = 傾き
float bx(float x, float h, float f) { return clamp((min(x + f, h) - max(x - f, -h)) / (2. * f), 0., 1.); }
float ip(float x, float P, float w) { return floor(x / P) * w + min(mod(x, P), w); }
float pl(float x, float P, float w, float f) { return (ip(x + f, P, w) - ip(x - f, P, w)) / (2. * f); }
float sg(vec2 p, vec2 a, vec2 b) { vec2 d = b - a, q = p - a; return length(q - d * clamp(dot(q, d) / dot(d, d), 0., 1.)); }
const vec2 CRS[17] = vec2[17](vec2(.60, .60), vec2(1.31, .64), vec2(2.04, .76), vec2(2.86, .97), vec2(3.64, 1.26), vec2(4.22, 1.54), vec2(4.74, 1.86), vec2(5.25, 2.27), vec2(5.80, 2.82), vec2(5.67, 2.52), vec2(5.62, 2.22), vec2(5.69, 1.74), vec2(5.84, 1.26), vec2(6.02, .84), vec2(6.24, .46), vec2(6.40, .22), vec2(6.56, 0.));
vec3 capi(vec2 w, vec2 dx, vec2 dy, out vec2 nr) {
  vec2 q = w - vec2(285., 620.), c = vec2(q.x * .990866 + q.y * .134851, q.y * .990866 - q.x * .134851), f = clamp((abs(vec2(dx.x * .990866 + dx.y * .134851, dx.y * .990866 - dx.x * .134851)) + abs(vec2(dy.x * .990866 + dy.y * .134851, dy.y * .990866 - dy.x * .134851))) * .5, .0015, 40.); nr = vec2(0.);
  float e1 = max(c.x - 28., 0.), kn = 38.15 + .0135 * e1 * e1, e2 = max(c.x - 26., 0.), km = 44.10 + .035 * e2 * e2, e3 = max(c.x - 29., 0.), ks = -63. - .025 * e3 * e3, kt = -69.7 - .010 * e3 * e3; bool st = c.y > kn && c.y < km || c.y < ks && c.y > kt, wk = c.y >= km || c.y <= kt;
  vec2 P = vec2(18., 18.01), g = c - vec2(11.71, 14.50), k = floor(g / P), t = g - k * P, sd = t - P * step(P * .5, t), m = abs(sd), ix = k * 3. + step(vec2(5.08), t) + step(P - 5.08, t); bool pn = abs(c.x - 2.71) < 7.9 && abs(c.y + 12.515) < 7.9;
  float s = 1. - (1. - bx(m.x, 1.125, f.x)) * (1. - bx(m.y, 1.125, f.y)) * (1. - bx(m.x - 5.08, .27, f.x)) * (1. - bx(m.y - 5.08, .27, f.y)); if (pn) s = 1.; if (st) s = 0.; if (wk) s = .85;
  float ed = max(max(bx(c.y - kn + .20, .17, f.y), bx(c.y - km - .16, .17, f.y)), max(bx(c.y - ks - .20, .17, f.y), bx(c.y - kt + .16, .17, f.y))), wear = 1. + .16 * (vn(w * .31) - .5) + .10 * (vn(w * 1.7 + 9.) - .5); vec3 A = vec3(0.), B = A;
  if (s < .999) {                                       // 小さな敷石: 列の幅 14 cm、長さ 19.5 cm。列の向きは区画ごとに市松に変わる
    bool al = !st && mod(ix.x + ix.y, 2.) > .5; vec2 p = al ? c : c.yx, fp = al ? f : f.yx; p.y += (vn(p * 1.3) - .5) * .025; float rw = floor(p.y / .14), o = rw * .0975 + h21(vec2(rw, 3.)) * .05; p.x += o; vec2 id = vec2(floor(p.x / .195), rw), e = vec2(p.x / .195 - id.x, p.y / .14 - rw) - .5; float h = h21(id), h2 = h21(id.yx + 71.), fm = max(fp.x, fp.y), kv = smoothstep(.13, .035, fm);
    vec3 a = h < .32 ? vec3(.965, 1.015, 1.01) : h < .60 ? vec3(1.02, 1.00, .985) : h < .76 ? vec3(1.085, .985, .94) : h < .90 ? vec3(.87, .90, .945) : vec3(1.06, 1.07, 1.07); a *= .90 + .20 * h2; a = mix(vec3(1.), a, kv); vec2 r = abs(e) - vec2(.5 - .034, .5 - .047); vec2 ef = vec2(fp.x / .195, fp.y / .14); float j = 1. - (1. - clamp(max(r.x / max(ef.x, .012) * .5 + .5, 0.), 0., 1.) * min(1., .07 / max(ef.x, .035))) * (1. - clamp(max(r.y / max(ef.y, .016) * .5 + .5, 0.), 0., 1.) * min(1., .10 / max(ef.y, .05)));
    float jl = mix(.50, .82, smoothstep(.35, .7, vn(w * .45 + 3.))); a *= mix(1., jl, j * smoothstep(.30, .05, fm)); a *= .93 + .14 * vn(w * 60.); A = a * vec3(.409, .369, .353); vec2 b = sign(e) * smoothstep(vec2(.30, .24), vec2(.5), abs(e)) * .42 * smoothstep(.05, .012, fm); b += (vec2(vn(w * 31.), vn(w * 31. + 17.)) - .5) * .22 * smoothstep(.05, .01, fm); nr = al ? b : b.yx; }
  if (s > .001) {                                       // 板石: 55 cm 角、1 列おきに半分ずらす
    bool iy = m.y < 1.13 || abs(m.y - 5.08) < .28, jx = m.x < 1.13 || abs(m.x - 5.08) < .28, hz = pn || wk || iy && (!jx || m.y < 1.13 || m.x > 1.13); vec2 p = hz ? c : c.yx, fp = hz ? f : f.yx; float sy = hz ? sd.y : sd.x, my = abs(sy), ac = pn ? c.y + 20.415 : wk ? c.y + 100. : my < 1.2 ? sy + 1.125 : my - 5.08 + .28, rw = my < 1.2 || pn || wk ? floor(ac / .5625) : 9.; p.x += .275 * mod(rw, 2.); vec2 id = vec2(floor(p.x / .55), rw + 13. * (hz ? k.y : k.x + 40.)); float h = h21(id), kv = smoothstep(.45, .10, max(fp.x, fp.y));
    vec3 b = vec3(.499, .444, .421) * (1. + ((h - .5) * .15 + (h21(id + 5.) < .12 ? -.09 : 0.)) * kv) * mix(vec3(1.), vec3(1.025, .99, .97), h21(id.yx) * kv); float j = max(pl(p.x + .006, .55, .012, fp.x), my < 1.2 || pn || wk ? pl(ac + .006, .5625, .012, fp.y) : 0.); b *= 1. - .48 * j; b *= .95 + .10 * vn(w * 40.); B = b; if (s > .5) nr = (vec2(vn(w * 23.), vn(w * 23. + 7.)) - .5) * .06; }
  vec3 o = mix(A, B, s); o = mix(o, vec3(.56, .52, .48) * (.93 + .12 * h21(vec2(floor(c.x / .9), 2.))) * (1. - .4 * pl(c.x, .9, .012, f.x)), ed * .85); vec2 x = abs(c - vec2(2.70, -12.48)); if (x.x < x.y) x = x.yx; float ff = max(f.x, f.y);
  if (x.x < 8.4) { float d = 9.; for (int i = 0; i < 16; i++) d = min(d, sg(x, CRS[i], CRS[i + 1])); float ds = min(length(x - vec2(7., 0.)), length(x - vec2(6.03, 3.5))); o = mix(o, vec3(.25, .22, .20), bx(d, .12, ff)); o = mix(o, vec3(.67, .63, .58), bx(d - .17, .05, ff)); o = mix(o, mix(vec3(.215, .19, .163) * (.9 + .2 * vn(w * 14.)), vec3(.39, .34, .28), bx(ds - .55, .03, ff)), clamp((.625 - ds) / (2. * ff) + .5, 0., 1.)); }
  if (abs(c.y - 30.15) < 2.) { float gr = bx(c.y - 30.15, .85, f.y) * max(bx(c.x + 6.6, 5.6, f.x), bx(c.x - 22., 6., f.x)); o = mix(o, vec3(.35, .355, .36) * (1. - .72 * pl(c.x, .033, .022, f.x) * pl(c.y, .066, .055, f.y)), gr); }
  nr = vec2(nr.x * .990866 - nr.y * .134851, nr.x * .134851 + nr.y * .990866); return clamp(o * wear, 0., 1.); }
// 舗装の模様: x = 明るさの倍率、yz = 傾き（東・北）
vec3 paving(vec2 p, float d) {
  vec2 j = (vec2(vn(p * 9.), vn(p * 9. + 41.)) - .5) * .22, g = p + j; float v = matAt(g), id = floor(v / 32.), a = floor(mod(v, 32.)) * .09817477, c = cos(a), s = sin(a);
  vec2 q = vec2(p.x * c + p.y * s, -p.x * s + p.y * c) * .25, dx = dFdx(p) * .25, dy = dFdy(p) * .25; vec4 t = textureGrad(uDet, vec3(q, id), vec2(dx.x * c + dx.y * s, -dx.x * s + dx.y * c), vec2(dy.x * c + dy.y * s, -dy.x * s + dy.y * c)); vec2 m = (t.yz - .5) * 2.; return vec3(t.x * 2., m.x * c - m.y * s, m.x * s + m.y * c); }
void main() {
  vec3 n = vK == 0 || vK == 6 ? normalize(vN) : flatN(vW); vec4 a = auxAt(vW); float d = distance(vW, uCam), un = vK == 0 ? smoothstep(.62, .38, a.a) : 0., cp = vK == 0 && d < 110. && abs(matAt(vU * 125.) - 1.5) < .4 ? 1. : 0.; vec3 c; vec2 cn = vec2(0.), wx = dFdx(vW.xz), wy = dFdy(vW.xz);
  if (vK == 3 || vK == 4) c = vK == 3 ? vec3(.62, .56, .50) : vec3(.42, .33, .27); else if (vK == 6) {                                     // 縁石: みかげ石。1 m ごとの継ぎ目
    vec2 u = vU * 125., w = vec2(vW.x - uO.x, vW.z + uO.y + 125.) / 125.; float st = floor(u.x), e = abs(fract(u.x) - .5), f = fwidth(u.x), g = vn(vW.xz * 160.) * .5 + vn(vec2(u.x * 60., u.y * 60.)) * .3 + vn(u * 7.) * .2; c = vec3(.665, .645, .615) * (.86 + .22 * g) * (.90 + .18 * h21(vec2(st, uO.x + uO.y))); c = mix(c, pic(w), .30); c *= 1. - .45 * smoothstep(.5 - .006 - f, .5, e) * clamp(.03 / max(f, .001), 0., 1.); }
  else if (vK > 6) {                                      // 石だたみの帯石（7）・自転車の印（8）・はめ込みの丸い石（9）・縁の帯（10）: まわりの石の色との比は写真で測った値
    vec2 u = vU * 125., w = vec2(vW.x - uO.x, vW.z + uO.y + 125.) / 125.; vec3 b = uMix > 0. ? textureLod(uMap, w, 4.6).rgb : texture(uMap2, w).rgb; float g = vn(vW.xz * 150.) * .45 + vn(vW.xz * 37.) * .35 + vn(vW.xz * 3.) * .2, r = length(u), f = fwidth(r); b = mix(vec3(dot(b, vec3(.33))), b, .4);
    if (vK == 7) c = b * mix(vec3(1.22, 1.08, 1.02), vec3(1.52, 1.18, 1.04), h21(floor(vW.xz * .7)) * .5 + g * .5); else if (vK == 8) c = min(b * vec3(2.25, 1.13, .70), vec3(.93, .47, .28)) * (.88 + .2 * g); else if (vK == 9) c = b * vec3(1.60, 1.56, 1.50) * (.9 + .16 * g) * (1. - .30 * smoothstep(1.045 - f, 1.06, r)) * (1. - .22 * smoothstep(.02 + f, .0, abs(r - .42)));
    else { float e = abs(fract(u.x) - .5), q = fwidth(u.x); c = b * vec3(1.63, 1.60, 1.52) * (.88 + .2 * g) * (1. - .4 * smoothstep(.5 - .006 - q, .5, e) * clamp(.03 / max(q, .001), 0., 1.)); } }
  else { vec2 u = vec2(vU.x, 1. - vU.y); vec3 t = pic(u); if (cp > 0.) { vec3 q = capi(vec2(vW.x, -vW.z), vec2(wx.x, -wx.y), vec2(wy.x, -wy.y), cn); t = mix(t, q, smoothstep(110., 60., d)); cn *= smoothstep(60., 30., d); } else if (vK == 0 && d < 45. && uMix > 0.) {
      float mg = max(length(dFdx(u)), length(dFdy(u))) * float(textureSize(uMap, 0).x); vec3 q = mg < 1.1 ? crisp(u, t, mg) : t, b = textureLod(uMap, u, max(log2(mg + 1e-6), 0.) + 2.4).rgb, e = q - b; float a = max(abs(e.r), max(abs(e.g), abs(e.b))); t = mix(t, clamp(b + e * smoothstep(.02, .085, a) * 1.25, 0., 1.), uMix * smoothstep(45., 20., d)); } c = t; }
  c = toLin(c); float ao = 1.;
  c = mix(c, vec3(.135, .125, .11) * (.75 + .5 * vn(vW.xz * 1.7)), un);
  if (vK == 0 || vK == 5) {                               // 地面・橋の床: 近くでは舗装の粒を足す
    c *= vec3(.86, .84, .87);
    if (cp > 0.) n = normalize(n + vec3(cn.x, 0., -cn.y)); else if (d < 70.) { vec3 p = paving(vK == 0 ? vU * 125. : vec2(vW.x - uO.x, -vW.z - uO.y), d); float k = smoothstep(70., 40., d); c *= mix(1., p.x, k); n = normalize(n + vec3(p.y, 0., -p.z) * k); }
    ao = vK == 5 ? .95 : (.34 + .66 * a.r) * (1. - .62 * un); }
  else if (vK == 4) ao = .55; else if (vK == 6) ao = .34 + .66 * a.r; else if (vK > 6) { c *= vec3(.86, .84, .87); ao = .34 + .66 * a.r; } else { ao = .95; if (vK < 3) c = max(mix(vec3(dot(c, vec3(.3, .59, .11))), c, 1.34), 0.) * vec3(1.07, .97, .93); }
  float nl = max(dot(n, uSunDir), 0.), s = nl > 0. ? shadowAt(vW, n) : 0.; vec3 L = uSunCol * nl * s + ambient(n, ao); if (vK == 0 || vK > 4) L += vec3(1., .69, .37) * (a.g * 1.15 * (1. - .5 * un) + .07 * cp * smoothstep(110., 70., d)) * uNight; oC = done(c * L, vW); }`,
  { uMap: f(map), uMap2: f(map2), uMix: f(map ? 1 : 0), uMat: f(mt || noMat), uAux: f(aux), uO: { value: new T.Vector2(o[0], o[1]) } });

export const matDepth = new T.RawShaderMaterial({ glslVersion: T.GLSL3, side: T.DoubleSide, vertexShader: VS + `in vec4 position; void main() { gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position.xyz, 1.); }`, fragmentShader: `precision mediump float; out vec4 o; void main() { o = vec4(1.); }`, colorWrite: false });
export { mk, VS, FS, FLATN };
