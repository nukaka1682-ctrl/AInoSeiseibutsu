// 橋の形（ground.js の buildGroundDetail から、橋の中ほどの点が入る範囲で作る）。
//
// - 深い水（ガロンヌ川）を渡る石の橋: 水の区間に橋脚とアーチを並べ、アーチの面の迫石（せりいし）の輪、アーチの下面
//   （レンガのヴォールト）、アーチの間の壁（スパンドレル）、上流・下流に尖った水切りと段々の石のピラミッドの笠を作る。
//   ポン・ヌフは写真と実物の寸法を手本に、大きさの違う 7 つのかご形のアーチ（中ほどがいちばん大きい約 30 m）、
//   白い石の迫石とレンガが交互のアーチの輪、橋脚の上を貫く丸い穴（デグロワール、直径約 4 m、石の縁取り）、
//   橋脚の下の低い石の台、両側の欄干の白鳥の首の街灯（吊り下げの灯具 1 つ、25〜30 m おき）、淡い花崗岩の板の歩道。
// - 点群と写真で測った橋（ポン・サン・ミシェル、ポン・サン・ピエール、ポン・デ・カタランなど。spandata.js）: 橋の本体は spans.js。
// - ほかの近代の橋（歩道橋、高速道路など、石の橋の一覧にないもの）: 薄いコンクリートの桁と細い橋脚。
// - 浅い水（運河）を渡る橋: 平らな橋（側面と底）。陸の上（道路・線路を越える）の橋: 高速道路を含めば厚いコンクリートの桁の高架
//   （上下線の way ごとの桁）、ほかは薄いコンクリートの桁。どちらも縁に鉄の手すり。
// 橋の側面は、橋の軸に沿った距離 s と高さ y の 2 次元で組み立てて、橋の折れ線に沿って 3D に置く。
// 車道の橋に歩道の橋が並ぶ（別の way）ときは、いちばん主要な way（親）が並んだ way の分まで幅を広げて橋の本体を作り、
// 並んだ way は橋面と欄干だけを作る（アーチや橋脚が重ならないように。陸の上の高架だけは way ごとに桁を作る）。
import * as THREE from 'three';
import { MeshWriter } from './meshwriter.js';
import { CAR_ROADS } from './parse.js';
import { Grid, clipPolylineToRect, closestOnSegment, hash01 } from '../geo.js';
import { offsets, roadStyle } from './ground.js';
import { DATUM } from './terrain.js';
import { cleanProfile, fitDeckEnds, segmentsCross } from './terraincond.js';
import { laneLayout, writeRoadMarkings } from './markings.js';
import { deckLook, deckPlan, isLane, writeDeckCatenary, writeDeckLamps, writeDeckMural, writePlannedDeck } from './decks.js';
import { extMap, inPatch, landMap, patchAreas, planDeckPatches, planShapes, shapeFloor, writeDeckExt, writeDeckZone, writeLandIsles, writeSitePaint, zoneCuts, zoneHeight } from './deckpatch.js';
import { projectShapes } from './deckshapes.js';
import { writeSpan } from './spans.js';
import { ASHLAR } from './textures.js';

const c3 = (hex, k = 1) => {
  const c = new THREE.Color(hex);
  return [c.r * k, c.g * k, c.b * k];
};
// 白っぽいレンガ模様のテクスチャ（plain、平均の明るさ約 0.85）に掛ける色なので、写真の色より少し明るくする
const T = (hex, k = 1) => c3(hex, 1.16 * k);

export const ARCH_MIN_DEPTH = 3; // これより深い水を渡る区間にだけアーチと橋脚を作る（m）
const CORNICE = -0.9; // 側面の蛇腹（コーニス）の下端。ここから上は橋面の way ごとに欄干と一緒に作る
const LAND_BOTTOM = -1.3; // 平らな橋・陸の上の橋の底
const SLAB_BOTTOM = -1.5; // 近代の橋の桁の下面
const FLAT_UV = [0.5, 0.5]; // 模様のない面（壁のテクスチャの 1 点）
const OVERPASS_DEPTH = 1.6; // 陸の上の高架の桁の深さ（利用者のストリートビュー: A620 の桁は約 1.5 m の平らなコンクリート）
const PARAPET = 1.05; // 欄干の高さ
export const PONT_NEUF_HALF = 10.5; // ポン・ヌフの幅の半分（実物は欄干の外まで約 21 m）
// ポン・ヌフ: 左岸（西）から右岸へ、7 つのアーチの径間と 6 つの橋脚の厚み（m、水の区間の長さに合わせて伸縮）
export const PONT_NEUF = { spans: [14.4, 20.4, 25.0, 31.7, 28.6, 25.4, 22.0], piers: [6.2, 6.6, 7.0, 7.2, 7.0, 6.6] };
// 石・レンガのアーチ橋として作る橋の名前（データに橋の構造・材料のタグがないので、実物が石積みの橋だけを挙げる）。
// ほかの深い水を渡る橋は近代の橋
// （Pont de la Croix de Pierre は写真帖 O08-024 で下から見ると、淡いコンクリートの平らな桁の橋）
// （Pont du Halage de Tounis は石の欄干と、約 21 m おきの石の水切りのある古い橋: 写真帖 M10-171〜176 と航空写真）
export const MASONRY_NAME = /^pont (neuf|des catalans|de tounis|du halage de tounis)$/i;
const ARCH_SPANS = [{ name: /^pont du halage de tounis$/i, span: 19 }]; // 径間が分かっている橋（m。なければ水面からの高さで決める）
// 欄干まで石の橋（橋面は石の橋の描き方のまま。Pont des Catalans はアーチの上に一段高い歩道と鉄の手すり: decks.js）
const STONE_DECK_NAME = /^pont (neuf|de tounis|du halage de tounis)$/i;
// 高速道路・幹線道路（とそのランプ）を含むまとまりは、名前によらず近代の橋
const MOTOR_TYPES = new Set(['motorway', 'motorway_link', 'trunk', 'trunk_link']);
// 並んだ way のまとまりの親を選ぶ順位（大きいほど親になる）。ランプは本線より下、歩道より上
const RANK = {
  motorway: 10, trunk: 9, primary: 8, secondary: 7, tertiary: 6, unclassified: 5, residential: 5, living_street: 4, service: 4,
  motorway_link: 3, trunk_link: 3, primary_link: 3, secondary_link: 3, tertiary_link: 3, pedestrian: 2, track: 2,
};
const rankOf = (r) => RANK[r.type] ?? 1;

const COL = {
  brick: T('#b9815c'), // スパンドレルの細長いレンガ
  vault: T('#a26a4b'), // アーチの下面（全面レンガ）
  stone: T('#c3b9a7'), // 迫石
  stoneWarm: T('#cbb995'), // 黄色みのある迫石（縁取りで交互に）
  ashlar: T('#c9bfae'), // 橋脚の切石
  nose: T('#d6c3a0'), // 水切り
  footing: T('#b9a77a'), // 橋脚の下の台
  cornice: T('#b3a58c'),
  parapet: T('#d9cfbd'), // 淡い石の欄干（写真 10・11）
  coping: T('#e3dacb'),
  flat: T('#c58a6e'),
  concrete: T('#b7b3ab'),
  soffit: T('#8f979c'),
  concreteDark: T('#9a978f'),
  railing: T('#56697c'), // 高架の鉄の手すり（青灰色）
  lamp: T('#8a9890'), // 明るい灰緑の鋳鉄（利用者の写真 0310_160523254: #8f948c 前後。日なたで茶色く見えないよう緑に寄せる）
  globe: T('#f1eee4'),
  brass: T('#b08d4a'), // 灯具の真鍮の帯
};

// 淡いコンクリートのアーチ橋（利用者の写真 NCM_0102・0103: Pont des Catalans は 1913 年の淡い灰色のコンクリート #b8b4ac）。
// 石の橋と同じ形で、レンガ・石の色だけ淡い灰色に替える（withPalette）
const PALE_NAME = /^pont des catalans$/i;
const PALE = {
  brick: T('#bdb8ae'), vault: T('#a9a49b'), stone: T('#c9c4ba'), stoneWarm: T('#c4bfb5'), ashlar: T('#c3beb4'),
  nose: T('#cfcac0'), footing: T('#b1aca2'), cornice: T('#bab5ab'), parapet: T('#d2cdc3'), coping: T('#dcd7cd'),
};
function withPalette(pal, fn) {
  if (!pal) return fn();
  const saved = {};
  for (const k of Object.keys(pal)) [saved[k], COL[k]] = [COL[k], pal[k]];
  try {
    return fn();
  } finally {
    Object.assign(COL, saved);
  }
}

export function deckHalf(road) {
  // ポン・ヌフは欄干の外まで約 21 m（歩道の上も橋面の高さ。地図の車道の幅だけだと歩道の所で橋の下の地面に落ちた）
  if (road.name === 'Pont Neuf' && CAR_ROADS.has(road.type)) return PONT_NEUF_HALF;
  return road.width / 2 + (CAR_ROADS.has(road.type) ? 2 : 0.3);
}

// ---- 折れ線に沿った距離 s で位置を引く ----
export function polyFrame(pts) {
  const cum = [0];
  for (let i = 0; i + 1 < pts.length; i++) cum.push(cum[i] + Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]));
  const length = cum[cum.length - 1];
  // s のある区間と、その中での割合（両端の外は端の区間を延ばす）
  const locate = (s) => {
    let i = 0;
    while (i < cum.length - 2 && s > cum[i + 1]) i++;
    return [i, (s - cum[i]) / (cum[i + 1] - cum[i] || 1)];
  };
  const tangent = (i) => {
    const dx = pts[i + 1][0] - pts[i][0], dz = pts[i + 1][1] - pts[i][1];
    const l = Math.hypot(dx, dz) || 1;
    return [dx / l, dz / l];
  };
  // line: pts と同じ点数の線（左右にずらした線など）の上で、中心線の距離 s に当たる点
  const at = (line, s) => {
    const [i, f] = locate(s);
    return [line[i][0] + (line[i + 1][0] - line[i][0]) * f, line[i][1] + (line[i + 1][1] - line[i][1]) * f];
  };
  return { cum, length, locate, tangent, at };
}

// ---- 並んだ way のまとまり ----
// 返り値: Map(road → { half: 橋面の幅の半分, root: 本体を作る親の way, extL/extR/members: 親だけ、本体の左右の幅とまとまりの way })
const groupCache = new WeakMap();
export function bridgeGroups(roads) {
  let info = groupCache.get(roads);
  if (info) return info;
  info = new Map();
  const list = roads.filter((r) => r.bridge && !r.tunnel && r.pts.length >= 2);
  const box = (r) => {
    let minX = Infinity, minZ = Infinity, maxX = -Infinity, maxZ = -Infinity;
    for (const [x, z] of r.pts) {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minZ = Math.min(minZ, z); maxZ = Math.max(maxZ, z);
    }
    return { minX, minZ, maxX, maxZ };
  };
  const better = (a, b) => {
    if (rankOf(a) !== rankOf(b)) return rankOf(a) > rankOf(b);
    if (a.width !== b.width) return a.width > b.width;
    return (a.id ?? 0) < (b.id ?? 0);
  };
  const near = (pts, x, z) => {
    let best = null;
    for (let i = 0; i + 1 < pts.length; i++) {
      const c = closestOnSegment(x, z, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]);
      if (!best || c.d2 < best.d2) best = { ...c, i };
    }
    const dx = pts[best.i + 1][0] - pts[best.i][0], dz = pts[best.i + 1][1] - pts[best.i][1];
    const l = Math.hypot(dx, dz) || 1;
    best.u = [dx / l, dz / l];
    best.lat = (x - best.x) * (-dz / l) + (z - best.z) * (dx / l); // 左（offsets の L 側）が正
    best.clamped = (best.i === 0 && best.t <= 1e-6) || (best.i === pts.length - 2 && best.t >= 1 - 1e-6); // 線の端より外
    return best;
  };
  const sampleAt = (r, ts) => {
    const fr = polyFrame(r.pts);
    return ts.map((t) => ({ p: fr.at(r.pts, fr.length * t), u: fr.tangent(fr.locate(fr.length * t)[0]) }));
  };
  const items = list.map((r) => ({ r, b: box(r), half: deckHalf(r), parent: null, members: [] }));
  const grid = new Grid(60);
  items.forEach((it, i) => grid.insertBounds(it.b.minX, it.b.minZ, it.b.maxX, it.b.maxZ, i));
  for (const it of items) {
    const ss = sampleAt(it.r, [0.25, 0.5, 0.75]);
    let bestD = Infinity;
    const seen = new Set();
    grid.queryPoint(ss[1].p[0], ss[1].p[1], 40, (j) => {
      const o = items[j];
      if (o === it || seen.has(j) || !better(o.r, it.r)) return;
      seen.add(j);
      // 同じ名前の平行な道（2 本に分かれた車道）は、もう少し離れていても 1 つの本体に（間の水にすき間ができないように）
      const lim = it.half + o.half + 3 + (it.r.name && it.r.name === o.r.name ? 8 : 0);
      // 真ん中が相手の線の端より先にある way は、並んだ橋ではなく縦の続き（Rue du Pont Guilhemery・Pont Garigliano: 運河・川の
      // 橋の途中の区間が前の区間の「横」に数えられ、橋が描かれていなかった）
      if (near(o.r.pts, ss[1].p[0], ss[1].p[1]).clamped) return;
      let sum = 0;
      for (const s of ss) {
        const c = near(o.r.pts, s.p[0], s.p[1]);
        if (c.d2 > lim * lim || Math.abs(c.u[0] * s.u[0] + c.u[1] * s.u[1]) < 0.8) return;
        sum += Math.sqrt(c.d2);
      }
      if (sum < bestD) {
        bestD = sum;
        it.parent = o;
      }
    });
  }
  const rootOf = (it) => {
    while (it.parent) it = it.parent;
    return it;
  };
  const regroup = () => {
    for (const it of items) it.members = [];
    for (const it of items) rootOf(it).members.push(it);
  };
  const T5 = [0.1, 0.3, 0.5, 0.7, 0.9];
  // way m の橋面の、親 it の中心線からの横の範囲 [右端, 左端]（親の端より外の点は数えない）。parallel: 親と平行な所だけ
  const lateral = (it, m, parallel = false) => {
    let lo = Infinity, hi = -Infinity;
    for (const s of sampleAt(m.r, T5)) {
      const c = near(it.r.pts, s.p[0], s.p[1]);
      if (c.clamped || (parallel && Math.abs(c.u[0] * s.u[0] + c.u[1] * s.u[1]) < 0.8)) continue;
      lo = Math.min(lo, c.lat - m.half);
      hi = Math.max(hi, c.lat + m.half);
    }
    return lo <= hi ? [lo, hi] : null;
  };
  const near2 = (a, b, pad) => a.minX - pad <= b.maxX && b.minX - pad <= a.maxX && a.minZ - pad <= b.maxZ && b.minZ - pad <= a.maxZ;
  // 親の本体は並んだ way の分まで、親の全長にわたって広がる。その広げた所（並んだ way の列）に、ほかのまとまりの橋が
  // 並んでいるとき（片側の車道が 2 本の way に分かれ、別々の親についた所など）は、本体どうしが重なるので、
  // 並んだ way を親から外して自分で本体を作る
  for (let pass = 0; pass < 3; pass++) {
    regroup();
    let changed = false;
    for (const it of items) {
      if (it.parent) continue;
      for (const m of it.members) {
        if (m === it) continue;
        const e = lateral(it, m);
        if (!e) continue;
        const lanes = [];
        if (e[1] > it.half + 0.5) lanes.push([Math.max(e[0], it.half), e[1]]);
        if (e[0] < -it.half - 0.5) lanes.push([e[0], Math.min(e[1], -it.half)]);
        const clash = lanes.length && items.some((o) => {
          if (rootOf(o) === it || !near2(o.b, it.b, 30)) return false;
          const f = lateral(it, o, true);
          return f && lanes.some(([a, b]) => Math.min(f[1], b) - Math.max(f[0], a) > 0.5);
        });
        if (clash) {
          m.parent = null;
          changed = true;
        }
      }
    }
    if (!changed) break;
  }
  regroup();
  for (const it of items) {
    const root = rootOf(it);
    const v = { half: it.half, root: root.r };
    info.set(it.r, v);
  }
  // 親: 並んだ way の外側の縁までを本体の幅にする。ポン・ヌフ（1 本の way だけのとき）は実物の幅に
  for (const it of items) {
    if (it.parent) continue;
    const v = info.get(it.r);
    v.members = it.members.map((m) => m.r);
    if (it.members.length === 1 && it.r.name === 'Pont Neuf' && CAR_ROADS.has(it.r.type)) v.half = Math.max(v.half, PONT_NEUF_HALF);
    let L = v.half, R = v.half;
    for (const m of it.members) {
      if (m === it) continue;
      const e = lateral(it, m);
      if (!e) continue;
      L = Math.max(L, e[1]);
      R = Math.max(R, -e[0]);
    }
    // 点群で測った橋は、測った橋面の幅（spandata.js）
    v.extL = it.r.span ? it.r.span.extL : L;
    v.extR = it.r.span ? it.r.span.extR : R;
  }
  // 橋面の上かどうか（欄干を立てるか、当たり判定）
  const segs = [];
  const segGrid = new Grid(20);
  for (const it of items) {
    const half = info.get(it.r).half;
    for (let i = 0; i + 1 < it.r.pts.length; i++) {
      const [ax, az] = it.r.pts[i], [bx, bz] = it.r.pts[i + 1];
      segGrid.insertSegment(ax, az, bx, bz, segs.length);
      segs.push({ ax, az, bx, bz, half, road: it.r });
    }
  }
  // self: 数えない way（1 本か、way の集まり Set）
  info.onDeck = (x, z, self = null, inset = 0.1) => {
    let hit = false;
    const many = self instanceof Set;
    segGrid.queryPoint(x, z, 25, (i) => {
      const s = segs[i];
      if (hit || s.road === self || (many && self.has(s.road))) return;
      if (closestOnSegment(x, z, s.ax, s.az, s.bx, s.bz).d2 < (s.half - inset) ** 2) hit = true;
    });
    return hit;
  };
  groupCache.set(roads, info);
  return info;
}

// 近代の橋の橋面の割り付け（decks.js の deckPlan）。橋のまとまり v（親の way root）ごとに 1 回だけ作る。
// 石の欄干の橋・高速道路の高架・歩道橋（車道のない橋）は null（way ごとの橋面 writeDeck のまま）
const plannedGroup = (root, v) => !STONE_DECK_NAME.test(root.name || '') && !v.members.some((m) => MOTOR_TYPES.has(m.type)) && v.members.some(isLane);
function groupPlan(info, root, rails) {
  const v = info.get(root);
  if (v.plan === undefined) v.plan = plannedGroup(root, v) ? deckPlan(root, v, (rails || []).filter((r) => r.type === 'tram')) : null;
  return v.plan;
}

// 当たり判定用: 橋面（欄干の内側）の上なら true（橋の上では水に落ちない）。1 枚の橋面にまとめた橋は、
// まとまりの幅の中ならどこでも（車道のあいだのトラムの帯・歩道）
export function makeDeckTest(roads) {
  const info = bridgeGroups(roads), segs = [], grid = new Grid(40), railed = new Set(); // railed: 歩道の内側にも手すりのある橋
  let reach = 0;
  for (const [r, v] of info) {
    const ride = v.root === r && r.span?.spec.rideIn;
    if (ride) railed.add(r);
    if (v.root !== r || (v.members.length < 2 && !ride) || !plannedGroup(r, v)) continue;
    reach = Math.max(reach, v.extL, v.extR);
    for (let i = 0; i + 1 < r.pts.length; i++) {
      grid.insertSegment(...r.pts[i], ...r.pts[i + 1], segs.length);
      segs.push([...r.pts[i], ...r.pts[i + 1], v.extL - (ride || 0.5), v.extR - (ride || 0.5)]);
    }
  }
  const wide = (x, z) => {
    let hit = false;
    grid.queryPoint(x, z, reach, (i) => {
      if (hit) return;
      const [ax, az, bx, bz, L, R] = segs[i], dx = bx - ax, dz = bz - az, l = Math.hypot(dx, dz) || 1;
      const s = ((x - ax) * dx + (z - az) * dz) / l, t = (-(x - ax) * dz + (z - az) * dx) / l;
      if (s >= -0.5 && s <= l + 0.5 && t < L && t > -R) hit = true;
    });
    return hit;
  };
  return (x, z) => info.onDeck(x, z, railed, 0.5) || (segs.length > 0 && wide(x, z));
}

// ---- アーチの並べ方（純粋な計算） ----

// 橋の軸に沿って step ごとに測った水の深さ depths（depths[i] は s = (i + 0.5) * step）から、深い水を渡る区間
// { s0, s1, depth } の一覧を返す。8 m より短い陸のすき間はつなぎ、6 m より短い区間は捨てる
export function wetIntervals(depths, step, minDepth = ARCH_MIN_DEPTH) {
  const out = [];
  let cur = null;
  depths.forEach((d, i) => {
    if (!(d > minDepth)) return;
    const s = i * step;
    if (cur && s - cur.s1 < 8) {
      cur.s1 = s + step;
      cur.depth = Math.max(cur.depth, d);
    } else out.push((cur = { s0: s, s1: s + step, depth: d }));
  });
  return out.filter((w) => w.s1 - w.s0 >= 6);
}

// 水の区間 [s0, s1] にアーチと橋脚を並べる。spans/piers を渡すとその比率で（区間の長さに合わせて伸縮、reverse で逆順）、
// なければ target 前後（minSpan〜maxSpan）の等しい径間。返り値: arches [{ c: 中心の s, a: 径間の半分 }]、piers [{ s0, s1 }]
export function archLayout(s0, s1, { spans = null, piers = null, reverse = false, target = 32, minSpan = 25, maxSpan = 40 } = {}) {
  const W = s1 - s0;
  let sp, pr;
  if (spans) {
    const total = spans.reduce((a, b) => a + b, 0) + piers.reduce((a, b) => a + b, 0);
    const k = W / total;
    sp = spans.map((x) => x * k);
    pr = piers.map((x) => x * k);
    if (reverse) {
      sp.reverse();
      pr.reverse();
    }
  } else {
    // 径間が target にいちばん近くなる数（比で比べる）。maxSpan を超えるものは、ほかに選べるなら選ばない
    const p = Math.max(3, target * 0.17);
    const spanOf = (m) => (W - (m - 1) * p) / m;
    let n = 1, best = Infinity;
    for (let m = 1; spanOf(m) >= Math.min(minSpan * 0.6, W); m++) {
      const cost = Math.abs(Math.log(spanOf(m) / target)) + (spanOf(m) > maxSpan ? 10 : 0);
      if (cost < best) {
        best = cost;
        n = m;
      }
    }
    sp = new Array(n).fill(spanOf(n));
    pr = new Array(n - 1).fill(p);
  }
  const arches = [], pierList = [];
  let s = s0;
  sp.forEach((span, i) => {
    arches.push({ c: s + span / 2, a: span / 2 });
    s += span;
    if (i < pr.length) {
      pierList.push({ s0: s, s1: s + pr[i] });
      s += pr[i];
    }
  });
  return { arches, piers: pierList };
}

// アーチの高さ: 起拱線（アーチの付け根）は水面の 0.7 m 上、要石の下は蛇腹から迫石の輪の分だけ下まで。
// ratio: 径間に対する高さ（ポン・ヌフは 0.38。利用者の写真 NCM_0111・0137: アーチは水面から蛇腹の近くまで届き、
// 大きなアーチの上のスパンドレルは薄い）
export function archRise(a, depth, ring, ratio = 0.3) {
  const spring = -depth + 0.7;
  const crownMax = CORNICE - ring - 0.25;
  return { spring, rise: Math.max(0, Math.min(crownMax - spring, ratio * 2 * a)) };
}

// ---- メッシュ ----

// 橋の端の地面を、測った橋面の高さまで上げる（地形をならす前に呼ぶ。ground.js）。
// 地形のデータ（LiDAR の地面）は橋を取り除いた面なので、橋の端の点が橋台より手前（下の河岸の道・土手の斜面の上）にあると、
// 端の地面が橋面より数 m 低い。そこへ橋面を合わせると、橋が端へ向かって下がり、その先の道との間に壁ができる
// （Pont des Catalans の南の端: 測った橋面 −4 m、端の地面 −8〜−10 m、20 m 先の道 −5 m。自転車が通れなかった）。
// 本物は橋面のまま道へ続くので、地形より測った橋面を信じて、端のまわり（半径 inner m は橋面の高さ、outer m までで元の地面へ）
// を盛り上げる。その後の conditionRoads が、続く道をこの高さからなだらかにつなぐ。
// 対象: 測った縦断面があり、端が橋でない道につながり、端の地面が橋面より minDrop〜maxDrop m 低い橋。返り値: 上げた端の一覧
// skip(x, z): 盛り上げない橋の端（写真で決めた盛り土の取り付けの端。quays.js の early）
// hold: 格子点ごとの盛り上げの強さ（railbridges.js の railHold。線路の上は盛り上げない）
export function raiseBridgeEnds(terrain, roads, proj, { minDrop = 1.5, maxDrop = 8.5, inner = 10, outer = 18, skip = null, hold = null } = {}) {
  if (!terrain || terrain.flat || !terrain.near || !proj) return [];
  const g = terrain.near, D = g.data, DAT = terrain.datum;
  const land = new Grid(20);
  for (const o of roads) if (!o.bridge && !o.tunnel && o.type !== 'steps') for (const q of o.pts) land.insertPoint(q[0], q[1], q);
  const onLand = (p) => {
    let hit = false;
    land.queryPoint(p[0], p[1], 1.5, (q) => {
      if (!hit && Math.hypot(q[0] - p[0], q[1] - p[1]) < 1.5) hit = true;
    });
    return hit;
  };
  // 歩道橋の階段の下（Impasse de la Baraquette の線路をまたぐ歩道橋）は盛り上げない。下から階段で上がる（setupDecks）
  const stairs = roads.filter((r) => r.bridge && r.type === 'steps').flatMap((r) => [r.pts[0], r.pts[r.pts.length - 1]]);
  const out = [];
  for (const b of terrain.profiles || []) {
    if (!b.y || b.y.length < 4) continue;
    const ys = cleanProfile(b.y.map((v) => v - DATUM));
    if (!ys) continue;
    for (const [ll, y] of [[b.a, ys[0]], [b.b, ys[ys.length - 1]]]) {
      const p = proj.project(...ll), drop = y - terrain.h(p[0], p[1]);
      if (!(drop > minDrop && drop < maxDrop) || !onLand(p) || (skip && skip(p[0], p[1])) || stairs.some((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) < 1.5)) continue;
      const c0 = Math.max(0, Math.floor(g.ax * (p[0] - outer) + g.bx)), c1 = Math.min(g.cols - 1, Math.ceil(g.ax * (p[0] + outer) + g.bx));
      const r0 = Math.max(0, Math.floor(g.az * (p[1] - outer) + g.bz)), r1 = Math.min(g.rows - 1, Math.ceil(g.az * (p[1] + outer) + g.bz));
      for (let r = r0; r <= r1; r++) {
        const z = (r - g.bz) / g.az;
        for (let c = c0; c <= c1; c++) {
          const x = (c - g.bx) / g.ax, k = r * g.cols + c, d = Math.hypot(x - p[0], z - p[1]);
          if (d >= outer || Number.isNaN(D[k])) continue;
          const f = d <= inner ? 1 : 1 - (d - inner) / (outer - inner), w = f * f * (3 - 2 * f);
          const cur = D[k] - DAT;
          if (cur < y) D[k] = cur + (y - cur) * w * (hold ? hold[k] : 1) + DAT;
        }
      }
      out.push({ name: b.name || '', x: p[0], z: p[1], y, drop });
    }
  }
  return out;
}

// 橋の両端の高さ [[始点, 終点]…]。list: [{ r（way）, p0, p1, h0, h1（端の地面）, y, L, step, measured }…] まとまりの親、
// onLand(p): ふつうの道路につながる端か、members: [{ r, i }…] 並んだ way（親は list[i]。端が親の線の途中にあれば親の橋面の高さ、
// 親の線の端より先なら、その way の続き）
export function jointHeights(list, onLand, members = []) {
  const nodes = [], grid = new Grid(20);
  const node = (p) => {
    let n = -1;
    grid.queryPoint(p[0], p[1], 2, (i) => {
      if (n < 0 && Math.hypot(nodes[i].p[0] - p[0], nodes[i].p[1] - p[1]) < 2) n = i;
    });
    if (n >= 0) return n;
    grid.insertPoint(p[0], p[1], nodes.length);
    return nodes.push({ p, land: [], own: [], edges: [], ground: [] }) - 1;
  };
  const idx = list.map((e) => [e.p0, e.p1].map((p, k) => {
    const n = node(p), q = nodes[n], h = k ? e.h1 : e.h0;
    q.ground.push(h);
    if (onLand(p)) q.land.push(h);
    if (e.measured) q.own.push(k ? e.y[e.y.length - 1] : e.y[0]);
    return n;
  }));
  const link = (a, b, L) => {
    const w = 1 / Math.max(1, L);
    if (a === b) return;
    nodes[a].edges.push([b, b, 0, w]);
    nodes[b].edges.push([a, a, 0, w]);
  };
  list.forEach((e, i) => {
    if (!e.measured) link(...idx[i], e.L);
  });
  for (const { r, i } of members) {
    const e = list[i];
    if (!e) continue;
    const ends = [r.pts[0], r.pts[r.pts.length - 1]].map((p) => {
      const n = node(p), { s, L, t } = alongLine(e.r.pts, p);
      if (!idx[i].includes(n) && t > 1e-6 && t < 1 - 1e-6) {
        if (e.measured) nodes[n].own.push(e.y[Math.min(e.y.length - 1, Math.round(s / e.step))]);
        else nodes[n].edges.push([...idx[i], s / L, 4 / Math.max(1, L)]);
      }
      return n;
    });
    link(...ends, alongLine(r.pts, r.pts[0]).L);
  }
  // 高さの手がかりのない行き止まり（並んだ way の、親の線から外れた端）は、つながる先の高さに使わない
  const known0 = (q) => q.land.length || q.own.length || q.ground.length;
  for (let again = true; again;) {
    again = false;
    for (const q of nodes) {
      q.edges = q.edges.filter(([a, b]) => !nodes[a].dead && !nodes[b].dead);
      if (q.dead || known0(q) || new Set(q.edges.flatMap(([a, b]) => [a, b])).size > 1) continue;
      q.dead = again = true;
    }
  }
  const mean = (v) => v.reduce((s, x) => s + x, 0) / v.length;
  for (const q of nodes) {
    q.fixed = q.land.length > 0 || q.own.length > 0 || new Set(q.edges.flatMap(([a, b]) => [a, b])).size < 2;
    q.h = q.land.length ? mean(q.land) : q.own.length ? mean(q.own) : q.ground.length ? mean(q.ground) : 0;
  }
  // 測っていない橋どうしの継ぎ目: つながる先の高さの、長さの逆数の重みの平均になるまで
  const free = nodes.filter((q) => !q.fixed), known = nodes.filter((q) => q.fixed && known0(q));
  if (known.length) for (const q of free) q.h = known.reduce((b, o) => (Math.hypot(o.p[0] - q.p[0], o.p[1] - q.p[1]) < Math.hypot(b.p[0] - q.p[0], b.p[1] - q.p[1]) ? o : b)).h;
  for (let n = 0; n < 200 && free.length; n++) {
    for (const q of free) {
      let s = 0, w = 0;
      for (const [a, b, t, k] of q.edges) {
        s += (nodes[a].h + (nodes[b].h - nodes[a].h) * t) * k;
        w += k;
      }
      q.h = s / w;
    }
  }
  return idx.map(([a, b]) => [nodes[a].h, nodes[b].h]);
}
// 点 p にいちばん近い、折れ線 pts の始点からの長さ s・全長 L・割合 t
function alongLine(pts, p) {
  let best = Infinity, s = 0, L = 0;
  for (let i = 0; i + 1 < pts.length; i++) {
    const c = closestOnSegment(p[0], p[1], ...pts[i], ...pts[i + 1]), l = Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]);
    if (c.d2 < best) {
      best = c.d2;
      s = L + c.t * l;
    }
    L += l;
  }
  return { s, L, t: L > 0 ? s / L : 0 };
}

// ---- 地形があるときの橋の高さ ----
// 橋のまとまり（親の way）ごとの橋面の縦断面を地形に登録する（terrain.deck）。事前取得で表面モデルから測った縦断面
// （両端の緯度経度で合わせる）があればそれ、なければ両端の地面を結ぶ線に少し山なりを足したもの。両端は 30 m かけて
// 地面の高さに合わせる（取り付けの道路と段差ができないように）。戻り値: 親の way → 縦断面 { pts, y, step, length, half }
const deckCache = new WeakMap();
// 高架の橋から島・河岸へ下りる坂の分かれる交差点は、角の弧が大きい（航空写真: 欄干の弧の半径 約 12 m）
const WIDE_CORNER = /^(Pont (Garigliano|Pierre de Coubertin|de la Croix[- ]de[- ]Pierre)|All[ée]e (Michel Viala|Jacques Lacassagne|Fernand Jourdant))$/i;
// rails: 線路（橋の上のトラムの帯を割り付ける）、traced: 航空写真からなぞった橋面の輪郭（deckshapes.js）
export function setupDecks(terrain, roads, proj, waterDepthAt = () => 0, rails = [], traced = projectShapes(proj)) {
  if (!terrain || terrain.flat) return new Map();
  const info = bridgeGroups(roads);
  const baked = (terrain.profiles || []).map((b) => ({ ...b, pa: proj.project(...b.a), pb: proj.project(...b.b) }));
  const near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 3;
  const out = new Map();
  const raw = [], seen = new Set();
  for (const v of info.values()) {
    const r = v.root;
    if (seen.has(r)) continue;
    seen.add(r);
    const fr = polyFrame(r.pts), L = fr.length, step = 5;
    const p0 = r.pts[0], p1 = r.pts[r.pts.length - 1];
    const b = baked.find((e) => near(e.pa, p0) && near(e.pb, p1));
    const n = Math.max(2, Math.ceil(L / step) + 1);
    const h0 = terrain.h(p0[0], p0[1]), h1 = terrain.h(p1[0], p1[1]);
    // 測った縦断面（外れ値を捨てる。信用できなければ両端の地面を結ぶ直線 + ゆるいアーチ）
    let y = null;
    if (b) {
      const ys = [];
      for (let k = 0; k < n; k++) ys.push(b.y[Math.min(b.y.length - 1, Math.round(Math.min(L, k * step) / step))] - DATUM);
      y = cleanProfile(ys);
    }
    if (!y) {
      y = [];
      for (let k = 0; k < n; k++) {
        const t = Math.min(L, k * step) / (L || 1);
        y.push(h0 + (h1 - h0) * t + Math.min(1.2, 0.01 * L) * 4 * t * (1 - t));
      }
    }
    raw.push({ r, y, L, step, p0, p1, h0, h1, measured: !!b });
  }
  // 両端の高さ: ふつうの道路につながる端は地面（取り付ける道路の高さ）。ほかの橋の端とだけつながる所（高架・川の橋の続き）は、
  // 測った橋面の高さ、測っていない短い橋どうしなら、つながる先の高さを長さで割り振った値（jointHeights）。橋の下の地面は使わない
  // （Pont Pompidou・Port Saint-Étienne・Pont Garigliano: 継ぎ目が下の線路・運河へ向かって 3〜4 m 沈んでいた）。
  // 差が大きいときは橋の中に長い坂を作る（fitDeckEnds）。どの橋も、端では必ず道路とつながる
  // 橋ではない道路の点（橋の端がふつうの道路につながるか）
  const roadNodes = new Grid(20);
  for (const o of roads) if (!o.bridge && !o.tunnel) for (const q of o.pts) roadNodes.insertPoint(q[0], q[1], q);
  const onLand = (p) => {
    let hit = false;
    roadNodes.queryPoint(p[0], p[1], 1.5, (q) => {
      if (!hit && Math.hypot(q[0] - p[0], q[1] - p[1]) < 1.5) hit = true;
    });
    return hit;
  };
  const members = [];
  for (const [m, v] of info) if (m !== v.root) members.push({ r: m, i: raw.findIndex((e) => e.r === v.root) });
  const targets = jointHeights(raw, onLand, members);
  raw.forEach((e, i) => {
    const { r } = e;
    const [t0, t1] = targets[i], nY = e.y.length;
    // 測っていない橋は、両端の高さを結ぶ線 + ゆるいアーチ
    const y = e.measured
      ? fitDeckEnds(e.y, e.step, e.L, t0, t1, r.type === 'steps' ? { grade: 0.45, minLen: 5 } : undefined) // 歩道橋の階段は急に
      : e.y.map((_, k) => {
        const t = nY > 1 ? Math.min(e.L, k * e.step) / (e.L || 1) : 0;
        return t0 + (t1 - t0) * t + Math.min(1.2, 0.01 * e.L) * 4 * t * (1 - t);
      });
    const { step, L } = e;
    // 幅: 並んだ way（歩道橋など）も含めた橋全体。左右で違う（親の way は端の車道のことがある。Pont Saint-Michel は北の端）
    const v = info.get(r), extL = v.extL + 0.3, extR = v.extR + 0.3;
    // lift(s, t): 橋面の中の一段高い所（歩道・トラムの帯。decks.js）の、車道の面からの高さ
    // rideL・rideR: 自転車の走れる幅（歩道の内側にも手すりのある橋。spandata.js の rideIn）
    const ride = r.span?.spec.rideIn;
    out.set(r, { pts: r.pts, y, step, length: L, half: Math.max(extL, extR), extL, extR, ...(ride && { rideL: v.extL - ride, rideR: v.extR - ride }), measured: e.measured, lift: (s, t) => groupPlan(info, r, rails)?.liftAt(s, t) || 0 });
  });
  terrain.setDecks([...out.values()]);
  deckCache.set(terrain, out);
  // 橋面のつぎ目（deckpatch.js）: 航空写真からなぞった輪郭の橋・端を岸壁まで延ばす・重なる橋どうしを 1 枚の面に
  const groups = [...out].map(([root, deck]) => ({ root, deck, plan: groupPlan(info, root, rails), rank: rankOf(root), corner: WIDE_CORNER.test(root.name || '') ? 12 : 0 })).filter((g) => g.plan);
  const shapes = planShapes(terrain, groups, traced);
  sinkUnderDecks(terrain, shapes);
  out.patches = terrain.deckPatches = planDeckPatches(terrain, groups, shapes);
  terrain.deckAreas = patchAreas(out.patches); // 街の歩道はこの面の縁で止める（streets.js）
  terrain.abutments = abutmentWalls(terrain, roads, waterDepthAt);
  return out;
}

// 橋面の下の地面を、橋面より下に抑える（利用者の指摘: 橋と岸のつなぎ目が変。橋の端のまわりの地面は橋面の高さまで
// 盛り上げてあり（raiseBridgeEnds）、5 m の格子の面が橋面から顔を出して、橋の上に広場や歩道の切れ端が重なっていた）。
// 橋の幅の中（+ 0.3 m）で、両端から 2 m より内側の格子点を、橋面 − すき間（端の近くは 0.25 m、端から 8 m で 0.9 m）まで
// 下げる。崖の 2 つの高さ（terrain.js の setCliffs）も同じに下げる。地形ごとに 1 回だけ。
// shapes: なぞった輪郭の橋（deckpatch.js の planShapes）。輪郭の中も同じに下げる
export function sinkUnderDecks(terrain, shapes = []) {
  if (!terrain || terrain.flat || terrain.decksSunk || !terrain.near) return 0;
  terrain.decksSunk = true;
  const g = terrain.near, D = g.data, DAT = terrain.datum;
  let n = 0;
  const cap = (k, lim) => {
    if (D[k] > lim) {
      D[k] = lim;
      n++;
    }
    const lv = terrain.cliffLevels?.get(k);
    if (lv) {
      lv[0] = Math.min(lv[0], lim);
      lv[1] = Math.min(lv[1], lim);
      terrain.levelCaps.set(k, Math.min(terrain.levelCaps.get(k) ?? Infinity, lim));
    }
  };
  for (const q of shapes) {
    const [x0, z0, x1, z1] = q.box, cs = [x0, x1].map((x) => g.ax * x + g.bx), rs = [z0, z1].map((z) => g.az * z + g.bz);
    for (let r = Math.max(0, Math.ceil(Math.min(...rs))); r <= Math.min(g.rows - 1, Math.floor(Math.max(...rs))); r++) {
      for (let c = Math.max(0, Math.ceil(Math.min(...cs))); c <= Math.min(g.cols - 1, Math.floor(Math.max(...cs))); c++) {
        const y = shapeFloor(q, (c - g.bx) / g.ax, (r - g.bz) / g.az);
        if (y != null) cap(r * g.cols + c, y + DAT);
      }
    }
  }
  for (const d of terrain.decks) {
    // 格子点 → いちばん近い線分での、橋の始点からの距離 s と横の位置 lat。ほかの線分で見ると、幅の広い橋の途中の折れ目から
    // 橋の幅の半径の中（橋の端より 15 m も先の道）まで橋の下に数えて、たもとの地面が 0.8 m 下がっていた（岸壁の上端が道を横切る
    // 白い帯に見えた: Pont Mendès-France・Avenue Jacques Chirac・Pont Garigliano）
    const under = new Map();
    let s0 = 0;
    for (let i = 0; i + 1 < d.pts.length; i++) {
      const [ax, az] = d.pts[i], [bx, bz] = d.pts[i + 1], len = Math.hypot(bx - ax, bz - az), R = d.half + 0.3;
      const c0 = Math.max(0, Math.ceil(g.ax * (Math.min(ax, bx) - R) + g.bx)), c1 = Math.min(g.cols - 1, Math.floor(g.ax * (Math.max(ax, bx) + R) + g.bx));
      const r0 = Math.max(0, Math.ceil(g.az * (Math.min(az, bz) - R) + g.bz)), r1 = Math.min(g.rows - 1, Math.floor(g.az * (Math.max(az, bz) + R) + g.bz));
      for (let r = r0; r <= r1; r++) {
        const z = (r - g.bz) / g.az;
        for (let c = c0; c <= c1; c++) {
          const x = (c - g.bx) / g.ax, cs = closestOnSegment(x, z, ax, az, bx, bz), k = r * g.cols + c, b = under.get(k);
          if (cs.d2 > R * R || (b && b.d2 <= cs.d2)) continue;
          under.set(k, { d2: cs.d2, s: s0 + cs.t * len, lat: (-(x - ax) * (bz - az) + (z - az) * (bx - ax)) / (len || 1) }); // 左が正
        }
      }
      s0 += len;
    }
    for (const [k, { s, lat }] of under) {
      if (d.extL != null && (lat > d.extL + 0.3 || lat < -d.extR - 0.3)) continue;
      const e = Math.min(s, d.length - s);
      if (e < 2) continue;
      cap(k, terrain.deckY(d, s) - (0.25 + 0.65 * Math.min(1, (e - 2) / 6)) + DAT);
    }
  }
  terrain.solveCliffs?.();
  return n;
}

// 陸の上の高速道路の高架の下をくぐる車道の両脇の擁壁（ユーザーのストリートビュー: A620 の下の Grande-Bretagne 通りは、
// 盛り土を支える淡いコンクリートの垂直な壁に赤い帯）。高架と交わる車道に沿って、交わる所から前後 ABUT_REACH m まで
// ABUT_STEP m ごとに道の縁から外へ地面を測り、道より 1 m 以上高くなる所（盛り土の斜面）があれば、その手前（道の縁から歩道の幅
// ABUT_WALK m 以上外）に盛り土の上（その先 10 m の最高）までの壁を立てる（道より ABUT_RISE m 以上高い所だけ）。ほかの道
// （盛り土を上る坂・階段）を横切る壁・ほかの車道の上に立つ壁は捨てる。
// 利用者のストリートビュー 210711: 擁壁は高架の下の短い橋台だけで、その手前は木と草の盛り土の斜面
// 地形の手直し（conditionUnderpasses、ground.js の buildGroundBase）で壁を決め、5 m の格子では垂直の段を表せないので、岸壁と同じく
// 壁は低い側の格子点の上に立てる: 壁の前と壁の裏 1 マス（UNDER_BACK m）の格子点を道の高さに下げ、その先 6 m を盛り土の上の高さに
// そろえる（壁の裏の斜面は道からは壁に隠れて見えない）。利用者の Street View 225619: A620 の下は両側とも歩道の先に垂直の壁
// （地形モデルは高架の下の地面を補間するので、道の端から斜面になり、車道が横に傾いて壁が斜面の途中に立っていた）
// 返り値: [{ ax, az, at, ab, bx, bz, bt, bb, nx, nz }]（at/ab: 上端・下端の y。n: 道の側に向く水平の向き）
const ABUT_REACH = 30, ABUT_STEP = 2, ABUT_RISE = 1.8, ABUT_WALK = 1.5, UNDER_BACK = 5.5, BRIDGE_END = 12;
function findUnderpassWalls(terrain, roads, inWater) {
  // 高架（両端の地面が交わる道より 3 m 以上高い高速道路の橋）の線
  const og = new Grid(50), osegs = [];
  for (const r of roads) {
    if (!r.bridge || r.tunnel || !MOTOR_TYPES.has(r.type)) continue;
    const endY = Math.min(terrain.h(...r.pts[0]), terrain.h(...r.pts[r.pts.length - 1]));
    for (let i = 0; i + 1 < r.pts.length; i++) {
      og.insertSegment(...r.pts[i], ...r.pts[i + 1], osegs.length);
      osegs.push([...r.pts[i], ...r.pts[i + 1], endY]);
    }
  }
  if (!osegs.length) return [];
  const all = new Grid(30), segs = [];
  for (const r of roads) {
    if (r.tunnel || (r.layer || 0) < 0) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      all.insertSegment(...r.pts[i], ...r.pts[i + 1], segs.length);
      segs.push([r, ...r.pts[i], ...r.pts[i + 1]]);
    }
  }
  // ほかの車道（並ぶ上下線の車道）の上か
  const onOtherCarriageway = (x, z, road) => {
    let hit = false;
    all.queryPoint(x, z, 20, (k) => {
      const [r, cx, cz, dx, dz] = segs[k];
      if (!hit && r !== road && !r.bridge && CAR_ROADS.has(r.type) && closestOnSegment(x, z, cx, cz, dx, dz).d2 < (r.width / 2 + 0.5) ** 2) hit = true;
    });
    return hit;
  };
  const walls = [];
  for (const road of roads) {
    if (!CAR_ROADS.has(road.type) || road.bridge || road.tunnel || road.pts.length < 2) continue;
    const fr = polyFrame(road.pts);
    // 高架と交わる所（道からの距離 s）
    const hits = [];
    for (let i = 0; i + 1 < road.pts.length; i++) {
      const [ax, az] = road.pts[i], [bx, bz] = road.pts[i + 1];
      og.query(Math.min(ax, bx), Math.min(az, bz), Math.max(ax, bx), Math.max(az, bz), (k) => {
        const [cx, cz, dx, dz, endY] = osegs[k];
        if (!segmentsCross(ax, az, bx, bz, cx, cz, dx, dz)) return;
        const den = (bx - ax) * (dz - cz) - (bz - az) * (dx - cx);
        if (Math.abs(den) < 1e-9) return;
        const t = ((cx - ax) * (dz - cz) - (cz - az) * (dx - cx)) / den;
        if (endY - terrain.h(ax + (bx - ax) * t, az + (bz - az) * t) > 3) hits.push(fr.cum[i] + t * Math.hypot(bx - ax, bz - az));
      });
    }
    if (!hits.length) continue;
    const ss = [];
    for (let s = 0; s <= fr.length; s += ABUT_STEP) if (hits.some((h) => Math.abs(s - h) <= ABUT_REACH)) ss.push(s);
    const hw = road.width / 2;
    for (const sd of [1, -1]) {
      let prev = null;
      const run = [];
      const flush = () => {
        // 上端を前後の 3 点でならして、隣どうしを壁でつなぐ
        const tops = run.map((p, i) => (run[Math.max(0, i - 1)].top + p.top + run[Math.min(run.length - 1, i + 1)].top) / 3);
        for (let i = 0; i + 1 < run.length; i++) {
          const A = run[i], B = run[i + 1];
          walls.push({ ax: A.x, az: A.z, at: tops[i], ab: A.y0 - 0.3, bx: B.x, bz: B.z, bt: tops[i + 1], bb: B.y0 - 0.3, nx: A.nx, nz: A.nz, road });
        }
        run.length = 0;
      };
      for (const s of ss) {
        if (prev != null && s - prev > ABUT_STEP + 1e-6) flush();
        prev = s;
        const [x, z] = fr.at(road.pts, s), [ux, uz] = fr.tangent(fr.locate(s)[0]);
        const nx = -uz * sd, nz = ux * sd, y0 = terrain.h(x, z);
        if (inWater(x, z)) {
          flush();
          continue;
        }
        let rise = 0;
        for (let d = hw + 0.5; d <= hw + 25; d += 0.5) {
          if (terrain.h(x + nx * d, z + nz * d) - y0 > 1) {
            rise = d;
            break;
          }
        }
        let top = -Infinity;
        if (rise) for (let d = rise; d <= rise + 10; d += 1) top = Math.max(top, terrain.h(x + nx * d, z + nz * d));
        const dw = Math.max(hw + ABUT_WALK, rise - 1), px = x + nx * dw, pz = z + nz * dw;
        if (!rise || top - y0 < ABUT_RISE || onOtherCarriageway(px, pz, road)) {
          flush();
          continue;
        }
        run.push({ x: px, z: pz, y0, top, nx: -nx, nz: -nz });
      }
      flush();
    }
  }
  // ほかの道（盛り土を上る坂・階段・歩道）を横切る壁は捨てる（頭の上を渡る橋は除く）
  return walls.filter((w) => {
    let hit = false;
    all.query(Math.min(w.ax, w.bx), Math.min(w.az, w.bz), Math.max(w.ax, w.bx), Math.max(w.az, w.bz), (k) => {
      const [r, cx, cz, dx, dz] = segs[k];
      if (!hit && r !== w.road && !r.bridge && segmentsCross(w.ax, w.az, w.bx, w.bz, cx, cz, dx, dz)) hit = true;
    });
    // 壁の裏（盛り土の側）のすぐそばを別の車道が壁の足元と同じ高さで通るなら、そこは盛り土ではなく分離帯（上下線の分かれた通りの
    // 真ん中。利用者のストリートビュー 225619: Grande-Bretagne 通りの高架の下に、車線のあいだの壁はない）
    const mx = (w.ax + w.bx) / 2, mz = (w.az + w.bz) / 2;
    for (const d of [1.5, 4, 7, 10]) {
      if (hit) break;
      const qx = mx - w.nx * d, qz = mz - w.nz * d;
      all.queryPoint(qx, qz, 20, (k) => {
        const [r, cx, cz, dx, dz] = segs[k];
        if (hit || r === w.road || r.bridge || !CAR_ROADS.has(r.type)) return;
        if (closestOnSegment(qx, qz, cx, cz, dx, dz).d2 < (r.width / 2 + 0.5) ** 2 && terrain.h(qx, qz) < (w.ab + w.bb) / 2 + 1.5) hit = true;
      });
    }
    delete w.road;
    return !hit;
  });
}
// skip(x, z): ここには壁を立てない（標高から見つけた掘割りの壁がある所。railbridges.js の nearRailWall）
export function conditionUnderpasses(terrain, roads, inWater = () => false, { skip = null } = {}) {
  if (!terrain || terrain.flat || !terrain.near) return [];
  const kept = findUnderpassWalls(terrain, roads, inWater).filter((w) => !skip || !skip((w.ax + w.bx) / 2, (w.az + w.bz) / 2));
  // 格子点: 壁の前（3 m まで）と壁の裏 UNDER_BACK m を道の高さに下げ、その裏 6 m を壁の上端までそろえる。壁の裏の車道
  // （盛り土の上を通る道。conditionRoads の重み 1）は触らない。下げる方を後に書く（道の側を平らに保つ）
  const g = terrain.near, D = g.data, DAT = terrain.datum, roadW = terrain.roadW;
  // 橋の端のまわり（BRIDGE_END m）も触らない（橋面の縦断面は端の地面の高さに合わせるので、壁の裏を下げると高架が下りてくる）
  const ends = new Grid(30);
  for (const r of roads) if (r.bridge && r.pts.length >= 2) for (const p of [r.pts[0], r.pts[r.pts.length - 1]]) ends.insertPoint(p[0], p[1], p);
  const nearEnd = (x, z) => {
    let hit = false;
    ends.queryPoint(x, z, BRIDGE_END, (p) => {
      if (!hit && Math.hypot(p[0] - x, p[1] - z) < BRIDGE_END) hit = true;
    });
    return hit;
  };
  const raise = new Map(), lower = new Map();
  for (const w of kept) {
    const R = UNDER_BACK + 6 + 3;
    const c0 = Math.max(0, Math.floor(g.ax * (Math.min(w.ax, w.bx) - R) + g.bx)), c1 = Math.min(g.cols - 1, Math.ceil(g.ax * (Math.max(w.ax, w.bx) + R) + g.bx));
    const r0 = Math.max(0, Math.floor(g.az * (Math.min(w.az, w.bz) - R) + g.bz)), r1 = Math.min(g.rows - 1, Math.ceil(g.az * (Math.max(w.az, w.bz) + R) + g.bz));
    for (let r = r0; r <= r1; r++) {
      const z = (r - g.bz) / g.az;
      for (let c = c0; c <= c1; c++) {
        const x = (c - g.bx) / g.ax, k = r * g.cols + c;
        if (Number.isNaN(D[k])) continue;
        // 壁の区間の横の点だけ（区間の端の点も含める。端より外は触らない）
        const ex = w.bx - w.ax, ez = w.bz - w.az, t = ((x - w.ax) * ex + (z - w.az) * ez) / (ex * ex + ez * ez || 1);
        if (t < -1e-6 || t > 1 + 1e-6) continue;
        const cs = { x: w.ax + ex * t, z: w.az + ez * t, t };
        const d = (x - cs.x) * w.nx + (z - cs.z) * w.nz;
        if (d < 0 && ((roadW && roadW[k] >= 0.99) || nearEnd(x, z))) continue;
        if (d > -UNDER_BACK && d <= 3) {
          const y = w.ab + 0.3 + (w.bb - w.ab) * cs.t + DAT;
          if (y < D[k] && !(lower.get(k) <= y)) lower.set(k, y);
        } else if (d <= -UNDER_BACK && d > -UNDER_BACK - 6) {
          const y = w.at + (w.bt - w.at) * cs.t + DAT;
          if (y > D[k] && !(raise.get(k) >= y)) raise.set(k, y);
        }
      }
    }
  }
  for (const [k, y] of raise) D[k] = y;
  for (const [k, y] of lower) D[k] = y;
  // 壁の裏の格子点を下げられなかった所（盛り土の上を通る車道）は壁の前から斜面になるので、壁を歩道の幅の中で斜面の足元へ寄せる
  for (const w of kept) {
    for (const e of ['a', 'b']) {
      const x = w[e + 'x'], z = w[e + 'z'], y0 = w[e + 'b'] + 0.3;
      let d = 0;
      while (d < ABUT_WALK - 0.3 && terrain.h(x + w.nx * d, z + w.nz * d) - y0 > 0.25) d += 0.25;
      w[e + 'x'] = x + w.nx * d;
      w[e + 'z'] = z + w.nz * d;
    }
  }
  return (terrain.underpass = kept);
}

// 高架の下の擁壁（setupDecks）。地形の手直しで決めた壁（conditionUnderpasses）を使う。手直しのない地形（テスト）は、高架と交わる
// 車道の脇の盛り土をその場で調べる
export function abutmentWalls(terrain, roads, waterDepthAt = () => 0) {
  if (!terrain || terrain.flat || !terrain.deck) return [];
  if (terrain.underpass) return terrain.underpass.map((w) => ({ ...w }));
  return findUnderpassWalls(terrain, roads, (x, z) => waterDepthAt(x, z) > 0);
}

// 擁壁の形: 道の側の面（ベージュのコンクリートに、上から 0.5 m と 0.83 m の細いテラコッタの帯）、厚さ 0.4 m の笠と裏の面
const ABUT_COL = { face: c3('#d6cbb8', 1.25), band: c3('#b5654c', 1.2), cap: c3('#d9d4ca', 1.2) }; // 利用者の Street View 225619: ベージュのコンクリートに細いテラコッタの帯 2 本
// 帯のあるコンクリートの面: 上端から下へ、面 0.5 m・帯 0.12 m・面 0.21 m・帯 0.12 m・残りは面（壁が低ければ下端で切る）。
// a・b: 両端 [x, z]（表が n を向く並び）、ta・tb: 上端、ba・bb: 下端の高さ。模様は打ち放しのコンクリート（4 m で 1 周）
// bands: false なら帯のない灰色の面
export function writeBandedConcrete(w, a, b, ta, tb, ba, bb, n, bands = true) {
  const L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, s = (a[0] * (b[0] - a[0]) + a[1] * (b[1] - a[1])) / L;
  const F = ABUT_COL.face, B = ABUT_COL.band;
  for (const [d0, d1, color] of bands ? [[0, 0.5, F], [0.5, 0.62, B], [0.62, 0.83, F], [0.83, 0.95, B], [0.95, Infinity, F]] : [[0, Infinity, PLAIN_CONCRETE]]) {
    const y0a = Math.max(ba, ta - d1), y0b = Math.max(bb, tb - d1), y1a = Math.max(ba, ta - d0), y1b = Math.max(bb, tb - d0);
    if (y1a <= y0a && y1b <= y0b) continue;
    w.quad([a[0], y0a, a[1]], [b[0], y0b, b[1]], [b[0], y1b, b[1]], [a[0], y1a, a[1]], n, [s / 4, y0a / 4], [(s + L) / 4, y0b / 4], [(s + L) / 4, y1b / 4], [s / 4, y1a / 4], color);
  }
}
const PLAIN_CONCRETE = c3('#c4bfb5');
export const CONCRETE_CAP = ABUT_COL.cap;
export function buildAbutments(list, mats) {
  const w = new MeshWriter();
  for (const q of list) {
    let { ax, az, at, ab, bx, bz, bt, bb } = q;
    const { nx, nz } = q;
    // 表の面（反時計回り）が n を向く並び
    if ((bx - ax) * nz - (bz - az) * nx < 0) [ax, az, at, ab, bx, bz, bt, bb] = [bx, bz, bt, bb, ax, az, at, ab];
    const th = 0.4, px = -nx * th, pz = -nz * th;
    writeBandedConcrete(w, [ax, az], [bx, bz], at, bt, ab, bb, [nx, 0, nz]);
    w.quad([ax, at, az], [ax + px, at, az + pz], [bx + px, bt, bz + pz], [bx, bt, bz], [0, 1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, ABUT_COL.cap);
    w.quad([bx + px, bb, bz + pz], [ax + px, ab, az + pz], [ax + px, at, az + pz], [bx + px, bt, bz + pz], [-nx, 0, -nz], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, ABUT_COL.face);
  }
  const m = new THREE.Mesh(w.toGeometry(), mats.concrete || mats.bridge);
  m.castShadow = true;
  m.receiveShadow = true;
  m.name = 'abutments';
  return m;
}

// 橋 root の頂点の高さの置き換え: 蛇腹より上（相対 y ≥ −1.5）は縦断面に載せ、下（アーチ・橋脚）は縦断面の 1.5 m 下から
// 水面（陸の上なら地面）まで引き延ばす。wet: 水の区間（相対の高さで作った水面の深さ depth。区間の外は最大の深さ）
// slab: 橋面からこの深さまでは橋面の縦断面に沿わせる（その下は水面・地面まで伸ばす）。陸の上の高架は桁の下面まで
// heightAt(x, z, s): 縦断面の代わりの高さ（橋どうしの重なる所。なければ null）
function deckMap(terrain, prof, wet, waterDepthAt, slab = 1.5, heightAt = null) {
  const dMax = Math.max(2, ...wet.map((w) => w.depth));
  const fr = polyFrame(prof.pts);
  const sAt = (x, z) => {
    let best = Infinity, s = 0;
    for (let i = 0; i + 1 < prof.pts.length; i++) {
      const c = closestOnSegment(x, z, ...prof.pts[i], ...prof.pts[i + 1]);
      if (c.d2 < best) {
        best = c.d2;
        s = fr.cum[i] + c.t * (fr.cum[i + 1] - fr.cum[i]);
      }
    }
    return s;
  };
  return (x, y, z) => {
    const s = sAt(x, z), D = heightAt?.(x, z, s) ?? terrain.deckY(prof, s);
    if (y >= -slab) return D + y;
    const dRef = Math.max(2, wet.find((w) => s >= w.s0 - 4 && s <= w.s1 + 4)?.depth ?? dMax);
    const low = waterDepthAt(x, z) > 0 ? terrain.waterLevel(x, z) : terrain.h(x, z);
    if (y < -dRef) return low + (y + dRef);
    const k = (D - 1.5 - low) / Math.max(0.5, dRef - 1.5);
    return D - 1.5 + (y + 1.5) * k;
  };
}

// 橋（tile の中の橋 bridges）を作る。allRoads: エリア全体の道路（並んだ橋のまとまりを調べる）。terrain: 地形（あれば橋面を縦断面に載せる）
// rails: 線路（橋の上のトラム）
export function buildBridges(bridges, allRoads, mats, waterDepthAt, clipRect, terrain = null, rails = []) {
  const info = bridgeGroups(allRoads);
  const decks = terrain && !terrain.flat ? deckCache.get(terrain) : null;
  const deck = new MeshWriter(decks ? { maxEdge: 5 } : {});
  const body = new MeshWriter(decks ? { maxEdge: 5 } : {});
  const walk = new MeshWriter(decks ? { maxEdge: 5 } : {}); // 石の橋の歩道（花崗岩の板）
  const marks = new MeshWriter(decks ? { maxEdge: 5 } : {}); // 橋面の標示
  const pave = new MeshWriter(decks ? { maxEdge: 5 } : {}); // 近代の橋の一段高い歩道・縁石・トラムの帯（decks.js）
  const frame = new MeshWriter(); // 点群で測った橋の桁・トラス・橋脚（spans.js。世界の高さで書くので w.map を使わない）
  const mural = new MeshWriter(decks ? { maxEdge: 5 } : {}); // 車道の絵（Pont Saint-Pierre）
  body.ashlar = new MeshWriter(decks ? { maxEdge: 5 } : {}); // 切石の面（石の橋の橋脚・水切り）
  frame.ashlar = new MeshWriter(); // 切石の面（Pont des Catalans の橋脚・橋台）
  const writers = [deck, body, body.ashlar, walk, marks, pave, mural];
  for (const road of bridges) {
    const v = info.get(road);
    if (!v) continue;
    const root = info.get(v.root);
    const prof = decks?.get(v.root);
    if (!root.style) root.style = bridgeStyle(v.root, root, waterDepthAt, prof ? (x, z) => terrain.waterLevel(x, z) : null, prof && ((s) => terrain.deckY(prof, s)));
    // 橋面のつぎ目（deckpatch.js）: この橋がかかる重なり
    const joints = prof ? decks.patches : null, zones = joints ? joints.zones.filter((q) => q.parts.some((p) => p.g.root === v.root)) : [];
    const map = prof ? deckMap(terrain, prof, root.style.wet, waterDepthAt, root.style.kind === 'overpass' ? OVERPASS_DEPTH + 0.01 : 1.5, zones.length ? zoneHeight(zones, v.root) : null) : null;
    const mapWith = (m) => {
      for (const w of writers) w.map = m;
    };
    mapWith(map);
    const plan = groupPlan(info, v.root, rails);
    withPalette(PALE_NAME.test(v.root.name || '') ? PALE : null, () => {
      if (plan) {
        if (isLane(road)) writeDeckMarks(marks, road, 0.09, clipRect, zoneCuts(zones, v.root, road));
        if (v.root === road) {
          const look = deckLook(road, root.style.kind), own = new Set(root.members), cornice = look.cornice ?? CORNICE;
          const open = (x, z, s) => info.onDeck(x, z, own) || (prof && s != null && inPatch(terrain, x, z, terrain.deckY(prof, s)));
          writePlannedDeck({ deck, pave, body, marks }, plan, look, { cornice, open, skip: joints?.skip.get(road) });
          for (const x of joints?.ext.get(road) || []) {
            if (!x) continue;
            mapWith(extMap(x));
            writeDeckExt({ deck, pave, body }, plan, x, look, { cornice, bottom: LAND_BOTTOM, soffit: COL.soffit });
          }
          for (const q of zones) {
            if (q.owner !== road) continue;
            mapWith((x, y, z) => q.H(x, z) + y);
            const kindOf = (r) => info.get(r).style?.kind ?? root.style.kind, lookOf = (r) => deckLook(r, kindOf(r));
            // なぞった橋は側面も下面もこの 1 枚の面で（桁の下面と同じ深さまで）
            const bottom = q.shape ? (q.parts.some((p) => kindOf(p.g.root) === 'modern') ? SLAB_BOTTOM : LAND_BOTTOM) : CORNICE;
            writeDeckZone({ deck, pave, body }, q, lookOf, { cornice: CORNICE, bottom, soffit: COL.soffit, open: (x, z, y) => onLevel(terrain, x, z, y) });
            if (q.shape) {
              // 路面の絵（塗った自転車レーン・横断歩道）と車道の中の島は、岸の車道の上へも続く
              writeSitePaint(marks, q);
              mapWith(landMap(terrain, q));
              writeSitePaint(marks, q, true);
              writeLandIsles(pave, q);
            }
          }
          mapWith(map);
          if (look.mural) writeDeckMural(mural, marks, plan);
          const poles = writeDeckCatenary(body, plan);
          if (look.lamps && !poles.length) writeDeckLamps(body, plan, { open: (x, z, s) => open(x, z, s) || !!prof?.hide?.some(([a, b]) => s >= a && s <= b) });
        } else for (const pts of plan.outside(road.pts)) {
          const m = pts[pts.length >> 1];
          if (joints && inPatch(terrain, m[0], m[1], terrain.deck(m[0], m[1]) ?? 0)) continue; // 延ばした橋面が代わりになる
          writeDeck({ deck, body, walk, marks: null }, { ...road, pts }, v.half, root.style.kind, info, clipRect);
        }
      } else writeDeck({ deck, body, walk, marks }, road, v.half, root.style.kind, info, clipRect);
      // 陸の上の高架は way ごとの桁（並んだ上下線の桁のあいだにすき間。利用者の Street View 225619: A620 の下から、上下線の
      // 桁のあいだに空が細く見える）。川の橋は親の way がまとまりの幅の本体を作る（間の水にすき間ができないように）
      if (root.style.kind === 'overpass') writeStructure(body, road, { ...root, extL: v.half, extR: v.half }, walk);
      else if (v.root === road && road.span && road.span.spec.form !== 'masonry') writeSpan(frame, road, root, road.span, spanLevels(road, root, prof, terrain, waterDepthAt));
      else if (v.root === road && !zones.some((q) => q.shape && q.parts.some((p) => p.g.root === road && p.full))) {
        writeStructure(body, road, prof?.hide ? { ...root, hide: prof.hide } : root, walk);
        // 陸の上の高架（A620 の Grande-Bretagne 通りの上。利用者のストリートビュー）は橋台から橋台まで 1 径間で、通りの中に橋脚はない
        if (prof && root.style.kind !== 'overpass') writeLandPiers(body, road, root, prof, terrain, waterDepthAt, Math.max(2, ...root.style.wet.map((w) => w.depth)));
      }
    });
    mapWith(null);
  }
  const g = new THREE.Group();
  g.name = 'bridges';
  for (const [w, mat, order] of [[deck, mats.deck, 0], [walk, mats.deckWalk || mats.deck, 0], [pave, mats.deckPave || mats.deck, 0], [mural, mats.deckMural, 0.4], [marks, mats.deckMarks, 0.5]]) {
    if (w.empty || !mat) continue;
    const m = new THREE.Mesh(w.toGeometry(), mat);
    m.receiveShadow = true;
    m.renderOrder = order; // 標示は橋面の後に描く（深度を書かない）
    g.add(m);
  }
  g.userData.lamps = [...(body.lampHeads || []), ...(frame.lampHeads || [])]; // 橋の街灯の灯具（夜の明かり。assemble.js・stream.js が小物の明かりに足す）
  for (const [w, mat] of [[body, mats.bridge], [frame, mats.bridge], [body.ashlar, mats.ashlar || mats.bridge], [frame.ashlar, mats.ashlar || mats.bridge]]) {
    if (w.empty) continue;
    const m = new THREE.Mesh(w.toGeometry(), mat);
    m.castShadow = true;
    m.receiveShadow = true;
    g.add(m);
  }
  return g;
}

// 点 (x, z) に、高さ y と同じ高さの橋面・地面が続くか（続けば橋の縁を立てない）
function onLevel(terrain, x, z, y) {
  let hit = inPatch(terrain, x, z, y);
  if (!hit) terrain.eachDeck(x, z, (d, s) => {
    if (Math.abs(terrain.deckY(d, s) - y) < 1) hit = true;
  });
  const g = terrain.top(x, z);
  return hit || (g > y - 0.45 && g < y + 2);
}

// 測った橋の本体（spans.js）に渡す高さ: deck(s) 橋面の縦断面、level(s) 橋脚の足元の水面（岸の上の橋脚は、いちばん近い
// 水の中の橋脚の水面。水のない橋は地面）、ground(s, t) 地面。地形のないときは橋面を 0 とした相対の高さ
function spanLevels(road, v, prof, terrain, waterDepthAt) {
  const fr = polyFrame(road.pts), O = offsets(road.pts, 1).L, c = (v.extL - v.extR) / 2;
  const at = (s, t = 0) => {
    const p = fr.at(road.pts, s), q = fr.at(O, s);
    return [p[0] + (q[0] - p[0]) * (t + c), p[1] + (q[1] - p[1]) * (t + c)];
  };
  if (!prof) {
    const d = Math.max(6, ...v.style.wet.map((w) => w.depth));
    return { deck: () => 0, level: () => -d, ground: () => -d };
  }
  const wet = [];
  for (let s = 1; s < fr.length; s += 2) if (waterDepthAt(...at(s)) > 0) wet.push([s, terrain.waterLevel(...at(s))]);
  const level = (s) => (wet.length ? wet.reduce((b, q) => (Math.abs(q[0] - s) < Math.abs(b[0] - s) ? q : b))[1] : terrain.h(...at(s)));
  return { deck: (s) => terrain.deckY(prof, s), level, ground: (s, t) => terrain.h(...at(s, t)) };
}

// 陸の上の高い橋（道路・線路を越える橋）: 橋面が地面より 2.5 m 以上高い所に、約 25 m ごとにコンクリートの橋脚
function writeLandPiers(w, road, v, prof, terrain, waterDepthAt, dRef) {
  const fr = polyFrame(road.pts);
  const n = Math.floor(fr.length / 25);
  for (let k = 1; k <= n; k++) {
    const s = (fr.length * k) / (n + 1);
    const [x, z] = fr.at(road.pts, s);
    if (waterDepthAt(x, z) > 0) continue;
    const D = terrain.deckY(prof, s);
    if (D - terrain.h(x, z) < 2.5) continue;
    const [ux, uz] = fr.tangent(fr.locate(s)[0]);
    const off = ((v.extL ?? 3) - (v.extR ?? 3)) / 2;
    writePier(w, x - uz * off, z + ux * off, ux, uz, ((v.extL ?? 3) + (v.extR ?? 3)) * 0.3, 0.6, 1.2, SLAB_BOTTOM, -dRef - 0.6, COL.concreteDark, true);
  }
}

// 橋の種類と、水の区間ごとのアーチの並び。levelAt(x, z) / deckAt(s): 地形があるときの水面と橋面の高さ（水の区間の深さを
// 本当の橋面から水面までの高さにして、アーチの大きさを本物の橋に合わせる）
export function bridgeStyle(road, v, waterDepthAt, levelAt = null, deckAt = null) {
  const fr = polyFrame(road.pts);
  const step = 1.5;
  const depths = [];
  for (let s = step / 2; s < fr.length; s += step) {
    const [x, z] = fr.at(road.pts, s);
    depths.push(waterDepthAt(x, z));
  }
  const wet = wetIntervals(depths, step).map((w) => ({ ...w, s1: Math.min(w.s1, fr.length) }));
  if (levelAt && deckAt) {
    for (const w of wet) {
      const hs = [];
      for (let s = w.s0; s <= w.s1; s += 4) hs.push(deckAt(s) - levelAt(...fr.at(road.pts, s)));
      hs.sort((a, b) => a - b);
      if (hs.length) w.depth = Math.max(w.depth, Math.min(18, hs[hs.length >> 1]));
    }
  }
  const members = v.members || [road];
  // 陸の上の高速道路・幹線道路の高架（A620 の Grande-Bretagne 通りの上など。写真: 淡いコンクリートの桁と青灰色の鉄の手すり）
  // ほかの陸の上の橋（道路・線路を越える坂・歩道橋。利用者の写真 NCM_0130: スタジアムの島へ下りる Allée Michel Viala の坂は、
  // 薄いコンクリートの桁の縁に金属の手すり。石の欄干ではない）は 'land'
  if (!wet.length) return { kind: members.some((m) => MOTOR_TYPES.has(m.type)) ? 'overpass' : 'land', wet };
  // 石の橋の一覧にない橋と、高速道路・幹線道路を含むまとまりは近代の橋
  if (!MASONRY_NAME.test(road.name || '') || members.some((m) => MOTOR_TYPES.has(m.type))) return { kind: 'modern', wet };
  const pontNeuf = road.name === 'Pont Neuf';
  const longest = wet.reduce((a, b) => (b.s1 - b.s0 > a.s1 - a.s0 ? b : a));
  // 橋脚の位置を測った石の橋（Pont du Halage de Tounis）: 橋脚から橋脚までのアーチ。両端は同じ間隔で橋の端まで
  if (road.span?.spec.form === 'masonry') {
    const P = road.span.piers, h = road.span.spec.pier / 2, gap = (P[P.length - 1] - P[0]) / (P.length - 1), ring = 0.6;
    const sup = [P[0] - gap, ...P, P[P.length - 1] + gap], depth = Math.max(...wet.map((w) => w.depth)), arches = [];
    for (let i = 0; i + 1 < sup.length; i++) {
      const s0 = Math.max(1.5, sup[i] + h), s1 = Math.min(fr.length - 1.5, sup[i + 1] - h), a = (s1 - s0) / 2;
      if (a > 3) arches.push({ c: s0 + a, a, ...archRise(a, depth, ring, 0.3), t: ring });
    }
    return { kind: 'arch', wet: [{ s0: 0, s1: fr.length, depth, ring, arches, piers: P.map((s) => ({ s0: s - h, s1: s + h })), a0: arches[0].c - arches[0].a, a1: arches[arches.length - 1].c + arches[arches.length - 1].a }] };
  }
  for (const w of wet) {
    const ring = pontNeuf ? 1.1 : 0.9;
    // way の端が水の中（橋が何本かの way に分かれている）なら、継ぎ目に橋脚の半分を残す
    const s0 = w.s0 < 1 ? 2.5 : w.s0, s1 = w.s1 > fr.length - 1 ? fr.length - 2.5 : w.s1;
    if (s1 - s0 < 6) continue;
    const maxRise = CORNICE - ring - 0.25 - (-w.depth + 0.7);
    if (maxRise < 1.5) continue;
    const target = ARCH_SPANS.find((q) => q.name.test(road.name || ''))?.span ?? Math.max(12, Math.min(32, maxRise / 0.24));
    const opts = pontNeuf && w === longest
      ? { ...PONT_NEUF, reverse: road.pts[0][0] > road.pts[road.pts.length - 1][0] }
      : { target, minSpan: target * 0.75, maxSpan: target * 1.25 };
    const lay = archLayout(s0, s1, opts);
    w.ring = ring;
    w.arches = lay.arches.map((ar) => ({ ...ar, ...archRise(ar.a, w.depth, ring, pontNeuf && w === longest ? 0.38 : 0.3), t: ring }));
    w.piers = lay.piers;
    w.pontNeuf = pontNeuf && w === longest;
    w.a0 = s0;
    w.a1 = s1;
  }
  const arched = wet.filter((w) => w.arches);
  return arched.length ? { kind: pontNeuf ? 'pontneuf' : 'arch', wet: arched } : { kind: 'flat', wet };
}

// ポン・ヌフの両端の取り付け道路: 橋の way の端（ほかの橋の way とつながらない端）から、橋でない同じ名前の車道を、
// 名前のあるほかの道が交わる所まで（40 m まで）たどった折れ線。名前のない細い道（歩道の上の側道・河岸へ下りる道。地図データに
// よっては橋の端のすぐ先でつながる）では止めない。返り値: [{ end: 橋の端 [x, z], pts: 端から外への折れ線, ways: Set, east }]
// （streets.js はこの道の歩道を作らず、ground.js が橋の歩道の続きを敷く）
export function pontNeufApproaches(roads) {
  const pn = roads.filter((r) => r.name === 'Pont Neuf' && CAR_ROADS.has(r.type) && !r.tunnel && r.pts.length >= 2);
  const bridge = pn.filter((r) => r.bridge), land = pn.filter((r) => !r.bridge);
  if (!bridge.length) return [];
  const near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 0.5;
  const ends = (r) => [r.pts[0], r.pts[r.pts.length - 1]];
  const others = roads.filter((r) => r.name && !pn.includes(r) && !r.tunnel && r.pts.length >= 2);
  const crossed = (p) => others.some((r) => r.pts.some((q) => near(p, q)));
  const out = [];
  const bEnds = bridge.flatMap((b) => ends(b).filter((p) => !bridge.some((o) => o !== b && ends(o).some((q) => near(p, q)))));
  for (const e of bEnds) {
    const pts = [e], ways = new Set();
    let len = 0;
    while (len < 40 && !(pts.length > 1 && crossed(pts[pts.length - 1]))) {
      const cur = pts[pts.length - 1];
      const nx = land.find((r) => !ways.has(r) && ends(r).some((q) => near(q, cur)));
      if (!nx) break;
      const seq = near(nx.pts[0], cur) ? nx.pts : nx.pts.slice().reverse();
      for (const p of seq.slice(1)) {
        len += Math.hypot(p[0] - pts[pts.length - 1][0], p[1] - pts[pts.length - 1][1]);
        pts.push(p);
      }
      ways.add(nx);
    }
    if (pts.length >= 2) out.push({ end: e, pts, ways, length: len });
  }
  // 東の端（x の大きい方）に印
  const xs = out.map((a) => a.end[0]);
  for (const a of out) a.east = a.end[0] === Math.max(...xs);
  return out;
}

// 車道の標示（中央線・バスレーン・自転車レーン。ポン・ヌフは写真 10・11）。橋の両端 4 m と、cuts（橋どうしの交差点）はあける
function writeDeckMarks(marks, road, y, clipRect, cuts = []) {
  const cum = [0];
  for (let i = 1; i < road.pts.length; i++) cum.push(cum[i - 1] + Math.hypot(road.pts[i][0] - road.pts[i - 1][0], road.pts[i][1] - road.pts[i - 1][1]));
  const total = cum[cum.length - 1];
  const clip = { minX: clipRect[0], minZ: clipRect[1], maxX: clipRect[2], maxZ: clipRect[3] };
  writeRoadMarkings(road, cum, laneLayout(road), [[-1, 4], ...cuts, [total - 4, total + 1]], clip, marks, marks, { y, solid: true });
}

// 橋面と欄干（way ごと）。並んだ橋の橋面の上には欄干を立てない
function writeDeck({ deck, body, walk, marks }, road, half, kind, info, clipRect) {
  const topY = CAR_ROADS.has(road.type) ? 0.08 : 0.14; // 歩道橋は少し高くして、重なっても Z ファイティングしないように
  const st = roadStyle(road);
  const modern = kind === 'modern' || kind === 'overpass' || kind === 'land';
  const car = CAR_ROADS.has(road.type) && st.tex === 'asphalt';
  if (car && marks) writeDeckMarks(marks, road, topY + 0.01, clipRect);
  for (const pts of clipPolylineToRect(road.pts, ...clipRect)) {
    if (pts.length < 2) continue;
    // 車道の橋は、車道の両側を明るい歩道に（暗いアスファルトのテクスチャを明るくする色）。
    // 石の橋は淡い花崗岩の板の歩道（写真 10・11）と、車道の縁の濃い石の帯（縁石）。並んだ橋の内側は今までどおり
    const stone = car && !modern && kind !== 'flat';
    writeDeckRibbon(deck, pts, half, car ? road.width / 2 : half, topY, st.tex === 'asphalt' ? st.color : c3('#c9c4ba'), c3('#e2d8ca', 1.6), stone ? { walk, road, info } : null);
    const edge = offsets(pts, half);
    const cor = offsets(pts, half + 0.3);
    const par = offsets(pts, half + 0.1);
    const inner = offsets(pts, half - (modern ? 0.3 : 0.4));
    for (const k of ['L', 'R']) {
      const side = edge[k], sgn = k === 'L' ? 1 : -1;
      for (let i = 0; i + 1 < side.length; i++) {
        const a = side[i], b = side[i + 1];
        const dx = b[0] - a[0], dz = b[1] - a[1];
        const l = Math.hypot(dx, dz) || 1;
        const n = [(-dz / l) * sgn, 0, (dx / l) * sgn]; // 外向き
        if (info.onDeck((a[0] + b[0]) / 2 + n[0] * 0.8, (a[1] + b[1]) / 2 + n[2] * 0.8, road)) continue;
        const ia = inner[k][i], ib = inner[k][i + 1];
        const ni = [-n[0], 0, -n[2]], up = [0, 1, 0], down = [0, -1, 0];
        const uvs = (y0, y1) => [[0, y0 / 20], [l / 8, y0 / 20], [l / 8, y1 / 20], [0, y1 / 20]]; // 石の目地の大きさ
        const vq = (p, q, y0, y1, nn, col) => body.quad([p[0], y0, p[1]], [q[0], y0, q[1]], [q[0], y1, q[1]], [p[0], y1, p[1]], nn, ...uvs(y0, y1), col);
        const hq = (p, q, r, s, y, nn, col) => body.quad([p[0], y, p[1]], [q[0], y, q[1]], [r[0], y, r[1]], [s[0], y, s[1]], nn, [0, 0], [l / 4, 0], [l / 4, 0.1], [0, 0.1], col);
        if (kind === 'overpass' || kind === 'land') {
          // コンクリートの縁（0.35 m）の上に青灰色の鉄の手すり（支柱 1.6 m おき・上と中の横桟、高さ 1.1 m）
          // 縁は模様のない打ち放し（石の目地のテクスチャにしない。利用者の Street View 225619: 平らな淡いコンクリートの桁）
          const ct = topY + 0.35, rt = topY + 1.1;
          const pq = (p, q, r, s, y0, y1, nn) => body.quad([p[0], y0, p[1]], [q[0], y0, q[1]], [r[0], y1, r[1]], [s[0], y1, s[1]], nn, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, COL.concrete);
          pq(a, b, b, a, CORNICE, ct, n);
          pq(a, b, ib, ia, ct, ct, up);
          pq(ia, ib, ib, ia, topY, ct, ni);
          const ma = [(a[0] + ia[0]) / 2, (a[1] + ia[1]) / 2], mb = [(b[0] + ib[0]) / 2, (b[1] + ib[1]) / 2];
          const tx = (mb[0] - ma[0]) / l, tz = (mb[1] - ma[1]) / l, ox = n[0] * 0.03, oz = n[2] * 0.03;
          for (const y of [rt, topY + 0.7]) {
            body.quad([ma[0] + ox, y - 0.06, ma[1] + oz], [mb[0] + ox, y - 0.06, mb[1] + oz], [mb[0] + ox, y, mb[1] + oz], [ma[0] + ox, y, ma[1] + oz], n, [0, 0], [1, 0], [1, 1], [0, 1], COL.railing);
            body.quad([mb[0] - ox, y - 0.06, mb[1] - oz], [ma[0] - ox, y - 0.06, ma[1] - oz], [ma[0] - ox, y, ma[1] - oz], [mb[0] - ox, y, mb[1] - oz], ni, [0, 0], [1, 0], [1, 1], [0, 1], COL.railing);
          }
          for (let d = 0.8; d < l; d += 1.6) {
            const px = ma[0] + tx * d, pz = ma[1] + tz * d;
            for (const sg of [1, -1]) {
              const qx = px + n[0] * 0.04 * sg, qz = pz + n[2] * 0.04 * sg;
              body.quad([qx - tx * 0.04, ct, qz - tz * 0.04], [qx + tx * 0.04, ct, qz + tz * 0.04], [qx + tx * 0.04, rt, qz + tz * 0.04], [qx - tx * 0.04, rt, qz - tz * 0.04], sg > 0 ? n : ni, [0, 0], [1, 0], [1, 1], [0, 1], COL.railing);
            }
          }
          continue;
        }
        if (modern) {
          const top = topY + 0.95;
          vq(a, b, CORNICE, top, n, COL.concrete);
          hq(a, b, ib, ia, top, up, COL.concrete);
          vq(ia, ib, topY, top, ni, COL.concrete);
          continue;
        }
        // 石の蛇腹（30 cm 張り出す）と、その上の石の欄干（笠石付き）
        const ca = cor[k][i], cb = cor[k][i + 1], pa = par[k][i], pb = par[k][i + 1];
        const ct = topY + 0.15, top = topY + PARAPET;
        vq(ca, cb, CORNICE, ct, n, COL.cornice);
        hq(a, b, cb, ca, CORNICE, down, COL.cornice);
        hq(pa, pb, cb, ca, ct, up, COL.cornice);
        // 欄干の面は淡い切り石（写真 10・11: 淡い石の約 1 m の欄干）。レンガではなく花崗岩の板のテクスチャ（walk。
        // 2.4 m で 1 周: 長さ 1.2 m・高さ 0.6 m の石。目地は細い横の線）に暖かい白の色をかける
        // 風雨のしみ: 区間ごとに少しずつ暗く・灰色がかった石（利用者の写真 NCM_0112・0123・211139: 地衣類の黒ずみの斑）
        const h = hash01(Math.round((a[0] + b[0]) * 3 + (a[1] + b[1]) * 7), 11), wk = h < 0.25 ? 0.82 + h * 0.4 : 0.93 + h * 0.07;
        const stoneC = PARAPET_STONE.map((c, j) => c * wk * (j === 2 ? 0.98 : 1)), copeC = COPING_STONE.map((c) => c * (0.9 + h * 0.1));
        const sq = (p, q, y0, y1, nn) => walk.quad([p[0], y0, p[1]], [q[0], y0, q[1]], [q[0], y1, q[1]], [p[0], y1, p[1]], nn, [0, y0 / 2.4], [l / 2.4, y0 / 2.4], [l / 2.4, y1 / 2.4], [0, y1 / 2.4], stoneC);
        sq(pa, pb, ct, top - 0.06, n);
        sq(ia, ib, topY, top - 0.06, ni);
        // 笠石: 丸く盛り上がった淡い石（利用者の写真 NCM_0112・0123: 厚い欄干の上は丸い笠）。外から内へ半円を 5 つの面で
        const R = 5, rise = 0.14;
        const cp = (j) => {
          const th = (Math.PI * j) / R, f = (1 - Math.cos(th)) / 2, y = top - 0.06 + Math.sin(th) * rise;
          return { a: [pa[0] + (ia[0] - pa[0]) * f, pa[1] + (ia[1] - pa[1]) * f], b: [pb[0] + (ib[0] - pb[0]) * f, pb[1] + (ib[1] - pb[1]) * f], y, th };
        };
        for (let j = 0; j < R; j++) {
          const q0 = cp(j), q1 = cp(j + 1), tm = (q0.th + q1.th) / 2, cn = Math.cos(tm), sn = Math.sin(tm);
          const nn = [n[0] * cn + 0, sn, n[2] * cn];
          walk.quad([q0.a[0], q0.y, q0.a[1]], [q0.b[0], q0.y, q0.b[1]], [q1.b[0], q1.y, q1.b[1]], [q1.a[0], q1.y, q1.a[1]], nn, [0, 0.1 + j * 0.04], [l / 2.4, 0.1 + j * 0.04], [l / 2.4, 0.14 + j * 0.04], [0, 0.14 + j * 0.04], copeC);
        }
        // 欄干の端（橋の way の端で欄干が終わる所）: 切り口をふさぐ端の石（蛇腹・欄干・丸い笠の断面）
        const wayEnd = (q) => [road.pts[0], road.pts[road.pts.length - 1]].some((e) => Math.hypot(e[0] - q[0], e[1] - q[1]) < 0.05); // 区画の切れ目でなく way の端
        for (const [atEnd, p, pi, pc, sgnU] of [[i === 0 && wayEnd(pts[0]), a, ia, ca, -1], [i + 2 === side.length && wayEnd(pts[pts.length - 1]), b, ib, cb, 1]]) {
          if (!atEnd) continue;
          const ux = (dx / l) * sgnU, uz = (dz / l) * sgnU, nu = [ux, 0, uz];
          const pp = sgnU < 0 ? pa : pb;
          const prof = [[pp, ct], [pp, top - 0.06]];
          for (let j = 1; j < R; j++) {
            const th = (Math.PI * j) / R, f = (1 - Math.cos(th)) / 2;
            prof.push([[pp[0] + (pi[0] - pp[0]) * f, pp[1] + (pi[1] - pp[1]) * f], top - 0.06 + Math.sin(th) * rise]);
          }
          prof.push([pi, top - 0.06], [pi, topY]);
          const V = prof.map(([q, y]) => [q[0], y, q[1]]);
          const c0 = [(pp[0] + pi[0]) / 2, (ct + top) / 2, (pp[1] + pi[1]) / 2];
          for (let j = 0; j + 1 < V.length; j++) walk.tri(c0, V[j], V[j + 1], nu, [0, 0.1], [0.1, 0.1], [0.1, 0.2], stoneC);
          walk.tri(c0, V[V.length - 1], V[0], nu, [0, 0.1], [0.1, 0.1], [0.1, 0.2], stoneC);
          // 蛇腹の切り口
          body.quad([pc[0], CORNICE, pc[1]], [p[0], CORNICE, p[1]], [p[0], ct, p[1]], [pc[0], ct, pc[1]], nu, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, COL.cornice);
        }
      }
    }
  }
}

const COPING_STONE = c3('#f0e8da'); // 欄干の笠石
const PARAPET_STONE = c3('#fbf3e6'); // 欄干・街灯の台座の淡い切り石（花崗岩の板のテクスチャにかける色）
// 花崗岩の板と、縁石の濃い帯。利用者の写真（ポン・ヌフの歩道）: 板は中くらいの灰色 #8f8b84 前後（テクスチャの淡い色を暗くする）
// 歩道の花崗岩（利用者の写真・Street View: ポン・ヌフの歩道は灰色の花崗岩、車道の縁に濃い帯）
const GRANITE = c3('#a6a7a6'), GRANITE_EDGE = c3('#8c8d8c');
function writeDeckRibbon(w, pts, half, inner, y, color, sideColor, stone = null) {
  const up = [0, 1, 0];
  const uv = (p) => [p[0] / 4, -p[1] / 4];
  const strip = (A, B, col) => {
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = A[i], b = B[i], c = B[i + 1], d = A[i + 1];
      w.quad([a[0], y, a[1]], [b[0], y, b[1]], [c[0], y, c[1]], [d[0], y, d[1]], up, uv(a), uv(b), uv(c), uv(d), col);
    }
  };
  const out = offsets(pts, half);
  if (inner > half - 0.3) return strip(out.L, out.R, color);
  const mid = offsets(pts, inner);
  strip(mid.L, mid.R, color);
  if (!stone) {
    strip(out.L, mid.L, sideColor);
    strip(mid.R, out.R, sideColor);
    return;
  }
  // 花崗岩の板の歩道: テクスチャの u = 橋の向き（2.4 m で 1 枚）、v = 横。車道の縁から 0.35 m は濃い縁石の帯。
  // 並んだ橋の内側（外に別の橋面がある辺）は今までどおりの明るいアスファルト
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const band = offsets(pts, inner + 0.35);
  for (const [k, sgn] of [['L', 1], ['R', -1]]) {
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = out[k][i], b = out[k][i + 1];
      const nx = (a[0] - pts[i][0]) / half, nz = (a[1] - pts[i][1]) / half;
      if (stone.info.onDeck((a[0] + b[0]) / 2 + nx * 0.8, (a[1] + b[1]) / 2 + nz * 0.8, stone.road)) {
        const A = [mid[k][i], mid[k][i + 1]], B = [a, b];
        w.quad([A[0][0], y, A[0][1]], [B[0][0], y, B[0][1]], [B[1][0], y, B[1][1]], [A[1][0], y, A[1][1]], up, uv(A[0]), uv(B[0]), uv(B[1]), uv(A[1]), sideColor);
        continue;
      }
      const u0 = cum[i] / 2.4, u1 = cum[i + 1] / 2.4;
      const q = (P0, P1, t0, t1, col) => {
        const [p0, p1, p2, p3] = sgn > 0 ? [P0[i], P1[i], P1[i + 1], P0[i + 1]] : [P1[i], P0[i], P0[i + 1], P1[i + 1]];
        const [v0, v1] = sgn > 0 ? [t0, t1] : [t1, t0];
        stone.walk.quad([p0[0], y, p0[1]], [p1[0], y, p1[1]], [p2[0], y, p2[1]], [p3[0], y, p3[1]], up, [u0, v0], [u0, v1], [u1, v1], [u1, v0], col);
      };
      q(mid[k], band[k], 0, 0.35 / 2.4, GRANITE_EDGE);
      q(band[k], out[k], 0.35 / 2.4, (half - inner) / 2.4, GRANITE);
    }
  }
}

// 橋の本体（親の way だけ）: 側面・底・アーチ・橋脚・水切り・街灯
function writeStructure(w, road, v, stone = w) {
  const { kind, wet } = v.style;
  const pts = road.pts;
  const fr = polyFrame(pts);
  const lines = { 1: offsets(pts, v.extL).L, [-1]: offsets(pts, v.extR).R };
  const U = (s) => fr.tangent(fr.locate(s)[0]);
  const N = (sd, s) => {
    const [ux, uz] = U(s);
    return sd > 0 ? [-uz, 0, ux] : [uz, 0, -ux];
  };
  // 橋脚が川の流れに合わせて斜めの橋（spandata.js の skew）: 左の側面は skew m 手前、右の側面は先
  const skew = road.span?.spec.skew || 0;
  const P = (sd, s, y) => {
    const [x, z] = fr.at(lines[sd], skew ? Math.min(fr.length, Math.max(0, s - sd * skew)) : s);
    return [x, y, z];
  };
  // 側面の 2 次元の四角形（a..d: [s, y]）。stone: 石の目地の大きさのテクスチャ、'panel': 模様のない打ち放しのコンクリート
  // （テクスチャの 1 点だけを使う）
  const fq = (sd, a, b, c, d, color, stone = false) => {
    if (Math.abs((b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0])) + Math.abs((c[0] - b[0]) * (d[1] - b[1]) - (c[1] - b[1]) * (d[0] - b[0])) < 1e-4) return;
    const uv = (q) => (stone === 'panel' ? FLAT_UV : stone ? [(q[0] * sd) / ASHLAR.u, q[1] / ASHLAR.v] : [(q[0] * sd) / 4, q[1] / 4]);
    (stone === true ? w.ashlar || w : w).quad(P(sd, ...a), P(sd, ...b), P(sd, ...c), P(sd, ...d), N(sd, (a[0] + c[0]) / 2), uv(a), uv(b), uv(c), uv(d), color);
  };
  const fl = fr.length;
  const plainSides = (bottom, color, panel = false, under = color) => {
    // 平らな側面（bottom〜蛇腹）と底面（v.hide: なぞった輪郭の 1 枚の面が代わりになる区間は作らない）
    const hide = v.hide || [], ss = [...new Set([...fr.cum, ...hide.flat().filter((s) => s > 0 && s < fr.length)])].sort((a, b) => a - b);
    const off = (i) => hide.some(([a, b]) => (ss[i] + ss[i + 1]) / 2 > a && (ss[i] + ss[i + 1]) / 2 < b);
    for (const sd of [1, -1]) for (let i = 0; i + 1 < ss.length; i++) if (!off(i)) fq(sd, [ss[i], bottom], [ss[i + 1], bottom], [ss[i + 1], CORNICE], [ss[i], CORNICE], color, panel && 'panel');
    for (let i = 0; i + 1 < ss.length; i++) {
      if (off(i)) continue;
      const a = P(1, ss[i], bottom), b = P(-1, ss[i], bottom), c = P(-1, ss[i + 1], bottom), d = P(1, ss[i + 1], bottom);
      // 打ち放しの下面: 法線を上向きにして、空の明るさ（青みの灰色）で照らす（下向きの面は地面の照り返しの茶色だけになり、
      // 写真の灰色の下面より暗く茶色い）。桁の上面の影の中なので日は当たらない。面は下から見えるように並べる
      if (panel) {
        const n0 = w.nor.length;
        w.quad(a, b, c, d, [0, -1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, under);
        for (let j = n0; j < w.nor.length; j += 3) [w.nor[j], w.nor[j + 1], w.nor[j + 2]] = [0, 1, 0];
      }
      else w.quad(a, b, c, d, [0, -1, 0], [0, 0], [1, 0], [1, 1], [0, 1], under);
    }
  };
  if (kind === 'flat') return plainSides(LAND_BOTTOM, COL.flat);
  if (kind === 'land') return plainSides(LAND_BOTTOM, COL.concrete, true, COL.soffit);
  // 桁の高さ（写真の A620 は淡いコンクリートの厚い桁）。下面は日陰の灰色（暖かい色の照り返しで茶色くならないよう青みに寄せる）
  if (kind === 'overpass') return plainSides(-OVERPASS_DEPTH, COL.concrete, true, COL.soffit);
  if (kind === 'modern') {
    plainSides(SLAB_BOTTOM, COL.concrete, true, COL.soffit);
    for (const wt of wet) {
      const W = wt.s1 - wt.s0;
      const n = Math.max(1, Math.round(W / 45));
      for (let k = 1; k < n; k++) {
        const s = wt.s0 + (W * k) / n;
        const c = fr.at(pts, s), [ux, uz] = U(s);
        const off = (v.extL - v.extR) / 2;
        writePier(w, c[0] - uz * off, c[1] + ux * off, ux, uz, (v.extL + v.extR) * 0.32, 0.9, 1.6, SLAB_BOTTOM, -wt.depth - 0.6, COL.concreteDark, true);
      }
    }
    return;
  }

  // ---- アーチ橋 ----
  // 側面の下端の線（[s, y]、s の順）。陸の上は LAND_BOTTOM、橋脚と橋台は水の底まで、アーチは迫石の輪の外側の楕円
  const bottom = [];
  const push = (s, y) => {
    if (s < 0 || s > fl) return;
    bottom.push([s, y]);
  };
  // 陸（とアーチを作らない短い水）の上: 底は LAND_BOTTOM（底面も作る）
  const land = (s0, s1) => {
    const ss = [s0, ...fr.cum.filter((s) => s > s0 && s < s1), s1];
    for (const s of ss) push(s, LAND_BOTTOM);
    for (let i = 0; i + 1 < ss.length; i++) {
      if (ss[i + 1] - ss[i] < 1e-3) continue;
      const a = P(1, ss[i], LAND_BOTTOM), b = P(-1, ss[i], LAND_BOTTOM), c = P(-1, ss[i + 1], LAND_BOTTOM), d = P(1, ss[i + 1], LAND_BOTTOM);
      w.quad(a, b, c, d, [0, -1, 0], [0, 0], [1, 0], [1, 1], [0, 1], COL.brick);
    }
  };
  let cur = 0;
  const boxes = []; // 丸い穴（デグロワール）の正方形 [s0, s1, y0, y1]
  const oculi = [];
  for (const wt of wet) {
    const { arches, ring: t } = wt;
    const first = arches[0], last = arches[arches.length - 1];
    const deep = -wt.depth - 0.6;
    const a0 = Math.max(cur, first.c - first.a - t - 3);
    land(cur, a0);
    push(a0, deep);
    arches.forEach((ar, k) => {
      push(ar.c - ar.a - t, deep);
      const K = voussoirs(ar);
      for (let j = 0; j <= K; j++) {
        const th = Math.PI * (1 - j / K);
        push(...archPoint(ar, th, t));
      }
      push(ar.c + ar.a + t, deep);
      if (k + 1 < arches.length) push(arches[k + 1].c - arches[k + 1].a - t, deep);
    });
    const a1 = Math.min(fl, last.c + last.a + t + 3);
    push(a1, deep);
    cur = a1;
    // 橋脚の上の丸い穴（ポン・ヌフ）: 水切りの笠の上から蛇腹の下までに入る大きさで
    if (wt.pontNeuf) {
      wt.piers.forEach((p, k) => {
        const A = arches[k], B = arches[k + 1];
        const sc = (p.s0 + p.s1) / 2;
        const capTop = cutwaterTop(A, B) + 3 * CAP_STEP + CAP_TIP * 0.5; // 尖りの先は縁取りの下のレンガにかかってよい
        for (let r = 2.0; r >= 1.4; r -= 0.05) {
          const R = r + 0.75 + 0.2;
          let low = capTop;
          for (let q = -R; q <= R; q += 0.25) low = Math.max(low, archY(A, sc + q, t), archY(B, sc + q, t));
          const yc = low + R + 0.1;
          if (yc + R <= CORNICE - 0.15) {
            boxes.push([sc - R, sc + R, yc - R, yc + R]);
            oculi.push({ sc, yc, r, R });
            break;
          }
        }
      });
    }
  }
  land(cur, fl);

  // 側面（スパンドレル・橋脚の面・陸の上の壁）: 縦の短冊で、下は切石、上はレンガ
  const stoneTop = wet.length ? Math.max(...wet.flatMap((wt) => wt.arches.map((ar) => ar.spring))) + 0.2 : LAND_BOTTOM;
  for (const sd of [1, -1]) {
    columns((a, b, c, d, color, stone) => fq(sd, a, b, c, d, color, stone), bottom, CORNICE, boxes, [[stoneTop, COL.ashlar, true], [Infinity, COL.brick, false]]);
  }
  for (const wt of wet) {
    const t = wt.ring;
    const deep = -wt.depth - 0.6;
    for (const ar of wt.arches) {
      const K = voussoirs(ar);
      const I = (th) => archPoint(ar, th, 0);
      const O = (th) => archPoint(ar, th, t);
      for (const sd of [1, -1]) {
        // 迫石の輪: ポン・ヌフは白い石とレンガを交互に、ほかは石
        for (let j = 0; j < K; j++) {
          const t0 = Math.PI * (1 - j / K), t1 = Math.PI * (1 - (j + 1) / K);
          const col = wt.pontNeuf ? (j % 2 ? COL.brick : COL.stone) : j % 2 ? COL.stoneWarm : COL.stone;
          fq(sd, I(t0), I(t1), O(t1), O(t0), col, true);
        }
        // 起拱線より下の、輪の外側の橋脚の面
        fq(sd, [ar.c - ar.a - t, deep], [ar.c - ar.a, deep], [ar.c - ar.a, ar.spring], [ar.c - ar.a - t, ar.spring], COL.ashlar, true);
        fq(sd, [ar.c + ar.a, deep], [ar.c + ar.a + t, deep], [ar.c + ar.a + t, ar.spring], [ar.c + ar.a, ar.spring], COL.ashlar, true);
      }
      // 起拱線より下の橋脚・橋台の、アーチの開口に向いた面（幅いっぱい）
      for (const [s, sg] of [[ar.c - ar.a, 1], [ar.c + ar.a, -1]]) {
        const [ux, uz] = U(s);
        w.quad(P(1, s, deep), P(-1, s, deep), P(-1, s, ar.spring), P(1, s, ar.spring), [ux * sg, 0, uz * sg],
          [v.extL / 8, deep / 20], [-v.extR / 8, deep / 20], [-v.extR / 8, ar.spring / 20], [v.extL / 8, ar.spring / 20], COL.ashlar);
      }
      // アーチの下面（レンガのヴォールト）
      for (let j = 0; j < K; j++) {
        const t0 = Math.PI * (1 - j / K), t1 = Math.PI * (1 - (j + 1) / K);
        const p0 = I(t0), p1 = I(t1);
        const [ux, uz] = U((p0[0] + p1[0]) / 2);
        const [ns, ny] = archNormal(ar, (t0 + t1) / 2);
        const arc0 = (ar.a * (Math.PI - t0)) / 4, arc1 = (ar.a * (Math.PI - t1)) / 4;
        const nrm = [ux * ns, ny, uz * ns];
        if (!wt.pontNeuf) {
          w.quad(P(1, ...p0), P(-1, ...p0), P(-1, ...p1), P(1, ...p1), nrm,
            [arc0, v.extL / 4], [arc0, -v.extR / 4], [arc1, -v.extR / 4], [arc1, v.extL / 4], COL.vault);
          continue;
        }
        // ポン・ヌフ: レンガのヴォールトに、幅の向き 2.6 m ごとに淡い石の帯（石とレンガが交互のはしご。利用者の写真 NCM_0111）
        const W = v.extL + v.extR, n = Math.max(2, Math.round(W / 2.6));
        const at = (p, f) => {
          const A = P(1, ...p), B = P(-1, ...p);
          return [A[0] + (B[0] - A[0]) * f, A[1] + (B[1] - A[1]) * f, A[2] + (B[2] - A[2]) * f];
        };
        const uvAt = (arc, f) => [arc, (v.extL - W * f) / 4];
        for (let k = 0; k < n; k++) {
          const fa = k / n, fb = (k + 1) / n, fr = fb - 0.55 / W; // 帯は区画の終わりの 0.55 m
          w.quad(at(p0, fa), at(p0, fr), at(p1, fr), at(p1, fa), nrm, uvAt(arc0, fa), uvAt(arc0, fr), uvAt(arc1, fr), uvAt(arc1, fa), COL.vault);
          if (k + 1 < n) w.quad(at(p0, fr), at(p0, fb), at(p1, fb), at(p1, fr), nrm, uvAt(arc0, fr), uvAt(arc0, fb), uvAt(arc1, fb), uvAt(arc1, fr), j % 2 ? COL.vault : COL.stone);
          else w.quad(at(p0, fr), at(p0, fb), at(p1, fb), at(p1, fr), nrm, uvAt(arc0, fr), uvAt(arc0, fb), uvAt(arc1, fb), uvAt(arc1, fr), COL.vault);
        }
      }
    }
    // 水切り（上流・下流の両側）
    wt.piers.forEach((p, k) => {
      const A = wt.arches[k], B = wt.arches[k + 1];
      for (const sd of [1, -1]) writeCutwater(w, P, N, sd, p, deep, cutwaterTop(A, B), wt.pontNeuf);
    });
  }
  // 丸い穴: 縁取りの石（外側はぎざぎざ）、まわりのレンガ、橋を貫く筒
  for (const o of oculi) writeOculus(w, P, U, o);
  // ポン・ヌフの街灯
  for (const wt of wet) {
    if (!wt.pontNeuf) continue;
    for (let s = wt.a0 + 6; s < wt.a1 - 3; s += 26.5) {
      for (const sd of [1, -1]) {
        const half = sd > 0 ? v.extL : v.extR;
        const c = fr.at(pts, s), n = N(sd, s);
        // 台座は欄干の内側に沿って歩道の上に立つ（利用者の写真 0310_160523254）
        const x = c[0] + n[0] * (half - 0.8), z = c[1] + n[2] * (half - 0.8);
        writeLamp(w, x, z, U(s), 0.08, [-n[0], -n[2]], stone);
      }
    }
  }
}

// かご形のアーチ（楕円より肩の張った超楕円 |x/a|^p + |y/b|^p = 1）。th: 0〜π（π が左の付け根）、grow: 輪の外側へ広げる幅
const ARCH_P = 2.4;
function archPoint(ar, th, grow = 0) {
  const c = Math.cos(th), sn = Math.sin(th), e = 2 / ARCH_P;
  return [ar.c + (ar.a + grow) * Math.sign(c) * Math.abs(c) ** e, ar.spring + (ar.rise + grow) * Math.abs(sn) ** e];
}
// アーチの下面の内向きの法線（[s 方向, y 方向]）
function archNormal(ar, th) {
  const c = Math.cos(th), sn = Math.sin(th), q = (2 * (ARCH_P - 1)) / ARCH_P;
  const ns = (-Math.sign(c) * Math.abs(c) ** q) / ar.a, ny = -(Math.abs(sn) ** q) / Math.max(ar.rise, 0.1);
  const l = Math.hypot(ns, ny) || 1;
  return [ns / l, ny / l];
}
// s の位置での、輪の外側（grow）の高さ（アーチの外なら -Infinity）
export function archY(ar, s, grow = 0) {
  const x = Math.abs(s - ar.c) / (ar.a + grow);
  return x < 1 ? ar.spring + (ar.rise + grow) * (1 - x ** ARCH_P) ** (1 / ARCH_P) : -Infinity;
}

// アーチ 1 つの迫石の数（奇数にして両端を石にする）
function voussoirs(ar) {
  const K = Math.max(9, Math.round((Math.PI * (ar.a + ar.rise)) / 2 / 0.85));
  return K % 2 ? K : K + 1;
}

// 水切りの胴の上端: 両側の低い方のアーチの 1/3 ほどの高さ。笠は 22 cm の段 3 つと、50 cm の尖り
const CAP_STEP = 0.22, CAP_TIP = 0.5;
function cutwaterTop(A, B) {
  return Math.max(A.spring, B.spring) + 0.32 * Math.min(A.rise, B.rise);
}

// 縦の短冊で壁を埋める。bottom: 下端の折れ線 [s, y]（s の順。同じ s が続く所は段差）、top: 上端の高さ。
// boxes の中は穴の側で作るので、短冊を上下に分ける。bands: 下から順に [上端の高さ, 色, 石か]
export function columns(fq, bottom, top, boxes, bands) {
  const stack = (a, ya, b, yb, yTop) => {
    let ca = ya, cb = yb;
    if (yTop <= Math.max(ya, yb) + 1e-3) return;
    for (const [lv, color, stone] of bands) {
      const lim = Math.min(lv, yTop);
      if (lim <= Math.max(ca, cb) + 0.01) {
        if (lv >= yTop) break;
        continue;
      }
      fq([a, ca], [b, cb], [b, lim], [a, lim], color, stone);
      ca = cb = lim;
      if (lim >= yTop) break;
    }
  };
  for (let k = 0; k + 1 < bottom.length; k++) {
    const [s0, y0] = bottom[k], [s1, y1] = bottom[k + 1];
    if (s1 - s0 < 1e-3) continue;
    const cuts = [s0, s1];
    for (const q of boxes) for (const e of [q[0], q[1]]) if (e > s0 + 1e-3 && e < s1 - 1e-3) cuts.push(e);
    cuts.sort((a, b) => a - b);
    for (let j = 0; j + 1 < cuts.length; j++) {
      const a = cuts[j], b = cuts[j + 1];
      const ya = y0 + ((y1 - y0) * (a - s0)) / (s1 - s0), yb = y0 + ((y1 - y0) * (b - s0)) / (s1 - s0);
      const m = (a + b) / 2;
      const q = boxes.find((bx) => m > bx[0] && m < bx[1]);
      if (q) {
        stack(a, ya, b, yb, q[2]);
        stack(a, q[3], b, q[3], top);
      } else stack(a, ya, b, yb, top);
    }
  }
}

// 水切り: 橋脚から上流・下流に突き出た三角柱（胴は切石）と、段々のピラミッドの笠。ポン・ヌフは足元に低い石の台
function writeCutwater(w, P, N, sd, pier, deep, topY, big) {
  const mid = (pier.s0 + pier.s1) / 2;
  const n = N(sd, mid);
  const len = (pier.s1 - pier.s0) * (big ? 0.85 : 0.7);
  const xz = (q) => [q[0], q[2]];
  const A = xz(P(sd, pier.s0, 0)), B = xz(P(sd, pier.s1, 0)), M = xz(P(sd, mid, 0));
  // 橋の面の上の底辺 A-B と、外へ突き出た頂点。f で面の中点 M に向かって縮める
  const tri = (f) => {
    const sc = (p) => [M[0] + (p[0] - M[0]) * f, M[1] + (p[1] - M[1]) * f];
    return [sc(A), [M[0] + n[0] * len * f, M[1] + n[2] * len * f], sc(B)];
  };
  const prism = (t, y0, y1, color) => {
    const cx = (t[0][0] + t[1][0] + t[2][0]) / 3, cz = (t[0][1] + t[1][1] + t[2][1]) / 3;
    for (let i = 0; i < 2; i++) {
      const p = t[i], q = t[i + 1];
      const dx = q[0] - p[0], dz = q[1] - p[1];
      const l = Math.hypot(dx, dz) || 1;
      let nx = dz / l, nz = -dx / l;
      if (((p[0] + q[0]) / 2 - cx) * nx + ((p[1] + q[1]) / 2 - cz) * nz < 0) {
        nx = -nx;
        nz = -nz;
      }
      (w.ashlar || w).quad([p[0], y0, p[1]], [q[0], y0, q[1]], [q[0], y1, q[1]], [p[0], y1, p[1]], [nx, 0, nz],
        [0, y0 / ASHLAR.v], [l / ASHLAR.u, y0 / ASHLAR.v], [l / ASHLAR.u, y1 / ASHLAR.v], [0, y1 / ASHLAR.v], color);
    }
  };
  const flat = (t, y, color) => w.tri([t[0][0], y, t[0][1]], [t[1][0], y, t[1][1]], [t[2][0], y, t[2][1]], [0, 1, 0], [0, 0], [0.5, 0], [0, 0.5], color);
  const ring = (t0, t1, y, color) => {
    for (let i = 0; i < 2; i++) {
      const a = t0[i], b = t0[i + 1], c = t1[i + 1], d = t1[i];
      w.quad([a[0], y, a[1]], [b[0], y, b[1]], [c[0], y, c[1]], [d[0], y, d[1]], [0, 1, 0], [0, 0], [0.3, 0], [0.3, 0.3], [0, 0.3], color);
    }
  };
  const body = tri(1);
  if (big) {
    // 足元の低い台（水面の 0.35 m 上まで、胴より少し広い）
    const foot = [[A[0] - (B[0] - A[0]) * 0.06, A[1] - (B[1] - A[1]) * 0.06], [M[0] + n[0] * (len + 0.7), M[1] + n[2] * (len + 0.7)], [B[0] + (B[0] - A[0]) * 0.06, B[1] + (B[1] - A[1]) * 0.06]];
    const fy = deep + 0.95;
    prism(foot, deep, fy, COL.footing);
    ring(foot, body, fy, COL.footing);
  }
  prism(body, deep, topY, COL.nose);
  // 段々の笠（ポン・ヌフは 3 段＋尖り、ほかは 2 段＋尖り）
  const steps = big ? 3 : 2;
  let prev = body, y = topY;
  for (let k = 1; k <= steps; k++) {
    const f = 1 - k * (big ? 0.2 : 0.25);
    const t = tri(f);
    ring(prev, t, y, COL.ashlar);
    prism(t, y, y + CAP_STEP, COL.ashlar);
    prev = t;
    y += CAP_STEP;
  }
  // 頂点へすぼまる尖り（外向き＋上向きの法線）
  const apex = [M[0] + n[0] * len * 0.12, M[1] + n[2] * len * 0.12];
  const cx = (prev[0][0] + prev[1][0] + prev[2][0]) / 3, cz = (prev[0][1] + prev[1][1] + prev[2][1]) / 3;
  for (let i = 0; i < 2; i++) {
    const p = prev[i], q = prev[i + 1];
    const ox = (p[0] + q[0]) / 2 - cx, oz = (p[1] + q[1]) / 2 - cz;
    const ol = Math.hypot(ox, oz) || 1;
    w.tri([p[0], y, p[1]], [q[0], y, q[1]], [apex[0], y + CAP_TIP, apex[1]], [(ox / ol) * 0.8, 0.6, (oz / ol) * 0.8], [0, 0], [0.3, 0], [0.15, 0.2], COL.ashlar);
  }
  flat(prev, y - 0.001, COL.ashlar);
}

// 丸い穴（デグロワール）: 正方形 [sc±R, yc±R] の中を、穴の縁（石の迫石、外側はぎざぎざ）とレンガで埋め、橋を貫く筒を作る
function writeOculus(w, P, U, { sc, yc, r, R }) {
  const NA = 24; // 15° ごと（正方形の角 45° を含む）
  const pts = [];
  for (let j = 0; j <= NA; j++) {
    const th = (j / NA) * Math.PI * 2;
    const c = Math.cos(th), s = Math.sin(th);
    const sq = R / Math.max(Math.abs(c), Math.abs(s));
    const mid = r + 0.75 * (j % 2 ? 1 : 0.62);
    pts.push({ c, s, in: [sc + r * c, yc + r * s], mid: [sc + mid * c, yc + mid * s], out: [sc + sq * c, yc + sq * s] });
  }
  for (const sd of [1, -1]) {
    const [ux, uz] = U(sc);
    const n = sd > 0 ? [-uz, 0, ux] : [uz, 0, -ux];
    const q = (a, b, c, d, color, k) => w.quad(P(sd, ...a), P(sd, ...b), P(sd, ...c), P(sd, ...d), n,
      [(a[0] * sd) / k, a[1] / k], [(b[0] * sd) / k, b[1] / k], [(c[0] * sd) / k, c[1] / k], [(d[0] * sd) / k, d[1] / k], color);
    for (let j = 0; j < NA; j++) {
      const a = pts[j], b = pts[j + 1];
      q(a.in, b.in, b.mid, a.mid, j % 2 ? COL.stone : COL.stoneWarm, 6);
      q(a.mid, b.mid, b.out, a.out, COL.brick, 4);
    }
  }
  // 筒の内側（レンガ）
  for (let j = 0; j < NA; j++) {
    const a = pts[j], b = pts[j + 1];
    const [ux, uz] = U(sc);
    const cm = (a.c + b.c) / 2, sm = (a.s + b.s) / 2;
    const n = [-cm * ux, -sm, -cm * uz];
    w.quad(P(1, ...a.in), P(-1, ...a.in), P(-1, ...b.in), P(1, ...b.in), n, [j / 6, 0], [j / 6, 5], [(j + 1) / 6, 5], [(j + 1) / 6, 0], COL.vault);
  }
}

// 近代の橋の橋脚: 流れの方向（橋と直交）に尖った細い六角柱
// flat: 模様のない打ち放しのコンクリート（なければレンガ・石の目地のテクスチャ）
function writePier(w, x, z, ux, uz, halfAcross, nose, thick, top, bottom, color, flat = false) {
  const vx = -uz, vz = ux;
  const t = thick / 2;
  const pts = [
    [x + vx * (halfAcross + nose), z + vz * (halfAcross + nose)],
    [x + vx * halfAcross + ux * t, z + vz * halfAcross + uz * t],
    [x - vx * halfAcross + ux * t, z - vz * halfAcross + uz * t],
    [x - vx * (halfAcross + nose), z - vz * (halfAcross + nose)],
    [x - vx * halfAcross - ux * t, z - vz * halfAcross - uz * t],
    [x + vx * halfAcross - ux * t, z + vz * halfAcross - uz * t],
  ];
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[(i + 1) % pts.length];
    const dx = b[0] - a[0], dz = b[1] - a[1];
    const l = Math.hypot(dx, dz) || 1;
    let nx = dz / l, nz = -dx / l;
    if (((a[0] + b[0]) / 2 - x) * nx + ((a[1] + b[1]) / 2 - z) * nz < 0) {
      nx = -nx;
      nz = -nz;
    }
    const uv = flat ? [FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV] : [[0, top / 4], [l / 4, top / 4], [l / 4, bottom / 4], [0, bottom / 4]];
    w.quad([a[0], top, a[1]], [b[0], top, b[1]], [b[0], bottom, b[1]], [a[0], bottom, a[1]], [nx, 0, nz], ...uv, color);
  }
}

// ポン・ヌフの街灯（写真 10・11）: 欄干の中の石の台座、灰緑の鋳鉄の柱（高さ約 6.6 m）、車道の側へ曲がった白鳥の首の
// 腕（約 1.2 m）の先に吊り下げた灯具 1 つ。[ix, iz]: 車道の側（内向き）
function writeLamp(w, x, z, [ux, uz], baseY, [ix, iz], stone = w) {
  const vx = -uz, vz = ux;
  const box = (cx, cz, y0, y1, hu, hv, color, out = w, uvk = 0) => {
    const c = (a, b) => [cx + ux * a + vx * b, cz + uz * a + vz * b];
    const P4 = [c(-hu, -hv), c(hu, -hv), c(hu, hv), c(-hu, hv)];
    for (let i = 0; i < 4; i++) {
      const a = P4[i], b = P4[(i + 1) % 4];
      const mx = (a[0] + b[0]) / 2 - cx, mz = (a[1] + b[1]) / 2 - cz, ml = Math.hypot(mx, mz) || 1;
      // uvk 0: 塗った鋳鉄（模様なし）
      if (!uvk) out.quad([a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y1, b[1]], [a[0], y1, a[1]], [mx / ml, 0, mz / ml], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
      else out.quad([a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y1, b[1]], [a[0], y1, a[1]], [mx / ml, 0, mz / ml], [0, y0 * uvk], [0.2, y0 * uvk], [0.2, y1 * uvk], [0, y1 * uvk], color);
    }
    out.quad([P4[0][0], y1, P4[0][1]], [P4[1][0], y1, P4[1][1]], [P4[2][0], y1, P4[2][1]], [P4[3][0], y1, P4[3][1]], [0, 1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
  };
  const y0 = baseY;
  // 台座: 歩道の上に立つ鋳鉄の四角い足と、輪の付いた太い根元（利用者の写真 0310_160523254・NCM_0123・0124: 欄干に石の
  // 柱はなく、灰緑の鋳鉄の柱が歩道に直に立つ）
  box(x, z, y0, y0 + 0.32, 0.27, 0.27, COL.lamp);
  box(x, z, y0 + 0.32, y0 + 0.42, 0.22, 0.22, COL.lamp);
  box(x, z, y0 + 0.42, y0 + PARAPET + 0.9, 0.15, 0.15, COL.lamp); // 柱の根元
  for (const yr of [y0 + 1.15, y0 + PARAPET + 0.9]) box(x, z, yr - 0.06, yr + 0.06, 0.19, 0.19, COL.lamp); // 輪
  // 柱（6 角、上ほど細い）
  const yb = y0 + PARAPET + 0.9, yt = y0 + 6.6;
  for (let i = 0; i < 6; i++) {
    const a0 = (i / 6) * Math.PI * 2, a1 = ((i + 1) / 6) * Math.PI * 2, am = (a0 + a1) / 2;
    const p = (a, r, y) => [x + Math.cos(a) * r, y, z + Math.sin(a) * r];
    w.quad(p(a0, 0.12, yb), p(a1, 0.12, yb), p(a1, 0.065, yt), p(a0, 0.065, yt), [Math.cos(am), 0.05, Math.sin(am)], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, COL.lamp); // 塗った鋳鉄（模様なし）
  }
  // 白鳥の首の腕: [内への距離, 高さ] の 5 点を 4 本の角棒でつなぐ
  const arm = [[0, 6.5], [0.12, 6.95], [0.42, 7.22], [0.85, 7.28], [1.22, 7.15]];
  const r = 0.04;
  for (let k = 0; k + 1 < arm.length; k++) {
    const [h0, a0] = arm[k], [h1, a1] = arm[k + 1];
    const L = Math.hypot(h1 - h0, a1 - a0) || 1;
    const ph = -(a1 - a0) / L, py = (h1 - h0) / L; // 腕に直角な向き（腕の面の中で上側）
    const V = (h, a, du, dn) => [x + ix * (h + ph * dn) + ux * du, y0 + a + py * dn, z + iz * (h + ph * dn) + uz * du];
    // 面の向きは法線で決まる（MeshWriter が巻きの向きを合わせる）
    const q = ([du0, dn0], [du1, dn1], n) => w.quad(V(h0, a0, du0, dn0), V(h1, a1, du0, dn0), V(h1, a1, du1, dn1), V(h0, a0, du1, dn1), n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, COL.lamp);
    q([-r, -r], [-r, r], [-ux, 0, -uz]);
    q([r, -r], [r, r], [ux, 0, uz]);
    q([-r, r], [r, r], [ix * ph, py, iz * ph]);
    q([-r, -r], [r, -r], [-ix * ph, -py, -iz * ph]);
  }
  // 吊り下げの灯具（腕の先から下がる。笠・ガラス・下の飾り）
  const [hl, al] = arm[arm.length - 1];
  const lx = x + ix * hl, lz = z + iz * hl, ya = y0 + al;
  // 鐘の形の灯具（笠・下に広がるガラス・真鍮の帯・下の飾り）
  box(lx, lz, ya - 0.18, ya, 0.025, 0.025, COL.lamp);
  box(lx, lz, ya - 0.3, ya - 0.18, 0.22, 0.22, COL.lamp);
  box(lx, lz, ya - 0.45, ya - 0.3, 0.12, 0.12, COL.globe);
  box(lx, lz, ya - 0.6, ya - 0.45, 0.16, 0.16, COL.globe);
  box(lx, lz, ya - 0.64, ya - 0.6, 0.2, 0.2, COL.brass);
  box(lx, lz, ya - 0.76, ya - 0.64, 0.19, 0.19, COL.globe);
  box(lx, lz, ya - 0.84, ya - 0.76, 0.08, 0.08, COL.lamp);
  // 夜の明かり（furniture.js の光の玉と光のたまり）のために、灯具のガラスの中心と足元の世界の高さを覚える（橋面に載せる w.map があれば通す）
  const wy = (px, py, pz) => (w.map ? w.map(px, py, pz) : py);
  (w.lampHeads ||= []).push({ x: lx, z: lz, y: wy(x, y0, z), head: wy(lx, ya - 0.5, lz) });
}

function writeGlobe(w, x, y, z, r, color) {
  const lat = 4, lon = 6;
  const p = (i, j) => {
    const t = (i / lat) * Math.PI, f = (j / lon) * Math.PI * 2;
    return [x + Math.sin(t) * Math.cos(f) * r, y + Math.cos(t) * r, z + Math.sin(t) * Math.sin(f) * r];
  };
  for (let i = 0; i < lat; i++) {
    for (let j = 0; j < lon; j++) {
      const a = p(i, j), b = p(i, j + 1), c = p(i + 1, j + 1), d = p(i + 1, j);
      const m = [(a[0] + c[0]) / 2 - x, (a[1] + c[1]) / 2 - y, (a[2] + c[2]) / 2 - z];
      const ml = Math.hypot(...m) || 1;
      const n = [m[0] / ml, m[1] / ml, m[2] / ml];
      if (i === 0) w.tri(a, c, d, n, [0, 0], [1, 1], [0, 1], color);
      else if (i === lat - 1) w.tri(a, b, d, n, [0, 0], [1, 0], [0, 1], color);
      else w.quad(a, b, c, d, n, [0, 0], [1, 0], [1, 1], [0, 1], color);
    }
  }
}
