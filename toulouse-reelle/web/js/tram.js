// トゥールーズの路面電車（アルストム シタディス 302）: 銀色の車体、黒い楕円の前面ガラス、窓の帯、5 両つづき（先頭 7.0 m・中 7.4 m・まん中 3.6 m）
// 横から見た断面: 高さ → 横の半分の幅
const PRO = [[.22, 1.10], [.34, 1.17], [.50, 1.20], [2.30, 1.20], [2.60, 1.17], [2.88, 1.08], [3.08, .92], [3.22, .70], [3.30, .42], [3.33, 0]];
const wid = y => { for (let i = 0; i < PRO.length - 1; i++) if (y <= PRO[i + 1][0]) { const [a, w] = PRO[i], [b, v] = PRO[i + 1]; return w + (v - w) * Math.max(0, (y - a) / (b - a)); } return 0; };
// 先頭の出っぱり: 高さ → 鼻の先の x
const NOSE = [[.22, 3.02], [.34, 3.16], [.50, 3.28], [.70, 3.40], [.88, 3.46], [1.05, 3.47], [1.30, 3.43], [1.60, 3.34], [1.90, 3.21], [2.15, 3.07], [2.38, 2.90], [2.60, 2.70], [2.76, 2.52], [2.90, 2.33], [3.02, 2.12], [3.12, 1.88], [3.20, 1.62], [3.26, 1.34], [3.30, 1.05], [3.33, .70]];
function hull(K, x0, x1, m) { for (const s of [1, -1]) for (let i = 0; i < PRO.length - 1; i++) { const [a, w] = PRO[i], [b, v] = PRO[i + 1], q = [[x0, a, s * w], [x1, a, s * w], [x1, b, s * v], [x0, b, s * v]]; s > 0 ? K.quad(...q, m) : K.quad(q[1], q[0], q[3], q[2], m); } for (const [x, s] of [[x0, -1], [x1, 1]]) K.box(x - s * .04, .24, 0, .06, 2.7, 2.1, 7); }
const bogie = (K, x) => K.box(x, .06, 0, 2.3, .22, 1.9, 2);
const bellows = (K, x) => { K.box(x, .30, 0, .42, 2.72, 2.12, 2); for (const d of [-.14, 0, .14]) K.box(x + d, .27, 0, .05, 2.80, 2.24, 16); };
export const TRAM = Kit => ({
  // 先頭（前 = +x）
  tramA: () => { const K = new Kit(), N = 11, x0 = -3.5, m = 48; const P = (i, k, s) => { const [y, xn] = NOSE[i], W = wid(y), xb = Math.min(1.85, xn - .85), t = k / N * Math.PI / 2; return [xb + (xn - xb) * Math.pow(Math.sin(t), .80), y, s * W * Math.pow(Math.cos(t), .80)]; };
    for (const s of [1, -1]) for (let i = 0; i < NOSE.length - 1; i++) { const side = [[x0, NOSE[i][0], s * wid(NOSE[i][0])], P(i, 0, s), P(i + 1, 0, s), [x0, NOSE[i + 1][0], s * wid(NOSE[i + 1][0])]]; s > 0 ? K.quad(...side, m) : K.quad(side[1], side[0], side[3], side[2], m); for (let k = 0; k < N; k++) { const q = [P(i, k, s), P(i, k + 1, s), P(i + 1, k + 1, s), P(i + 1, k, s)]; s > 0 ? K.quad(...q, m) : K.quad(q[1], q[0], q[3], q[2], m); } }
    K.box(x0 + .04, .24, 0, .06, 2.7, 2.1, 7); bogie(K, -1.0); K.box(-1.2, 3.28, 0, 2.7, .24, 1.45, 16, 0, .04); K.box(2.72, .10, 0, .5, .20, 1.7, 2); return K; },
  // 中の長い車体（両開きの戸が 2 つ）。前後に、じゃばら
  tramB: () => { const K = new Kit(); hull(K, -3.5, 3.5, 49); for (const s of [1, -1]) bellows(K, s * 3.70); K.box(-.2, 3.28, 0, 4.6, .24, 1.45, 16, 0, .03); return K; },
  // まん中の短い車体。屋根にパンタグラフ
  tramC: () => { const K = new Kit(); hull(K, -1.62, 1.62, 50); bogie(K, 0); K.box(0, 3.28, 0, 1.9, .16, 1.3, 16); for (const z of [-.42, .42]) K.rod([-.55, 3.46, z], [.72, 4.60, z * .5], .030, 5, 16).rod([.72, 4.60, z * .5], [-.30, 5.98, z * .8], .020, 5, 16); K.rod([.72, 4.60, -.24], [.72, 4.60, .24], .03, 5, 16).rod([-.30, 6.00, -.78], [-.30, 6.00, .78], .022, 5, 7).rod([-.10, 6.00, -.78], [-.10, 6.00, .78], .022, 5, 7).rod([-.55, 3.46, -.5], [-.55, 3.46, .5], .05, 6, 16); return K; }
});
// 編成: [形, まん中からの位置, 向きを測る幅の半分, 反対向きか]
export const SET = [['tramA', -12.75, 2.3, 1], ['tramB', -5.55, 2.5, 0], ['tramC', 0, 1.2, 0], ['tramB', 5.55, 2.5, 0], ['tramA', 12.75, 2.3, 0]];
export const BASE = { tramA: [7.0, 2.4], tramB: [7.4, 2.4], tramC: [3.4, 2.4] };
// 塗り分け（props.js の PF から呼ぶ）。p: 車体の中の位置、d: x = 1 前照灯 / 0 尾灯
export const TRAMFS = /* glsl */`
void tram(int m, vec3 p, vec3 d, inout vec3 c, inout float g, inout float em) {
  float Y = p.y, X = p.x, Z = abs(p.z), e = .003 + length(vec2(dFdx(Y), dFdy(Y))) + length(vec2(dFdx(X), dFdy(X))) * .7 + length(vec2(dFdx(p.z), dFdy(p.z))) * .7, a, th = min(1., .022 / e); vec3 sil = vec3(.42, .435, .45), blk = vec3(.017, .019, .022); c = sil; g = .72; em = 0.;
  float win = smoothstep(.985, .985 + e, Y) * smoothstep(2.44, 2.44 - e, Y), fr = 0., x0, x1, dx;                              // 窓の帯
  if (Y < 2.62 && Y > .30) {
    if (m == 49) { dx = abs(abs(X) - 1.95); float dr = smoothstep(.70, .70 - e, dx) * smoothstep(.40, .40 + e, Y); win = max(win * smoothstep(3.42, 3.42 - e, abs(X)), dr); fr = max(smoothstep(.030, .030 - e, abs(dx - .66)), smoothstep(.022, .022 - e, dx)) * dr; fr = max(fr, smoothstep(.028, .028 - e, abs(X)) * win); }
    else if (m == 50) { win *= smoothstep(1.52, 1.52 - e, abs(X)); fr = smoothstep(.03, .03 - e, abs(X)) * win; }
    else { dx = abs(X - 1.28); float dr = smoothstep(.44, .44 - e, dx) * smoothstep(.40, .40 + e, Y); win = max(win * smoothstep(-3.40, -3.40 + e, X), dr); fr = smoothstep(.030, .030 - e, abs(dx - .41)) * dr; fr = max(fr, win * max(smoothstep(.03, .03 - e, abs(X + 1.35)), smoothstep(.05, .05 - e, abs(X - 1.80)))); }
  } else win = 0.;
  if (Y < .98 && Y > .42) {                                                                                                     // 下の板の、細い曲線の飾り
    float u = X + (m == 48 ? 20. : m == 49 ? 9. : 0.); a = th * smoothstep(.008 + e, .004, abs(Y - .66 - .13 * sin(u * .85))); c = mix(c, vec3(.05, .09, .42), a); a = th * smoothstep(.008 + e, .004, abs(Y - .70 - .11 * sin(u * .62 + 1.7))); c = mix(c, vec3(.78, .48, .06), a); a = th * smoothstep(.007 + e, .003, abs(Y - .60 - .10 * sin(u * 1.05 + 3.9))); c = mix(c, vec3(.80), a); }
  c = mix(c, vec3(.05), smoothstep(.36, .30, Y)); a = smoothstep(.012, .006, abs(Y - 2.545)) + smoothstep(.010, .004, abs(Y - .42)) * .6; c *= 1. - .6 * min(a, 1.); if (Y > 3.24) { c = vec3(.20); g = .3; }
  if (win > .001) { float n = h21(vec2(floor(X * 1.6), 3.)); c = mix(c, mix(blk, blk * .55, fr), win); g = mix(g, mix(1., .5, fr), win); em = win * (1. - fr) * (17. + 9. * n) * smoothstep(.75, 1.5, Y); }
  if (m == 48 && X > 1.2) {                                                                                                     // 前の顔
    float zb = Y > 1.72 ? .82 - .10 * smoothstep(2.3, 3.2, Y) : .82 * sqrt(max(0., 1. - pow((1.72 - Y) / .80, 2.))), k = smoothstep(zb + e, zb - e, Z), f = smoothstep(1.86, 1.98, X); vec3 q = sil; float gg = .72;
    float sw = smoothstep(zb + .15, zb + .15 + e, Z) * smoothstep(.985, .985 + e, Y) * smoothstep(2.46, 2.46 - e, Y); sw = max(sw, smoothstep(.93, .93 + e, Z) * smoothstep(.44, .44 + e, Y) * smoothstep(1.0, 1.0 - e, Y) * smoothstep(2.35, 2.45, X)); q = mix(q, blk, sw); gg = mix(gg, 1., sw); q = mix(q, blk, k); gg = mix(gg, 1., k); q = mix(q, vec3(.05), smoothstep(.36, .30, Y)); q *= 1. - .5 * smoothstep(.010, .004, abs(Y - .56)) * (1. - k);
    float z = p.z, ld = step(abs(z + .06), .40) * step(abs(Y - 2.70), .085) * step(.45, h21(vec2(floor(z * 42.), floor(Y * 42.)))) * step(.18, h21(vec2(floor(z * 7.), 5.))), t1 = step(abs(z - .50), .085) * step(abs(Y - 2.70), .085); if (X > 2.0) { q = mix(q, vec3(1.2, .42, .05), ld * .8); q = mix(q, vec3(.02, .10, .50), t1); }
    float l = length(vec2(Z - .72, Y - .96)), r = length(vec2(Z - .63, Y - .82)), hl = smoothstep(.085, .075, l), rl = smoothstep(.055, .046, r); q = mix(q, vec3(.30), smoothstep(.105, .095, l) * (1. - hl)); q = mix(q, d.x > .5 ? vec3(.95) : vec3(.50), hl); q = mix(q, vec3(.55, .02, .02), rl); float ee = d.x > .5 ? hl * 5. : rl * 6.;
    float wd = k * smoothstep(1.15, 1.3, Y) * smoothstep(2.58, 2.5, Y); c = mix(c, q, f); g = mix(g, gg, f); em = mix(em, ee + ld * 3. * step(2., X) + wd * 5., f); }
}`;
