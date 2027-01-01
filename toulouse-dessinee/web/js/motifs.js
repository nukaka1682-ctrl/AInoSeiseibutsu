// 模様: れんが・石・漆喰・瓦・窓・よろい戸・手すりなどを、すべて計算で描く。写真は使わない
// 1 枚目 T0 = 色（a: 1 なら頂点の色で染める、0 なら模様そのものの色。手すりと葉は透けぐあい）、2 枚目 T1 = でこぼこの向き xy・つや・くぼみの暗さ
import * as T from 'three';
export const S = 512, L = 41;
// 模様 1 枚の大きさ [m]（0 = 0〜1 でぴったり）
export const SIZE = [3, 2, 2.4, 2, 2.4, 2, 2, 4, 3, 4, 3, 1.5, 3, 2, 3, 3, 1.5, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 1, 0, 8, 1, 1.5, 3, 0, 0, 0, 0, 0];
let seed = 1; const R = () => { seed = Math.imul(seed ^ seed >>> 15, 2246822519) + 1013904223 | 0; return (seed >>> 0) / 4294967296; };
const H2 = (a, b) => { let h = Math.imul(a | 0, 374761393) + Math.imul(b | 0, 668265263) | 0; h = Math.imul(h ^ h >>> 13, 1274126177); return ((h ^ h >>> 16) >>> 0) / 4294967296; };
// くり返せるむら（f = 1 枚あたりの目の数）
const NT = {}; const noise = (f, k = 0) => NT[f + '_' + k] ||= (() => { const g = new Float32Array(f * f).map((_, i) => H2(i + k * 977, f * 31 + k)), o = new Float32Array(S * S); for (let y = 0; y < S; y++) { const v = y / S * f, j = v | 0, b = v - j, B = b * b * (3 - 2 * b), j1 = (j + 1) % f; for (let x = 0; x < S; x++) { const u = x / S * f, i = u | 0, a = u - i, A = a * a * (3 - 2 * a), i1 = (i + 1) % f; o[y * S + x] = (g[j * f + i] * (1 - A) + g[j * f + i1] * A) * (1 - B) + (g[j1 * f + i] * (1 - A) + g[j1 * f + i1] * A) * B; } } return o; })();
const fbm = (fs, k = 0) => { const o = new Float32Array(S * S); let a = .5, t = 0; for (const f of fs) { const n = noise(f, k); for (let i = 0; i < o.length; i++) o[i] += n[i] * a; t += a; a *= .6; } for (let i = 0; i < o.length; i++) o[i] = o[i] / t; return o; };
const ss = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); }, mix = (a, b, t) => a + (b - a) * t;
// 絵筆: px(x, y 0..1 上向き, i) → [明るさか [r,g,b], 染める度合い, 高さ, つや]
export function paint() {
  const A = new Uint8Array(S * S * 4 * L), B = new Uint8Array(S * S * 4 * L), F1 = fbm([4, 8, 16, 32]), F2 = fbm([16, 32, 64, 128], 3), F3 = noise(256, 5), F4 = fbm([2, 4, 8], 7);
  const lay = (l, f, str = 1, tint = true) => {
    const h = new Float32Array(S * S), q = new Float32Array(S * S * 5); let m = 0, mw = 0;
    for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) { const i = y * S + x, r = f((x + .5) / S, (y + .5) / S, i), c = r[0], k = i * 5; if (typeof c === 'number') q[k] = q[k + 1] = q[k + 2] = c; else { q[k] = c[0]; q[k + 1] = c[1]; q[k + 2] = c[2]; } q[k + 3] = r[1]; h[i] = r[2]; q[k + 4] = r[3] || 0; if (r[1] > .5) { m += Math.pow(Math.max(0, q[k] * .3 + q[k + 1] * .55 + q[k + 2] * .15), 2.2); mw++; } }
    const g = tint && mw ? Math.pow(.42 / (m / mw), 1 / 2.2) : 1, o = l * S * S * 4, Z = (x, y) => h[((y + S) % S) * S + (x + S) % S];
    for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) { const i = y * S + x, k = i * 5, e = o + i * 4, t = q[k + 3] > .5 && tint ? g : 1; for (let c = 0; c < 3; c++) A[e + c] = Math.max(0, Math.min(255, q[k + c] * t * 255)); A[e + 3] = Math.max(0, Math.min(255, q[k + 3] * 255)); const dx = (Z(x + 1, y) - Z(x - 1, y)) * str, dy = (Z(x, y + 1) - Z(x, y - 1)) * str, n = 1 / Math.sqrt(dx * dx + dy * dy + 1), av = (Z(x + 3, y) + Z(x - 3, y) + Z(x, y + 3) + Z(x, y - 3)) / 4; B[e] = 127.5 - dx * n * 127; B[e + 1] = 127.5 - dy * n * 127; B[e + 2] = q[k + 4] * 255; B[e + 3] = Math.max(60, Math.min(255, 255 - Math.max(0, av - h[i]) * str * 130)); }
  };
  const bond = (x, y, nx, ny, off, gx, gy, k = 0, jit = 0) => { const Y = y * ny, j = Math.floor(Y), X = x * nx + (j % 2 ? off : 0) + (jit ? (H2(j, 5 + k) - .5) * jit : 0), i = ((Math.floor(X) % nx) + nx) % nx, u = X - Math.floor(X), v = Y - j; return [Math.min(ss(0, gx, u), ss(0, gx, 1 - u)) * Math.min(ss(0, gy, v), ss(0, gy, 1 - v)), H2(i + k * 71, j), H2(i + 9, j + k * 13), u, v]; };
  // 0 漆喰
  lay(0, (x, y, i) => [.81 + (F1[i] - .5) * .10 + (F3[i] - .5) * .05, 1, F2[i] * .6 + F3[i] * .25], 1.4);
  // 1 れんが: トゥールーズの平たいれんが（長さ 40 cm、厚さ 5 cm、目地 1.5 cm）
  lay(1, (x, y, i) => { const [m, a, b] = bond(x, y, 5, 31, .5, .035, .20, 1, .5), c = .74 + (a - .5) * .13 + (F2[i] - .5) * .12 + (F1[i] - .5) * .08, hot = (b - .5) * .10, mo = .75 + (F2[i] - .5) * .14, t = ss(.25, .8, m); return [[mix(mo, c * (1 + hot * .3), t), mix(mo * 1.08, c * (1 - hot), t), mix(mo * 1.13, c * (1 - hot * 1.5), t)], 1, t * .55 + F2[i] * .3]; }, 1.3);
  // 2 切石
  lay(2, (x, y, i) => { const [m, a] = bond(x, y, 3, 6, .5, .02, .035, 2), c = .78 + (a - .5) * .13 + (F1[i] - .5) * .16; return [mix(.60, c, m), 1, m * .8 + F2[i] * .4]; }, 1.3);
  // 3 なめらかな石・漆喰のふち
  lay(3, (x, y, i) => [.82 + (F1[i] - .5) * .12 + (F3[i] - .5) * .03, 1, F2[i] * .35], .8);
  // 4 丸瓦（上の瓦と下の瓦が交互。20 cm ごと、1 枚 40 cm）
  lay(4, (x, y, i) => { const X = x * 12, u = X - Math.floor(X), Y = y * 6 + H2(Math.floor(X), 3) * .25, j = Math.floor(Y), v = Y - j, a = H2(Math.floor(X), ((j % 6) + 6) % 6), up = u < .62, s = up ? Math.sqrt(Math.max(0, 1 - ((u - .31) / .31) ** 2)) : -.35 * Math.sqrt(Math.max(0, 1 - ((u - .81) / .19) ** 2)), c = .72 + (a - .5) * .22 + (F2[i] - .5) * .20; const moss = ss(.58, .75, F1[i]) * .3; return [[c * (1 - moss), c * (.98 - moss * .8) + (a - .5) * .05, c * (.96 - moss)], 1, s * 1.9 + (1 - v) * .35 + F3[i] * .1]; }, 3.2);
  // 5 スレート
  lay(5, (x, y, i) => { const [m, a, , , v] = bond(x, y, 9, 12, .5, .06, .05, 3); return [(.74 + (a - .5) * .28 + (F2[i] - .5) * .1) * mix(.6, 1, m), 1, m * .5 + (1 - v) * .5, .35]; }, 1.2);
  // 6 亜鉛板
  lay(6, (x, y, i) => { const u = x * 4 % 1, r = ss(.06, .03, Math.abs(u - .5)); return [.78 + (F1[i] - .5) * .2 - r * .05, 1, r * 1.5 + F2[i] * .08, .4]; }, 2);
  // 7 砂利の平らな屋根
  lay(7, (x, y, i) => [.68 + (F3[i] - .5) * .3 + (F4[i] - .5) * .3, 1, F3[i]], 1);
  lay(8, (x, y, i) => { const j = Math.min(ss(0, .006, x % .5), ss(0, .006, y % .5)); return [(.76 + (F1[i] - .5) * .2) * mix(.7, 1, j), 1, F2[i] * .3 + j * .5]; }, 1);
  // 9 車道のアスファルト / 10 歩道のアスファルト（細かく、少し明るい）
  const pat = (x, y, i) => ss(.60, .62, F4[i]) * .05;
  lay(9, (x, y, i) => [.60 + (F3[i] - .5) * .18 + (F1[i] - .5) * .10 - pat(x, y, i) + ss(.495, .5, F4[i]) * ss(.505, .5, F4[i]) * -.10, 1, F3[i] * .9], 1.1);
  lay(10, (x, y, i) => [.68 + (F3[i] - .5) * .22 + (F1[i] - .5) * .16, 1, F3[i] * .6], .8);
  // 11 小さな敷石 / 12 大きな板石 / 13 平らな敷石
  lay(11, (x, y, i) => { const [m, a, b] = bond(x, y, 12, 14, .5, .12, .12, 4, .4), c = .74 + (a - .5) * .15 + (F2[i] - .5) * .12 + (F1[i] - .5) * .08; return [[mix(.54, c * (1 + (b - .5) * .05), m), mix(.525, c, m), mix(.505, c * (1 - (b - .5) * .06), m)], 1, m * .9 + F2[i] * .3]; }, 1.3);
  lay(12, (x, y, i) => { const [m, a] = bond(x, y, 4, 6, .5, .014, .022, 5), c = .78 + (a - .5) * .07 + (F1[i] - .5) * .12 + (F3[i] - .5) * .08; return [mix(.62, c, m), 1, m * .35 + F3[i] * .15, .12]; }, 1.);
  lay(13, (x, y, i) => { const [m, a] = bond(x, y, 7, 11, .5, .025, .04, 6), c = .76 + (a - .5) * .09 + (F2[i] - .5) * .10 + (F1[i] - .5) * .08; return [mix(.61, c, m), 1, m * .35 + F3[i] * .15]; }, 1.);
  lay(14, (x, y, i) => [.72 + (F3[i] - .5) * .26 + (F1[i] - .5) * .26, 1, F3[i] * .7], 1);
  lay(15, (x, y, i) => { const g = .58 + (F3[i] - .5) * .5 + (F1[i] - .5) * .3; return [[g * .96, g * 1.02, g * .72], 1, F3[i] * 1.5]; }, 1.4);
  lay(16, (x, y, i) => { let d = 9, a = 0; const X = x * 12, Y = y * 12; for (let p = -1; p < 2; p++) for (let q = -1; q < 2; q++) { const I = Math.floor(X) + p, J = Math.floor(Y) + q, h = H2((I + 12) % 12, (J + 12) % 12), k = H2((J + 12) % 12, (I + 12) % 12 + 50), e = Math.hypot(X - I - .25 - h * .5, Y - J - .25 - k * .5); if (e < d) { d = e; a = h; } } const m = ss(.62, .2, d); return [mix(.42, .62 + a * .3, m), 1, m * 1.5]; }, 2);
  lay(17, (x, y, i) => { const g = F2[(Math.floor(y * S) * S + Math.floor(x * 90 % 1 * 8 + x * 40) % S) % (S * S)]; return [.78 + (g - .5) * .22, 1, g * .3, .1]; }, .8);
  // 18 よろい戸: 斜めの羽根板。0〜1 で 1 枚
  const fr = (x, y, a, b) => Math.min(x, 1 - x) < a || Math.min(y, 1 - y) < b;
  lay(18, (x, y, i) => { if (fr(x, y, .10, .035) || Math.abs(y - .5) < .025) return [.84 + (F2[i] - .5) * .08, 1, 1.2, .12]; const v = y * 34 % 1; return [mix(.42, .86, ss(0, .55, v)) + (F2[i] - .5) * .06, 1, v * .9, .1]; }, 2.2);
  // 19・20 フランス窓: 両開き。a = 0（窓枠の色だけ頂点の色で染める）
  const glass = (x, y, i, k) => { const cur = k && ss(.62, .58, Math.abs(Math.sin(x * 46 + F4[i] * 3)) * .2 + (x % .5 < .25 ? x % .5 : .5 - x % .5) * 2.4), b = .10 + .07 * y; return [mix(b, .46, cur * .55), mix(b * 1.05, .45, cur * .55), mix(b * 1.15, .42, cur * .55)]; };
  const win = (l, rows, imp, cur = 0) => lay(l, (x, y, i) => { const X = x < .5 ? x * 2 : (1 - x) * 2; let f = X < .12 || X > .90 || y < .055 || y > .97, h = f ? 1 : 0; if (X > .965) h = 1.5; if (X > .992) h = .7; const top = imp ? .74 : .97; if (imp && Math.abs(y - .74) < .022) { f = true; h = 1.3; } for (let r = 1; r < rows; r++) if (Math.abs(y - .05 - (top - .05) * r / rows) < .009 && X > .1) { f = true; h = .8; } if (f) return [.86 + (F2[i] - .5) * .08, 1, h, .12]; const g = glass(x, y, i, cur); return [g, 0, 0, 1]; }, 3, true);
  win(19, 3, false, 1); win(20, 3, true); win(36, 1, false, 1); win(37, 1, true); win(38, 2, false); win(39, 4, false);
  // 35 明るい色に塗られた、または古びたれんが: 目地はほとんど見えない
  lay(35, (x, y, i) => { const [m, a, b] = bond(x, y, 5, 31, .5, .035, .20, 1, .5), c = .78 + (a - .5) * .055 + (F2[i] - .5) * .08 + (F1[i] - .5) * .09, t = ss(.25, .8, m), mo = c * .95; return [[mix(mo, c, t), mix(mo, c, t), mix(mo, c * (1 - (b - .5) * .05), t)], 1, t * .22 + F2[i] * .3]; }, 1.2);
  // 21 新しい建物の窓: 細い枠の引き戸・開き戸。うすいカーテン
  lay(21, (x, y, i) => { const X = x * 2 % 1, f = fr(x, y, .035, .03) || fr(X, y, .045, .05); if (f) return [.84 + (F2[i] - .5) * .05, 1, 1, .25]; const g = .11 + .06 * y, k = ss(.34, .30, X + Math.sin(x * 60) * .01) * (x < .5 ? 1 : 0) * .45; return [[mix(g, .5, k), mix(g * 1.08, .5, k), mix(g * 1.18, .48, k)], 0, 0, 1 - k * .6]; }, 2.5);
  // 22 店の窓: 暗い店の中、下に並ぶ品物、ところどころのポスター、小さな明かり
  lay(22, (x, y, i) => { const u = Math.floor(x * 11), q = H2(u, 3), w = Math.abs((x * 11 % 1) - .5), u2 = Math.floor(x * 7 + .5), q2 = H2(u2, 9); let c = .075 + .07 * F1[i] + .05 * ss(.5, 1, y), k = [c * 1.06, c, c * .92]; if (y > .30 && y < .52 + .2 * q2 && Math.abs((x * 7 + .5) % 1 - .5) < .20 + .2 * q2) { c = .11 + .10 * q2; k = [c * (1 + .25 * (q - .5)), c, c * (1 - .3 * (q - .5))]; } if (y < .10 + q * .24 && w < .28 + .2 * H2(u, 8)) { c = (.16 + .34 * H2(u, 12)) * (.85 + .3 * F2[i]); k = [c * (.85 + .4 * H2(u, 14)), c * .96, c * (.75 + .5 * H2(u, 15))]; } if (y < .07) k = [.20, .19, .17]; for (const [px, py, pw, ph, r, g, b] of [[.19, .44, .055, .15, .62, .60, .55], [.68, .56, .07, .10, .56, .36, .28], [.90, .40, .045, .13, .42, .50, .55]]) if (Math.abs(x - px) < pw && Math.abs(y - py) < ph) { const e = .9 + .2 * (F2[i] - .5) - (Math.floor(y * 60) % 3 ? 0 : .12); k = [r * e, g * e, b * e]; } const l = ss(.028, .008, Math.hypot(((x * 5 + .2) % 1 - .5) / 5, (y - .93) * 1.6)) * .55; return [k.map(v => Math.min(1, v + l)), .40, 0, .85]; }, 0, false);
  // 23 玄関の扉（鏡板） / 24 大きな門
  const door = (l, two) => lay(l, (x, y, i) => { const X = two ? (x < .5 ? x * 2 : (x - .5) * 2) : x; let h = 1; if (two && Math.abs(x - .5) < .008 || X < .03 || X > .97) h = .2; const pan = (x0, x1, y0, y1) => { const d = Math.min(X - x0, x1 - X, (y - y0) * 2, (y1 - y) * 2); return d > 0 ? d : -1; }; const im = y > .80; if (im) { const d = pan(.08, .92, .83, .97); if (d > 0) return [[.13, .14, .16], 0, 0, 1]; } else for (const [a, b, c, e] of [[.14, .86, .06, .30], [.14, .86, .36, .76]]) { const d = pan(a, b, c, e); if (d > 0) h = d < .04 ? .35 + d * 8 : d < .10 ? .68 : 1.05; } const k = Math.hypot((X - .12) * (two ? 2.4 : 1.1), (y - .40) * 2.4); if (k < .025) return [[.62, .52, .28], 0, 1.6, .8]; return [.74 + (F2[i] - .5) * .10 + (h - 1) * .12, 1, h, .22]; }, 2.6);
  door(23, false); door(24, true);
  lay(25, (x, y, i) => { const v = y * 30 % 1; return [.70 + .22 * Math.sin(v * 3.14), 1, Math.sin(v * 3.14), .2]; }, 1.5);
  // 26・27 鉄の手すり（透ける）: 1 m × 高さ 1 m
  lay(26, (x, y) => { const u = x * 9 % 1, b = Math.abs(u - .5) < .085 && y < .97, r = y > .95 || y < .035 || Math.abs(y - .84) < .014, o = Math.abs(Math.hypot(x * 9 % 1 - .5, (y - .895) * 9) - .36) < .10; return [.8, b || r || o ? 1 : 0, 1, .2]; }, 0, false);
  lay(27, (x, y) => { const u = x * 4 % 1, X = (u - .5) * .25, Y = y - .46, r = Math.hypot(X, Y), a = Math.atan2(Y, X); let on = y > .95 || y < .035 || Math.abs(y - .86) < .012 || Math.abs(y - .08) < .010 || u < .06 || u > .94; for (const [cx, cy, R0] of [[.055, .22, .05], [-.055, .22, .05], [.055, -.22, .05], [-.055, -.22, .05], [0, 0, .075]]) { const d = Math.hypot(X - cx, Y - cy), t = (Math.atan2(Y - cy, X - cx) + Math.PI) / 6.2832; if (Math.abs(d - R0) < .009 || Math.abs(d - R0 * (.35 + .5 * t)) < .008) on = true; } if (Math.abs(X) < .010 && Math.abs(Y) < .40) on = true; if (Math.abs((y * 1 + .5) % 1 - .5) < 0) on = true; const s = Math.hypot((u - .5) * .25, (y - .905)); if (Math.abs(s - .032) < .009) on = true; return [.8, on ? 1 : 0, 1, .2]; }, 0, false);
  lay(28, (x, y, i) => [.8 + (F2[i] - .5) * .05, 1, 0, .35], 0);
  // 29 葉の房（透ける）: まん中から出る小枝にそって葉が付き、外がわはまばら。奥の葉は暗い / 40 = 小さい葉の木
  const houppe = (l, nt, N, le, fond) => {
    const a = new Float32Array(S * S), b = new Float32Array(S * S), c = new Float32Array(S * S);
    const f = (cx, cy, an, l, br) => { const w = l * .58, co = Math.cos(an), si = Math.sin(an), jau = R(); for (let y = Math.max(0, (cy - l) * S | 0); y < Math.min(S, (cy + l) * S); y++) for (let x = Math.max(0, (cx - l) * S | 0); x < Math.min(S, (cx + l) * S); x++) { const X = x / S - cx, Y = y / S - cy, u = (X * co + Y * si) / l, v = (-X * si + Y * co) / w; if (Math.abs(v) < (1 - u * u) * (.78 + .22 * Math.cos(u * 9))) { const k = y * S + x; a[k] = 1; c[k] = jau; b[k] = br * (Math.abs(v) < .06 ? 1.1 : 1) * (.93 + .09 * v); } } };
    for (let k = 0; k < fond; k++) { const q = Math.sqrt(R()) * .30, t = R() * 6.283; f(.5 + Math.cos(t) * q, .5 + Math.sin(t) * q, R() * 6.283, le * (.8 + .4 * R()), .44 + .20 * R()); }
    for (let t = 0; t < nt; t++) { const a0 = (t + R() * .8) / nt * 6.283, Lt = .22 + R() * .22, be = (R() - .5) * 1.6; for (let k = 0; k < N; k++) { const s = (k + R()) / N, an = a0 + be * s, x = .5 + Math.cos(a0 + be * s * .5) * Lt * s, y = .5 + Math.sin(a0 + be * s * .5) * Lt * s, sd = k & 1 ? 1 : -1; f(x + Math.cos(an + sd * 1.1) * le * .9, y + Math.sin(an + sd * 1.1) * le * .9, an + sd * (.5 + .7 * R()), le * (.75 + .45 * R()), .62 + .38 * R()); } }
    for (let i = 0; i < b.length; i++) if (!a[i]) { b[i] = .74; c[i] = .5; } lay(l, (x, y, i) => [[b[i] * (.90 + .12 * c[i]), b[i], b[i] * (.94 - .20 * c[i])], a[i], b[i], .15], .8, false);
  };
  houppe(29, 11, 11, .056, 46); houppe(40, 15, 17, .034, 120);
  // 30 プラタナスの幹（まだら）
  lay(30, (x, y, i) => { const k = ss(.48, .52, F1[i]), k2 = ss(.60, .63, F4[i]); return [[mix(.60, .80, k) - k2 * .13, mix(.575, .775, k) - k2 * .125, mix(.52, .70, k) - k2 * .12], 1, k * .6 + F2[i] * .4]; }, 1.2);
  // 31 看板の板（文字なし）
  lay(31, (x, y, i) => { const v = y * 8 % 1; return [.80 + (F2[i] - .5) * .04 - (v < .06 || v > .94 ? .2 : 0), 1, .5, .18]; }, .8);
  lay(32, (x, y, i) => [[.5, .5, .5], 1, F1[i] * 1.6 + F2[i] * .8], 2.2);
  lay(33, (x, y, i) => [.80 + (F3[i] - .5) * .26 + (F1[i] - .5) * .1, 1, F3[i] * .4], .8);
  // 34 れんがの薄い段と、川の丸石の段を交互に積んだ壁（トゥールーズの昔ながらの積み方）
  lay(34, (x, y, i) => {
    const Y = y * 8, j = Math.floor(Y), v = Y - j;
    if (v < .36) { const X = x * 5 + (j % 2 ? .5 : 0) + (H2(j, 41) - .5) * .3, a = ((Math.floor(X) % 5) + 5) % 5, u = X - Math.floor(X), m = Math.min(ss(0, .035, u), ss(0, .035, 1 - u)) * Math.min(ss(0, .07, v), ss(0, .07, .36 - v)), k = .86 + H2(a + 3, j) * .26 + (F2[i] - .5) * .16; return [[mix(.70, .74 * k, m), mix(.62, .46 * k, m), mix(.52, .36 * k, m)], 0, m * 1.5 + F2[i] * .2, .05]; }
    const w = (v - .36) / .64, n = 15, X = x * n + H2(j, 7) * 1.0, a0 = Math.floor(X); let d = 9, id = 0;
    for (let k = -1; k <= 1; k++) { const a = a0 + k, h = H2(((a % n) + n) % n, j + 20), g = H2(((a % n) + n) % n + 50, j), dx = (X - a - .5 - (h - .5) * .3) / (.50 + g * .10), dy = (w - .5 - (g - .5) * .12) / (.44 + h * .07), q = Math.hypot(dx, dy); if (q < d) { d = q; id = h; } }
    const m = ss(1, .78, d), z = Math.sqrt(Math.max(0, 1 - Math.min(1, d * d))), c = .40 + id * .30 + (F2[i] - .5) * .16, t = id * 7 % 1; return [[mix(.70, c * (1.02 + t * .08), m), mix(.63, c * .98, m), mix(.53, c * (.90 - t * .10), m)], 0, m * (1.2 + z * 2.2), .08];
  }, 1.1);
  return [A, B];
}
export function motifs(gl, px) {
  const mk = (d, srgb) => { const t = new T.DataArrayTexture(d, S, S, L); t.format = T.RGBAFormat; t.type = T.UnsignedByteType; t.colorSpace = srgb ? T.SRGBColorSpace : T.NoColorSpace; t.wrapS = t.wrapT = T.RepeatWrapping; t.minFilter = T.LinearMipmapLinearFilter; t.magFilter = T.LinearFilter; t.generateMipmaps = true; t.anisotropy = Math.min(4, gl.capabilities.getMaxAnisotropy()); t.needsUpdate = true; return t; }; return [mk(px[0], true), mk(px[1], false)];
}
