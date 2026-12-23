// 近代の橋・運河や線路を越える橋の橋面（bridges.js の buildBridges から）。石のアーチ橋・歩道橋・高速道路は bridges.js の writeDeck。
//
// 写真帖で確かめた形:
// - ガロンヌ川の近代の橋（O10-186・O09-098・O08-020 Pont Garigliano・Pont Pierre de Coubertin、M10-203・M10-209 Pont Saint-Michel）:
//   アスファルトの車道の両側に、約 17 cm 高い淡いベージュのコンクリートの歩道。車道の縁は明るい縁石で、そのすぐ内側に黒い排水の蓋が並ぶ。
//   橋の縁は黒に近い緑の鉄の手すり（柱・平たい笠木・縦の格子、高さ約 1.05 m）
// - 運河・線路を越える橋（J12-185 Pont Gabriel Péri、J13-026 Avenue de la Gloire、L13-013 Avenue Jean Rieux、K13-210 Rue de l'Aqueduc）:
//   街の歩道と同じえんじ色のアスファルトの一段高い歩道と、縦の格子の鉄の手すり（Jean Rieux は白い横の管）
// - スタジアムの島へ下りる坂（利用者の写真 NCM_0130）: コンクリートの縁の上に青灰色の鉄の手すり
// 何本かの way に分かれた橋（Pont Saint-Michel は南の車道・トラムの線路・北の車道・歩道。Pont des Minimes など）も 1 枚の橋面にする:
// 親の way の線に沿った横断面（station）ごとに、車道の way の位置から車道の帯を決め、残りを歩道かトラムの帯（車道よりわずかに高い、
// 同じ淡いコンクリートにレール）にする。way ごとに橋面を描くと、あいだに水が見え、トラムの線路もなかった
import * as THREE from 'three';
import { CAR_ROADS } from './parse.js';
import { offsets, roadStyle } from './ground.js';
import { polyFrame } from './bridges.js';
import { hash01 } from '../geo.js';
import { CELL, CELLS } from './markings.js';

const c3 = (hex, k = 1) => {
  const c = new THREE.Color(hex);
  return [c.r * k, c.g * k, c.b * k];
};
export const ROAD_Y = 0.08; // 車道の面（橋の縦断面から。terrain.js の DECK_TOP と同じ）
export const DECK_LIFT = { lane: 0, tram: 0.05, walk: 0.17, cycle: 0.1 }; // 車道の面からの高さ（歩道・トラムの帯・自転車の帯。橋ごとの値は spandata.js の lift）
export const KERB = 0.28; // 縁石の幅
const GAP = 0.6; // これより狭い車道どうしのすき間はつなぐ
const OVER = 8; // 途中で終わる way を延ばして数える長さ（m）
const STEP = 4; // 横断面の間隔（m）
const EDGE = 0.5; // 橋の縁に必ず残す歩道（m）
const TRAM_HALF = 1.7; // トラムの帯の半幅（線路の中心から）
const GAUGE = 0.72; // レールの位置（線路の中心から）
const FLAT_UV = [0.5, 0.5];
const UP = [0, 1, 0];
const WIRE_Y = 5.8;

// 橋面の車道になる way（アスファルトの車の通る道）
export const isLane = (r) => CAR_ROADS.has(r.type) && roadStyle(r).tex === 'asphalt';

// 橋のまとまり group（bridgeGroups の親の値 { members, extL, extR }）の橋面の割り付け。trams: 橋の上のトラムの線 [{ pts }…]。
// 横の位置 t は親の線の左（offsets の L 側）が正。車道の way がなければ null。
// 返り値: { S: 横断面の位置（始点からの距離）, pairs: 横断面のあいだごとの帯 [{ type: 'lane' | 'walk' | 'tram', a0, b0, a1, b1, m, rails }…]
//   （右から左へ。a は右の縁・b は左の縁、0・1 は前後の横断面）, at(s, t): 点, liftAt(s, t): 車道の面からの高さ, side(p) }
export function deckPlan(root, group, trams = []) {
  const lanes = (group.members || [root]).filter(isLane), { extL, extR } = group, spec = root.span?.spec, lift = { ...DECK_LIFT, ...spec?.lift };
  if (!lanes.length || root.pts.length < 2) return null;
  const pts = root.pts, fr = polyFrame(pts), L = fr.length;
  if (!(L > 1)) return null;
  const O = offsets(pts, 1).L, M = pts.map((p, i) => [O[i][0] - p[0], O[i][1] - p[1]]);
  const at = (s, t) => {
    const [i, f] = fr.locate(s), g = 1 - f;
    return [(pts[i][0] + M[i][0] * t) * g + (pts[i + 1][0] + M[i + 1][0] * t) * f, (pts[i][1] + M[i][1] * t) * g + (pts[i + 1][1] + M[i + 1][1] * t) * f];
  };
  // 線 line が横断面 s を横切る位置 t（線の両端は over m まで延ばす。横切らなければ null）
  const cross = (line, s, over) => {
    const o = at(s, 0), q = at(s, 1), dx = q[0] - o[0], dz = q[1] - o[1];
    let best = null;
    for (let i = 0; i + 1 < line.length; i++) {
      const [ax, az] = line[i], ex = line[i + 1][0] - ax, ez = line[i + 1][1] - az, det = dx * ez - dz * ex, len = Math.hypot(ex, ez) || 1;
      if (Math.abs(det) < 1e-9 * len) continue;
      const rx = ax - o[0], rz = az - o[1], t = (rx * ez - rz * ex) / det, k = (rx * dz - rz * dx) / det;
      if (k < (i === 0 ? -over / len : -1e-9) || k > (i === line.length - 2 ? 1 + over / len : 1 + 1e-9)) continue;
      if (best == null || Math.abs(t) < Math.abs(best)) best = t;
    }
    return best;
  };
  const S = [0];
  for (const s of [...fr.cum, ...Array.from({ length: Math.floor(L / STEP) }, (_, i) => (i + 1) * STEP)].sort((a, b) => a - b)) if (s > S[S.length - 1] + 0.05 && s < L - 0.05) S.push(s);
  S.push(L);
  const T = lanes.map((m) => S.map((s) => (m === root ? 0 : cross(m.pts, s, OVER))));
  const R = trams.map((r) => S.map((s) => cross(r.pts, s, 3))).filter((r) => r.some((t) => t != null && t > -extR && t < extL));
  const lo = -extR + EDGE, hi = extL - EDGE, pairs = [];
  for (let k = 0; k + 1 < S.length; k++) {
    const cars = [];
    lanes.map((m, j) => ({ m, p: T[j][k], q: T[j][k + 1], h: m.width / 2 }))
      .filter((r) => r.p != null && r.q != null)
      .map(({ m, p, q, h }) => ({ type: 'lane', m, a0: Math.max(lo, p - h), b0: Math.min(hi, p + h), a1: Math.max(lo, q - h), b1: Math.min(hi, q + h) }))
      .filter((r) => r.b0 - r.a0 > 0.3 && r.b1 - r.a1 > 0.3)
      .sort((p, q) => p.a0 + p.a1 - q.a0 - q.a1)
      .forEach((r) => {
        const c = cars[cars.length - 1];
        if (!c || (r.a0 + r.a1 - c.b0 - c.b1) / 2 >= GAP) return cars.push({ ...r });
        c.b0 = Math.max(c.b0, r.b0);
        c.b1 = Math.max(c.b1, r.b1);
        c.a0 = Math.min(c.a0, r.a0);
        c.a1 = Math.min(c.a1, r.a1);
        if (r.m.width > c.m.width) c.m = r.m;
      });
    const rails = R.map((r) => [r[k], r[k + 1]]).filter(([p, q]) => p != null && q != null).sort((p, q) => p[0] - q[0]);
    const strips = [], add = (type, a0, b0, a1, b1, on) => {
      if ((b0 - a0 + b1 - a1) / 2 > 0.04) strips.push({ type, a0, b0, a1, b1, ...(on && { rails: on }) });
    };
    let a0 = -extR, a1 = -extR;
    for (let i = 0; i <= cars.length; i++) {
      const c = cars[i], b0 = c ? c.a0 : extL, b1 = c ? c.a1 : extL;
      const on = rails.filter(([p, q]) => p > a0 - 0.3 && p < b0 + 0.3 && q > a1 - 0.3 && q < b1 + 0.3);
      if (!on.length) add('walk', a0, b0, a1, b1);
      else if (i > 0 && c) add('tram', a0, b0, a1, b1, on); // 車道のあいだは全部がトラムの帯
      else {
        // 橋の縁の側にトラム: 線路のまわりだけ帯にし、残りは歩道（車道までの残りが狭ければ車道の縁まで）
        let p0 = Math.max(a0, on[0][0] - TRAM_HALF), p1 = Math.max(a1, on[0][1] - TRAM_HALF);
        let q0 = Math.min(b0, on[on.length - 1][0] + TRAM_HALF), q1 = Math.min(b1, on[on.length - 1][1] + TRAM_HALF);
        if (i > 0 && Math.max(p0 - a0, p1 - a1) < 0.8) [p0, p1] = [a0, a1];
        if (c && Math.max(b0 - q0, b1 - q1) < 0.8) [q0, q1] = [b0, b1];
        add('walk', a0, p0, a1, p1);
        add('tram', p0, q0, p1, q1, on);
        add('walk', q0, b0, q1, b1);
      }
      if (c) {
        strips.push(c);
        [a0, a1] = [c.b0, c.b1];
      }
    }
    // 縁の歩道の内側の、一段低い自転車の帯（Pont des Catalans。縁から cycle m が歩道）
    if (spec?.cycle) {
      const c = spec.cycle, first = strips[0], last = strips[strips.length - 1];
      if (last.type === 'walk' && Math.min(last.b0 - last.a0, last.b1 - last.a1) > c + 0.8) {
        strips.push({ ...last, a0: last.b0 - c, a1: last.b1 - c });
        Object.assign(last, { type: 'cycle', b0: last.b0 - c, b1: last.b1 - c });
      }
      if (first.type === 'walk' && Math.min(first.b0 - first.a0, first.b1 - first.a1) > c + 0.8) {
        strips.unshift({ ...first, b0: first.a0 + c, b1: first.a1 + c });
        Object.assign(first, { type: 'cycle', a0: first.a0 + c, a1: first.a1 + c });
      }
    }
    pairs.push(strips);
  }
  const liftAt = (s, t) => {
    let i = 0, j = S.length - 2;
    while (i < j) {
      const k = (i + j + 1) >> 1;
      if (S[k] <= s) i = k;
      else j = k - 1;
    }
    const f = Math.min(1, Math.max(0, (s - S[i]) / (S[i + 1] - S[i]))), u = Math.min(extL - 1e-3, Math.max(-extR + 1e-3, t));
    for (const q of pairs[i]) if (u >= q.a0 + (q.a1 - q.a0) * f && u <= q.b0 + (q.b1 - q.b0) * f) return lift[q.type];
    return 0;
  };
  // 線 line のうち、親の橋の始まり・終わりの横断面より外にはみ出す部分（way ごとの橋面のまま描く）
  const outside = (line) => {
    const out = [], n = pts.length - 1;
    for (const [p, q] of [[pts[0], pts[1]], [pts[n], pts[n - 1]]]) {
      const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, ux = (p[0] - q[0]) / l, uz = (p[1] - q[1]) / l, d = ([x, z]) => (x - p[0]) * ux + (z - p[1]) * uz;
      let cur = [];
      const flush = () => {
        if (cur.length > 1 && cur.slice(1).reduce((s, c, i) => s + Math.hypot(c[0] - cur[i][0], c[1] - cur[i][1]), 0) > 0.6) out.push(cur);
        cur = [];
      };
      line.forEach((c, i) => {
        const dc = d(c);
        if (i) {
          const b = line[i - 1], db = d(b);
          if (db > 0 !== dc > 0) {
            const t = db / (db - dc), m = [b[0] + (c[0] - b[0]) * t, b[1] + (c[1] - b[1]) * t];
            if (dc > 0) cur = [m];
            else {
              cur.push(m);
              flush();
            }
          }
        }
        if (dc > 0) cur.push(c);
      });
      flush();
    }
    // 橋から遠く離れた続き（別の橋の区間）は数えない
    return out.filter((l) => l.some((p) => [pts[0], pts[n]].some((e) => Math.hypot(p[0] - e[0], p[1] - e[1]) < extL + extR + 2)));
  };
  return { root, S, pairs, at, liftAt, lift, outside, length: L, extL, extR };
}

// ---------------------------------------------------------------- 橋の見え方
// rail: 縁の手すり（dark: 黒に近い緑の縦の格子、green: 淡い緑の縦の格子、white: 白い横の管 3 本、concrete: コンクリートの縁の上に
// 青灰色の手すり、brick: 低いレンガの塀、teal: 青緑の飾りのある手すり、rosette: 丸い飾りの並ぶ鋳鉄の手すり）。
// inner: 歩道の内側（車道との境）の手すり。pave: 歩道（pale: 淡いベージュのコンクリート、red: えんじ色のアスファルト、grey: 灰色）
// cornice: 縁の側面の下端（橋面の縦断面から。測った橋の本体は spans.js）
// lamps: 両側の街灯（ガロンヌ川の近代の橋）
const LOOKS = [
  { name: /^Pont (Garigliano|Pierre de Coubertin|de la Croix[- ]de[- ]Pierre)$/i, rail: 'dark', pave: 'pale', lamps: true }, // O10-184〜186・O09-083・O08-020・O08-090
  { name: /^Pont Saint[- ]Michel$/i, rail: 'dark', pave: 'pale', cornice: -0.55 }, // M10-203・M10-209（灯りは真ん中の架線柱）
  { name: /^Pont Saint[- ]Pierre$/i, rail: 'teal', inner: 'tealbars', pave: 'pale', cornice: 0.4, mural: true }, // K09-092〜122・NCM_0105
  { name: /^Pont des Catalans$/i, rail: 'rosette', pave: 'red', cornice: -0.42, edge: '#d9dcda' }, // K08-168〜206・NCM_0103（街灯は spans.js）
  { name: /^All[ée]e (Michel Viala|Jacques Lacassagne|Fernand Jourdant)$/i, rail: 'concrete', pave: 'grey' }, // NCM_0130・O09-055
  { name: /^Avenue Jean Rieux$/i, rail: 'white', pave: 'red' }, // L13-012・013
  { name: /^Pont Gabriel P[ée]ri$/i, rail: 'green', pave: 'red' }, // J12-184・185
  { name: /^Pont du B[ée]arnais$/i, rail: 'green', pave: 'red' }, // I08-222
  { name: /^Boulevard Mar[ée]chal Leclerc$/i, rail: 'brick', pave: 'grey' }, // J08-323（Canal de Brienne の上の低いレンガの塀）
  { name: /^Rue de l'Aqueduc$/i, rail: 'dark', pave: 'grey' }, // K13-210・211
];
export function deckLook(road, kind) {
  const l = LOOKS.find((q) => q.name.test(road.name || ''));
  return l || (kind === 'land' ? { rail: 'dark', pave: 'red' } : { rail: 'dark', pave: 'pale' });
}

const PAVE = { pale: [1.9, 1.74, 1.5], red: c3('#e2b6a0'), grey: c3('#e6e2dc', 1.05), cycle: c3('#d9c3b0', 1.12) };
export const CURB_TOP = [2.35, 2.25, 2.05], CURB_FACE = [1.25, 1.2, 1.1];
const PLATFORM = [1.72, 1.57, 1.36], RAIL = [0.16, 0.165, 0.175], DRAIN = [0.035, 0.035, 0.036];
const IRON = { dark: c3('#2c3835'), green: c3('#8fa295'), white: c3('#e4e2da'), grey: c3('#56697c', 1.16), teal: c3('#79b3a9'), tealbars: c3('#72ada3'), pale: c3('#bdb6a8', 1.1), rosette: c3('#5f8271') };
const CONCRETE = c3('#b7b3ab', 1.16), BRICK = c3('#b0785a', 1.16), COPING = c3('#cdc3b2', 1.16), MAST = c3('#7f8783'), WIRE = c3('#2a2c2e');

// 歩道の色と、橋の縁（側面・低い縁・手すり）の形: lip 縁の高さ、edge 側面の色、cap 上の色、flat レンガの模様なし
export const paveColor = (look, type = 'walk') => PAVE[type === 'cycle' ? 'cycle' : look.pave];
export const edgeLook = (look) => {
  const brick = look.rail === 'brick';
  return { lip: { concrete: 0.2, brick: 0.75, white: 0.1 }[look.rail] ?? 0.06, edge: look.edge ? c3(look.edge, 1.16) : brick ? BRICK : CONCRETE, cap: brick ? COPING : CONCRETE, flat: !brick };
};
// 帯（deckPlan の pairs の 1 つ）の面・縁石・レールを塗る。quad(w, a0, b0, a1, b1, y, 色): 横 a〜b の上の面、
// face(w, t0, t1, y0, y1, sg, 色): 横 t の縦の面（sg +1 = 左を向く）。h: 色のむら（0〜1）
export function paintStrips(strips, lift, look, { deck, pave }, { quad, face }, h = 0.5) {
  const tone = (c) => c.map((v) => v * (0.95 + h * 0.1));
  strips.forEach((q, i) => {
    const y = ROAD_Y + lift[q.type], low = (o) => o && lift[o.type] < lift[q.type];
    if (q.type === 'lane') return quad(deck, q.a0, q.b0, q.a1, q.b1, y, roadStyle(q.m).color);
    const ra = low(strips[i - 1]) ? KERB : 0, rb = low(strips[i + 1]) ? KERB : 0;
    if (ra) face(pave, q.a0, q.a1, ROAD_Y + lift[strips[i - 1].type] - 0.02, y, -1, CURB_FACE);
    if (rb) face(pave, q.b0, q.b1, ROAD_Y + lift[strips[i + 1].type] - 0.02, y, 1, CURB_FACE);
    if (Math.min(q.b0 - q.a0, q.b1 - q.a1) < ra + rb + 0.15) return quad(pave, q.a0, q.b0, q.a1, q.b1, y, CURB_TOP);
    if (ra) quad(pave, q.a0, q.a0 + ra, q.a1, q.a1 + ra, y, CURB_TOP);
    if (rb) quad(pave, q.b0 - rb, q.b0, q.b1 - rb, q.b1, y, CURB_TOP);
    let p0 = q.a0 + ra, p1 = q.a1 + ra;
    const e0 = q.b0 - rb, e1 = q.b1 - rb;
    if (q.type !== 'tram') return quad(pave, p0, e0, p1, e1, y, tone(paveColor(look, q.type)));
    // レールの所で帯を切る（重ねて描くと遠くでちらつく）
    for (const [r0, r1] of q.rails.flatMap(([a, b]) => [[a - GAUGE, b - GAUGE], [a + GAUGE, b + GAUGE]]).sort((a, b) => a[0] - b[0])) {
      if (r0 - 0.045 < p0 || r0 + 0.045 > e0 || r1 - 0.045 < p1 || r1 + 0.045 > e1) continue;
      quad(pave, p0, r0 - 0.045, p1, r1 - 0.045, y, tone(PLATFORM));
      quad(pave, r0 - 0.045, r0 + 0.045, r1 - 0.045, r1 + 0.045, y, RAIL);
      [p0, p1] = [r0 + 0.045, r1 + 0.045];
    }
    quad(pave, p0, e0, p1, e1, y, tone(PLATFORM));
  });
}

// 橋面を書く。w: { deck（車道のアスファルト）, pave（歩道・縁石・トラムの帯）, body（手すり・縁・柱）, marks（排水の蓋） }。
// look: deckLook の値。open(x, z, s): その点の外にほかの橋面が続くか（続けば縁を立てない。s: 橋の始点からの距離）。
// skip: 描かない横断面のあいだの番号（橋どうしの重なる所。deckpatch.js が 1 枚の面にする）
export function writePlannedDeck({ deck, pave, body, marks }, plan, look, { cornice = -0.9, open = () => false, skip = null } = {}) {
  const { S, pairs, at, extL, extR, lift } = plan;
  const uv = (p) => [p[0] / 4, -p[2] / 4];
  const quad = (w, k, a0, b0, a1, b1, y, color) => {
    const A = at(S[k], a0), B = at(S[k], b0), C = at(S[k + 1], b1), D = at(S[k + 1], a1);
    const V = [A, B, C, D].map((p) => [p[0], y, p[1]]);
    w.quad(...V, UP, ...V.map(uv), color);
  };
  // 横の向き（左が正）と、進む向き
  const across = (s) => {
    const p = at(s, 0), q = at(s, 1), l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
    return [(q[0] - p[0]) / l, (q[1] - p[1]) / l];
  };
  // 帯の縁 t0（前の横断面）・t1（次）の縦の面。sg: 面の向き（+1 = 左を向く）
  const face = (w, k, t0, t1, y0, y1, sg, color, flat = false) => {
    const A = at(S[k], t0), B = at(S[k + 1], t1), n = across((S[k] + S[k + 1]) / 2);
    const q = (p, y) => (flat ? FLAT_UV : [(p[0] + p[1]) / 4, y / 4]);
    w.quad([A[0], y0, A[1]], [B[0], y0, B[1]], [B[0], y1, B[1]], [A[0], y1, A[1]], [n[0] * sg, 0, n[1] * sg], q(A, y0), q(B, y0), q(B, y1), q(A, y1), color);
  };
  pairs.forEach((strips, k) => {
    if (skip?.has(k)) return;
    paintStrips(strips, lift, look, { deck, pave }, {
      quad: (w, a0, b0, a1, b1, y, color) => quad(w, k, a0, b0, a1, b1, y, color),
      face: (w, t0, t1, y0, y1, sg, color) => face(w, k, t0, t1, y0, y1, sg, color),
    }, hash01(k, 71));
  });
  // 橋の両端の歩道の切り口
  for (const [k, e, sg] of [[0, 0, -1], [pairs.length - 1, 1, 1]]) {
    if (skip?.has(k)) continue;
    const s = S[k + e], n = across(s), u = [n[1] * sg, 0, -n[0] * sg]; // 左が (−uz, ux) なので、進む向きは (n[1], −n[0])
    for (const q of pairs[k]) {
      if (q.type === 'lane') continue;
      const A = at(s, e ? q.a1 : q.a0), B = at(s, e ? q.b1 : q.b0), y = ROAD_Y + lift[q.type];
      pave.quad([A[0], -0.3, A[1]], [B[0], -0.3, B[1]], [B[0], y, B[1]], [A[0], y, A[1]], u, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, CURB_FACE);
    }
  }
  // 排水の蓋: 縁石のすぐ内側に約 6 m おき（写真帖 O10-186・M10-203 の黒い四角）
  if (look.pave === 'pale' && !look.inner && marks) {
    const m = [(CELL.solid + 0.5) / CELLS, 0.5];
    for (let s = 3, n = 0; s < plan.length - 3; s += 6, n++) {
      const k = Math.max(0, S.findIndex((v) => v > s) - 1), f = (s - S[k]) / (S[k + 1] - S[k]), strips = pairs[k];
      if (skip?.has(k)) continue;
      strips.forEach((q, i) => {
        if (q.type !== 'walk') return;
        const a = q.a0 + (q.a1 - q.a0) * f, b = q.b0 + (q.b1 - q.b0) * f, y = ROAD_Y + lift.walk + 0.01;
        if (b - a < 1.4) return;
        for (const [side, c] of [[strips[i - 1], a + KERB + 0.28], [strips[i + 1], b - KERB - 0.28]]) {
          if (side?.type !== 'lane') continue;
          const V = [[s - 0.27, c - 0.2], [s + 0.27, c - 0.2], [s + 0.27, c + 0.2], [s - 0.27, c + 0.2]].map(([u, v]) => at(u, v)).map((p) => [p[0], y, p[1]]);
          marks.quad(...V, UP, m, m, m, m, DRAIN);
        }
      });
    }
  }
  // 橋の縁: 側面の上の部分（蛇腹から歩道まで）と手すり
  const top = ROAD_Y + lift.walk, { lip, edge, cap, flat } = edgeLook(look);
  for (const sg of [1, -1]) {
    const e = sg > 0 ? extL : extR;
    let run = [];
    const flush = () => {
      if (run.length > 1) writeEdgeRailing(body, run.map((s) => {
        const p = at(s, sg * (e - 0.16));
        return [p[0], p[1], top + lip];
      }), look.rail);
      run = [];
    };
    for (let k = 0; k + 1 < S.length; k++) {
      const sm = (S[k] + S[k + 1]) / 2, [ox, oz] = at(sm, sg * (e + 0.8));
      if (skip?.has(k) || open(ox, oz, sm)) {
        flush();
        continue;
      }
      const t = sg * e, i = sg * (e - 0.32);
      face(body, k, t, t, cornice, top + lip, sg, edge, flat);
      face(body, k, i, i, top, top + lip, -sg, edge, flat);
      const A = at(S[k], Math.min(t, i)), B = at(S[k], Math.max(t, i)), C = at(S[k + 1], Math.max(t, i)), D = at(S[k + 1], Math.min(t, i));
      body.quad(...[A, B, C, D].map((p) => [p[0], top + lip, p[1]]), UP, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, cap);
      if (!run.length) run.push(S[k]);
      run.push(S[k + 1]);
    }
    flush();
    // 歩道の内側（一段低い車道との境）の手すり
    if (look.inner) {
      const pts = S.map((s, i) => {
        const strips = pairs[Math.min(i, pairs.length - 1)], q = sg > 0 ? strips[strips.length - 1] : strips[0], last = i === pairs.length;
        const p = at(s, sg > 0 ? (last ? q.a1 : q.a0) + 0.14 : (last ? q.b1 : q.b0) - 0.14);
        return [p[0], p[1], top];
      });
      writeEdgeRailing(body, pts, look.inner, 0.18);
    }
  }
}

// ---- 手すり ----
// 線 pts（[[x, z, y]…]）を長さ s で引く
function along(pts) {
  const cum = [0];
  for (let i = 0; i + 1 < pts.length; i++) cum.push(cum[i] + Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]));
  return {
    length: cum[cum.length - 1],
    at(s) {
      let i = 0;
      while (i + 2 < pts.length && s > cum[i + 1]) i++;
      const a = pts[i], b = pts[i + 1], l = cum[i + 1] - cum[i] || 1, t = (s - cum[i]) / l;
      return { x: a[0] + (b[0] - a[0]) * t, z: a[1] + (b[1] - a[1]) * t, y: a[2] + (b[2] - a[2]) * t, ux: (b[0] - a[0]) / l, uz: (b[1] - a[1]) / l };
    },
  };
}
// 線に沿う横桟（幅 2 hw・高さ 2 hh、線からの高さ h）
function railBar(w, pts, h, hw, hh, color) {
  for (let i = 0; i + 1 < pts.length; i++) {
    const a = pts[i], b = pts[i + 1], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, nx = (-(b[1] - a[1]) / l) * hw, nz = ((b[0] - a[0]) / l) * hw;
    const P = (p, s, t) => [p[0] + nx * s, p[2] + h + hh * t, p[1] + nz * s], q = (n, ...v) => w.quad(...v, n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
    q([nx / hw, 0, nz / hw], P(a, 1, -1), P(b, 1, -1), P(b, 1, 1), P(a, 1, 1));
    q([-nx / hw, 0, -nz / hw], P(b, -1, -1), P(a, -1, -1), P(a, -1, 1), P(b, -1, 1));
    q(UP, P(a, 1, 1), P(b, 1, 1), P(b, -1, 1), P(a, -1, 1));
    q([0, -1, 0], P(b, 1, -1), P(a, 1, -1), P(a, -1, -1), P(b, -1, -1));
  }
}
// 縦の棒（半分の幅: 線の向き a・横 b）。slim: 前後の 2 面だけ
function upright(w, p, a, b, y0, y1, color, slim = false) {
  const nx = -p.uz, nz = p.ux, C = (s, t) => [p.x + p.ux * a * s + nx * b * t, p.z + p.uz * a * s + nz * b * t];
  const q = (c, d, n) => w.quad([c[0], y0, c[1]], [d[0], y0, d[1]], [d[0], y1, d[1]], [c[0], y1, c[1]], n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
  q(C(-1, 1), C(1, 1), [nx, 0, nz]);
  q(C(1, -1), C(-1, -1), [-nx, 0, -nz]);
  if (slim) return;
  q(C(1, 1), C(1, -1), [p.ux, 0, p.uz]);
  q(C(-1, -1), C(-1, 1), [-p.ux, 0, -p.uz]);
}
// 橋の縁の手すり（kind は LOOKS の rail）。pts: 縁の上の線 [[x, z, y]…]。bars: 格子の間隔（m）
export function writeEdgeRailing(w, pts, kind, bars = 0.16) {
  if (kind === 'brick') return;
  const f = along(pts), H = kind === 'concrete' ? 0.9 : 1.05;
  const each = (gap, fn) => {
    const n = Math.max(1, Math.round(f.length / gap));
    for (let i = 0; i <= n; i++) fn(f.at((f.length * i) / n), i, n);
  };
  if (kind === 'concrete' || kind === 'white') {
    // 支柱と横桟（青灰色は上と中の 2 本、Avenue Jean Rieux の白い手すりは太い管 3 本）
    const col = IRON[kind === 'white' ? 'white' : 'grey'];
    each(kind === 'white' ? 2.2 : 1.6, (p) => upright(w, p, 0.045, 0.045, p.y - 0.05, p.y + H, col));
    for (const [h, r] of kind === 'white' ? [[0.3, 0.05], [0.63, 0.05], [0.97, 0.06]] : [[0.5, 0.035], [H - 0.03, 0.04]]) railBar(w, pts, h, r * 0.8, r, col);
    return;
  }
  const col = IRON[kind] || IRON.dark;
  if (kind === 'teal' || kind === 'rosette') {
    // 鋳鉄の柱のあいだに、縦の棒と丸い飾り（Pont Saint-Pierre・Pont des Catalans）
    const gap = kind === 'teal' ? 1.9 : 2.2, r = kind === 'teal' ? 0.2 : 0.23, mid = H * 0.52;
    each(gap, (p) => upright(w, p, 0.075, 0.06, p.y - 0.05, p.y + H + 0.03, col));
    railBar(w, pts, H - 0.02, 0.06, 0.03, col.map((v) => v * 1.2));
    railBar(w, pts, H - 0.17, 0.018, 0.014, col);
    railBar(w, pts, 0.1, 0.03, 0.022, col);
    each(bars, (p) => upright(w, p, 0.013, 0.01, p.y + 0.1, p.y + H - 0.17, col, true));
    const n = Math.max(1, Math.round(f.length / gap));
    for (let i = 0; i < n; i++) {
      const p = f.at((f.length * (i + 0.5)) / n), P = (th, q) => [p.x + p.ux * Math.cos(th) * q, p.y + mid + Math.sin(th) * q, p.z + p.uz * Math.cos(th) * q];
      for (let j = 0; j < 8; j++) {
        const a = (Math.PI * j) / 4, b = (Math.PI * (j + 1)) / 4;
        for (const sg of [1, -1]) w.quad(P(a, r - 0.045), P(b, r - 0.045), P(b, r), P(a, r), [-p.uz * sg, 0, p.ux * sg], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, col);
      }
    }
    return;
  }
  if (kind === 'tealbars' || kind === 'pale') {
    // 平たい縦の板が並ぶ手すり（Pont Saint-Pierre の車道の側、Pont des Catalans の左岸のトンネルの通路〔pale。K08-313〜315〕）
    each(2.1, (p) => upright(w, p, 0.05, 0.05, p.y - 0.05, p.y + H, col));
    railBar(w, pts, H - 0.02, 0.05, 0.03, col.map((v) => v * 1.2));
    railBar(w, pts, 0.1, 0.03, 0.022, col);
    each(bars, (p) => upright(w, p, 0.035, 0.01, p.y + 0.1, p.y + H - 0.04, col, true));
    return;
  }
  each(2.4, (p) => upright(w, p, 0.045, 0.045, p.y - 0.05, p.y + H, col)); // 柱
  railBar(w, pts, H, 0.075, 0.022, col.map((v) => v * 1.35)); // 平たい笠木
  railBar(w, pts, H - 0.1, 0.02, 0.015, col);
  railBar(w, pts, 0.1, 0.02, 0.015, col);
  each(bars, (p) => upright(w, p, 0.011, 0.008, p.y + 0.1, p.y + H - 0.1, col, true)); // 縦の格子
}

// Pont Saint-Pierre の車道の絵（航空写真・写真帖 K09-107〜123）: 上流（南東）の側の 6.1 m に、波と渦の絵が 41 m ごとにくり返す。
// 下流の側の残り 2.6 m は両方向の自転車の道で、進む向きの白い三角が約 28 m おきに並ぶ。
// w: 絵の面（材質は textures.js の makeMuralTexture）、marks: 白い三角。s は南西の端から、横は下流から上流へ測る
export const MURAL = { unit: 41, s0: -2.4, t0: -1.78, width: 6.1, arrows: 28 };
export function writeDeckMural(w, marks, plan) {
  const { S, pairs, at, extL, extR, length } = plan, c = (extL - extR) / 2, q0 = at(0, 0), q1 = at(length, 0), l0 = at(0, 1);
  const fwd = q1[0] > q0[0]; // 線の始点が南西の端か
  const sg = l0[1] - q0[1] + (l0[0] - q0[0]) > 0 ? 1 : -1; // 左が上流（南東）か
  const y = ROAD_Y + 0.006, P = (s, t) => {
    const p = at(s, c + sg * t);
    return [p[0], y, p[1]];
  };
  const U = (s) => ((fwd ? s : length - s) - MURAL.s0) / MURAL.unit;
  for (let k = 0; k < pairs.length; k++) {
    const lane = pairs[k].find((q) => q.type === 'lane');
    if (!lane) continue;
    // 車道の上流の側の縁まで
    const e = [[lane.a0, lane.b0], [lane.a1, lane.b1]].map(([a, b]) => (sg > 0 ? b - c : c - a)), t1 = [0, 1].map((i) => Math.min(MURAL.t0 + MURAL.width, e[i]));
    if (Math.min(...t1) < MURAL.t0 + 1) continue;
    const v = (t) => 1 - (t - MURAL.t0) / MURAL.width;
    const V = [P(S[k], MURAL.t0), P(S[k], t1[0]), P(S[k + 1], t1[1]), P(S[k + 1], MURAL.t0)], uv = [[U(S[k]), 1], [U(S[k]), v(t1[0])], [U(S[k + 1]), v(t1[1])], [U(S[k + 1]), 1]];
    if (sg < 0) [V, uv].forEach((q) => q.reverse()); // 上を向く巻き順に
    w.quad(...V, UP, ...uv, [1, 1, 1]);
  }
  // 自転車の道の白い三角（右側通行。上流の側が北東へ、下流の側が南西へ）
  const m = [(CELL.solid + 0.5) / CELLS, 0.5], tri = (s, t, dir) => {
    const d = fwd ? dir : -dir;
    marks.tri(P(s + d * 0.75, t), P(s - d * 0.55, t + d * sg * 0.62), P(s - d * 0.55, t - d * sg * 0.62), UP, m, m, m, [0.8, 0.8, 0.78]);
  };
  for (let s = 11; s < length - 4; s += MURAL.arrows) {
    tri(fwd ? s : length - s, MURAL.t0 - 0.75, 1);
    if (s + 15 < length - 4) tri(fwd ? s + 15 : length - s - 15, MURAL.t0 - 1.95, -1);
  }
}

// 橋の上のトラムの架線: 複線の真ん中に 1 本の柱と両側への腕（写真帖 M10-203・M09-314。約 35 m おき）、線路の上の架線。
// 柱には車道の灯り（腕の先の灯具）も付く。返り値: 柱の位置 [[x, z]…]
export function writeDeckCatenary(w, plan) {
  const { S, pairs, at } = plan, y0 = ROAD_Y + plan.lift.tram, poles = [];
  if (!pairs.some((p) => p.some((q) => q.type === 'tram'))) return poles;
  const lines = (k) => pairs[k].flatMap((q) => q.rails || []);
  for (let k = 0; k + 1 < S.length; k++) {
    for (const [a, b] of lines(k)) {
      const A = at(S[k], a), B = at(S[k + 1], b), l = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1, nx = -(B[1] - A[1]) / l, nz = (B[0] - A[0]) / l, y = y0 + WIRE_Y;
      w.quad([A[0] - nx * 0.012, y, A[1] - nz * 0.012], [B[0] - nx * 0.012, y, B[1] - nz * 0.012], [B[0] + nx * 0.012, y, B[1] + nz * 0.012], [A[0] + nx * 0.012, y, A[1] + nz * 0.012], [0, -1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, WIRE);
      for (const sg of [1, -1]) w.quad([A[0], y, A[1]], [B[0], y, B[1]], [B[0], y + 0.03, B[1]], [A[0], y + 0.03, A[1]], [nx * sg, 0, nz * sg], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, WIRE);
    }
  }
  const n = Math.max(1, Math.round(plan.length / 35));
  for (let i = 0; i < n; i++) {
    const s = (plan.length * (i + 0.5)) / n, k = Math.max(0, S.findIndex((v) => v > s) - 1), f = (s - S[k]) / (S[k + 1] - S[k]);
    const t = lines(k).map(([a, b]) => a + (b - a) * f).sort((a, b) => a - b);
    for (let j = 0; j < t.length; j++) {
      const twin = j + 1 < t.length && t[j + 1] - t[j] > 2 && t[j + 1] - t[j] < 7, c = twin ? (t[j] + t[j + 1]) / 2 : t[j] + 2.2;
      const p = at(s, c), q = at(s, c + 1), l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, pole = { x: p[0], z: p[1], ux: (q[1] - p[1]) / l, uz: -(q[0] - p[0]) / l };
      upright(w, pole, 0.11, 0.11, y0, y0 + 8.4, MAST);
      const arm = (t0, t1, y, r) => {
        const A = at(s, t0), B = at(s, t1);
        railBar(w, [[A[0], A[1], y0 + y], [B[0], B[1], y0 + y]], 0, r, r, MAST);
      };
      arm(twin ? t[j] - 0.2 : t[j] - 0.2, twin ? t[j + 1] + 0.2 : c, WIRE_Y + 0.45, 0.045);
      for (const r of twin ? [t[j], t[j + 1]] : [t[j]]) {
        const h = at(s, r);
        upright(w, { ...pole, x: h[0], z: h[1] }, 0.025, 0.025, y0 + WIRE_Y, y0 + WIRE_Y + 0.42, MAST);
      }
      // 灯り: 柱の上から車道の側へ
      const reach = 2.6;
      arm(c - reach, c + reach, 8.2, 0.04);
      for (const sg of [1, -1]) {
        const h = at(s, c + sg * reach);
        upright(w, { ...pole, x: h[0], z: h[1] }, 0.12, 0.35, y0 + 8.12, y0 + 8.24, MAST);
        lampHead(w, h[0], h[1], y0, y0 + 8.05);
      }
      poles.push([p[0], p[1]]);
      if (twin) j++;
    }
  }
  return poles;
}

// 夜の明かり（furniture.js の光の玉と光のたまり）のための灯具の位置（bridges.js の writeLamp と同じ形）
function lampHead(w, x, z, y, head) {
  const wy = (v) => (w.map ? w.map(x, v, z) : v);
  (w.lampHeads ||= []).push({ x, z, y: wy(y), head: wy(head) });
}

// ガロンヌ川の近代の橋の街灯: 手すりの際に立つ黒っぽい高い柱（約 9 m）と、車道へ伸びる短い腕の先の平たい灯具
// （写真帖 O10-184・O09-083・O08-095: 両側に約 30 m おき、左右は半分ずらす）
export function writeDeckLamps(w, plan, { step = 30, open = () => false } = {}) {
  const n = Math.floor(plan.length / step), out = [];
  if (n < 2) return out;
  const y0 = ROAD_Y + plan.lift.walk, col = IRON.dark;
  for (const sg of [1, -1]) {
    const e = sg > 0 ? plan.extL : plan.extR;
    for (let i = 0; i < n; i++) {
      const s = (plan.length * (i + (sg > 0 ? 0.3 : 0.75))) / n, p = plan.at(s, sg * (e - 0.6)), q = plan.at(s, sg * (e - 1.6));
      if (open(...plan.at(s, sg * (e + 0.8)), s)) continue;
      const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, ix = (q[0] - p[0]) / l, iz = (q[1] - p[1]) / l, pole = { x: p[0], z: p[1], ux: iz, uz: -ix };
      upright(w, pole, 0.09, 0.09, y0, y0 + 1.2, col);
      upright(w, pole, 0.06, 0.06, y0 + 1.2, y0 + 8.8, col);
      const hx = p[0] + ix * 1.5, hz = p[1] + iz * 1.5;
      railBar(w, [[p[0], p[1], y0 + 8.75], [hx, hz, y0 + 8.95]], 0, 0.035, 0.035, col);
      upright(w, { ...pole, x: p[0] + ix * 1.75, z: p[1] + iz * 1.75 }, 0.14, 0.36, y0 + 8.88, y0 + 8.98, col);
      lampHead(w, p[0] + ix * 1.75, p[1] + iz * 1.75, y0, y0 + 8.8);
      out.push(p);
    }
  }
  return out;
}
