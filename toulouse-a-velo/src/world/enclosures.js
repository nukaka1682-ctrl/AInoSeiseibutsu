// 敷地を隔てる塀（data/walls.js で地籍と LiDAR から見つけたもの）と、LiDAR で見つけた木を、ローカル座標に直して作る。
// 塀はレンガ（ときどき漆喰）の壁に、瓦をのせた笠木。当たり判定も付ける。
// 見た目は Wikimedia Commons のトゥールーズのレンガ壁の写真を手本にしたテクスチャ（textures.js の makeEnclosureTexture）。
import * as THREE from 'three';
import { MeshWriter } from './meshwriter.js';
import { Grid, closestOnSegment, hash01, pointInRing } from '../geo.js';

const THICK = 0.4;
const HEDGE_OVER = 1.06; // 生け垣の上の面の張り出し（塀の笠木の 1.4 倍だと上だけ厚い茸の形になる）
const HEDGE_HALF = 0.45; // 塀のない生け垣（kind 'hedge'）の厚さの半分（写真帖 H09-124: 約 0.9 m）
const IVY_HALF = 0.35; // ツタに覆われた塀（kind 'ivy'）の厚さの半分（塀の芯と両側の葉）
const IVY_TINT = [1.6, 1.42, 0.7]; // ツタの葉の色（生け垣より黄緑。写真帖 J13-049・J14-013）
const CAP = [0.78, 0.45, 0.32]; // 笠木の瓦（瓦のテクスチャに掛ける色）
const FILL = [0.8, 0.78, 0.74]; // 土留めの上の平らな面（漆喰のテクスチャに掛ける、歩道の淡い花崗岩の板のような色。写真の D124 の歩道）

// walls: [経度 1, 緯度 1, 経度 2, 緯度 2, 高さ] の配列 → [[x1, z1, x2, z2, 高さ], ...]
export function projectWalls(walls, proj) {
  return walls.map(([lon1, lat1, lon2, lat2, h]) => [...proj.project(lat1, lon1), ...proj.project(lat2, lon2), h]);
}

// 道路の上にかかる部分は切り取る（LiDAR に写った大型車や門の上の構造物などの誤検出。道はふさがない）
export function clearRoads(segs, onRoad) {
  const out = [];
  for (const [ax, az, bx, bz, h] of segs) {
    const L = Math.hypot(bx - ax, bz - az);
    const n = Math.max(1, Math.ceil(L / 0.5));
    let start = -1;
    for (let k = 0; k <= n; k++) {
      const t = k / n;
      const free = k < n && !onRoad(ax + (bx - ax) * t, az + (bz - az) * t);
      if (free && start < 0) start = k;
      if (!free && start >= 0) {
        const t0 = start / n, t1 = Math.min(1, (k - (k === n ? 0 : 1)) / n);
        if ((t1 - t0) * L >= 1) out.push([ax + (bx - ax) * t0, az + (bz - az) * t0, ax + (bx - ax) * t1, az + (bz - az) * t1, h]);
        start = -1;
      }
    }
  }
  return out;
}

// LiDAR の誤検出らしい高い塀をならす（木・電柱・街灯が塀に見えたもの。ぽつんと短くて高い塀は細いレンガの柱に見える）。
// 焼いた塀は高さ TALL m 超が 4 割ほどある（実際の敷地の塀はたいてい 2〜3 m）。
// - 高さ TALL m 超で、ほかの塀の端が LONE m 以内にない（ひとつだけの）短い塀: 長さ 2 m 未満は捨て、4 m 未満は SHORT_CAP m に
// - それ以外の高い塀: 建物（buildings の外形）に端が付いていなければ TALL m に下げる（建物に付いた長い塀は残す）
const TALL = 4, SHORT_CAP = 2.5, ATTACH = 1.5, LONE = 1;
export function tameWalls(segs, buildings = []) {
  let grid = null; // 建物の索引（高い長い塀があるときだけ作る）
  const attached = (x, z) => {
    if (!grid) {
      grid = new Grid(40);
      buildings.forEach((b, i) => b.bounds && grid.insertBounds(b.bounds.minX - ATTACH, b.bounds.minZ - ATTACH, b.bounds.maxX + ATTACH, b.bounds.maxZ + ATTACH, i));
    }
    let hit = false;
    grid.queryPoint(x, z, 0, (k) => {
      if (hit) return;
      const r = buildings[k].outer;
      for (let i = 0, j = r.length - 1; i < r.length && !hit; j = i++) {
        if (closestOnSegment(x, z, r[j][0], r[j][1], r[i][0], r[i][1]).d2 < ATTACH * ATTACH) hit = true;
      }
    });
    return hit;
  };
  // 塀の端の索引（1 m のマス）
  const ends = new Map();
  const cell = (x, z) => `${Math.floor(x / LONE)},${Math.floor(z / LONE)}`;
  segs.forEach((sg, i) => {
    for (const [x, z] of [[sg[0], sg[1]], [sg[2], sg[3]]]) {
      const k = cell(x, z);
      const l = ends.get(k);
      if (l) l.push(i, x, z);
      else ends.set(k, [i, x, z]);
    }
  });
  const lone = (i) => {
    const sg = segs[i];
    for (const [x, z] of [[sg[0], sg[1]], [sg[2], sg[3]]]) {
      const cx = Math.floor(x / LONE), cz = Math.floor(z / LONE);
      for (let dx = -1; dx <= 1; dx++) {
        for (let dz = -1; dz <= 1; dz++) {
          const l = ends.get(`${cx + dx},${cz + dz}`);
          if (!l) continue;
          for (let k = 0; k < l.length; k += 3) if (l[k] !== i && (l[k + 1] - x) ** 2 + (l[k + 2] - z) ** 2 < LONE * LONE) return false;
        }
      }
    }
    return true;
  };
  const out = [];
  segs.forEach((sg, i) => {
    const [ax, az, bx, bz, h] = sg;
    if (h <= TALL) {
      out.push(sg);
      return;
    }
    const L = Math.hypot(bx - ax, bz - az);
    if (L < 4 && lone(i)) {
      if (L >= 2) out.push([ax, az, bx, bz, SHORT_CAP]);
      return;
    }
    out.push(attached(ax, az) || attached(bx, bz) ? sg : [ax, az, bx, bz, TALL]);
  });
  return out;
}

// trees: [経度, 緯度, 高さ, 半径] の配列 → buildTrees の点
export function projectTrees(trees, proj) {
  return trees.map(([lon, lat, h, r]) => {
    const [x, z] = proj.project(lat, lon);
    return { x, z, y: 0, h, r };
  });
}

// 写真で決まる塀（データにない擁壁など）: [緯度, 経度] の折れ線と高さ・面。利用者の写真 225015・224901:
// Rue Laganne の東の歩道沿いの、Cours Dillon を支える高さ約 3.2 m の漆喰の擁壁（上に Cours Dillon のプラタナス）。
// Rue Marie Magne より北（224901）は、擁壁が縦列駐車の車のすぐ脇まで寄り、西は庭を囲む古い赤レンガの高い塀
// （北の端の建物から南の集合住宅まで。parse.js の ROAD_FIXES で通りの線も実際の位置へずらす）。tint: 面の色に掛ける色
// （擁壁は写真では灰色の粗い漆喰）。rail: 高い側の地面からの高さ（既定は低い側から h、高い側から 1 m の胸壁）
const LAGANNE_GREY = [0.6, 0.72, 1]; // 漆喰のテクスチャ（ベージュ）を灰色に
const WAGNER_CONCRETE = [0.97, 0.95, 0.9]; // 打ち放しのコンクリートのテクスチャを、少し黄みの灰色に
const FENCE = [0.44, 0.47, 0.46]; // 壁の上の鉄の手すり（亜鉛めっきの灰色）
const GARDEN_CREAM = [[1.06, 1.03, 0.95], [1.1, 1.08, 1.04], [1.04, 0.95, 0.84]]; // 郊外の庭の塀の漆喰（クリーム・白・淡い黄土）
const PILLAR = 0.4; // 門の柱の幅（frontwalls.js の門の幅に含む）
// 庭の塀の上の格子柵の色（黒が多い。濃い灰色・濃い緑・白）
const GRILLE = [[0.12, 0.12, 0.13], [0.12, 0.12, 0.13], [0.14, 0.14, 0.15], [0.3, 0.32, 0.34], [0.3, 0.32, 0.34], [0.15, 0.25, 0.18], [0.85, 0.86, 0.84]];
const FIXED_WALLS = [
  { pts: [[43.595281, 1.435751], [43.5945, 1.435416], [43.594186, 1.43528], [43.593359, 1.434932], [43.593153, 1.434846]], h: 3.2, kind: 'render', tint: LAGANNE_GREY },
  { pts: [[43.595281, 1.435751], [43.595441, 1.435768], [43.596323, 1.436135], [43.59672, 1.436308]], h: 3.2, kind: 'render', tint: LAGANNE_GREY },
  { pts: [[43.59655, 1.436127], [43.595812, 1.435823]], h: 3.6, kind: 'brick' },
  // 利用者の Street View 225653: Avenue de Grande-Bretagne の西行きの北の歩道沿いの、Purpan の病院の敷地の高さ約 2.5 m の
  // サーモンピンクの漆喰の塀（航空写真で位置を決める。車道は盛り土で敷地より最大 1.7 m 高いが、塀は歩道から約 2.5 m）。
  // 写真では信号の先まで続く: 航空写真 2024 の塀の影で、病院へ入る脇道（信号）の手前まで延ばし、脇道の先にもう 1 区間
  { pts: [[43.606275, 1.401358], [43.605966, 1.402092], [43.605769, 1.402484], [43.605545, 1.402931], [43.60551, 1.403]], h: 2.5, kind: 'render', tint: [0.95, 0.72, 0.62], rail: 2.5 },
  { pts: [[43.60659, 1.400639], [43.606415, 1.401048]], h: 2.5, kind: 'render', tint: [0.95, 0.72, 0.62], rail: 2.5 },
  // 写真帖 K07-078〜123（2026 年 4 月）: Boulevard Richard Wagner の川側（北）は、上に並木のある堤防（LiDAR の地形で道より
  // 3〜4.5 m 高い）。西の端は草の斜面のままで、東経 1.4212 から堤防の裾の、車道の縁から約 1 m の所に灰色がかった
  // ベージュのコンクリートの壁（上に鉄の手すり）: 初めは低く（K07-093・096）、すぐ約 2 m（K07-081・084・099）。
  // その先はツタと生け垣で緑の壁（K07-102・116・119・088）、東の端は堤防の上の遊歩道を支える高さ約 3.5 m の擁壁
  // （K07-103・121）と、曲がり角の手前の手すりの壁（K07-104）。線は車道の中心線から川の側へ 4.6 m（航空写真）。
  // low: 高さ h を壁の足元の地面から測る（堤防の裾の壁は、後ろの高い地面に胸壁をのせた高さにしない）。fence: 上の鉄の手すりの高さ、
  // concrete: 笠木も瓦でなくコンクリート
  { pts: [[43.603753, 1.4212], [43.603688, 1.421586], [43.603669, 1.4217]], h: 1.3, kind: 'render', tint: WAGNER_CONCRETE, low: true, fence: 1.0, concrete: true },
  { pts: [[43.603669, 1.4217], [43.603573, 1.422254], [43.603462, 1.422817], [43.603445, 1.4229]], h: 2.1, kind: 'render', tint: WAGNER_CONCRETE, low: true, fence: 1.0, concrete: true },
  { pts: [[43.603445, 1.4229], [43.603397, 1.423129], [43.603293, 1.423625], [43.603276, 1.4237]], h: 2.2, kind: 'render', tint: [0.42, 0.58, 0.3], low: true, concrete: true },
  { pts: [[43.603276, 1.4237], [43.603171, 1.424162], [43.603124, 1.4243]], h: 3.2, kind: 'render', tint: WAGNER_CONCRETE, rail: 0.3, concrete: true },
  { pts: [[43.603124, 1.4243], [43.603107, 1.424348], [43.603045, 1.42447]], h: 2.4, kind: 'render', tint: WAGNER_CONCRETE, low: true, fence: 1.0, concrete: true },
  // Compans の Boulevard de l'Embouchure の運河の側（写真帖 H09-111〜161、2026 年 4 月）: 縁石のすぐ外に、刈り込んだ高さ約 1 m・
  // 厚さ約 0.9 m の生け垣が、運河へ下りる横断歩道の先から北東の工事の柵まで途切れずに続く（kind 'hedge': 塀のない生け垣だけ）
  { pts: [[43.613941, 1.43165], [43.613955, 1.431678], [43.614178, 1.432078], [43.614211, 1.432136], [43.614271, 1.432242], [43.614491, 1.432571], [43.6146, 1.43272]], h: 1.05, kind: 'hedge' },
  // その西、Pont du Béarnais の東から Compans の交差点の手前まで（写真帖 I08-005〜046・H08-122〜131、2026 年 4 月）も、運河の側の
  // 縁石の外（車道の中心から 4.2 m）に同じ生け垣。Passerelle Kléber Haedens の下と、運河へ下りる道の所はあける
  { pts: [[43.612254, 1.425317], [43.612267, 1.425452], [43.612277, 1.425503], [43.612318, 1.425713], [43.612403, 1.42616], [43.612456, 1.426434], [43.612477, 1.426537], [43.612741, 1.427801], [43.61275, 1.427841], [43.61279, 1.428033], [43.612952, 1.428807], [43.612957, 1.428825], [43.613013, 1.429089], [43.613041, 1.429181]], h: 1.05, kind: 'hedge' },
  { pts: [[43.613042, 1.429203], [43.6132, 1.429727], [43.613204, 1.429724], [43.613293, 1.430016], [43.613369, 1.430265], [43.613389, 1.43033], [43.613409, 1.430395], [43.613415, 1.430412], [43.613493, 1.430613], [43.613511, 1.430656]], h: 1.05, kind: 'hedge' },
  { pts: [[43.613532, 1.430709], [43.613619, 1.430931], [43.613698, 1.431125]], h: 1.05, kind: 'hedge' },
  // Terre-Cabade 墓地の南の塀（Avenue de la Gloire の北の歩道沿い。写真帖 J13-045〜J14-025、2026 年 9 月）: 西の端は淡いばら色の
  // 漆喰にレンガの柱の高さ約 3 m の塀、Rue de la Providence の先からは全体がツタ（黄緑の葉）に覆われた緑の壁で、後ろに糸杉。
  // LiDAR の塀（車道の中心線の北 5〜6.6 m、高さ 3.3〜3.9 m）はレンガの塀になっていた。線は中心線の北 6 m
  { pts: [[43.605826, 1.46045], [43.605889, 1.460815], [43.605927, 1.461]], h: 3, kind: 'render', tint: [0.98, 0.84, 0.74] },
  { pts: [[43.605927, 1.461], [43.605953, 1.461124], [43.606268, 1.462451], [43.606375, 1.463321], [43.60641, 1.463502], [43.606687, 1.464783], [43.606824, 1.465331], [43.607042, 1.466202], [43.607085, 1.466376]], h: 3.1, kind: 'ivy' },
  // 右岸の堤（digue des Amidonniers。dykes.js）の天端の遊歩道の陸の側（写真帖 J07-003〜028・K08-008〜012）: 赤い建物の先の
  // 月桂樹の高い生け垣と、スポーツ場の金網の先の、ツタに覆われた柵（垂直の壁の上の縁）
  { pts: [[43.604442, 1.427089], [43.604449, 1.426904], [43.60446, 1.426719], [43.604474, 1.426498]], h: 2.6, kind: 'hedge' },
  { pts: [[43.605038, 1.423683], [43.60508, 1.423506], [43.605137, 1.42327], [43.605193, 1.423034], [43.605226, 1.422893]], h: 2.6, kind: 'ivy' },
];
// 写真で決めた塀に沿う LiDAR の塀（同じ塀の測りの切れ端。レンガの短い高い塀になって、漆喰の塀の先に立っていた）は除く:
// 中点が写真の塀の線から FIXED_NEAR m 以内で、向きが 30° 以内（Purpan の塀の脇の 6.8 m の切れ端は線から 4 m）
const FIXED_NEAR = 5;
// 塀のない広場（利用者の写真: Square Charles-de-Gaulle とキャピトル広場は平らな舗装で、LiDAR で見つかる塀は
// 地下鉄の出入口・植え込みの縁・日よけ）。中点がこの名前の地図の多角形の中にある塀を除く
const WALL_FREE = /^(Square Charles de Gaulle|Place du Capitole)$/i;
// 塀のない円 [緯度, 経度, 半径 m]（利用者のストリートビュー 210837: Route de Bayonne のマクドナルドの敷地は低い植え込みの島の
// 駐車場で、LiDAR で見つかる塀は生け垣と車止め。利用者の写真 NCM_0101: メディアテークの南の小さな広場は開けた舗装で、
// LiDAR で見つかる短い高い塀は街灯・植え込み）
const WALL_FREE_DISCS = [[43.60828, 1.39535, 40], [43.609749, 1.455105, 22]];
export function clearNamedAreas(segs, areas, proj = null) {
  const rings = areas.filter((a) => WALL_FREE.test(a.name || '')).map((a) => a.outer);
  const discs = proj ? WALL_FREE_DISCS.map(([lat, lon, r]) => [...proj.project(lat, lon), r]) : [];
  // 写真で決めた塀・墓地の外周の塀に沿う LiDAR の塀は除く（同じ塀）
  let minX = Infinity, minZ = Infinity, maxX = -Infinity, maxZ = -Infinity;
  for (const [ax, az, bx, bz] of segs) [minX, minZ, maxX, maxZ] = [Math.min(minX, ax, bx), Math.min(minZ, az, bz), Math.max(maxX, ax, bx), Math.max(maxZ, az, bz)];
  const near = ([ax, az, bx, bz]) => Math.max(ax, bx) > minX - 10 && Math.min(ax, bx) < maxX + 10 && Math.max(az, bz) > minZ - 10 && Math.min(az, bz) < maxZ + 10;
  const fixed = proj ? fixedWalls(proj).concat(cemeteryWalls(areas)).filter(near) : [];
  if (!rings.length && !discs.length && !fixed.length) return segs;
  const nearFixed = (ax, az, bx, bz) => {
    const mx = (ax + bx) / 2, mz = (az + bz) / 2, L = Math.hypot(bx - ax, bz - az) || 1;
    return fixed.some(([fx, fz, gx, gz]) => {
      const M = Math.hypot(gx - fx, gz - fz) || 1;
      if (Math.abs(((bx - ax) * (gx - fx) + (bz - az) * (gz - fz)) / (L * M)) < Math.cos(Math.PI / 6)) return false;
      return closestOnSegment(mx, mz, fx, fz, gx, gz).d2 < FIXED_NEAR * FIXED_NEAR;
    });
  };
  return segs.filter(([ax, az, bx, bz]) => {
    const mx = (ax + bx) / 2, mz = (az + bz) / 2;
    return !rings.some((r) => pointInRing(mx, mz, r)) && !discs.some(([x, z, r]) => (mx - x) ** 2 + (mz - z) ** 2 < r * r) && !nearFixed(ax, az, bx, bz);
  });
}

// 旧市街の外の LiDAR の塀を庭の塀（kind 'garden'。buildEnclosures が漆喰の低い塀と生け垣にする）に。inOld(x, z): 旧市街か
export function gardenWalls(segs, inOld) {
  return segs.map((w) => (w.length === 5 && !inOld((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) ? [...w, 'garden'] : w));
}

// 範囲 bounds に中点が入る区間を [ax, az, bx, bz, h, kind, { tint, rail }] にして返す
export function fixedWalls(proj, bounds = null) {
  const out = [];
  for (const w of FIXED_WALLS) {
    const p = w.pts.map(([lat, lon]) => proj.project(lat, lon));
    for (let i = 0; i + 1 < p.length; i++) {
      const mx = (p[i][0] + p[i + 1][0]) / 2, mz = (p[i][1] + p[i + 1][1]) / 2;
      if (bounds && !(mx >= bounds.minX && mx < bounds.maxX && mz >= bounds.minZ && mz < bounds.maxZ)) continue;
      out.push([p[i][0], p[i][1], p[i + 1][0], p[i + 1][1], w.h, w.kind, { tint: w.tint, rail: w.rail, low: w.low, fence: w.fence, concrete: w.concrete }]);
    }
  }
  return out;
}

// 墓地の外周の塀（写真帖 I14-093〜J14-032 Terre-Cabade・M08-004〜M08-188 Saint-Cyprien: 歩道の際に高さ 2〜2.5 m の灰色の
// コンクリートの板・漆喰・石積みの塀が続き、上に糸杉と墓の屋根がのぞく。LiDAR では途切れ途切れか、見つからなかった）。
// 地図の墓地の外形（IGN の cimetiere）の辺に沿って。別の墓地と接する辺・写真で決めた塀（FIXED_WALLS）に沿う辺は除き、
// 道の上（門・通り抜けの小道）は clearRoads であける。辺は CEM_STEP m ほどに切る（タイルには中点の入る区間だけ）。
// 外形が道の上まで描かれた辺（Terre-Cabade の Chemin de Caillibens の北側: 道の中心から 2 m）は、塀を道の外まで
// 垂直にずらす（両側を CEM_NUDGE m ずつ試して近い方。門のように道が辺を横切るところは、ずらしても道の上なのであける）
// 塀の色は写真の雨に汚れた灰色（白すぎた）。Saint-Cyprien（左岸の 2 つ。写真帖 M08-001〜013 Chemin de la Néboude・M08-182）は
// 灰褐色の石積みで少し低い（CEM_STYLES: 墓地の外形の中心が入る緯度経度の範囲 [南, 西, 北, 東] ごとの高さと色）
const CEM_H = 2.4, CEM_STEP = 8, CEM_TINT = [0.72, 0.7, 0.66], CEM_NUDGE = 0.25, CEM_NUDGE_MAX = 4;
const CEM_STYLES = [{ box: [43.588, 1.424, 43.594, 1.433], h: 2, tint: [0.84, 0.78, 0.68] }];
export function cemeteryWalls(areas, proj = null, bounds = null, onRoad = null) {
  const cems = areas.filter((a) => a.type === 'cemetery');
  if (!cems.length) return [];
  const fixed = proj ? fixedWalls(proj) : [];
  const inOther = (a, x, z) => cems.some((o) => o !== a && x >= o.bounds.minX && x <= o.bounds.maxX && z >= o.bounds.minZ && z <= o.bounds.maxZ && pointInRing(x, z, o.outer));
  const segs = [];
  for (const a of cems) {
    const r = a.outer;
    const cx = (a.bounds.minX + a.bounds.maxX) / 2, cz = (a.bounds.minZ + a.bounds.maxZ) / 2;
    const ll = proj ? proj.unproject(cx, cz) : null;
    const style = (ll && CEM_STYLES.find(({ box: [s, w, n, e] }) => ll[0] >= s && ll[0] <= n && ll[1] >= w && ll[1] <= e)) || { h: CEM_H, tint: CEM_TINT };
    for (let i = 0; i < r.length; i++) {
      const [ax, az] = r[i], [bx, bz] = r[(i + 1) % r.length];
      const L = Math.hypot(bx - ax, bz - az);
      if (L < 0.5) continue;
      const nx = -(bz - az) / L, nz = (bx - ax) / L;
      const n = Math.max(1, Math.round(L / CEM_STEP));
      for (let k = 0; k < n; k++) {
        const x0 = ax + ((bx - ax) * k) / n, z0 = az + ((bz - az) * k) / n;
        const x1 = ax + ((bx - ax) * (k + 1)) / n, z1 = az + ((bz - az) * (k + 1)) / n;
        const mx = (x0 + x1) / 2, mz = (z0 + z1) / 2;
        if (bounds && !(mx >= bounds.minX && mx < bounds.maxX && mz >= bounds.minZ && mz < bounds.maxZ)) continue;
        if (inOther(a, mx + nx * 1.5, mz + nz * 1.5) || inOther(a, mx - nx * 1.5, mz - nz * 1.5)) continue;
        const along = fixed.some(([fx, fz, gx, gz]) => {
          const M = Math.hypot(gx - fx, gz - fz) || 1;
          return Math.abs(((x1 - x0) * (gx - fx) + (z1 - z0) * (gz - fz)) / ((L / n) * M)) > Math.cos(Math.PI / 6) && closestOnSegment(mx, mz, fx, fz, gx, gz).d2 < 64;
        });
        if (along) continue;
        let off = 0; // 道の上の辺は、中点が道の外に出るまでずらす
        if (onRoad && onRoad(mx, mz)) {
          for (let d = CEM_NUDGE; d <= CEM_NUDGE_MAX && !off; d += CEM_NUDGE) {
            if (!onRoad(mx + nx * d, mz + nz * d)) off = d;
            else if (!onRoad(mx - nx * d, mz - nz * d)) off = -d;
          }
        }
        segs.push([x0 + nx * off, z0 + nz * off, x1 + nx * off, z1 + nz * off, style.h, style.tint]);
      }
    }
  }
  // clearRoads は [ax, az, bx, bz, h] だけを返すので、色は高さで引く
  const tintOf = (h) => (CEM_STYLES.find((st) => st.h === h) || { tint: CEM_TINT }).tint;
  return (onRoad ? clearRoads(segs, onRoad) : segs).map(([ax, az, bx, bz, h]) => [ax, az, bx, bz, h, 'render', { tint: tintOf(h), concrete: true }]);
}

// 塀のメッシュ（materials は buildings.js の enclosureBrick・enclosureRender）。collision があれば当たり判定を足す
// terrain: 地形（塀を地面に沿わせる。y は地面からの高さ）
export function buildEnclosures(segs, materials, collision = null, terrain = null) {
  const o = { drape: terrain, lift: -0.05 }; // 少し地面に埋める（地面の細かい凹凸で浮かないように）
  const brick = new MeshWriter(o), render = new MeshWriter(o), cap = new MeshWriter(o);
  const sloped = terrain && !terrain.flat;
  // 生け垣の色: 葉のテクスチャ（materials.hedge）があれば少しずつ違う緑に、なければ漆喰の面を緑に
  const hedgeTint = (seed) => (materials.hedge ? [0.9 + hash01(seed, 9) * 0.2, 0.92 + hash01(seed, 10) * 0.16, 0.85 + hash01(seed, 11) * 0.2] : [0.3, 0.46, 0.22]);
  const plain = sloped ? { brick: new MeshWriter(), render: new MeshWriter(), cap: new MeshWriter(), fill: new MeshWriter(), hedge: new MeshWriter(), concrete: new MeshWriter(), grille: new MeshWriter() } : null;
  const metal = new MeshWriter(); // 壁の上の鉄の手すり（写真で決めた塀の fence）
  const hedges = new MeshWriter(o); // 平らな地面の生け垣（kind 'hedge'。地形の上は plain.hedge）
  for (const [ax, az, bx, bz, h, kind, { tint, rail, low, fence, concrete, color: gateColor } = {}] of segs) {
    const L = Math.hypot(bx - ax, bz - az);
    if (L < 0.5) continue;
    // 塀の面: kind（'render' | 'brick'）が決まっていなければ 4 本に 3 本はレンガ
    const pick = (seed) => (kind ? kind === 'render' : hash01(seed, 1) >= 0.75);
    if (kind === 'hedge' || kind === 'ivy') {
      // 塀のない生け垣（写真で決めた線）: 地面から h、上端は刈り込みのゆるいでこぼこ、厚さ HEDGE_HALF × 2。
      // ツタに覆われた塀（ivy）: 黄緑の葉の壁で、上端は垂れたり伸びたりして大きくでこぼこ
      const ivy = kind === 'ivy', half = ivy ? IVY_HALF : HEDGE_HALF;
      const seed = Math.floor(ax * 3.1) * 7919 + Math.floor(az * 2.3);
      const P = sloped
        ? wallProfile(terrain, ax, az, bx, bz, h, { rail: h, retain: Infinity, half, win: 1 })
        : [{ x: ax, z: az, base: -0.1, top: h }, { x: bx, z: bz, base: -0.1, top: h }];
      const tone = (c) => (ivy ? c.map((v, i) => v * IVY_TINT[i]) : c);
      writeSlopedWall(sloped ? plain.hedge : hedges, sloped ? plain.hedge : hedges, hedgeProfile(P, seed, ivy ? 0.6 : 0.14), seed, null, undefined, tone(hedgeTint(seed)), tone(hedgeTint(seed + 1).map((v) => v * 1.12)), half, HEDGE_OVER);
      if (collision) collision.addSegment(ax, az, bx, bz);
      continue;
    }
    if (kind === 'gate') {
      // 郊外の家の門（frontwalls.js。写真帖 E12-126・G08-258）: 両脇に漆喰の柱（幅 0.4 m、高さ h + 0.15 m）、そのあいだに
      // 地面から高さ h の鉄の格子の扉（閉まっている）。平らな地形のエリアでは描かない
      if (!sloped || L < 2 * PILLAR + 0.3) continue;
      const seed = Math.floor(ax * 3.1) * 7919 + Math.floor(az * 2.3);
      const ux = (bx - ax) / L, uz = (bz - az) / L;
      const cream = GARDEN_CREAM[Math.floor(hash01(seed, 7) * GARDEN_CREAM.length)];
      for (const [x0, z0] of [[ax, az], [bx - ux * PILLAR, bz - uz * PILLAR]]) {
        const P = wallProfile(terrain, x0, z0, x0 + ux * PILLAR, z0 + uz * PILLAR, h + 0.15, { rail: h + 0.15, retain: Infinity, step: PILLAR, half: PILLAR / 2 });
        writeSlopedWall(plain.render, plain.cap, P, seed, null, undefined, cream, CAP, PILLAR / 2, 1.15);
      }
      const G = wallProfile(terrain, ax + ux * PILLAR, az + uz * PILLAR, bx - ux * PILLAR, bz - uz * PILLAR, 0.02, { rail: 0.02, retain: Infinity, step: 1, win: 1 });
      writeGrille(plain.grille, G, h, gateColor || GRILLE[0]);
      if (collision) collision.addSegment(ax, az, bx, bz);
      continue;
    }
    if (sloped && kind === 'garden') {
      // 旧市街の外の庭の塀（街路写真帖 E08・F08・G07 など: 郊外の家の前は高さ約 1 m のクリーム色・白の漆喰の低い塀で、
      // 上は生け垣か鉄の格子柵か何もない。LiDAR の高さ 2 m 前後は生け垣ごとの高さ）: 漆喰の低い塀（1 m まで）と、高い塀の半分は
      // その上に生け垣（塀の高さまで）、3 分の 1 強は鉄の格子柵。土留めの塀（両側の地面の高さが違う）は普通の塀のまま
      const seed = Math.floor(ax * 3.1) * 7919 + Math.floor(az * 2.3);
      const full = wallProfile(terrain, ax, az, bx, bz, h, rail ? { rail } : undefined);
      if (!full.some((p) => p.fill)) {
        const low = wallProfile(terrain, ax, az, bx, bz, Math.min(h, 1.0), { rail: Math.min(h, 1.0) });
        const cream = GARDEN_CREAM[Math.floor(hash01(seed, 7) * GARDEN_CREAM.length)];
        writeSlopedWall(plain.render, plain.cap, low, seed, null, undefined, cream);
        const top = h > 1.3 ? hash01(seed, 8) : 1;
        if (top < 0.5) {
          // 生け垣: 厚さ約 0.7 m（塀からはみ出す）、上端は刈り込みのゆるいでこぼこ（0.5 m ごとに ±7 cm）、上の面も葉で覆う
          const hedge = hedgeProfile(low.map((p, i) => ({ x: p.x, z: p.z, base: p.top - 0.05, top: Math.max(p.top + 0.3, full[i].top + 0.1) })), seed);
          writeSlopedWall(plain.hedge, plain.hedge, hedge, seed, null, undefined, hedgeTint(seed), hedgeTint(seed + 1).map((v) => v * 1.12), 0.35, HEDGE_OVER);
        } else if (top < 0.85) {
          // 鉄の格子柵（写真帖 F08-031・F08-163: 黒・濃い灰色が多く、ときどき濃い緑・白）。高さは LiDAR の塀の高さまで（0.6〜1.2 m）
          const gh = Math.min(1.2, Math.max(0.6, h - 1.0));
          writeGrille(plain.grille, low, gh, GRILLE[Math.floor(hash01(seed, 13) * GRILLE.length)]);
        }
        if (collision) collision.addSegment(ax, az, bx, bz);
        continue;
      }
    }
    if (sloped) {
      // 地形の上: 地面にそのまま沿わせると、段差（河岸・土手）を斜めに横切る塀の上端が 5 m の格子ごとにのこぎりの歯になる。
      // 上端はなめらかな線（wallProfile）、下端は地面より下まで（地面に隠れる）の普通の面で作る
      const seed = Math.floor(ax * 3.1) * 7919 + Math.floor(az * 2.3);
      // low: 高さは足元の地面から h（土留めとみなさず、高い側に胸壁をのせた高さにしない）
      const P = wallProfile(terrain, ax, az, bx, bz, h, low ? { rail: h, retain: Infinity } : rail ? { rail } : undefined);
      // concrete: 打ち放しのコンクリートの壁で、笠木も瓦でなく同じコンクリート（写真帖 K07-084・099）
      const face = concrete ? plain.concrete : pick(seed) ? plain.render : plain.brick;
      writeSlopedWall(face, concrete ? plain.concrete : plain.cap, P, seed, plain.fill, undefined, tint, concrete ? (tint || [1, 1, 1]).map((v) => v * 0.94) : CAP);
      if (fence) writeFence(metal, P, fence);
      if (collision) collision.addSegment(ax, az, bx, bz);
      continue;
    }
    const ux = (bx - ax) / L, uz = (bz - az) / L;
    const nx = -uz * (THICK / 2), nz = ux * (THICK / 2);
    const seed = Math.floor(ax * 3.1) * 7919 + Math.floor(az * 2.3);
    const w = pick(seed) ? render : brick;
    const color = wallColor(seed, tint);
    const u0 = hash01(seed, 5) * 4; // 塀ごとにテクスチャの位置をずらす
    const top = h - 0.12;
    // 両側の面
    for (const s of [1, -1]) {
      const p = [ax + nx * s, az + nz * s], q = [bx + nx * s, bz + nz * s];
      w.quad([p[0], 0, p[1]], [q[0], 0, q[1]], [q[0], top, q[1]], [p[0], top, p[1]], [-uz * s, 0, ux * s],
        [u0, 0], [u0 + L / 4, 0], [u0 + L / 4, top / 4], [u0, top / 4], color);
    }
    // 端の面
    for (const [x, z, s] of [[ax, az, -1], [bx, bz, 1]]) {
      w.quad([x + nx, 0, z + nz], [x - nx, 0, z - nz], [x - nx, top, z - nz], [x + nx, top, z + nz], [ux * s, 0, uz * s],
        [0, 0], [THICK / 4, 0], [THICK / 4, top / 4], [0, top / 4], color);
    }
    // 笠木（少し張り出した瓦）
    const cx = nx * 1.4, cz = nz * 1.4, ex = ux * 0.05, ez = uz * 0.05;
    const c = [[ax - ex + cx, az - ez + cz], [bx + ex + cx, bz + ez + cz], [bx + ex - cx, bz + ez - cz], [ax - ex - cx, az - ez - cz]];
    const at = (i, y) => [c[i][0], y, c[i][1]];
    cap.quad(at(0, h), at(1, h), at(2, h), at(3, h), [0, 1, 0], [0, 0], [L / 1.6, 0], [L / 1.6, 0.35], [0, 0.35], CAP);
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) % 4;
      const ex2 = c[j][0] - c[i][0], ez2 = c[j][1] - c[i][1];
      const l = Math.hypot(ex2, ez2) || 1;
      cap.quad(at(i, top), at(j, top), at(j, h), at(i, h), [ez2 / l, 0, -ex2 / l], [0, 0], [l / 1.6, 0], [l / 1.6, 0.06], [0, 0.06], CAP);
    }
    if (fence) writeFence(metal, [{ x: ax, z: az, top: h }, { x: bx, z: bz, top: h }], fence);
    if (collision) collision.addSegment(ax, az, bx, bz);
  }
  const group = new THREE.Group();
  group.name = 'enclosure-walls';
  const list = [[brick, materials.enclosureBrick], [render, materials.enclosureRender], [cap, materials.roof]];
  if (plain) list.push([plain.brick, materials.enclosureBrick], [plain.render, materials.enclosureRender], [plain.cap, materials.roof], [plain.fill, materials.enclosureRender], [plain.hedge, materials.hedge || materials.enclosureRender]);
  if (plain) list.push([plain.concrete, materials.enclosureConcrete || materials.enclosureRender]);
  if (plain && materials.grille) list.push([plain.grille, materials.grille]);
  if (materials.monumentMetal) list.push([metal, materials.monumentMetal]);
  list.push([hedges, materials.hedge || materials.enclosureRender]);
  for (const [w, material] of list) {
    if (w.empty) continue;
    const m = new THREE.Mesh(w.toGeometry(), material);
    m.castShadow = !material.alphaTest; // 透過の格子柵は影を落とさない（板の影になる）
    m.receiveShadow = true;
    m.matrixAutoUpdate = false;
    group.add(m);
  }
  return group;
}

// 低い塀の上の格子柵: 塀の点 P（top: 笠木の上端）から高さ gh の 1 枚の面（透過のテクスチャ、両面）。u: 1 m で 1 周、v: 下 0 → 上 1
export function writeGrille(w, P, gh, color) {
  let s0 = 0;
  for (let i = 0; i + 1 < P.length; i++) {
    const p = P[i], q = P[i + 1], d = Math.hypot(q.x - p.x, q.z - p.z);
    if (d < 1e-6) continue;
    const n = [-(q.z - p.z) / d, 0, (q.x - p.x) / d];
    w.quad([p.x, p.top, p.z], [q.x, q.top, q.z], [q.x, q.top + gh, q.z], [p.x, p.top + gh, p.z], n, [s0, 0], [s0 + d, 0], [s0 + d, 1], [s0, 1], color);
    s0 += d;
  }
}

// 地形の上の塀の縦断面。step m ごとの点 { x, z, base, top }（y。base: 塀の足＝両側の地面の低い方より bury m 下、
// top: 笠木の上端）。上端は「低い側の地面 + h」と「高い側の地面 + 胸壁 min(h, rail) m」の大きい方を、±win m の最大で包んでから
// ±win m で平均する（包んだ線の平均なので、どの点でも元の高さより下がらない）。段差を斜めに横切る塀ものこぎりの歯にならない
// 土留め: 塀から両側へ reach m 先の地面（と塀の足）の高さが retain m 以上違えば（盛り土の道の脇の塀など）、塀は高い側を支える
// 土留めの壁: 上端は高い側 + 胸壁。高い側が塀の足より高ければ点に fill: { s: 側（+1: 法線の側）, y } を付ける
// （writeSlopedWall が塀からその側へ reach m の平らな面で、5 m の格子の土の斜面を隠す）
export function wallProfile(terrain, ax, az, bx, bz, h, { step = 2, win = 4, rail = 1, bury = 0.3, half = THICK / 2, reach = 5.5, retain = 1.2 } = {}) {
  const L = Math.hypot(bx - ax, bz - az), n = Math.max(1, Math.ceil(L / step));
  const ux = (bx - ax) / (L || 1), uz = (bz - az) / (L || 1), nx = -uz * half, nz = ux * half;
  const pts = [], lo = [], raw = [];
  for (let i = 0; i <= n; i++) {
    const x = ax + ((bx - ax) * i) / n, z = az + ((bz - az) * i) / n;
    const g1 = terrain.h(x + nx, z + nz), g2 = terrain.h(x - nx, z - nz), g0 = terrain.h(x, z);
    const l = Math.min(g0, g1, g2), u = Math.max(g0, g1, g2);
    const k = reach / half, f1 = terrain.h(x + nx * k, z + nz * k), f2 = terrain.h(x - nx * k, z - nz * k);
    // 両側の地面の高さが retain m 以上違えば土留めの壁: 上端は高い側 + 胸壁（LiDAR の塀の高さは低い側の本当の地面から測った値で、
    // 5 m の格子と道路のならしで塀の足元が高い側の高さまで上がると、高すぎる塀になる。ポン・ヌフ左岸の取り付け道路の脇は道から 1 m）
    const fy = Math.max(f1, f2), retaining = fy - Math.min(f1, f2, l) > retain;
    const fill = retaining && fy > u + 0.3 ? { s: f1 >= f2 ? 1 : -1, y: fy } : null;
    pts.push({ x, z, base: 0, top: 0, fill });
    lo.push(l);
    raw.push(retaining ? Math.max(fy + rail, u + 0.3) : Math.max(l + h, u + Math.min(h, rail)));
  }
  const w = Math.max(1, Math.round(win / (L / n)));
  const env = raw.map((_, i) => Math.max(...raw.slice(Math.max(0, i - w), i + w + 1)));
  for (let i = 0; i <= n; i++) {
    const a = Math.max(0, i - w), b = Math.min(n, i + w);
    let s = 0;
    for (let k = a; k <= b; k++) s += env[k];
    pts[i].top = s / (b - a + 1);
    pts[i].base = Math.min(...lo.slice(Math.max(0, i - 1), i + 2)) - bury;
  }
  return pts;
}

// 壁の上の鉄の手すり（写真帖 K07-084・099: 笠木の上に高さ約 1 m の、縦の細い桟の並ぶ亜鉛めっきの手すり）。
// P: wallProfile の点（top: 笠木の上端の y）、height: 手すりの高さ。桟は 0.16 m おき、支柱は 2 m おき、上と下に横の棒
export function writeFence(w, P, height) {
  const box = (x0, z0, x1, z1, y0a, y0b, y1a, y1b, t) => {
    // a→b の線に沿う、幅 t の角材（y0: 下端、y1: 上端。a 側と b 側で違ってよい）。上と両側の面
    const L = Math.hypot(x1 - x0, z1 - z0) || 1, nx = (-(z1 - z0) / L) * t / 2, nz = ((x1 - x0) / L) * t / 2;
    for (const s of [1, -1]) {
      w.quad([x0 + nx * s, y0a, z0 + nz * s], [x1 + nx * s, y0b, z1 + nz * s], [x1 + nx * s, y1b, z1 + nz * s], [x0 + nx * s, y1a, z0 + nz * s],
        [nx * s, 0, nz * s], [0, 0], [1, 0], [1, 1], [0, 1], FENCE);
    }
    w.quad([x0 + nx, y1a, z0 + nz], [x1 + nx, y1b, z1 + nz], [x1 - nx, y1b, z1 - nz], [x0 - nx, y1a, z0 - nz], [0, 1, 0], [0, 0], [1, 0], [1, 1], [0, 1], FENCE);
  };
  let carry = 0;
  for (let i = 0; i + 1 < P.length; i++) {
    const p = P[i], q = P[i + 1], d = Math.hypot(q.x - p.x, q.z - p.z);
    if (d < 1e-6) continue;
    const ux = (q.x - p.x) / d, uz = (q.z - p.z) / d;
    // 上の棒・下の棒（笠木の 8 cm 上）
    box(p.x, p.z, q.x, q.z, p.top + height - 0.05, q.top + height - 0.05, p.top + height, q.top + height, 0.05);
    box(p.x, p.z, q.x, q.z, p.top + 0.08, q.top + 0.08, p.top + 0.12, q.top + 0.12, 0.03);
    for (let s = carry; s < d; s += 0.16) {
      const t = s / d, x = p.x + (q.x - p.x) * t, z = p.z + (q.z - p.z) * t, y = p.top + (q.top - p.top) * t;
      const post = Math.abs(((s + i * 0.37) % 2) - 1) > 0.92; // おおよそ 2 m おきに太い支柱
      const r = post ? 0.03 : 0.009;
      box(x - ux * r, z - uz * r, x + ux * r, z + uz * r, y, y, y + height - 0.05, y + height - 0.05, post ? 0.05 : 0.018);
    }
    carry = (carry + Math.ceil((d - carry) / 0.16) * 0.16) - d;
  }
}

// wallProfile の点で塀を書く（地形の上。w: 壁の面、cap: 笠木）
// 塀の面の色（塀ごとに少し変える）。tint があれば掛ける
function wallColor(seed, tint) {
  const k = 0.9 + hash01(seed, 2) * 0.15;
  const c = [k, k * (0.97 + hash01(seed, 3) * 0.03), k * (0.94 + hash01(seed, 4) * 0.06)];
  return tint ? c.map((v, i) => v * tint[i]) : c;
}

// 生け垣の縦断面: 塀の点（2 m ごと）を 0.5 m ごとに分け、上端に刈り込みのゆるいでこぼこを足す
// amp: 上端のでこぼこの幅（m）
export function hedgeProfile(P, seed, amp = 0.14) {
  const out = [];
  for (let i = 0; i + 1 < P.length; i++) {
    const p = P[i], q = P[i + 1], n = Math.max(1, Math.round(Math.hypot(q.x - p.x, q.z - p.z) / 0.5));
    for (let k = i ? 1 : 0; k <= n; k++) {
      const t = k / n, j = out.length;
      const bump = (hash01(seed + j * 7919, 12) - 0.5) * amp;
      out.push({ x: p.x + (q.x - p.x) * t, z: p.z + (q.z - p.z) * t, base: p.base + (q.base - p.base) * t, top: p.top + (q.top - p.top) * t + bump });
    }
  }
  return out;
}

// over: 笠木の張り出し（壁の厚さの何倍。生け垣は上が張り出さない）
function writeSlopedWall(w, cap, P, seed, fillW = null, reach = 5.5, tint = null, capColor = CAP, half = THICK / 2, over = 1.4) {
  const color = wallColor(seed, tint);
  const u0 = hash01(seed, 5) * 4;
  const A = P[0], Z = P[P.length - 1], L = Math.hypot(Z.x - A.x, Z.z - A.z);
  const ux = (Z.x - A.x) / L, uz = (Z.z - A.z) / L, nx = -uz * half, nz = ux * half;
  const ft = (p) => p.top - 0.12; // 壁の面の上端（その上に笠木）
  let s0 = 0;
  for (let i = 0; i + 1 < P.length; i++) {
    const p = P[i], q = P[i + 1], d = Math.hypot(q.x - p.x, q.z - p.z), s1 = s0 + d;
    for (const s of [1, -1]) {
      const a = [p.x + nx * s, p.z + nz * s], b = [q.x + nx * s, q.z + nz * s];
      w.quad([a[0], p.base, a[1]], [b[0], q.base, b[1]], [b[0], ft(q), b[1]], [a[0], ft(p), a[1]], [-uz * s, 0, ux * s],
        [u0 + s0 / 4, p.base / 4], [u0 + s1 / 4, q.base / 4], [u0 + s1 / 4, ft(q) / 4], [u0 + s0 / 4, ft(p) / 4], color);
    }
    // 笠木（少し張り出した瓦。端だけ 5 cm 延ばす）
    const cx = nx * over, cz = nz * over, ea = i === 0 ? 0.05 : 0, eb = i + 2 === P.length ? 0.05 : 0;
    const c = [[p.x - ux * ea + cx, p.z - uz * ea + cz, p.top], [q.x + ux * eb + cx, q.z + uz * eb + cz, q.top], [q.x + ux * eb - cx, q.z + uz * eb - cz, q.top], [p.x - ux * ea - cx, p.z - uz * ea - cz, p.top]];
    const at = (j, dy = 0) => [c[j][0], c[j][2] + dy, c[j][1]];
    cap.quad(at(0), at(1), at(2), at(3), [0, 1, 0], [s0 / 1.6, 0], [s1 / 1.6, 0], [s1 / 1.6, 0.35], [s0 / 1.6, 0.35], capColor);
    for (const [j0, j1] of [[0, 1], [2, 3]]) {
      const ex2 = c[j1][0] - c[j0][0], ez2 = c[j1][1] - c[j0][1], l = Math.hypot(ex2, ez2) || 1;
      cap.quad(at(j0, -0.12), at(j1, -0.12), at(j1), at(j0), [ez2 / l, 0, -ex2 / l], [0, 0], [l / 1.6, 0], [l / 1.6, 0.06], [0, 0.06], capColor);
    }
    // 土留めの上の平らな面（盛り土の側。地面より 2 cm 下なので、平らな所では地面・歩道に隠れる）
    if (fillW && p.fill && q.fill && p.fill.s === q.fill.s) {
      const s = p.fill.s, ox = (-uz) * s, oz = ux * s, ya = p.fill.y - 0.02, yb = q.fill.y - 0.02;
      const a0 = [p.x + nx * s, p.z + nz * s], b0 = [q.x + nx * s, q.z + nz * s];
      let quad = [[a0[0], ya, a0[1]], [b0[0], yb, b0[1]], [b0[0] + ox * reach, yb, b0[1] + oz * reach], [a0[0] + ox * reach, ya, a0[1] + oz * reach]];
      // 表（反時計回り）が上を向く並びに: (b - a) × (d - a) の y が正
      const [A0, B0, , D0] = quad;
      if ((D0[0] - A0[0]) * (B0[2] - A0[2]) - (D0[2] - A0[2]) * (B0[0] - A0[0]) < 0) quad = [quad[0], quad[3], quad[2], quad[1]];
      fillW.quad(...quad, [0, 1, 0], [0, 0], [d / 4, 0], [d / 4, reach / 4], [0, reach / 4], FILL);
    }
    s0 = s1;
  }
  // 端の面と笠木の端
  for (const [p, s, j0, j1] of [[A, -1, 3, 0], [Z, 1, 1, 2]]) {
    w.quad([p.x + nx, p.base, p.z + nz], [p.x - nx, p.base, p.z - nz], [p.x - nx, ft(p), p.z - nz], [p.x + nx, ft(p), p.z + nz], [ux * s, 0, uz * s],
      [0, 0], [THICK / 4, 0], [THICK / 4, (ft(p) - p.base) / 4], [0, (ft(p) - p.base) / 4], color);
    const e = 0.05 * s, cx = nx * over, cz = nz * over;
    const c = j0 === 3 ? [[p.x + e * ux - cx, p.z + e * uz - cz], [p.x + e * ux + cx, p.z + e * uz + cz]] : [[p.x + e * ux + cx, p.z + e * uz + cz], [p.x + e * ux - cx, p.z + e * uz - cz]];
    cap.quad([c[0][0], p.top - 0.12, c[0][1]], [c[1][0], p.top - 0.12, c[1][1]], [c[1][0], p.top, c[1][1]], [c[0][0], p.top, c[0][1]], [ux * s, 0, uz * s],
      [0, 0], [0.5, 0], [0.5, 0.06], [0, 0.06], capColor);
  }
}
