// 舗装の細かい模様（4 m 四方のくり返し、8 種類）を、起動のときに GPU で描く
// R = 色の濃さの倍率（0.5 が 1 倍）、G・B = 表面の傾き（東・北、0.5 が平ら）、A = 高さ
// 0 アスファルト 1 小さなでこぼこの敷石 2 大きな板石 3 平らな長方形の敷石（17×28 cm） 4 コンクリート 5 砂・砂利 6 草 7 丸石
import * as T from 'three';
export const PM = 4;                                        // くり返しの大きさ（m）
const FSD = /* glsl */`precision highp float; precision highp int; in vec2 vU; out vec4 oC; uniform int uL; uniform float uPx;
float h1(ivec2 p, int per, int s) { p = ((p % per) + per) % per; uvec2 q = uvec2(p + s * 131) * uvec2(1597334673u, 3812015801u); uint n = (q.x ^ q.y) * 1597334673u; n ^= n >> 15; n *= 2246822519u; return float(n >> 8) / 16777216.; }
vec2 h2(ivec2 p, int per, int s) { return vec2(h1(p, per, s), h1(p, per, s + 7)); }
float vn(vec2 u, int per, int s) { vec2 p = u * float(per); ivec2 i = ivec2(floor(p)); vec2 f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(h1(i, per, s), h1(i + ivec2(1, 0), per, s), f.x), mix(h1(i + ivec2(0, 1), per, s), h1(i + ivec2(1, 1), per, s), f.x), f.y); }
float fbm(vec2 u, int per, int s) { return vn(u, per, s) * .5 + vn(u, per * 2, s + 1) * .3 + vn(u, per * 4, s + 2) * .2; }
// ボロノイ: x = いちばん近い点まで、y = 2 番目との差、z = 粒ごとの乱数
vec3 voro(vec2 u, int per, int s, float j) { vec2 p = u * float(per); ivec2 i = ivec2(floor(p)); vec2 f = fract(p); float a = 9., b = 9., r = 0.; for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { ivec2 g = ivec2(x, y); vec2 o = vec2(g) + .5 + (h2(i + g, per, s) - .5) * j - f; float d = length(o); if (d < a) { b = a; a = d; r = h1(i + g, per, s + 3); } else if (d < b) b = d; } return vec3(a, b - a, r); }
// 石を並べた模様: 段の数 n（x 方向）、1 段の石の数 m、目地の幅 w（m）、段ごとのずれ st。x = 目地の内側か、y = 角の丸み、z = 石の乱数
vec3 rows(vec2 u, int n, int m, float w, float st, float rl, int s) {
  float a = u.x * float(n), k = floor(a), fx = fract(a); int kk = int(k) % n; float off = st < 0. ? h1(ivec2(kk, 5), 997, s) : fract(float(kk) * st), b = u.y * float(m) + off, c = floor(b), fy = fract(b); int cc = (int(c) + m * 2) % m;
  float l0 = (h1(ivec2(kk * 31 + cc, 9), 9973, s) - .5) * rl, l1 = (h1(ivec2(kk * 31 + (cc + 1) % m, 9), 9973, s) - .5) * rl; if (fy < l0) { cc = (cc + m - 1) % m; float lp = (h1(ivec2(kk * 31 + cc, 9), 9973, s) - .5) * rl; fy = (fy + 1. - lp) / (1. + l0 - lp); } else if (fy > 1. + l1) { cc = (cc + 1) % m; float ln = (h1(ivec2(kk * 31 + (cc + 1) % m, 9), 9973, s) - .5) * rl; fy = (fy - 1. - l1) / (1. + ln - l1); } else fy = (fy - l0) / (1. + l1 - l0);
  vec2 sz = vec2(4. / float(n), 4. / float(m)), e = (.5 - abs(vec2(fx, fy) - .5)) * sz; float d = min(e.x, e.y) - w * .5, cr = min(1., .6 + 0.); vec2 q = max(vec2(.018) - (e - w * .5), 0.); d = min(d, .018 - length(q)); return vec3(smoothstep(-uPx, uPx, d), clamp(d / .018, 0., 1.), h1(ivec2(kk, cc), 997, s + 11)); }
// 明るさの倍率と高さ（m）
vec2 surf(vec2 u) {
  if (uL == 0) { vec3 v = voro(u, 380, 1, .9), w = voro(u, 170, 2, .9); float t = .80 + .36 * v.z + (w.z > .93 ? .42 * smoothstep(.5, .2, w.x) : 0.); t *= .92 + .16 * fbm(u, 24, 5); return vec2(t * mix(.72, 1., smoothstep(.0, .25, v.y)), .0022 * smoothstep(.6, .1, v.x) + .0016 * smoothstep(.5, .1, w.x) * step(.6, w.z)); }
  if (uL == 1) { vec3 r = rows(u, 32, 24, .011, -1., .35, 3); float g = fbm(u, 60, 8), f = vn(u, 420, 9); float st = (.80 + .40 * r.z) * (.86 + .28 * g) * (.93 + .14 * f), jt = 1.06 * (.8 + .4 * vn(u, 300, 4)); return vec2(mix(jt, st, r.x), r.x * (.004 + .008 * sqrt(r.y)) + .0015 * g + .0006 * f); }
  if (uL == 2) { vec3 r = rows(u, 10, 6, .007, -1., .45, 5); float g = fbm(u, 40, 8), f = vn(u, 460, 9), sp = voro(u, 300, 12, .9).z; float st = (.88 + .22 * r.z) * (.92 + .16 * g) * (.90 + .20 * sp); return vec2(mix(.52, st, r.x), r.x * (.003 + .002 * smoothstep(0., .35, r.y)) + .0004 * f); }
  if (uL == 3) { vec3 r = rows(u, 24, 14, .007, -1., .42, 7); float g = fbm(u, 50, 8), f = vn(u, 420, 9); float st = (.88 + .22 * r.z) * (.91 + .18 * g) * (.94 + .12 * f); return vec2(mix(.55, st, r.x), r.x * (.0025 + .003 * smoothstep(0., .4, r.y)) + .0006 * f); }
  if (uL == 4) { vec3 v = voro(u, 260, 3, .95), w = voro(u, 520, 4, .95); float t = mix(.92 + .10 * w.z, .74 + .56 * v.z, smoothstep(.10, .20, v.y) * step(.25, v.z)); return vec2(t * (.92 + .16 * fbm(u, 16, 6)), .0018 * smoothstep(.0, .3, v.y) * step(.25, v.z)); }
  if (uL == 5) { vec3 v = voro(u, 130, 3, 1.), w = voro(u, 330, 4, 1.); float k = step(.72, v.z) * smoothstep(.12, .25, v.y); float t = (.82 + .34 * w.z) * (.84 + .32 * fbm(u, 14, 6)); t = mix(t, .80 + .55 * fract(v.z * 7.), k); return vec2(t, .0025 * smoothstep(0., .4, w.y) + k * .006 * smoothstep(.55, 0., v.x)); }
  if (uL == 6) { float t = 0., h = 0.; for (int i = 0; i < 3; i++) { vec2 q = u; q.x += .010 * (vn(u, 34, 20 + i) - .5); q.y += .010 * (vn(u, 34, 24 + i) - .5); vec3 v = voro(q, 190 - 50 * i, 30 + i, 1.); float b = smoothstep(.55, .05, v.x) * (.6 + .8 * v.z); t += b; h = max(h, b * .02); } return vec2((.42 + .52 * t) * (.8 + .4 * fbm(u, 10, 6)), h); }
  vec3 v = voro(u, 46, 3, .62); float d = smoothstep(.02, .30, v.y), g = vn(u, 300, 5); return vec2(mix(.50 + .2 * g, (.78 + .55 * v.z) * (.86 + .24 * g), d), .022 * sqrt(d) * smoothstep(.75, .1, v.x) + .0008 * g); }
void main() { float e = uPx * .5 / 4. * 1.6; vec2 a = surf(vU), b = surf(vU + vec2(e, 0.)), c = surf(vU + vec2(0., e)); vec2 g = vec2(a.y - b.y, a.y - c.y) / (e * 4.); vec3 n = normalize(vec3(g, 1.)); oC = vec4(clamp(a.x * .5, 0., 1.), n.xy * .5 + .5, clamp(a.y * 30., 0., 1.)); }`;

export function makeDetail(gl, size = 1024, aniso = 8) {
  const rt = new T.WebGLArrayRenderTarget(size, size, 8, { generateMipmaps: true, minFilter: T.LinearMipmapLinearFilter, magFilter: T.LinearFilter, wrapS: T.RepeatWrapping, wrapT: T.RepeatWrapping, depthBuffer: false, anisotropy: aniso });
  const m = new T.RawShaderMaterial({ glslVersion: T.GLSL3, depthTest: false, depthWrite: false, uniforms: { uL: { value: 0 }, uPx: { value: PM / size } }, vertexShader: `in vec3 position; out vec2 vU; void main() { vU = position.xy * .5 + .5; gl_Position = vec4(position.xy, 0., 1.); }`, fragmentShader: FSD });
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3)); const q = new T.Mesh(g, m), s = new T.Scene(), c = new T.Camera(); q.frustumCulled = false; s.add(q); const old = gl.getRenderTarget(), ac = gl.autoClear; gl.autoClear = false;
  for (let i = 0; i < 8; i++) { rt.texture.generateMipmaps = i === 7; m.uniforms.uL.value = i; gl.setRenderTarget(rt, i); gl.render(s, c); } gl.setRenderTarget(old); gl.autoClear = ac; g.dispose(); m.dispose(); return rt.texture;
}
