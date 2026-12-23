// OSM の生データ（Overpass JSON）を、ゲームで使う地物（ローカル座標）に変換する。
// three.js に依存しない（Node のテストから使える）。
import { METZ_REDONE } from './metz.js';
import {
  Grid, centroid, clipRingToRect, closestOnSegment, hash01, pointInPolygon, pointInRing, ringBounds, signedArea, simplifyRing, strHash,
} from '../geo.js';
import { reshapeRoads } from './ramblas.js';
import { LANE_LIST } from './markings.js';
import { gardenPaths } from './squares.js';
import { measureSpans } from './spandata.js';
import { applyUnderpasses } from './underpassdata.js';
import { paleBasins, parkPaths } from './parks.js';
import { dykePaths, projectDykes } from './dykedata.js';
import { historicCoreTest, oldTownTest } from '../config.js';
import polygonClipping from 'polygon-clipping';

export const FLOOR_HEIGHT = 3.1;

export function parseLength(v) {
  if (v == null) return NaN;
  const s = String(v).replace(',', '.');
  const m = s.match(/-?\d+(\.\d+)?/);
  if (!m) return NaN;
  let n = parseFloat(m[0]);
  if (/ft|'/.test(s)) n *= 0.3048;
  return n;
}

// 閉じたリングの内部にある点（重心が外にある凹多角形にも対応）
export function interiorPoint(ring) {
  const c = centroid(ring);
  if (pointInRing(c[0], c[1], ring)) return c;
  const z = c[1];
  const xs = [];
  for (let i = 0, n = ring.length, j = n - 1; i < n; j = i++) {
    const a = ring[j], b = ring[i];
    if ((a[1] > z) !== (b[1] > z)) xs.push(a[0] + ((z - a[1]) / (b[1] - a[1])) * (b[0] - a[0]));
  }
  xs.sort((p, q) => p - q);
  let best = null, bestW = -1;
  for (let i = 0; i + 1 < xs.length; i += 2) {
    if (xs[i + 1] - xs[i] > bestW) {
      bestW = xs[i + 1] - xs[i];
      best = [(xs[i] + xs[i + 1]) / 2, z];
    }
  }
  return best || c;
}

// マルチポリゴンのメンバー way（ノード id 配列）をつないで閉じたリングにする
export function assembleRings(wayNodeLists) {
  const pool = wayNodeLists.filter((w) => w && w.length >= 2).map((w) => w.slice());
  const rings = [];
  while (pool.length) {
    let cur = pool.pop();
    let guard = 0;
    while (cur[0] !== cur[cur.length - 1] && guard++ < 10000) {
      const end = cur[cur.length - 1];
      let idx = -1, rev = false;
      for (let i = 0; i < pool.length; i++) {
        if (pool[i][0] === end) { idx = i; rev = false; break; }
        if (pool[i][pool[i].length - 1] === end) { idx = i; rev = true; break; }
      }
      if (idx < 0) break;
      const next = pool.splice(idx, 1)[0];
      if (rev) next.reverse();
      cur = cur.concat(next.slice(1));
    }
    if (cur.length >= 4 && cur[0] === cur[cur.length - 1]) rings.push(cur.slice(0, -1));
  }
  return rings;
}

const ROAD_DEFAULT_WIDTH = {
  motorway: 14, trunk: 12, primary: 10, secondary: 9, tertiary: 7.5,
  motorway_link: 6, trunk_link: 6, primary_link: 6, secondary_link: 6, tertiary_link: 6,
  unclassified: 6, residential: 6, road: 6, living_street: 5, service: 4,
  pedestrian: 6, footway: 2.5, path: 2, cycleway: 2.5, steps: 2.5, track: 3, bridleway: 2,
};
const SKIP_HIGHWAY = new Set(['proposed', 'construction', 'corridor', 'platform', 'bus_stop', 'elevator', 'raceway', 'abandoned', 'razed', 'services', 'rest_area']);

// 車道（歩道を描く道）
export const CAR_ROADS = new Set([
  'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'road',
  'trunk_link', 'primary_link', 'secondary_link', 'tertiary_link',
]);

// データの誤りを写真に合わせて直す道（置き換えるタグ。shift: 線を進む向きの右へずらす m、parkSide: 路上駐車する側
// 'right' / 'left'、bare: 路面の標示（車線・自転車レーン・絵）を描かない）。
// 道は、通りの名前（name）・場所（box [南, 西, 北, 東]。道の両端の中点が入る）・データの値（when）・進む向き（west: 西行き）で選ぶ。
// IGN の道の番号は、データが更新されると変わる（2026 年秋の更新で番号がずれ、番号で選んでいた補正が外れた）ので使わない
const ROAD_FIXES = [
  // 利用者の Street View: Avenue de Grande-Bretagne の西行き（トラムの軌道の北側）の車道は 1 車線（約 4 m）。
  // データは 4〜5 車線・14〜17 m
  { name: /Grande[- ]Bretagne/i, box: [43.6035, 1.4025, 43.6056, 1.4070], when: (t) => t.oneway && +t.lanes >= 4, fix: { lanes: '1', width: '4' } },
  // 利用者の Street View 225653: Purpan の脇（A620 の西）の Avenue de Grande-Bretagne の西行きは標示のない 1 車線（約 4.5 m）。
  // データは 3 車線・8〜9 m で、線はトラムの軌道の縁にあり、実際の車線の中心はもう少し北（航空写真。軌道の芝との間を
  // あけすぎないよう 2 m）
  { name: /Grande[- ]Bretagne/i, box: [43.6052, 1.40183, 43.6062, 1.4030], west: true, when: (t) => t.oneway && +t.lanes === 3, fix: { lanes: '1', width: '4.5', shift: 2, bare: true } },
  // 利用者の Street View 224901: Rue Laganne（Prairie des Filtres の西）は、西の庭の塀から東の擁壁まで約 8 m で、
  // 1 車線＋東の擁壁沿いの縦列駐車（約 5.5 m）と西の約 2 m の歩道。データの線は通りの中心より約 2 m 東（航空写真）
  { name: /^Rue Laganne$/i, box: [43.5955, 1.4355, 43.5966, 1.4365], fix: { width: '5.5', shift: -2, parkSide: 'right' } },
  // Pont Saint-Pierre と Rue du Pont Saint-Pierre（サン・シプリアン）: 2024 年 4 月から、サン・シプリアンから都心へ（北東へ）の
  // 一方通行（Le Journal Toulousain「le pont Saint-Pierre définitivement à sens unique」。夏は車を止めて歩行者・自転車だけ）。
  // データは両方向 2 車線（IGN）・向きなし（OSM の橋と斜路）。along: 車の進む向き [緯度, 経度] の符号（逆向きの way は oneway=-1）
  // 橋の上の車道は 8.8 m（fr.wikipedia「largeur roulable 2 × 4,4 m」、点群の縁石）。IGN は 7 m
  { name: /^Pont Saint[- ]Pierre$/i, box: [43.6011, 1.4339, 43.6033, 1.4358], when: (t) => t.bridge && t.bridge !== 'no', along: [1, 1], fix: { oneway: 'yes', lanes: '1', width: '8.8' } },
  { name: /Pont Saint[- ]Pierre/i, box: [43.5978, 1.4316, 43.6034, 1.4358], along: [1, 1], fix: { oneway: 'yes', lanes: '1' } },
  // Pont des Catalans: 車道は縁石から縁石まで約 12.8 m の 4 車線（点群の断面・航空写真）
  { name: /^Pont des Catalans$/i, box: [43.6018, 1.4270, 43.6046, 1.4290], when: (t) => t.bridge && t.bridge !== 'no' && +t.width >= 10, fix: { width: '12.8', lanes: '4' } },
  // 写真帖 K07-081〜121（2026 年 4 月）: Boulevard Richard Wagner の川側（北）は堤防の裾の壁が車道の縁まで来て、駐車はない。
  // 車は南（建物の側）にだけ止まる。データは幅 7 m で、両側に駐車していた。park: 駐車する側 [緯度, 経度] の向き（way の向きによらない）
  { name: /^Boulevard Richard Wagner$/i, box: [43.6026, 1.4200, 43.6040, 1.4252], park: [-1, 0], fix: {} },
  // 写真帖 H09-111〜161・I08-005〜046・H08-122〜124（2026 年 4 月）: Boulevard de l'Embouchure（運河の北西の車道、北東へ 2 車線。
  // Ponts-Jumeaux の東から Compans まで）は、建物の側（北西）にだけ縦列駐車があり、運河の側は生け垣と並木。運河の側に止まっていた。
  // 建物の側の脇の細い道（IGN の 3 m。I08-022 の駐車の並ぶ道）も建物の側に止める
  { name: /^Boulevard de l'Embouchure$/i, box: [43.6118, 1.4252, 43.6150, 1.4331], when: (t) => t.highway === 'secondary', park: [1, -1], fix: {} },
  { name: /^Boulevard de l'Embouchure$/i, box: [43.6118, 1.4252, 43.6150, 1.4331], when: (t) => t.highway === 'residential' && +t.width <= 3, park: [1, -1], fix: { width: '5', lanes: '1' } },
  { name: /^Boulevard de l'Embouchure$/i, box: [43.6138, 1.4312, 43.6150, 1.4331], park: [1, -1], fix: {} },
  // 写真帖 G09・F09（2026 年 3〜4 月）・航空写真: Avenue des Minimes（Pont des Minimes の北から Barrière de Paris の手前まで）は、
  // 片側 2 車線の 4 車線に、両側の縁石沿いの縦列駐車（並木のあいだ）。建物から建物まで約 23 m。IGN は 9 m・3 車線で、
  // 両側の駐車が車線をふさぎ、住宅街の細い通りに見えていた。parkLane: 縁石から車線の標示までの駐車の帯の幅（m）
  { name: /^Avenue des Minimes$/i, box: [43.6180, 1.4330, 43.6256, 1.4370], when: (t) => !t.oneway && +t.width === 9, fix: { width: '15', lanes: '4', parkLane: 2.1 } },
  // 写真帖 G13-143〜157（2023 年 11 月）: Rue du Faubourg Bonnefoy の北の区間（Rue Mazas のあたりから Avenue de Lyon の手前まで）は、
  // 両方向の 2 車線に、北行きの側（東）の緑に塗った自転車レーンと、南行きの側（西）の縁石沿いの縦列駐車。IGN は 6 m の 2 車線だけ。
  // bike: 自転車レーンの側 [緯度, 経度] の向き（park と同じ）
  { name: /^Rue du Faubourg Bonnefoy$/i, box: [43.6187, 1.4560, 43.6213, 1.4582], when: (t) => !t.oneway, park: [0, -1], bike: [0, 1], fix: { width: '10', lanes: '2', parkLane: 2.1 } },
  // 写真帖 L10-158〜197（2026 年 6 月）: Quai de Tounis は南行きの 2 車線（約 6.5 m。左＝建物の側がバスレーン、markings.js の
  // LANE_LIST）で、駐車はない（NO_PARKING）。IGN は幅 4 m。建物の側の歩道の縁はそのままに、川の側（進む向きの右）へ広げる
  { name: /^Quai de Tounis$/i, box: [43.5945, 1.4400, 43.5997, 1.4410], fix: { width: '6.5', lanes: '2', shift: 1.25 } },
  // 写真帖 I07-259〜H07-070（2026 年 4 月）: Boulevard de Suisse の中ほど（Rue de la Pourvoirie のあたりから Avenue des États-Unis
  // の手前まで）は、片側 1 車線の真ん中に白い斜線の帯（導流帯）、両側の縁石沿いに縦列駐車。IGN は 10.5〜12 m の 3 車線で、
  // 3 車線の破線と片側の駐車になっていた
  { name: /^Boulevard de Suisse$/i, box: [43.6128, 1.4185, 43.6181, 1.4232], when: (t) => !t.oneway && +t.lanes === 3, fix: { width: '12.5', lanes: '2', parkLane: 2, median: '2' } },
  // 写真帖 J09-063〜102・I09-058〜074（2026 年 4 月）: Boulevard Armand Duportal は、真ん中に破線のある両方向の 2 車線に、両側の
  // 縁石沿いの縦列駐車（並木のあいだ。撮影の車は北へ走る）。IGN は南行きの一方通行の 1 車線・幅 4 m で、駐車のない細い道だった
  { name: /^Boulevard Armand Duportal$/i, box: [43.6055, 1.4340, 43.6105, 1.4355], fix: { width: '10', lanes: '2', oneway: 'no', parkLane: 2 } },
  // 写真帖 I11-293〜311（2023 年 11 月。北東へ駅の方へ撮る）: Rue Matabiau（Boulevard de Strasbourg から駅まで）は、建物のあいだ
  // 約 15 m に車道 2 車線（南西へのバスの車線ともう 1 車線）と、南東の縁石沿いの縦列駐車。IGN は幅 4 m の 2 車線で、両側に車止めの
  // 並ぶ駐車のない細い道だった。park は駐車する側の向き [北, 東]
  { name: /^Rue Matabiau$/i, box: [43.6097, 1.4464, 43.6129, 1.4490], when: (t) => +t.width <= 4, park: [-0.5, 1], fix: { width: '8.5', lanes: '2' } },
  // 写真帖 L10-110〜L10-135・K10-057（2026 年 5 月）: Tounis・Pont Neuf の下の段の遊歩道（OSM では Promenade Henri Martin）は
  // 白っぽいコンクリート（灰色のアスファルトの帯に見えていた。下の段の覆いは cover.js の PLAIN_QUAYS の遊歩道）
  // 写真帖 J08-425・航空写真: Ramier du Bazacle（Pont des Catalans の右岸の台の東から Bazacle まで）は、縁石のあるアスファルトの並木道。
  // IGN の「関係者のみ通行」で、旧市街の石畳の通りの姿になっていた
  { name: /^Ramier du Bazacle$/i, box: [43.6030, 1.4280, 43.6050, 1.4325], fix: { highway: 'residential', width: '4' } },
  { name: /^Promenade (Henri Martin|Fran[çc]ois Gauzy)$/i, box: [43.5930, 1.4389, 43.6009, 1.4412], when: (t) => t.highway === 'footway' || t.highway === 'path', fix: { surface: 'concrete' } },
];
// tags: 道のタグ、a・b: 道の両端 [緯度, 経度]（一方通行は進む向きの順）
export function roadFix(tags, a, b) {
  if (!tags?.highway || !tags.name) return null;
  const lat = (a[0] + b[0]) / 2, lon = (a[1] + b[1]) / 2;
  for (const f of ROAD_FIXES) {
    if (!f.name.test(tags.name) || lat < f.box[0] || lon < f.box[1] || lat > f.box[2] || lon > f.box[3]) continue;
    if ((f.when && !f.when(tags)) || (f.west && !(b[1] < a[1]))) continue;
    if (f.along) return (b[0] - a[0]) * f.along[0] + (b[1] - a[1]) * f.along[1] * 0.72 >= 0 ? f.fix : { ...f.fix, oneway: '-1' };
    // 進む向き (東, 北) = (dx, dy) の右は (dy, -dx)。駐車する側の向きとの内積が正なら右
    const side = (v) => ((b[0] - a[0]) * v[1] - (b[1] - a[1]) * 0.72 * v[0] >= 0 ? 'right' : 'left');
    if (f.park || f.bike) return { ...f.fix, ...(f.park && { parkSide: side(f.park) }), ...(f.bike && { bikeSide: side(f.bike) }) };
    return f.fix;
  }
  return null;
}
// 補正のある通り（両端の緯度・経度を求めるのはこの通りだけ）。ROAD_FIXES の名前から作る（別に書くと書き忘れる）
const FIX_NAMES = new RegExp(ROAD_FIXES.map((f) => `(?:${f.name.source})`).join('|'), 'i');

// 地図の建物の一部を別の建物に分けて高さを直す（表面モデル・航空写真で確かめた）。at [緯度, 経度] を含む建物の、
// box [南, 西, 北, 東] に入る部分を tags の建物にする（残りは元のまま）
export const BUILDING_SPLITS = [
  // IGN の La Grave（サン・シプリアン）の大きな建物（多角形 1 つ、高さ 17.2 m）は、Pont Saint-Pierre の取り付けの西に沿う細い腕と
  // 橋の端までの東の端も含む。表面モデルでは東経 1.43352 より東は 4〜8 m の低い建物（オレンジの瓦の屋根。屋根は高架の
  // 路面とほぼ同じ高さ）で、腕が 14 m の壁になって道の上に 7 m 突き出し、橋の端に細い刃のような屋根が立っていた
  { at: [43.60105, 1.43380], box: [43.6008, 1.43352, 43.6014, 1.43415], tags: { building: 'yes', height: '5.5', 'roof:shape': 'hipped', 'roof:height': '1.5', 'roof:material': 'roof_tiles', 'building:material': 'brick' } },
];

// 屋根だけの構造物にする所（IGN では壁のある建物）: 円 [緯度, 経度, 半径 m] の中の、高さ maxHeight m 以下の陸屋根の建物を
// building=roof（柱の上の屋根。自転車はくぐれる）に。アレーヌのバスターミナル（写真 Commons「Gare routière des Arènes 1〜3」）:
// バスの乗り場の上は暗い灰色の鉄の骨組みののこぎり屋根の上屋で、壁のない吹き放し。窓と扉のあるピンクの家になっていた
export const CANOPY_ZONES = [{ at: [43.59362, 1.41845], r: 40, maxHeight: 4.6 }];
export function canopyTags(tags, lat, lon) {
  if (!tags?.building || tags['roof:shape'] !== 'flat' || !(parseLength(tags.height) > 0)) return null;
  for (const z of CANOPY_ZONES) {
    if (Math.hypot((lat - z.at[0]) * 111320, (lon - z.at[1]) * 80600) < z.r && parseLength(tags.height) <= z.maxHeight) return { ...tags, building: 'roof', 'roof:colour': '#4a4d50' };
  }
  return null;
}

// 建物 b（{ outer, holes }。ローカル座標）を、ローカル座標の箱 [x0, z0, x1, z1] の中と外に分ける。返り値: { inside, outside }
// （それぞれ [{ outer, holes }…]。輪は閉じない）
export function splitByBox(b, [x0, z0, x1, z1]) {
  const open = (ring) => ring.slice(0, -1);
  const poly = [b.outer.concat([b.outer[0]]), ...(b.holes || []).map((h) => h.concat([h[0]]))];
  const box = [[[x0, z0], [x1, z0], [x1, z1], [x0, z1], [x0, z0]]];
  const conv = (mp) => mp.map((pg) => ({ outer: open(pg[0]), holes: pg.slice(1).map(open) })).filter((p) => p.outer.length >= 3 && Math.abs(signedArea(p.outer)) >= 2);
  return { inside: conv(polygonClipping.intersection(poly, box)), outside: conv(polygonClipping.difference(poly, box)) };
}

// 地図では水面だが、上を広場が覆っている所（[緯度, 経度] の輪）。水域からこの輪を切り取る（地面と広場になる）。
// Matabiau 駅の前（航空写真・写真帖 I12-174〜185・I12-178）: ミディ運河は駅前の広場 Parvis Valéry Giscard-d'Estaing の
// 下をくぐり、北の Pont Matabiau の脇から南の Espace Georges Malgouyres の先まで約 100 m は灰色の石の板の広場の下。
// 開いた細い水路と芝の土手になっていた
export const COVERED_WATER = [
  [[43.611694, 1.452347], [43.611694, 1.452824], [43.61099, 1.453132], [43.610978, 1.452722]],
];
// 水域 a（{ outer, holes }。ローカル座標）から、覆われた所 covered（ローカル座標の輪のリスト）を切り取る。
// 返り値: 残りの [{ outer, holes }…]（重ならなければ [a] のまま）
export function cutCoveredWater(a, covered) {
  const ringsMeet = covered.filter((r) => {
    const b = ringBounds(r);
    return b.maxX > a.bounds.minX && b.minX < a.bounds.maxX && b.maxZ > a.bounds.minZ && b.minZ < a.bounds.maxZ;
  });
  if (!ringsMeet.length) return [a];
  const close = (ring) => ring.concat([ring[0]]);
  const open = (ring) => ring.slice(0, -1);
  const poly = [close(a.outer), ...(a.holes || []).map(close)];
  const out = polygonClipping.difference(poly, ...ringsMeet.map((r) => [close(r)]));
  return out.map((pg) => ({ outer: open(pg[0]), holes: pg.slice(1).map(open) })).filter((q) => q.outer.length >= 3 && Math.abs(signedArea(q.outer)) >= 2);
}

// 地図の誤りで、そこには無い道（名前のない道だけ。両端が box [南, 西, 北, 東] に入る、highway が type の道）
const ROAD_DROPS = [
  // IGN: Pont Saint-Pierre の左岸の取り付けの高架の上の点から、5 m 下の Place Lange へ 11 m で下りる道。表面モデルと
  // OpenStreetMap では高架の下をくぐる地下道（Place Lange と La Grave を結ぶ）の口で、橋面にはつながっていない
  { box: [43.60086, 1.43386, 43.60097, 1.43406], type: 'residential' },
  // 写真帖 L10-158〜197（2026 年 6 月）: Quai de Tounis は 1 本の 2 車線の一方通行（建物の側がバスレーン）で、川の側はプラタナスの
  // 並木の広い歩道。IGN は本線の 5 m 川寄りに名前のない幅 3 m の両方向の道を別に持ち、2 本のあいだの 1.5 m が中央分離帯
  // （車止めと赤い歩道）、並木の下が 2 本目の車道になっていた（本線は ROAD_FIXES で 2 車線の幅に広げる）
  { box: [43.5945, 1.4402, 43.5996, 1.4407], type: 'residential' },
  // 同じ所の、Quai de Tounis の川側の歩道の上を 160 m 走る「Promenade Henri Martin」の幅 3 m の車道（OSM 108655。下の段の
  // 遊歩道へ下りる坂）。上の段の平らな道として、並木の歩道の上に 2 本目の車道と赤い歩道を作っていた（写真帖 L10-197）。
  // name: 名前のある道も落とす（ほかの項目は名前のない道だけ）
  { box: [43.5944, 1.4400, 43.5962, 1.4407], type: 'residential', name: /^Promenade Henri Martin$/i },
];
// tags: 道のタグ、a・b: 道の両端 [緯度, 経度]
export function dropRoad(tags, a, b) {
  if (!tags?.highway) return false;
  const inBox = (p, f) => p[0] >= f.box[0] && p[1] >= f.box[1] && p[0] <= f.box[2] && p[1] <= f.box[3];
  return ROAD_DROPS.some((f) => tags.highway === f.type && (f.name ? f.name.test(tags.name || '') : !tags.name) && inBox(a, f) && inBox(b, f));
}
const DROP_TYPES = new Set(ROAD_DROPS.map((f) => f.type));

// ポン・ヌフの橋の端のまわりの、名前のない細い車道（IGN の 2026 年秋のデータで増えた、河岸へ下りる道・歩道の上の側道。
// 橋の端のすぐ先で橋の道の中心につながり、橋の歩道とその続きの上に路面や別の橋として重なる）は作らない。
// 橋の way の端から PN_LANE_REACH m 以内に全部の点がある、幅 PN_LANE_WIDTH m 以下の名前のない道
const PN_LANE_REACH = 30, PN_LANE_WIDTH = 3.5, PN_LANE_TRIM = 12;
export function dropPontNeufLanes(roads) {
  const ends = roads.filter((r) => r.name === 'Pont Neuf' && r.bridge && r.pts.length >= 2).flatMap((r) => [r.pts[0], r.pts[r.pts.length - 1]]);
  if (!ends.length) return roads;
  const near = (p) => ends.some((e) => Math.hypot(p[0] - e[0], p[1] - e[1]) < PN_LANE_REACH);
  const lane = (r) => !r.name && r.width <= PN_LANE_WIDTH && CAR_ROADS.has(r.type);
  const out = roads.filter((r) => !(lane(r) && r.pts.every(near)));
  // 遠くから来て橋の端の歩道の上で終わる細い道（河岸沿いの側道）は、歩道の手前（橋の端から PN_LANE_TRIM m）で止める
  const inApron = (p) => ends.some((e) => Math.hypot(p[0] - e[0], p[1] - e[1]) < PN_LANE_TRIM);
  for (const r of out) {
    if (!lane(r)) continue;
    let i0 = 0, i1 = r.pts.length;
    while (i1 - i0 > 2 && inApron(r.pts[i0])) i0++;
    while (i1 - i0 > 2 && inApron(r.pts[i1 - 1])) i1--;
    if (i0 === 0 && i1 === r.pts.length) continue;
    r.pts = r.pts.slice(i0, i1);
    if (r.nodeIds) r.nodeIds = r.nodeIds.slice(i0, i1);
  }
  return out;
}

// 折れ線 pts（と頂点の番号 ids）を進む向きの右へ d m ずらす。両端（交差点）はそのままで、端から ramp m かけてずらしきる
// （その所に頂点を足す。番号は way の番号から作る）
function shiftLine(pts, ids, d, wid, ramp = 12) {
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const total = cum[cum.length - 1];
  if (total < ramp * 3) return;
  const at = (s) => {
    let i = 0;
    while (i + 2 < pts.length && cum[i + 1] < s) i++;
    const t = (s - cum[i]) / (cum[i + 1] - cum[i] || 1);
    return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t, i];
  };
  // 進む向きの右の法線（頂点では前後の辺の平均）
  const normal = (i) => {
    let nx = 0, nz = 0;
    for (const [a, b] of [[i - 1, i], [i, i + 1]]) {
      if (a < 0 || b >= pts.length) continue;
      const L = Math.hypot(pts[b][0] - pts[a][0], pts[b][1] - pts[a][1]) || 1;
      nx += -(pts[b][1] - pts[a][1]) / L;
      nz += (pts[b][0] - pts[a][0]) / L;
    }
    const L = Math.hypot(nx, nz) || 1;
    return [nx / L, nz / L];
  };
  const list = pts.map((p, i) => ({ p, s: cum[i], id: ids[i], n: normal(i) }));
  for (const [s, k] of [[ramp, 1], [total - ramp, 2]]) {
    if (list.some((q) => Math.abs(q.s - s) < 2)) continue;
    const [x, z, i] = at(s);
    const L = cum[i + 1] - cum[i] || 1;
    list.push({ p: [x, z], s, id: `${wid}:${k}`, n: [-(pts[i + 1][1] - pts[i][1]) / L, (pts[i + 1][0] - pts[i][0]) / L] });
  }
  list.sort((a, b) => a.s - b.s);
  pts.length = ids.length = 0;
  for (const q of list) {
    const o = d * Math.min(1, q.s / ramp, (total - q.s) / ramp);
    pts.push([q.p[0] + q.n[0] * o, q.p[1] + q.n[1] * o]);
    ids.push(q.id);
  }
}

function roadWidth(tags) {
  const hw = tags.highway;
  let w = parseLength(tags.width);
  if (!(w >= 1 && w <= 40)) {
    const lanes = parseLength(tags.lanes);
    if (lanes >= 1 && lanes <= 8 && CAR_ROADS.has(hw)) w = lanes * 3.2;
    else w = ROAD_DEFAULT_WIDTH[hw] ?? 4;
  }
  if (hw === 'service' && (tags.service === 'driveway' || tags.service === 'alley')) w = Math.min(w, 3.2);
  if (hw === 'footway' && tags.footway === 'sidewalk') w = Math.min(w, 2);
  return w;
}

function defaultLevels(tags, area, id) {
  const b = tags.building || tags['building:part'] || 'yes';
  const r = hash01(id, 7);
  switch (b) {
    case 'house': case 'detached': case 'semidetached_house': case 'terrace': case 'bungalow':
      return 2;
    case 'garage': case 'garages': case 'shed': case 'hut': case 'kiosk': case 'carport': case 'toilets': case 'cabin':
      return 1;
    case 'industrial': case 'warehouse': case 'retail': case 'supermarket': case 'service':
      return 2;
    case 'apartments': case 'residential': case 'office': case 'commercial': case 'hotel': case 'university': case 'college':
      return 4 + Math.floor(r * 3);
    default:
      if (area < 20) return 1;
      if (area < 60) return 2 + Math.floor(r * 2);
      return 3 + Math.floor(r * 3); // トゥールーズ旧市街は 3〜5 階建てが中心
  }
}

const CHURCH = new Set(['church', 'cathedral', 'chapel', 'basilica', 'religious', 'temple', 'monastery']);

export function buildingInfo(b) {
  const t = b.tags;
  const area = Math.abs(signedArea(b.outer));
  const kind = t.building || t['building:part'] || 'yes';
  const isChurch = CHURCH.has(kind) || t.amenity === 'place_of_worship';
  const osmHeight = parseLength(t.height);
  let levels = parseLength(t['building:levels']);
  const roofLevels = parseLength(t['roof:levels']);

  let wallTop, heightSource;
  let roofHeight = parseLength(t['roof:height']);
  let roofShape = t['roof:shape'];

  if (osmHeight > 0) {
    // OSM の height は屋根を含む全体の高さ
    heightSource = t['height:source'] === 'IGN' ? 'IGN' : 'OSM';
    wallTop = osmHeight;
  } else if (b.bdHeight > 0) {
    heightSource = 'IGN';
    wallTop = b.bdHeight; // BD TOPO の hauteur は軒（雨どい）までの高さ
  } else if (levels > 0) {
    heightSource = 'OSM（階数）';
    wallTop = levels * FLOOR_HEIGHT + (roofLevels > 0 ? roofLevels * 2.6 : 0);
  } else {
    heightSource = '推定';
    if (isChurch) wallTop = 14 + hash01(b.id, 3) * 6;
    else wallTop = defaultLevels(t, area, b.id) * FLOOR_HEIGHT + 0.6;
  }
  if (!(levels > 0)) levels = b.bdLevels > 0 ? b.bdLevels : Math.max(1, Math.round(wallTop / FLOOR_HEIGHT));

  if (kind === 'roof' || kind === 'carport') {
    // 屋根だけの構造物（キャノピーなど）
    return { area, kind, isChurch, height: Math.max(3, Math.min(wallTop, 6)), minHeight: Math.max(2.6, Math.min(wallTop, 6) - 0.5), roofShape: 'flat', roofHeight: 0, levels: 1, floorHeight: FLOOR_HEIGHT, heightSource, collide: false };
  }

  let minHeight = parseLength(t.min_height);
  if (!(minHeight >= 0)) {
    const ml = parseLength(t['building:min_level']);
    minHeight = ml > 0 ? ml * FLOOR_HEIGHT : 0;
  }

  if (!roofShape) roofShape = 'auto';
  if (!(roofHeight >= 0)) roofHeight = NaN;
  // OSM の高さは屋根込みなので、屋根の高さを引いて壁の高さにする
  let height = wallTop;
  if (osmHeight > 0 && roofHeight > 0 && roofHeight < osmHeight) height = osmHeight - roofHeight;
  if (minHeight >= height) minHeight = Math.max(0, height - 1);

  const floorHeight = Math.min(5, Math.max(2.6, (height - minHeight) / Math.max(1, levels)));
  return {
    area, kind, isChurch, height, minHeight, roofShape, roofHeight, levels, floorHeight, heightSource,
    collide: minHeight < 2.2,
  };
}

// 水面の低さ（depth、地面からの m）と種類。ガロンヌ川のような広い川（平均の幅 60 m 以上）は、実物の河岸の岸壁の高さに
// 合わせて約 10 m 下（橋のアーチが入る高さ）。平均の幅は 2 × 面積 / 周長。
// 川は何枚にも切れているので、最後に unifyWaterLevels で長い継ぎ目でつながった水の深さをそろえる
export function waterKind(tags, area, perimeter = 0) {
  const w = tags.water;
  if ((w === 'river' || tags.waterway === 'riverbank') && area > 20000) {
    const width = perimeter > 0 ? (2 * area) / perimeter : 0;
    return { depth: width > 60 ? 10 : 6, kind: 'river' };
  }
  if (w === 'canal' || w === 'lock' || area > 20000) return { depth: 2.2, kind: 'canal' };
  return { depth: 0.7, kind: 'pond' };
}

function greenKind(tags) {
  // 競技場・陸上競技場・プール（面の色と白線は pitches.js）
  if (tags.leisure === 'pitch' || tags.leisure === 'track' || tags.leisure === 'swimming_pool') return 'pitch';
  if (tags.landuse === 'cemetery') return 'cemetery';
  if (tags.landuse === 'forest' || tags.natural === 'wood' || tags.natural === 'scrub') return 'forest';
  if (tags.leisure || tags.landuse || tags.natural) return 'grass';
  return null;
}

// 折れ線を左（進む向きの左）へ d m ずらす（頂点では前後の辺の法線の平均。鋭い角は伸ばしすぎない）
export function offsetLine(pts, d) {
  const n = pts.length;
  return pts.map((p, i) => {
    let nx = 0, nz = 0;
    for (const [a, b] of [[pts[i - 1], p], [p, pts[i + 1]]]) {
      if (!a || !b) continue;
      const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (L < 1e-9) continue;
      nx += -(b[1] - a[1]) / L;
      nz += (b[0] - a[0]) / L;
    }
    const L = Math.hypot(nx, nz);
    if (L < 1e-9) return [p[0], p[1]];
    nx /= L;
    nz /= L;
    // 角での伸び（1 / cos(半角)）。2 倍まで
    let k = 1;
    if (i > 0 && i < n - 1) {
      const a = pts[i - 1], L1 = Math.hypot(p[0] - a[0], p[1] - a[1]) || 1;
      const c = (-(p[1] - a[1]) / L1) * nx + ((p[0] - a[0]) / L1) * nz;
      k = 1 / Math.max(0.5, c);
    }
    return [p[0] + nx * d * k, p[1] + nz * d * k];
  });
}

// 1 本の線で両方向を表しているトラムの区間を、複線（線路の中心の間隔 gap m）に分ける。IGN の線は、T1 の Saint-Cyprien – Arènes の先から
// Avenue de Muret・Pont Saint-Michel を通って Palais de Justice まで（約 3 km）だけ 1 本で、ほかは上下線の 2 本。本物は全線が複線
// （航空写真・写真帖 O08-060〜M09-168）。並んで走る線（0.8〜near m 横）が半分より少ない way を分ける。
// 2 本の線に分かれる所（Fer-à-Cheval の輪など）では、分かれた線の端を複線の端に寄せてつなぐ
const TRAM_GAP = 3.1;
export function doubleTrams(rails, { gap = TRAM_GAP, near = 14 } = {}) {
  const trams = rails.filter((r) => r.type === 'tram' && r.tracks === 1 && r.pts.length > 1);
  if (!trams.length) return rails;
  const box = new Map(trams.map((r) => [r, r.pts.reduce((b, [x, z]) => [Math.min(b[0], x), Math.min(b[1], z), Math.max(b[2], x), Math.max(b[3], z)], [Infinity, Infinity, -Infinity, -Infinity])]));
  const beside = (r, x, z, ux, uz) => trams.some((o) => {
    const b = box.get(o);
    if (o === r || x < b[0] - near || x > b[2] + near || z < b[1] - near || z > b[3] + near) return false;
    for (let j = 0; j + 1 < o.pts.length; j++) {
      const [ax, az] = o.pts[j], ex = o.pts[j + 1][0] - ax, ez = o.pts[j + 1][1] - az, L = Math.hypot(ex, ez);
      if (L < 1e-6 || Math.abs(ex * ux + ez * uz) < 0.92 * L) continue; // 向きが 23° より違う（交わる線・先へ続く線の曲がり）
      const c = closestOnSegment(x, z, ax, az, ax + ex, az + ez);
      if (c.t > 0 && c.t < 1 && c.d2 > 0.64 && c.d2 < near * near) return true;
    }
    return false;
  });
  const single = new Set(trams.filter((r) => {
    let n = 0, with2 = 0;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az), k = Math.max(1, Math.round(L / 8));
      if (L < 1e-6) continue;
      for (let q = 0; q < k; q++) {
        const f = (q + 0.5) / k;
        n += L / k;
        if (beside(r, ax + (bx - ax) * f, az + (bz - az) * f, (bx - ax) / L, (bz - az) / L)) with2 += L / k;
      }
    }
    return with2 < n / 2;
  }));
  if (!single.size) return rails;
  const same = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 0.6;
  // 端の点 p につながる、ほかの線（その端から数えた点の列）
  const from = (p, r, pick) => trams.filter((o) => o !== r && pick(o)).flatMap((o) => (same(o.pts[0], p) ? [{ o, pts: o.pts, end: 0 }] : same(o.pts[o.pts.length - 1], p) ? [{ o, pts: o.pts.slice().reverse(), end: 1 }] : []));
  const out = [], moved = new Map(); // moved: 分かれた線の端の移り [線 → [始点の移り, 終点の移り]]
  for (const r of rails) {
    if (!single.has(r)) {
      out.push(r);
      continue;
    }
    // 続きの線の 1 点先まで延ばしてからずらす（継ぎ目で 2 本の線が食い違わないように）
    const pts = r.pts, n = pts.length, ext = pts.slice();
    const next = (p, q) => {
      const c = from(p, r, (o) => single.has(o)).map((k) => k.pts[1]).filter((k) => (k[0] - p[0]) * (p[0] - q[0]) + (k[1] - p[1]) * (p[1] - q[1]) > 0);
      return c.length === 1 ? c[0] : null;
    };
    const a = next(pts[0], pts[1]), b = next(pts[n - 1], pts[n - 2]);
    if (a) ext.unshift(a);
    if (b) ext.push(b);
    const [L, R] = [gap / 2, -gap / 2].map((d) => offsetLine(ext, d).slice(a ? 1 : 0, (a ? 1 : 0) + n));
    for (const p of [L, R]) out.push({ ...r, pts: p, axis: pts, tracks: 2 });
    // 分かれた線の端: 進む先が左右のどちらかで、複線の端のどちらかに寄せる
    for (const e of [0, n - 1]) {
      const o = pts[e], ends = [[L[e][0] - o[0], L[e][1] - o[1]], [R[e][0] - o[0], R[e][1] - o[1]]];
      const c = from(o, r, (q) => !single.has(q)).map((k) => {
        let d = 0, q = k.pts[1];
        for (let i = 1; i < k.pts.length && d < 12; i++) {
          d += Math.hypot(k.pts[i][0] - k.pts[i - 1][0], k.pts[i][1] - k.pts[i - 1][1]);
          q = k.pts[i];
        }
        return { ...k, t: (q[0] - o[0]) * ends[0][0] + (q[1] - o[1]) * ends[0][1] };
      }).sort((p, q) => q.t - p.t);
      c.forEach((k, i) => {
        const m = moved.get(k.o) || moved.set(k.o, [null, null]).get(k.o);
        m[k.end] = ends[c.length > 1 ? (i < c.length / 2 ? 0 : 1) : k.t >= 0 ? 0 : 1];
      });
    }
  }
  // 端の移りを、端から 25 m までなだらかに減らす
  return out.map((r) => {
    const m = moved.get(r);
    if (!m) return r;
    const cum = r.pts.reduce((c, p, i) => (i ? [...c, c[i - 1] + Math.hypot(p[0] - r.pts[i - 1][0], p[1] - r.pts[i - 1][1])] : [0]), []), total = cum[cum.length - 1];
    const pts = r.pts.map((p, i) => {
      const k = [Math.max(0, 1 - cum[i] / 25), Math.max(0, 1 - (total - cum[i]) / 25)];
      return [0, 1].map((x) => p[x] + (m[0] ? m[0][x] * k[0] : 0) + (m[1] ? m[1][x] * k[1] : 0));
    });
    return { ...r, pts, axis: pts };
  });
}

/**
 * @param {object} osm Overpass JSON（compact 済み）
 * @param {import('../geo.js').LocalProjection} proj
 * @param {{minX:number,minZ:number,maxX:number,maxZ:number}} rect プレイエリア
 * @param {Array} bdtopo BD TOPO の建物（[lon,lat] リング + 高さ）
 */
export function parseOsm(osm, proj, rect, bdtopo = []) {
  const nodePos = new Map();
  const ways = new Map();
  const rels = new Map();
  const trees = [];
  const named = [];

  for (const el of osm.elements) {
    if (el.type === 'node') {
      const p = proj.project(el.lat, el.lon);
      nodePos.set(el.id, p);
      if (el.tags) {
        if (el.tags.natural === 'tree') trees.push(p);
        if (el.tags.name) named.push({ name: el.tags.name, tags: el.tags, x: p[0], z: p[1], pts: [p] });
      }
    } else if (el.type === 'way') {
      const prev = ways.get(el.id);
      if (!prev || (!prev.tags && el.tags)) ways.set(el.id, el);
    } else if (el.type === 'relation') {
      const prev = rels.get(el.id);
      if (!prev || (!prev.tags && el.tags)) rels.set(el.id, el);
    }
  }

  const coordsOf = (ids) => {
    const out = [];
    for (const id of ids) {
      const p = nodePos.get(id);
      if (p) out.push(p);
    }
    return out;
  };
  const isClosed = (w) => w.nodes && w.nodes.length >= 4 && w.nodes[0] === w.nodes[w.nodes.length - 1];

  // ポリゴン（way または multipolygon relation）を列挙
  const polygons = [];
  for (const w of ways.values()) {
    if (!w.tags || !isClosed(w)) continue;
    const outer = coordsOf(w.nodes.slice(0, -1));
    if (outer.length >= 3) polygons.push({ id: w.id, tags: w.tags, outer, holes: [] });
  }
  for (const r of rels.values()) {
    if (!r.tags || r.tags.type !== 'multipolygon') continue;
    const outerLists = [], innerLists = [];
    for (const m of r.members || []) {
      if (m.type !== 'way') continue;
      const w = ways.get(m.ref);
      if (!w || !w.nodes) continue;
      (m.role === 'inner' ? innerLists : outerLists).push(w.nodes);
    }
    const outers = assembleRings(outerLists).map(coordsOf).filter((r2) => r2.length >= 3);
    const inners = assembleRings(innerLists).map(coordsOf).filter((r2) => r2.length >= 3);
    outers.forEach((outer, i) => {
      const holes = inners.filter((h) => pointInRing(h[0][0], h[0][1], outer));
      polygons.push({ id: r.id * 10 + i + 1e12, tags: r.tags, outer, holes });
    });
  }

  // ---- 建物 ----
  const buildings = [];
  const parts = [];
  for (const p of polygons) {
    const t = p.tags;
    const isPart = t['building:part'] && t['building:part'] !== 'no';
    const isBuilding = t.building && t.building !== 'no';
    if (!isPart && !isBuilding) continue;
    if (t.location === 'underground' || parseLength(t.layer) < 0) continue;
    const outer = simplifyRing(p.outer, 0.2);
    if (outer.length < 3 || Math.abs(signedArea(outer)) < 2) continue;
    const b = { id: p.id, tags: t, outer, holes: p.holes.map((h) => simplifyRing(h, 0.2)).filter((h) => h.length >= 3), isPart };
    b.bounds = ringBounds(outer);
    b.inside = interiorPoint(outer);
    if (isBuilding && !isPart) b.tags = canopyTags(t, ...proj.unproject(...b.inside)) || t; // 屋根だけの上屋（CANOPY_ZONES）
    (isPart ? parts : buildings).push(b);
  }

  // 写真・表面モデルで決めた、建物の一部の高さの直し（BUILDING_SPLITS）
  for (const [k, f] of BUILDING_SPLITS.entries()) {
    const [ax, az] = proj.project(...f.at);
    const i = buildings.findIndex((b) => pointInRing(ax, az, b.outer) && !b.holes.some((h) => pointInRing(ax, az, h)));
    if (i < 0) continue;
    const b = buildings[i], p1 = proj.project(f.box[2], f.box[1]), p2 = proj.project(f.box[0], f.box[3]);
    const { inside, outside } = splitByBox(b, [Math.min(p1[0], p2[0]), Math.min(p1[1], p2[1]), Math.max(p1[0], p2[0]), Math.max(p1[1], p2[1])]);
    if (!inside.length) continue;
    const make = (p, id, tags, fixed = false) => {
      const nb = { id, tags: { ...tags }, outer: p.outer, holes: p.holes, isPart: false, fixed }; // fixed: 写真で決めた建物（landmarkfacades.js の BRICK_SITES で屋根を変えない）
      nb.bounds = ringBounds(nb.outer);
      nb.inside = interiorPoint(nb.outer);
      return nb;
    };
    buildings.splice(i, 1, ...outside.map((p, j) => make(p, j ? b.id + j * 1e-3 : b.id, b.tags)), ...inside.map((p, j) => make(p, 9e12 + k * 100 + j, f.tags, true)));
  }

  // building:part を持つ建物は、外形を描かずパーツを描く（当たり判定は外形で行う）
  const bGrid = new Grid(40);
  buildings.forEach((b, i) => bGrid.insertBounds(b.bounds.minX, b.bounds.minZ, b.bounds.maxX, b.bounds.maxZ, i));
  for (const part of parts) {
    const [x, z] = part.inside;
    bGrid.queryPoint(x, z, 0, (i) => {
      const b = buildings[i];
      if (!part.hasParent && pointInRing(x, z, b.outer)) {
        b.partArea = (b.partArea || 0) + Math.abs(signedArea(part.outer));
        part.hasParent = true;
      }
    });
  }
  // パーツが外形の半分以上を覆っていれば外形は描かない（Simple 3D Buildings の慣習）
  for (const b of buildings) if (b.partArea >= 0.5 * Math.abs(signedArea(b.outer))) b.hasParts = true;

  // BD TOPO の実測高さを OSM の建物に割り当てる
  if (bdtopo.length) assignBdHeights(buildings, bGrid, bdtopo, proj);
  // パーツにも親の BD TOPO 高さを引き継ぐ（パーツに高さタグが無い場合用）
  for (const part of parts) {
    const [x, z] = part.inside;
    bGrid.queryPoint(x, z, 0, (i) => {
      const b = buildings[i];
      if (part.bdHeight == null && b.bdHeight && pointInRing(x, z, b.outer)) part.bdHeight = b.bdHeight;
    });
  }

  for (const b of buildings.concat(parts)) {
    b.info = buildingInfo(b);
    if (b.tags.name) named.push({ name: b.tags.name, tags: b.tags, x: b.inside[0], z: b.inside[1], pts: b.outer, polygon: true, building: true });
  }

  // ---- 道路 ----
  const roads = [];
  const areas = [];
  const rails = [];
  const waterLines = [];
  for (const w of ways.values()) {
    let fix = null;
    if (w.tags?.highway && w.nodes && FIX_NAMES.test(w.tags.name || '')) {
      const ends = [w.nodes[0], w.nodes[w.nodes.length - 1]].map((id) => nodePos.get(id));
      if (ends[0] && ends[1]) {
        const ll = ends.map((p) => proj.unproject(p[0], p[1]));
        if (w.tags.oneway === '-1' || w.tags.oneway === 'reverse') ll.reverse();
        fix = roadFix(w.tags, ll[0], ll[1]);
      }
    }
    if (w.tags?.highway && w.nodes && DROP_TYPES.has(w.tags.highway)) {
      const ends = [w.nodes[0], w.nodes[w.nodes.length - 1]].map((id) => nodePos.get(id));
      if (ends[0] && ends[1] && dropRoad(w.tags, proj.unproject(...ends[0]), proj.unproject(...ends[1]))) continue;
    }
    const t = fix ? { ...w.tags, ...fix } : w.tags;
    if (!t || !w.nodes) continue;
    if (t.highway && !SKIP_HIGHWAY.has(t.highway)) {
      if (t.area === 'yes' && isClosed(w)) continue; // 広場はポリゴン側で処理
      if (t.highway === 'elevator') continue;
      const ids = [], pts = [];
      for (const id of w.nodes) {
        const p = nodePos.get(id);
        if (p) { ids.push(id); pts.push(p); }
      }
      if (pts.length < 2) continue;
      // 逆向きの一方通行（oneway=-1）は頂点の順を逆にして、車の進む向き＝頂点の順にそろえる（路面の矢印・車線・駐車の向き）
      const reverse = t.oneway === '-1' || t.oneway === 'reverse';
      if (reverse) {
        pts.reverse();
        ids.reverse();
      }
      if (fix?.shift) shiftLine(pts, ids, +t.shift, w.id);
      const tunnel = t.tunnel && t.tunnel !== 'no' && t.tunnel !== 'building_passage';
      const layer = parseLength(t.layer) || 0;
      roads.push({
        id: w.id,
        type: t.highway,
        name: t.name || '',
        width: roadWidth(t),
        pts,
        nodeIds: ids,
        bridge: !!(t.bridge && t.bridge !== 'no'),
        tunnel: !!tunnel,
        layer,
        oneway: t.oneway === 'yes' || t.oneway === '1' || reverse,
        surface: t.surface || '',
        sidewalk: t.sidewalk || '',
        lanes: Math.round(parseLength(t.lanes)) || 0, // 車線の数（IGN の nombre_de_voies・OSM の lanes。路面の車線の破線）
        cycleway: t.cycleway || '', // OSM の自転車レーン（lane など）
        parkSide: fix?.parkSide || '', // 路上駐車する側（写真で決めた道だけ）
        bare: !!fix?.bare, // 路面の標示を描かない（写真で決めた道だけ）
        parkLane: +fix?.parkLane || 0, // 縁石沿いの駐車の帯の幅（m）。車線の標示はその内側だけ（写真で決めた道と addMultiLaneParking）
        median: +fix?.median || 0, // 真ん中の白い斜線の帯（導流帯）の幅（m）。写真で決めた道だけ（markings.js の laneLayout）
        bikeSide: fix?.bikeSide || '', // 片側だけの自転車レーン（写真で決めた道だけ。markings.js の laneLayout）
      });
      if (t.name) named.push({ name: t.name, tags: t, x: pts[0][0], z: pts[0][1], pts, line: true });
    } else if (t.railway && !(t.tunnel && t.tunnel !== 'no')) {
      const pts = coordsOf(w.nodes);
      if (pts.length >= 2) {
        // 複線（tracks）は平行な線に分ける（線路の中心の間隔: 鉄道 3.6 m、トラム 3.1 m）。航空写真・写真帖 M07-136:
        // Arènes の東の本線は複線。分けないと単線の細い帯になっていた
        const n = Math.max(1, Math.min(4, parseInt(t.tracks, 10) || 1)), gap = t.railway === 'tram' ? 3.1 : 3.6;
        for (let k = 0; k < n; k++) {
          const off = (k - (n - 1) / 2) * gap;
          // axis・tracks: 元の線と線路の数（複線の橋の桁を 1 つにまとめる。railbridges.js）
          rails.push({ type: t.railway, pts: off ? offsetLine(pts, off) : pts, bridge: !!(t.bridge && t.bridge !== 'no'), siding: t.service === 'siding' || t.service === 'yard', axis: pts, tracks: n });
        }
      }
    } else if (t.waterway === 'canal' || t.waterway === 'river') {
      const pts = coordsOf(w.nodes);
      if (pts.length >= 2) {
        waterLines.push({ name: t.name || '', pts });
        if (t.name) named.push({ name: t.name, tags: t, x: pts[0][0], z: pts[0][1], pts, line: true });
      }
    } else if (t.natural === 'tree_row') {
      const pts = coordsOf(w.nodes);
      for (let i = 1; i < pts.length; i++) {
        const [ax, az] = pts[i - 1], [bx, bz] = pts[i];
        const len = Math.hypot(bx - ax, bz - az);
        const n = Math.max(1, Math.round(len / 9));
        for (let k = i === 1 ? 0 : 1; k <= n; k++) trees.push([ax + ((bx - ax) * k) / n, az + ((bz - az) * k) / n]);
      }
    }
  }

  // ---- 面（水・緑地・広場・駐車場） ----
  const { minX, minZ, maxX, maxZ } = rect;
  const clipPoly = (p, pad = 0) => {
    const outer = clipRingToRect(p.outer, minX - pad, minZ - pad, maxX + pad, maxZ + pad);
    if (outer.length < 3) return null;
    const holes = p.holes.map((h) => clipRingToRect(h, minX - pad, minZ - pad, maxX + pad, maxZ + pad)).filter((h) => h.length >= 3);
    return { outer, holes };
  };
  for (const p of polygons) {
    const t = p.tags;
    if (t.building || t['building:part']) continue;
    let kind = null;
    let extra = {};
    if (t.natural === 'water' || t.waterway === 'riverbank') {
      const area = Math.abs(signedArea(p.outer));
      let perimeter = 0;
      for (let i = 0; i < p.outer.length; i++) {
        const a = p.outer[i], b = p.outer[(i + 1) % p.outer.length];
        perimeter += Math.hypot(b[0] - a[0], b[1] - a[1]);
      }
      const wk = waterKind(t, area, perimeter);
      kind = 'water';
      extra = wk;
    } else if (t.highway && t.area === 'yes' && (t.highway === 'pedestrian' || t.highway === 'footway' || t.highway === 'service' || t.highway === 'living_street')) {
      kind = 'plaza';
    } else if (t.amenity === 'parking' && t.parking !== 'underground' && t.parking !== 'multi-storey' && t.parking !== 'rooftop') {
      kind = 'parking';
    } else {
      kind = greenKind(t);
      if (kind) extra = { kind2: kind };
    }
    if (!kind) continue;
    const clipped = clipPoly(p, kind === 'water' ? 0 : 50);
    if (!clipped) continue;
    let pieces = [clipped];
    if (kind === 'water') {
      const covered = COVERED_WATER.map((r) => r.map(([la, lo]) => proj.project(la, lo)));
      pieces = cutCoveredWater({ ...clipped, bounds: ringBounds(clipped.outer) }, covered);
    }
    for (const piece of pieces) {
      const a = { id: p.id, type: kind, name: t.name || '', tags: t, ...piece, ...extra };
      if (kind !== 'water' && extra.kind2) a.type = extra.kind2;
      a.bounds = ringBounds(a.outer);
      a.area = Math.abs(signedArea(a.outer));
      areas.push(a);
    }
    if (t.name) {
      const ip = interiorPoint(p.outer);
      named.push({ name: t.name, tags: t, x: ip[0], z: ip[1], pts: p.outer, polygon: true });
    }
  }

  reshapeRoads(roads, proj); // ジャン・ジョレス通りの 2023 年の車道の位置（ramblas.js）
  applyUnderpasses(roads, proj); // 大通りの台の下をくぐる道をトンネルに、台の上の短い橋をふつうの道に（Pont des Catalans の両岸）
  gardenPaths(roads, proj); // 広場の真ん中の庭の砂の園路（squares.js。Place Wilson）
  parkPaths(roads, areas); // 公園の中の小道は砂の園路（parks.js）
  dykePaths(roads, projectDykes(proj)); // ガロンヌ川の堤の天端と足元の道（dykes.js）
  addParkingLanes(roads, proj); // フォーブールの狭い一方通行の通りの駐車の帯
  measureSpans(roads, proj); // 点群で測った橋の橋脚の位置と橋面の幅（spandata.js）
  markNoParking(roads, proj); // 写真で駐車のない通り
  addMultiLaneParking(roads, proj); // 車線が 2 本以上の一方通行の、車線の外の片側の駐車の帯
  alignParkSides(roads); // 駐車の側の決まっていない通りは、通りの同じ物理的な側に（furniture.js）
  markPlainPedestrian(roads, proj); // 旧市街の外の歩行者の道はアスファルト（ground.js の roadStyle）
  markAsphaltAccess(roads, proj); // 団地・病院・大学・駐車場の中の「関係者のみ通行」の道もアスファルト
  markConcretePaths(roads, proj); // 南の Garonne の右岸の堤防の上の遊歩道は白っぽいコンクリート
  unifyWaterLevels(areas);
  paleBasins(areas, proj); // Grand Rond の噴水の浅い淡い水（parks.js）
  fillWaterUnderBridges(areas, roads);
  parkPavilions(buildings, areas);
  return { nodePos, buildings, parts, roads: dropPontNeufLanes(roads), areas, rails: doubleTrams(rails), waterLines, trees, named, proj };
}

// フォーブール・郊外の狭い一方通行の通り（IGN の幅は走る車線だけの 3〜4 m）: 車道に駐車の帯 PARK_LANE m を足し、片側に
// 路上駐車させる（街路写真帖 I11・I12・L09・M11・M12: Rue de la Concorde・Rue de Bourgogne・Rue de Fleurance など、車線の脇に
// 車がずらりと並び、歩道は狭い。足さないと建物の前まで広い歩道に車のない通りになっていた）。旧市街の歴史的な中心
// （config.js の historicCoreTest。石畳の通りで駐車しない）・橋・トンネル・写真で直した道・行き止まりの短い道は除く
const PARK_LANE = 2;
// 写真で駐車する側の分かる通り（進む向きの左・右。一方通行なので通りのどこでも同じ側）。写真の撮り手の進む向きと道の向き
// （IGN の一方通行の向き）から換算した（撮り手が逆向きに進む写真もある）
const PARK_SIDES = [
  { name: /^Rue de la Colombette$/i, side: 'left' }, // 写真帖 J12-333・J12-345（東行きの左＝北の側）
  { name: /^Rue de la Concorde$/i, side: 'left' }, // 写真帖 I11-211（北東行きの左）
  { name: /^Rue Raymond IV$/i, side: 'right' }, // 写真帖 I11-335〜I12-395（北東行きの右。左は逆向きの緑の自転車レーン）
  { name: /^Rue de Belfort$/i, side: 'right' }, // 写真帖 I11-171・J12-280・J12-281
  { name: /^Rue Roquelaine$/i, side: 'right' }, // 写真帖 I11-383・I11-384
  { name: /^Rue Nicolas Bachelier$/i, side: 'right' }, // 写真帖 J12-484・J12-486（南東行きの右。左は車止めの並ぶ狭い歩道）
  // 車線が 2 本以上の一方通行（addMultiLaneParking）
  { name: /^Avenue Fr[ée]d[ée]ric Est[èe]be$/i, side: 'left' }, // 写真帖 G09-084〜G09-112（北行きの左、車止めの外）
  { name: /^Boulevard des Minimes$/i, side: 'left' }, // 写真帖 H10-038・H11-033・H11-045（東行きの左）
  { name: /^Rue Vincent Scotto$/i, side: 'right' }, // 写真帖 L06-137（北東行きの右に駐車、左に逆向きの緑の自転車レーン）
];
// 写真で逆向きの自転車レーンの分かる一方通行の通り（駐車の反対側の縁石沿いに、緑に塗った 1.8 m の帯。markings.js の bikeSide）。
// 車道はその分広い（写真帖 I11-336〜338・I12-395 Rue Raymond IV: 左から 緑の逆向きのレーン・1 車線・右の縦列駐車。
// L06-137 Rue Vincent Scotto: 緑の逆向きのレーンと、反対側の駐車）
const CONTRA_BIKE = /^(Rue Raymond IV|Rue Vincent Scotto)$/i;
const CONTRA_W = 1.8;
const PARK_LANE_TYPES = new Set(['residential', 'tertiary', 'unclassified']);
export function addParkingLanes(roads, proj) {
  if (!proj) return 0;
  const core = historicCoreTest(proj);
  let n = 0;
  for (const r of roads) {
    if (!r.oneway || !PARK_LANE_TYPES.has(r.type) || r.width > 4 || r.bridge || r.tunnel || r.parkSide || r.pts.length < 2) continue;
    let L = 0;
    for (let i = 0; i + 1 < r.pts.length; i++) L += Math.hypot(r.pts[i + 1][0] - r.pts[i][0], r.pts[i + 1][1] - r.pts[i][1]);
    const m = r.pts[r.pts.length >> 1];
    if (L < 15 || core(m[0], m[1])) continue;
    r.width += PARK_LANE;
    r.lanes = 1; // 走る車線は 1 本（車線の境の破線を引かない）
    // 駐車する側は通りの名前で決める（一方通行の通りは区間の向きがそろうので、通りの同じ側にずっと並ぶ。写真帖 J12-333・J12-345
    // Rue de la Colombette・I11-211 Rue de la Concorde は左側にずっと駐車。区間ごとに決めると交差点ごとに左右が入れ替わり、
    // 30 m ほどの短い区間では交差点の前後をあけると車がほとんど並ばなかった）
    r.parkSide = parkSideOf(r, m);
    r.parkAuto = true; // 決めた側に縁石のない所は反対側（furniture.js）
    if (CONTRA_BIKE.test(r.name)) {
      r.width += CONTRA_W;
      r.bikeSide = r.parkSide === 'right' ? 'left' : 'right';
    }
    n++;
  }
  return n;
}

// 駐車の側が決まっていない名前のある通り（片側だけに止める幅の両方向の通りなど。furniture.js の parkMode が 'one'）は、
// 通りの名前で物理的な側を決める（区間ごとに乱数で決めると、IGN の 50〜100 m の区間の継ぎ目ごとに左右が入れ替わった。写真帖の
// 通りは一続きで同じ側）。同じ名前の区間の主な向き（長さで重みを付けた向きの平均。線の向きの逆な区間も同じ軸）に対して、
// 区間の向きが逆なら左右を入れ替える
export function alignParkSides(roads) {
  const byName = new Map();
  for (const r of roads) if (r.name && !r.parkSide && r.pts.length >= 2) (byName.get(r.name) || byName.set(r.name, []).get(r.name)).push(r);
  let n = 0;
  for (const [name, list] of byName) {
    let c = 0, s = 0;
    for (const r of list) {
      for (let i = 0; i + 1 < r.pts.length; i++) {
        const dx = r.pts[i + 1][0] - r.pts[i][0], dz = r.pts[i + 1][1] - r.pts[i][1], L = Math.hypot(dx, dz);
        if (L < 1e-6) continue;
        const a = Math.atan2(dz, dx);
        c += Math.cos(2 * a) * L;
        s += Math.sin(2 * a) * L;
      }
    }
    const a = Math.atan2(s, c) / 2, ux = Math.cos(a), uz = Math.sin(a);
    const base = hash01(strHash(name), 63) < 0.5;
    for (const r of list) {
      const [ax, az] = r.pts[0], [bx, bz] = r.pts[r.pts.length - 1];
      const flip = (bx - ax) * ux + (bz - az) * uz < 0;
      r.parkPrefer = base !== flip ? 'right' : 'left';
      n++;
    }
  }
  return n;
}

const parkSideOf = (r, m) => PARK_SIDES.find((q) => q.name.test(r.name))?.side || (hash01(r.name ? strHash(r.name) : r.id ?? Math.round(m[0] * 7 + m[1] * 13), 61) < 0.5 ? 'right' : 'left');

// 車線が 2 本以上の一方通行（IGN の nombre_de_voies。幅は走る車線だけのことが多く、5〜6 m で 2 車線）: 写真帖では駐車は片側だけ、
// 車線の外の帯に並ぶ（L12-102 Allées François Verdier・I12-021 Boulevard de Bonrepos・H09-021 Avenue des Minimes・
// M09-074 Allées Charles de Fitte）。furniture.js の parkMode のままだと片側か両側の車線の上に止まり、2 車線の通りが
// 車のあいだの 1 車線に見えていた。車線のほかに 2 m の帯の残る道はその帯に、残らない 6.5 m 以下の道は帯を足して片側に止める。
// 広げられない道（広い道・広場のまわり・旧市街の中心・上下線の分かれた通りで広げると真ん中の分離帯がなくなる所: Allées Charles de
// Fitte・Boulevard Lascrosses など）は、幅の中に帯を取り、車線を 1 本減らす（markings.js の laneLayout が残りの幅に入るだけ引く。
// 写真帖 I11-032 Boulevard de Strasbourg・I10-078 Boulevard d'Arcole: 2 車線と片側の駐車）。
// 名前のない道（立体交差の取り付け道路など）・ロータリー・橋の名前の道と、写真で駐車のない通り（NO_PARKING）は止めない。車線の数が幅に合わない道（旧市街の 4 m で 2 車線など）と、バス・自転車レーンの一覧の通り（markings.js の LANE_LIST:
// Jean Jaurès など）は今まで
const MULTI_LANE_W = 2.5; // 1 車線の最小の幅（markings.js の LANE_MIN）
const MULTI_WIDEN_MAX = 6.5; // 駐車の帯を足す道の最大の幅
const MULTI_MIN_LANE = 3; // 幅の中に帯を取るとき残す車道の最小の幅（m）
const MULTI_PARK_TYPES = new Set(['residential', 'unclassified', 'tertiary', 'secondary', 'road']); // furniture.js の PARK_TYPES
const MULTI_NO_PARK = /^(Rond-?point|Pont|Carrefour)\b/i;
const MULTI_NO_WIDEN = /^(Place|Square)\b/i;
const MEDIAN_KEEP = 1.5; // 広げても残す分離帯の幅（m）
// r の線分の中点から、同じ名前の平行な別の道（線分の内側に垂線の足が落ちる所だけ）までのいちばん近い距離
export function twinGap(r, same) {
  let best = Infinity;
  for (let i = 0; i + 1 < r.pts.length; i++) {
    const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1];
    const L = Math.hypot(bx - ax, bz - az);
    if (L < 1) continue;
    const x = (ax + bx) / 2, z = (az + bz) / 2, ux = (bx - ax) / L, uz = (bz - az) / L;
    for (const o of same) {
      if (o === r || o.bridge || o.tunnel) continue;
      for (let j = 0; j + 1 < o.pts.length; j++) {
        const [cx, cz] = o.pts[j], [dx, dz] = o.pts[j + 1];
        const M = Math.hypot(dx - cx, dz - cz);
        if (M < 1 || Math.abs((ux * (dx - cx) + uz * (dz - cz)) / M) < 0.8) continue;
        const t = ((x - cx) * (dx - cx) + (z - cz) * (dz - cz)) / (M * M);
        if (t <= 0.02 || t >= 0.98) continue;
        best = Math.min(best, Math.hypot(cx + (dx - cx) * t - x, cz + (dz - cz) * t - z));
      }
    }
  }
  return best;
}
export function addMultiLaneParking(roads, proj) {
  if (!proj) return 0;
  const core = historicCoreTest(proj);
  const byName = new Map();
  for (const r of roads) if (r.name && !r.bridge && !r.tunnel) (byName.get(r.name) || byName.set(r.name, []).get(r.name)).push(r);
  let n = 0;
  for (const r of roads) {
    // 写真で駐車の側を決めた道（ROAD_FIXES の park: Boulevard de l'Embouchure など）も、その側に帯を取る
    if (!r.oneway || !(r.lanes >= 2) || !MULTI_PARK_TYPES.has(r.type) || r.bridge || r.tunnel || r.noParking || r.parkLane || r.bikeSide || r.pts.length < 2) continue;
    const need = r.lanes * MULTI_LANE_W;
    if (r.width < need || LANE_LIST.some((l) => l.match.test(r.name))) continue;
    const m = r.pts[r.pts.length >> 1];
    if (!r.name || MULTI_NO_PARK.test(r.name) || r.width - PARK_LANE < MULTI_MIN_LANE) {
      r.noParking = true;
      n++;
      continue;
    }
    const twin = () => {
      const g = twinGap(r, byName.get(r.name));
      return g < Infinity && byName.get(r.name).some((o) => o !== r && g < (r.width + (o.width - (o.widened || 0))) / 2 + PARK_LANE + MEDIAN_KEEP);
    };
    if (r.width < need + PARK_LANE && r.width <= MULTI_WIDEN_MAX && !MULTI_NO_WIDEN.test(r.name) && !core(m[0], m[1]) && !twin()) {
      r.width += PARK_LANE;
      r.widened = PARK_LANE; // 足した駐車の帯の幅（m）
    }
    r.parkLane = PARK_LANE;
    r.parkSide = r.parkSide || parkSideOf(r, m);
    n++;
  }
  return n;
}

// 路上駐車のない通りの区間（写真で決める）: 名前と、中点が入る箱 [南, 西, 北, 東]。furniture.js の parkMode が止めない。
// Matabiau 駅の正面の Boulevard Pierre Semard（写真帖 I12-133・149: 1 車線と自転車の標示、両側に車止めの列で、駐車はない）
// shared: 壁から壁まで段差のない石の舗装に作り直した通り（streets.js の classifyStreet。Rue de Metz の東半分: metz.js）
export const NO_PARKING = [
  { name: /^Boulevard Pierre S[ée]mard$/i, box: [43.6100, 1.4525, 43.6125, 1.4545] },
  { name: /^Quai de Tounis$/i, box: [43.5945, 1.4400, 43.5997, 1.4410] }, // 写真帖 L10-158〜197（2026 年 6 月）: 2 車線とバスレーンで駐車なし
  // 2 車線の一方通行で駐車のない通り（写真帖 H14-044〜K16-029 Avenue Jacques Chirac: 自転車レーンと植え込み・塀。O10-041 Allée Jacques
  // Lacassagne・N10-035〜O10-136 Boulevard du Maréchal Juin の南: 駐車場は車道の外）
  { name: /^Avenue Jacques Chirac$/i, box: [43.5995, 1.4640, 43.6165, 1.4775] },
  { name: /^All[ée]e Jacques Lacassagne$/i, box: [43.5835, 1.4365, 43.5865, 1.4385] },
  { name: /^Boulevard du Mar[ée]chal Juin$/i, box: [43.5835, 1.4385, 43.5905, 1.4430] },
  // 写真帖 H13-002〜H14-071: 右の緑の自転車レーンの外の、車道から分かれた所に駐車（markings.js の LANE_LIST）
  { name: /^Avenue L[ée]on Blum$/i, box: [43.6125, 1.4590, 43.6160, 1.4660] },
  // 旧市街のまわりの、車の流れる 2〜3 車線の通り（写真帖 J11-165〜186 Place Wilson のまわり・J11-008〜014 Allées Roosevelt・
  // J11-383 Rue Lafayette・K11-026 Place Esquirol・L11-131・M11-024 Rue du Languedoc: 車止めの列で駐車なし。L12-177・M12-188
  // Boulingrin: Grand Rond のまわりも車止めの列）
  { name: /^Place du Pr[ée]sident Thomas Woodrow Wilson$/i, box: [43.6035, 1.4455, 43.6062, 1.4490] },
  { name: /^All[ée]es du Pr[ée]sident Franklin Roosevelt$/i, box: [43.6035, 1.4465, 43.6070, 1.4505] },
  { name: /^Rue Lafayette$/i, box: [43.6035, 1.4415, 43.6058, 1.4480] },
  { name: /^Place Etienne Esquirol$/i, box: [43.5990, 1.4425, 43.6012, 1.4460] },
  { name: /^Rue du Languedoc$/i, box: [43.5945, 1.4425, 43.6002, 1.4475] },
  { name: /^Boulingrin$/i, box: [43.5930, 1.4490, 43.5985, 1.4565] },
  // 写真帖 I12-045〜I12-033: Matabiau 駅に近い Boulevard de Bonrepos の南半分は車止めの並ぶ歩道で駐車なし（駐車は北の I12-029 から）
  { name: /^Boulevard de Bonrepos$/i, box: [43.6085, 1.4515, 43.6116, 1.4545] },
  // 写真帖 L09-470〜486（2024 年 9 月）: Rue du Pont Saint-Pierre（サン・シプリアン。都心へ向かう一方通行の 20 km/h の通り）は駐車なし
  { name: /^Rue du Pont Saint[- ]Pierre$/i, box: [43.5978, 1.4316, 43.6005, 1.4340] },
  // 写真帖 K08-306・307・313〜315（2026 年 4 月）: 台の下のトンネルの前後の Rue Robert Champeaux は、縁石と車止めの 1 車線で駐車なし
  { name: /^Rue Robert Champeaux$/i, box: [43.6010, 1.4268, 43.6022, 1.4290] },
  { name: /^Ramier du Bazacle$/i, box: [43.6030, 1.4280, 43.6050, 1.4325] },
  { ...METZ_REDONE, shared: true },
];
export function markNoParking(roads, proj) {
  if (!proj) return 0;
  let n = 0;
  for (const r of roads) {
    if (r.pts.length < 2) continue;
    const m = r.pts[r.pts.length >> 1], [la, lo] = proj.unproject(m[0], m[1]);
    const z = NO_PARKING.find((q) => q.name.test(r.name || '') && la > q.box[0] && lo > q.box[1] && la < q.box[2] && lo < q.box[3]);
    if (z) {
      r.noParking = true;
      if (z.shared) r.sharedStreet = true;
      n++;
    }
  }
  return n;
}

// 旧市街の外の名前のない歩行者専用の道（IGN の「車の通れない道」の多く: 運河の曳舟道・公園や団地の中の通路。約 1200 本・120 km）は
// 模様の石畳ではなく、歩道と同じアスファルト（ground.js の roadStyle）。写真帖 H10-044・H11-052（Boulevard des Minimes の運河の
// 曳舟道）、G09・K07・N10 の団地の通路など 24 枚: どれもアスファルトの歩道・自転車道か砂利の小道で、石畳の模様はない。
// 名前のある歩行者の通り・旧市街の中（石畳の通り）・橋はそのまま
// 南の Garonne の右岸（Empalot の東の堤防の上から Passerelle Anita Conti まで）の名前のない遊歩道は、明るいベージュがかった
// 白のコンクリート（写真帖 N10-042・O10-051・O10-121・P10-021・P09-069、2026 年 5 月。幅 3 m ほどで、両側は刈っていない草）。
// IGN の 2.5 m の歩道で、灰色のアスファルトになっていた。北の河岸（J07・K07 の Amidonniers）と Île du Ramier の道は
// アスファルト・砂利のまま。CONCRETE_PATHS の線 line [緯度, 経度] から r m 以内に頂点がみな入る、名前のない歩道・小道
export const CONCRETE_PATHS = [
  {
    line: [[43.5902, 1.4409], [43.5889, 1.4398], [43.5878, 1.4392], [43.5869, 1.4390], [43.5853, 1.4393], [43.5842, 1.4392], [43.5829, 1.4389],
      [43.5822, 1.4386], [43.5812, 1.4380], [43.5803, 1.4373], [43.5793, 1.4368]],
    r: 10,
    width: 3,
  },
];
export function markConcretePaths(roads, proj) {
  if (!proj) return 0;
  const lines = CONCRETE_PATHS.map((c) => ({ ...c, pts: c.line.map(([la, lo]) => proj.project(la, lo)) }));
  const near = (x, z, L) => L.pts.some((q, k) => k > 0 && closestOnSegment(x, z, ...L.pts[k - 1], ...q).d2 <= L.r * L.r);
  let n = 0;
  for (const r of roads) {
    if (r.name || r.bridge || r.surface || !(r.type === 'footway' || r.type === 'path' || r.type === 'cycleway') || r.pts.length < 2) continue;
    const L = lines.find((c) => r.pts.every(([x, z]) => near(x, z, c)));
    if (!L) continue;
    r.type = 'footway'; // 自転車道の赤茶色の舗装にしない
    r.surface = 'concrete';
    r.width = Math.max(r.width, L.width);
    n++;
  }
  return n;
}

// 旧市街の外の名前のある歩行者の道で、石やコンクリートの板の広場のもの（航空写真の 18 か所。Place du Fer à Cheval・Allée de l'Octroi など）。
// 団地や運河沿いの Allée・Boulevard の歩行者の道はアスファルト
const PALE_WALK = /^(Place|Parvis|Esplanade|Espace|All[ée]es Jules Guesde|All[ée]e de l'Octroi)(?![a-zà-ü])/i;
// 白っぽいコンクリートの細い遊歩道（同じ航空写真。Garonne の左岸とトラムの脇）
const CONCRETE_WALK = /^All[ée]e (H[ée]l[èe]ne Rivi[èe]re|Jos[ée]phine Baker)$/i;
export function markPlainPedestrian(roads, proj) {
  if (!proj) return 0;
  const old = oldTownTest(proj);
  let n = 0;
  for (const r of roads) {
    if (r.type !== 'pedestrian' || PALE_WALK.test(r.name || '') || r.bridge || r.pts.length < 2) continue;
    const m = r.pts[r.pts.length >> 1];
    if (old(m[0], m[1])) continue;
    r.plainPed = true;
    if (CONCRETE_WALK.test(r.name || '')) r.surface = 'concrete';
    n++;
  }
  return n;
}

// IGN の「関係者のみ通行」（Restreint aux ayants droit → living_street）の道は、旧市街の石畳の通りのほかに、団地・病院・大学・駅の構内や
// 駐車場の通路が大半（中心から 3.5 km で 29 km のうち、旧市街の名前のある通りは 2.5 km）。航空写真で無作為に選んだ 48 か所の
// うち 45 か所がアスファルトだった（すべてが淡い石畳に見えていた）。石の舗装は旧市街の名前のある通りと、次の広場だけ
const PAVED_ACCESS = /^(All[ée]es Jules Guesde|Place Alfon[sc]e Jourdain|Esplanade de la Capitainerie|Espace )/i;
const ASPHALT_ACCESS = /^(Place de Bologne)$/i; // 旧市街の中のアスファルトの駐車場（写真帖 K09-058・航空写真）
export function markAsphaltAccess(roads, proj) {
  if (!proj) return 0;
  const old = oldTownTest(proj);
  let n = 0;
  for (const r of roads) {
    if (r.type !== 'living_street' || r.pts.length < 2 || PAVED_ACCESS.test(r.name || '')) continue;
    const m = r.pts[r.pts.length >> 1];
    if (r.name && old(m[0], m[1]) && !ASPHALT_ACCESS.test(r.name)) continue;
    r.asphalt = true;
    n++;
  }
  return n;
}

// 公園・庭園・芝生の中の、高さのない建物（IGN の高さなしが 1 % ほど。売店・物置・温室・あずまや）は 1 階建てにする。
// 推定（面積 60 m² 以上は 3〜5 階）のままだと、プレリー・デ・フィルトルの真ん中に 5 階建てが立っていた（航空写真・表面モデル:
// 高さ 3〜4 m の小屋と温室）。建物の中の点が多角形の中なら（穴は除く）
const PARK_TAGS = (t) => t.leisure === 'park' || t.leisure === 'garden' || t.landuse === 'grass' || t.landuse === 'village_green' || t.landuse === 'recreation_ground';
export function parkPavilions(buildings, areas) {
  const parks = areas.filter((a) => a.type === 'grass' && a.tags && PARK_TAGS(a.tags));
  if (!parks.length) return 0;
  let n = 0;
  for (const b of buildings) {
    const t = b.tags;
    if (!t || parseLength(t.height) > 0 || parseLength(t['building:levels']) > 0 || b.bdHeight > 0 || CHURCH.has(t.building)) continue;
    const [x, z] = b.inside;
    const inPark = parks.some((a) => x >= a.bounds.minX && x <= a.bounds.maxX && z >= a.bounds.minZ && z <= a.bounds.maxZ && pointInRing(x, z, a.outer) && !(a.holes || []).some((h) => pointInRing(x, z, h)));
    if (!inPark) continue;
    b.tags = { ...t, 'building:levels': '1' };
    if (b.info) b.info = { ...b.info, ...buildingInfo(b) }; // 高さは解析のときに決めてあるので、決め直す
    n++;
  }
  return n;
}

// 水面の高さをそろえる: 長い継ぎ目（合わせて minSeam m 以上）で接している水は、いちばん深い水と同じ深さ・種類にする。
// データの川は何枚にも切れていて（範囲の切り口・データの継ぎ目）、平均の幅で決めた深さが切れ方で変わるため。
// 運河・閘門は別の水面（閘門で上がる）なので含めない。支流の合流口のような短い継ぎ目も別の水面のまま（岸に段差の壁を作る）。
// そのあと、運河に長く（minSeam / 2 m 以上）接する池・船だまりは運河と同じ水面にする（運河どうしはつながないので閘門は別のまま）
export function unifyWaterLevels(areas, minSeam = 40) {
  const all = areas.filter((a) => a.type === 'water' && !a.patch);
  if (all.length < 2) return;
  const isCanal = (a) => a.tags.water === 'canal' || a.tags.water === 'lock';
  const grid = new Grid(200);
  all.forEach((a, i) => grid.insertBounds(a.bounds.minX - 1, a.bounds.minZ - 1, a.bounds.maxX + 1, a.bounds.maxZ + 1, i));
  // 辺の中点から水の外へ 0.6 m の点が、ほかの水の中にあれば継ぎ目（両側から数えるので、片側の長さは半分）
  const seam = new Map();
  all.forEach((a, i) => {
    for (const [ring, hole] of [[a.outer, false], ...a.holes.map((h) => [h, true])]) {
      const sg = (signedArea(ring) > 0 ? 1 : -1) * (hole ? -1 : 1);
      for (let k = 0; k < ring.length; k++) {
        const p = ring[k], q = ring[(k + 1) % ring.length];
        const L = Math.hypot(q[0] - p[0], q[1] - p[1]);
        if (L < 0.05) continue;
        const x = (p[0] + q[0]) / 2 + ((q[1] - p[1]) / L) * sg * 0.6, z = (p[1] + q[1]) / 2 - ((q[0] - p[0]) / L) * sg * 0.6;
        let hit = -1;
        grid.queryPoint(x, z, 0, (j) => {
          if (hit < 0 && j !== i && pointInPolygon(x, z, all[j])) hit = j;
        });
        if (hit < 0) continue;
        const key = Math.min(i, hit) * all.length + Math.max(i, hit);
        seam.set(key, (seam.get(key) || 0) + L / 2);
      }
    }
  });
  const pairs = [...seam].map(([key, len]) => [key % all.length, Math.floor(key / all.length), len]);
  const parent = all.map((_, i) => i);
  const find = (i) => (parent[i] === i ? i : (parent[i] = find(parent[i])));
  for (const [i, j, len] of pairs) {
    if (len >= minSeam && !isCanal(all[i]) && !isCanal(all[j])) parent[find(i)] = find(j);
  }
  const deepest = new Map();
  all.forEach((a, i) => {
    if (isCanal(a)) return;
    const r = find(i), d = deepest.get(r);
    if (!d || a.depth > d.depth) deepest.set(r, a);
  });
  all.forEach((a, i) => {
    if (isCanal(a)) return;
    const d = deepest.get(find(i));
    a.depth = d.depth;
    a.kind = d.kind;
  });
  // 運河に接する池（池から池へも伝わる）
  for (let pass = 0, changed = true; changed && pass < 4; pass++) {
    changed = false;
    const toCanal = new Map();
    for (const [i, j, len] of pairs) {
      for (const [x, y] of [[all[i], all[j]], [all[j], all[i]]]) {
        if (x.kind === 'pond' && y.kind === 'canal') toCanal.set(x, [(toCanal.get(x)?.[0] || 0) + len, y]);
      }
    }
    for (const [x, [len, y]] of toCanal) {
      if (len < minSeam / 2) continue;
      x.depth = y.depth;
      x.kind = 'canal';
      changed = true;
    }
  }
}

// IGN BD TOPO などでは、橋の下の部分が水面から切り抜かれている（穴になっている／水面が分断されている）。
// そのままだと橋が陸の上に架かって見えるので、橋の下を水に戻す。
// 橋の下を水で埋めるパッチ。深さは橋が渡る水路の深さ: 片側が池でもう片側が運河・川なら池は数えない。
// 川に注ぐ運河・支流の口（両側の深さが違う）では浅い側の深さで埋め、深い側へは水の始まる所（+0.2 m）までしか広げない
// （そこに深い水へ下りる段差の壁を岸の側で作る）。浅い側へは水の見つかった所より 2 m 先まで
export function fillWaterUnderBridges(areas, roads) {
  const water = areas.filter((a) => a.type === 'water');
  if (!water.length) return;
  const bridges = roads.filter((r) => r.bridge && !r.tunnel);
  const distToBridge = (x, z) => {
    let best = Infinity;
    for (const r of bridges) {
      for (let i = 0; i + 1 < r.pts.length; i++) {
        const d = Math.sqrt(closestOnSegment(x, z, r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1]).d2) - r.width / 2;
        if (d < best) best = d;
      }
    }
    return best;
  };
  // 1) 橋の真下にある穴を消す
  for (const a of water) a.holes = a.holes.filter((h) => distToBridge(...interiorPoint(h)) > 4);

  // 2) 橋に沿って調べ、橋の上流側と下流側の両方が水なら「橋の下も水」とみなしてパッチで埋める
  //    （BD TOPO では橋の下が岸から岸まで切り抜かれていて、橋の中心線上には水がない）
  const waterAt = (x, z) => {
    let best = null;
    for (const a of water) {
      if (x < a.bounds.minX || x > a.bounds.maxX || z < a.bounds.minZ || z > a.bounds.maxZ) continue;
      if ((!best || a.depth > best.depth) && pointInRing(x, z, a.outer) && !a.holes.some((h) => pointInRing(x, z, h))) best = a;
    }
    return best;
  };
  const OFFSETS = [4, 8, 13, 19, 26];
  const step = 1.5;
  for (const r of bridges) {
    const samples = [];
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1];
      const len = Math.hypot(bx - ax, bz - az);
      if (len < 0.01) continue;
      const dx = (bx - ax) / len, dz = (bz - az) / len;
      for (let t = 0; t <= len; t += step) {
        const x = ax + dx * t, z = az + dz * t;
        const here = waterAt(x, z);
        const q = { x, z, dx, dz, depth: here ? here.depth : 0, gap: false, side: null };
        if (!here) {
          // 左右それぞれ、少しずつ離れながら水を探す（sg: 左 +1、右 -1）
          const side = [1, -1].map((sg) => {
            let prev = 0;
            for (const o of OFFSETS) {
              const off = r.width / 2 + o;
              const a = waterAt(x - dz * off * sg, z + dx * off * sg);
              if (a) return { a, sg, lo: prev, hi: off };
              prev = off;
            }
            return null;
          });
          if (side[0] && side[1]) {
            const ds = side.filter((s) => s.a.kind !== 'pond');
            q.depth = Math.min(...(ds.length ? ds : side).map((s) => s.a.depth));
            q.gap = true;
            q.side = side;
          }
        }
        samples.push(q);
      }
    }
    // 深い側の水の始まる所（橋の中心からの距離）を二分法で
    const edgeOf = (q, s) => {
      let { lo, hi } = s;
      for (let k = 0; k < 7; k++) {
        const m = (lo + hi) / 2;
        if (waterAt(q.x - q.dz * m * s.sg, q.z + q.dx * m * s.sg)) hi = m;
        else lo = m;
      }
      return hi + 0.2;
    };
    for (let i = 0; i < samples.length; i++) {
      if (!samples[i].gap) continue;
      let j = i;
      while (j < samples.length && samples[j].gap) j++;
      const run = samples.slice(i, j);
      const depth = Math.max(...run.map((q) => q.depth));
      // 左右それぞれの広がり: 浅い側（パッチと同じ深さ以下）は一律、深い側はサンプルごと
      const ext = [0, 1].map((k) => {
        const shallow = Math.max(...run.map((q) => (q.side[k].a.depth > depth + 0.01 ? 0 : q.side[k].hi))) + 2;
        return run.map((q) => (q.side[k].a.depth > depth + 0.01 ? edgeOf(q, q.side[k]) : shallow));
      });
      // 前後に 1 つずつ（水のある所まで）伸ばす。広がりは隣のサンプルと同じ
      const seg = [...(i > 0 ? [[samples[i - 1], 0]] : []), ...run.map((q, k) => [q, k]), ...(j < samples.length ? [[samples[j], run.length - 1]] : [])];
      const left = seg.map(([q, k]) => [q.x - q.dz * ext[0][k], q.z + q.dx * ext[0][k]]);
      const right = seg.map(([q, k]) => [q.x + q.dz * ext[1][k], q.z - q.dx * ext[1][k]]).reverse();
      const outer = left.concat(right);
      const patch = { id: -1 - areas.length, type: 'water', name: '', tags: {}, outer, holes: [], depth, kind: depth >= 6 ? 'river' : 'canal', patch: true };
      patch.bounds = ringBounds(outer);
      patch.area = Math.abs(signedArea(outer));
      areas.push(patch);
      i = j;
    }
  }
}

function assignBdHeights(buildings, bGrid, bdtopo, proj) {
  const bd = [];
  const grid = new Grid(40);
  for (const it of bdtopo) {
    if (!it.h) continue;
    const ring = it.ring.map(([lon, lat]) => proj.project(lat, lon));
    if (ring.length >= 3) {
      const r = ring[0][0] === ring[ring.length - 1][0] && ring[0][1] === ring[ring.length - 1][1] ? ring.slice(0, -1) : ring;
      const item = { ring: r, h: it.h, levels: it.levels, area: Math.abs(signedArea(r)), inside: interiorPoint(r), bounds: ringBounds(r) };
      grid.insertBounds(item.bounds.minX, item.bounds.minZ, item.bounds.maxX, item.bounds.maxZ, bd.length);
      bd.push(item);
    }
  }
  // 1) OSM 建物の内部点を含む BD TOPO 建物（最小のもの）
  for (const b of buildings) {
    const [x, z] = b.inside;
    let best = null;
    grid.queryPoint(x, z, 0, (i) => {
      const it = bd[i];
      if ((!best || it.area < best.area) && pointInRing(x, z, it.ring)) best = it;
    });
    if (best) {
      b.bdHeight = best.h;
      b.bdLevels = best.levels;
      best.used = true;
    }
  }
  // 2) まだ高さのない OSM 建物には、その中にある BD TOPO 建物の面積加重平均
  const acc = new Map();
  for (const it of bd) {
    const [x, z] = it.inside;
    bGrid.queryPoint(x, z, 0, (i) => {
      const b = buildings[i];
      if (b.bdHeight == null && pointInRing(x, z, b.outer)) {
        const a = acc.get(i) || { sum: 0, w: 0, levels: 0 };
        a.sum += it.h * it.area;
        a.w += it.area;
        a.levels = Math.max(a.levels, it.levels || 0);
        acc.set(i, a);
      }
    });
  }
  for (const [i, a] of acc) {
    buildings[i].bdHeight = a.sum / a.w;
    if (a.levels) buildings[i].bdLevels = a.levels;
  }
}
