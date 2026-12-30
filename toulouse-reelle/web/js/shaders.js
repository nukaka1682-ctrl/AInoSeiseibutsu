// 共通の光の計算（太陽・空・影・もや・色の仕上げ）
export const LIGHT = /* glsl */`
uniform vec3 uSunDir, uSunCol, uSkyUp, uSkyHor, uBounce, uFogCol, uFogSun, uCam; uniform float uExpo, uFogK, uNight, uTime, uHaze;
uniform highp sampler2DShadow uSh0, uSh1, uSh2, uShB; uniform mat4 uShM[3]; uniform vec3 uShT;
float shTap(highp sampler2DShadow s, vec3 p, float r) {
  float a = 0.; a += texture(s, p); a += texture(s, p + vec3(r, r * .4, 0.)); a += texture(s, p + vec3(-r, -r * .4, 0.)); a += texture(s, p + vec3(-r * .4, r, 0.)); a += texture(s, p + vec3(r * .4, -r, 0.)); return a * .2; }
float shadowAt(vec3 w, vec3 n) {
  vec4 q; float b = 1. - clamp(dot(n, uSunDir), 0., 1.);
  q = uShM[0] * vec4(w + n * (uShT.x * (1. + b * 1.5)), 1.); vec3 a = abs(q.xyz - .5);
  if (max(a.x, a.y) < .485 && a.z < .5) { float s = shTap(uSh0, q.xyz, .0011); if (s > 0.) { q = uShM[1] * vec4(w + uSunDir * 2.2, 1.); a = abs(q.xyz - .5); if (max(a.x, a.y) < .49 && a.z < .5) s = min(s, shTap(uSh1, q.xyz, .0007)); } return s; }    // 近くの 1 枚には葉がない（shadow.js）。葉や屋根など 2 m より先の物は、中くらいの 1 枚でやわらかく
  q = uShM[1] * vec4(w + n * (uShT.y * (1. + b * 1.5)), 1.); a = abs(q.xyz - .5); if (max(a.x, a.y) < .49 && a.z < .5) return shTap(uSh1, q.xyz, .0006);
  q = uShM[2] * vec4(w + n * (uShT.z * (1. + b * 1.2)), 1.); a = abs(q.xyz - .5); if (max(a.x, a.y) < .49 && a.z < .5) return shTap(uSh2, q.xyz, .0005);
  return 1.; }
float shadow1(vec3 w) { // 1 点だけの影（葉の厚みを量るのに使う）
  vec4 q = uShM[1] * vec4(w, 1.); vec3 a = abs(q.xyz - .5); if (max(a.x, a.y) < .49 && a.z < .5) return texture(uSh1, q.xyz);
  q = uShM[2] * vec4(w, 1.); a = abs(q.xyz - .5); if (max(a.x, a.y) < .49 && a.z < .5) return texture(uSh2, q.xyz); return 1.; }
float shLeaf(vec3 w) { vec4 q = uShM[1] * vec4(w, 1.); vec3 a = abs(q.xyz - .5); if (max(a.x, a.y) < .49 && a.z < .5) return shTap(uSh1, q.xyz, .0005); return shadowAt(w, uSunDir); }
float sunB(vec3 w) { vec4 q = uShM[2] * vec4(w + uSunDir * 1.6, 1.); vec3 a = abs(q.xyz - .5); return max(a.x, a.y) < .49 && a.z < .5 ? shTap(uShB, q.xyz, .0016) : 1.; }      // 建物の日かげでないか
vec3 under(vec3 w, float s) { return uSunCol * (max(uSunDir.y, 0.) * .085 * max(sunB(w) - s, 0.)) * vec3(1., 1.02, .80); }                                       // 木かげに届く、葉を通った光・葉の間で散った光
vec3 toLin(vec3 c) { return c * (c * (c * .305306011 + .682171111) + .012522878); }
vec3 ambient(vec3 n, float ao) { float u = n.y * .5 + .5; vec3 h = mix(uSkyHor, uSkyUp, clamp(n.y, 0., 1.)); return (h * mix(.5, 1., u) + uBounce * (1. - u) * .9) * ao; }
vec3 fog(vec3 c, vec3 w) { vec3 v = w - uCam; float d = length(v); v /= d; float f = 1. - exp(-pow(d * uFogK, 1.25)); float s = pow(max(dot(v, uSunDir), 0.), 6.); return mix(c, mix(uFogCol, uFogSun, s * .8), f * uHaze); }
vec3 tone(vec3 c) {                                       // 明るい所だけをなだらかに抑える。暗い所の色みは変えない
  c *= uExpo; float p = max(c.r, max(c.g, c.b)); const float s = .72; if (p < s) return c; float d = 1. - s, q = 1. - d * d / (p + d - s); c *= q / p; float g = 1. - 1. / (.18 * (p - q) + 1.); return mix(c, vec3(q), g); }
vec3 toSrgb(vec3 c) { return mix(c * 12.92, 1.055 * pow(max(c, 0.), vec3(1. / 2.4)) - .055, step(.0031308, c)); }
vec4 done(vec3 c, vec3 w) { return vec4(toSrgb(tone(fog(c, w))), 1.); }
float h21(vec2 p) { uvec2 q = uvec2(ivec2(floor(p))) * uvec2(1597334673u, 3812015801u); return float(((q.x ^ q.y) * 1597334673u) >> 8) / 16777216.; }
float vn(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + vec2(1, 1)), f.x), f.y); }
`;
export const LAMP = /* glsl */`uniform sampler2D uAux; uniform vec2 uO;
// uAux: R = 空の見える割合, G = 街灯の明るさ, B = まわりの建物の高さ/5 m
vec4 auxAt(vec3 w) { vec2 t = vec2(w.x - uO.x, -w.z - uO.y) / 125.; return texture(uAux, vec2(t.x, 1. - t.y)); }
`;
