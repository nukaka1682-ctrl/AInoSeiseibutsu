// 建物の 3D メッシュ生成。OSM の外形を押し出し、壁に窓のテクスチャ、屋根に瓦を貼る。
// 屋根は roofs.js のストレートスケルトンで、どんな外形にも寄棟・切妻をかける（隣と接する壁は切妻の壁）。
// 300 m 四方のチャンクごとにまとめて描画コールを減らし、視錐台カリングを効かせる。
import * as THREE from 'three';
import { MeshWriter, writeFlatPolygon } from './meshwriter.js';
import { Grid, centroid, hash01, isConvex, pointInRing, signedArea } from '../geo.js';
import { writeTower } from './towers.js';
import { CHURCH_TILE, STYLE, stylePlainColor, useContactShade, useFacadeAtlas, useFloodlight } from './facades.js';
import { ORDER } from './ground.js';
import { facadeSpan } from './landmarkfacades.js';
import { buildRoof, cleanRing, clipGable, ringsSimple, triangulate2 } from './roofs.js';
import { GENOISE, eaveRuns, eaveShifts, placeChimneys, writeChimney, writeGenoise, writeRidgeTiles } from './roofdetail.js';

const CHUNK = 300;
export const BAY = 3.5; // 窓 1 列分の幅（m）

// トゥールーズ「ばら色の街」の壁の色（レンガ）と、漆喰・石の色
const BRICK = ['#bb7c5f', '#b47257', '#c4876a', '#b06e54', '#bf8266', '#b8795d', '#c99173'];
const STUCCO = ['#e4d6be', '#d9c6a5', '#ece2ce', '#d4bf9c', '#e8d2b3', '#dccbb4'];
const STONE = ['#cfc5b3', '#c4b9a5', '#d8cfbf'];
const GLASS = ['#8d9ba5', '#7f8f99'];
// 丸瓦の色: 年月を経た茶色・くすんだばら色と、葺き替えたばかりの明るい橙赤が建物ごとに混ざる（屋根の写真 #896450〜#bd8663、
// 上から見た旧市街の屋根の連なり #b0705a〜#c08060。瓦のテクスチャの陰影・斜面の向きで暗くなる分だけ明るめ）
const ROOF_TILE = ['#d79573', '#cd8668', '#e09c74', '#c28168', '#cd795a', '#d78660', '#e08158', '#ed9264'];
const FLAT_ROOF = ['#9b928a', '#8f8b86', '#a59c90', '#878079'];
// 煙突の筒: むき出しのレンガ（#8a5f49 前後）と、漆喰塗り（白〜クリーム）
const CHIMNEY_BRICK = ['#8a5f49', '#94654c', '#9c6c52', '#83594a'];
const CHIMNEY_RENDER = ['#e2d9c8', '#d8cdb8', '#ebe3d3'];

const tmpColor = new THREE.Color();

function colorFromTag(value) {
  if (!value) return null;
  try {
    tmpColor.setStyle(String(value).split(';')[0].trim().replace(/^([0-9a-f]{6})$/i, '#$1'));
    return [tmpColor.r, tmpColor.g, tmpColor.b];
  } catch {
    return null;
  }
}

const parsedColors = new Map(); // 色の文字列 → [r, g, b]（毎回の文字列の解析を省く）
function paletteColor(palette, id, salt) {
  const hex = palette[Math.floor(hash01(id, salt) * palette.length)];
  let c = parsedColors.get(hex);
  if (!c) {
    tmpColor.set(hex);
    parsedColors.set(hex, (c = [tmpColor.r, tmpColor.g, tmpColor.b]));
  }
  const k = 0.93 + hash01(id, salt + 1) * 0.12;
  return [c[0] * k, c[1] * k, c[2] * k];
}

export function wallColor(b) {
  const t = b.tags;
  const tag = colorFromTag(t['building:colour']);
  if (tag) return tag;
  if (b.style === STYLE.glass) return paletteColor([stylePlainColor(STYLE.glass)], b.id, 1); // ガラスの塔の細い壁もガラスの色
  const mat = t['building:material'];
  if (mat === 'brick') {
    // 旧市街の外の漆喰を塗ったレンガの家（STYLE_MIX.brickHouse）は、窓のない壁も漆喰の色（旧市街は境の壁がむき出しのレンガのことが多い）
    const plaster = b.oldTown && !b.leftBank ? null : stylePlainColor(facadeStyle(b));
    return paletteColor(plaster ? [plaster] : BRICK, b.id, 1);
  }
  if (mat === 'stone' || mat === 'concrete' || mat === 'sandstone' || mat === 'limestone') return paletteColor(STONE, b.id, 1);
  if (mat === 'plaster' || mat === 'render') return paletteColor(STUCCO, b.id, 1);
  if (mat === 'glass') return paletteColor(GLASS, b.id, 1);
  if (b.info.isChurch) return paletteColor(BRICK, b.id, 1); // 南仏ゴシックのレンガ造り
  // 窓のない壁（境界の壁・切妻）は、ファサードの様式と同じ色にそろえる（漆喰の家はその色、レンガの家はレンガ）
  const plaster = stylePlainColor(facadeStyle(b));
  return plaster ? paletteColor([plaster], b.id, 1) : paletteColor(BRICK, b.id, 1);
}

// ファサードの様式（facades.js）: 壁の材料ごとに、トゥールーズで見かける割合で選ぶ
const STYLE_MIX = {
  brick: [[STYLE.brickStone, 0.3], [STYLE.brickShutters, 0.36], [STYLE.rose, 0.12], [STYLE.ochre, 0.1], [STYLE.salmon, 0.12]],
  stone: [[STYLE.cream, 0.6], [STYLE.brickStone, 0.2], [STYLE.taupe, 0.2]],
  concrete: [[STYLE.modern, 0.6], [STYLE.cream, 0.25], [STYLE.ochre, 0.15]],
  wood: [[STYLE.modern, 1]],
  other: [[STYLE.brickStone, 0.2], [STYLE.brickShutters, 0.24], [STYLE.ochre, 0.1], [STYLE.taupe, 0.1], [STYLE.salmon, 0.12], [STYLE.cream, 0.1], [STYLE.rose, 0.14]],
  // 郊外の低い家（街路写真帖 01〜05 の北の住宅地: クリーム色・ベージュ・サーモン色の漆喰〔crépi〕に瓦屋根が大半、レンガは少し）
  // 街路写真帖 K14・N12・O12（Côte Pavée・Busca・Saint-Agne）のフォーブールの低い家（toulousaine）は、漆喰にレンガの弓形の窓枠と
  // 灰色の板の鎧戸が多い（STYLE.faubourg）
  suburb: [[STYLE.cream, 0.25], [STYLE.faubourg, 0.25], [STYLE.ochre, 0.15], [STYLE.salmon, 0.1], [STYLE.taupe, 0.1], [STYLE.brickShutters, 0.15]],
  // 旧市街の外の 3 階建てまでのレンガの家（IGN の壁の材料はファイル・フォンシエの構造で、レンガに漆喰を塗った家もレンガ）:
  // 街路写真帖の 60 枚（F〜P の 08〜16 の区画。近くの家がみな IGN のレンガ）では、むき出しのレンガは環状の大通りの近くで 4 分の 1、
  // 郊外では 6 分の 1 ほどで、残りはクリーム色・白・ベージュ・サーモン色・黄土色の漆喰（レンガの窓枠のものも）。以前は 3 分の 2 が
  // むき出しのレンガで、Minimes・Barrière de Paris の漆喰の家並み（写真帖 H10-257・G10-158）がレンガの家並みになっていた
  brickHouse: [[STYLE.brickStone, 0.1], [STYLE.brickShutters, 0.14], [STYLE.faubourg, 0.16], [STYLE.rose, 0.14], [STYLE.salmon, 0.12], [STYLE.ochre, 0.1], [STYLE.cream, 0.14], [STYLE.taupe, 0.1]],
  brickSuburb: [[STYLE.brickStone, 0.06], [STYLE.brickShutters, 0.1], [STYLE.cream, 0.28], [STYLE.faubourg, 0.16], [STYLE.salmon, 0.12], [STYLE.ochre, 0.1], [STYLE.rose, 0.08], [STYLE.taupe, 0.1]],
  // 旧市街の外の 4 階以上の 1940 年より前のレンガの建物（IGN の壁の構造がレンガ。漆喰塗りも含む）: 街路写真帖の 18 枚（Saint-Aubin・
  // Matabiau・Minimes・Saint-Michel の J12-245・I11-205・I11-384・L12-403・J12-280 など）では、むき出しのレンガは 4 割ほど
  // （1930 年代の棟 H10-142・K12-206 に多い）で、残りはクリーム色の石・漆喰に鉄の手すりのバルコニー、黄土色・サーモン色・ばら色の
  // 漆喰。以前は STYLE_MIX.brick で 3 分の 2 がむき出しのレンガだった（Rue Raymond IV〔I11-336〕のクリーム色の家並みがレンガに）
  brickTown: [[STYLE.brickStone, 0.18], [STYLE.brickShutters, 0.22], [STYLE.cream, 0.16], [STYLE.ochre, 0.12], [STYLE.salmon, 0.12], [STYLE.rose, 0.1], [STYLE.faubourg, 0.05], [STYLE.taupe, 0.05]],
  // 旧市街のレンガ造り・材料の分からない建物: 街路写真帖の旧市街の細い通り（大通り・広場・19 世紀の切り石の通りを除く）の 80 枚では、
  // むき出しのレンガは半分ほどで、残りはばら色・サーモン色の漆喰（レンガの窓枠）と、黄土色・クリーム色の漆喰（灰色の鎧戸）
  oldTown: [[STYLE.brickStone, 0.24], [STYLE.brickShutters, 0.26], [STYLE.rose, 0.16], [STYLE.salmon, 0.1], [STYLE.ochre, 0.1], [STYLE.cream, 0.08], [STYLE.faubourg, 0.06]],
  // 左岸のサン・シプリアン（config.js の SAINT_CYPRIEN。旧市街の範囲の外のレンガの家も）: 写真帖の細い通りの 24 枚（Rue du Pont Saint-Pierre L09-470〜474・
  // Rue Villeneuve・Rue Sainte-Lucie・Rue Adolphe Coll・Rue Gamelsy・Rue des Arcs Saint-Cyprien・Rue Jean de Pins など）では、
  // むき出しのレンガは 2 割ほど（M08-263・L08-474）で、残りはクリーム色・ベージュ・灰褐色・サーモン色・ばら色・白の漆喰。以前は
  // 右岸と同じ STYLE_MIX.oldTown で半分がむき出しのレンガだった
  leftBank: [[STYLE.brickStone, 0.1], [STYLE.brickShutters, 0.12], [STYLE.cream, 0.22], [STYLE.ochre, 0.12], [STYLE.salmon, 0.12], [STYLE.rose, 0.1], [STYLE.taupe, 0.1], [STYLE.faubourg, 0.12]],
  // 1950 年以降の 2 階建てまでの家（写真帖 N06-151・M14-233・E12-055: 漆喰の平らな壁に巻き上げシャッター。レンガの窓枠はない）
  // 写真帖 G08-209・G08-199（1961〜64 年の家並み）: 白〜淡い黄色の平らな漆喰に低く四角い窓（pavillon）。19 世紀の様式の石の窓枠・
  // 飾りはない
  postwarHouse: [[STYLE.pavillon, 0.4], [STYLE.pavillonWarm, 0.3], [STYLE.modern, 0.3]],
};
// 郊外の様式にする、エリアの原点（ポン・ヌフのあたり）からの距離（m）。内側（環状の大通りのすぐ外まで）はレンガの家並み
const SUBURB_R = 1600;
// 郊外の家並みか: 中心から SUBURB_R m より外か、西の街並み（westQuarter: 左岸と右岸の Amidonniers）のサン・シプリアンより外。
// 写真帖の Patte d'Oie・Arènes・Amidonniers の 24 枚（J07-203・J07-273・J07-376 Rue Saint-Bruno・L07-267・L07-189・K07-306
// など。中心から 1.6 km まで）では、むき出しのレンガは 1 割ほどで、残りはクリーム色・ベージュ・ばら色・白の漆喰（以前は環状の
// 大通りの近くと同じ STYLE_MIX.brickHouse・other で、Rue Saint-Bruno の漆喰の家並みがレンガの壁に）
const suburban = (b) => !!b.inside && ((b.westQuarter && !b.leftBank) || Math.hypot(b.inside[0], b.inside[1]) > SUBURB_R);
export function facadeStyle(b) {
  if (b.style != null) return b.style; // 決まった様式（landmarkfacades.js の歴史的な建物）
  if (b.styleOf) return facadeStyle(b.styleOf); // 大きな建物から分かれた小さな棟は本体と同じ様式（landmarkfacades.js の inheritYear）
  if (b.tags.building === 'grandstand') return STYLE.whiteModern; // 競技場の観客席は白い外壁（ign.js）
  const mat = b.tags['building:material'];
  // 背の高い戦後の集合住宅（レンガ・石でない。旧市街の外は 7 階以上か 20 m 以上、旧市街（サン・シプリアンを含む）は 8 階以上で
  // 25 m 以上: 歴史的な建物はそこまで高くない。IGN の階数は当てにならないことがあるので高さもみる）: 半分強はサーモン色の漆喰に
  // 白いバルコニーの帯、3 割は白い漆喰に暗いガラスの手すり（利用者の写真 225056・225323）、残りは現代的な様式
  const lv = b.info?.levels || 0, h = b.info?.height || 0;
  // IGN の建てられた年（ファイル・フォンシエ。建物の約半分、住宅はほぼすべてにある）が分かれば、それで 19 世紀の家と戦後の建物を
  // 分ける（写真帖: Rue des Fontaines の 1960 年の 6 階の棟、迷った J11-193 の 1972 年の棟。旧市街は 1870 年代が最も多く、北の
  // 郊外は 1950〜60 年代が多い）。1950 年以降は戦後の様式、1940 年より前は高さ・陸屋根の規則で戦後にしない
  const year = buildYear(b);
  if (builtPostwar(b)) return postwarStyle(b, mat, lv, h);
  const old = year > 0 && year < 1940;
  if (!old && mat !== 'brick' && mat !== 'stone' && (b.oldTown ? lv >= 8 && h >= 25 : lv >= 7 || h >= 20)) {
    const r = hash01(b.id, 21);
    return r < 0.55 ? STYLE.residence : r < 0.85 ? whiteStyle(b) : STYLE.modern;
  }
  // 旧市街の外の、陸屋根（IGN: コンクリートの屋根・屋根の高低差なし）の 4 階以上（11 m 以上）の建物は戦後の集合住宅・事務所
  // （利用者の Street View 225323・210635: Avenue de Grande-Bretagne の赤レンガ・白い漆喰の集合住宅が、19 世紀の家の様式
  // 〔レンガの壁に半円アーチの扉と鎧戸〕で描かれていた）。レンガは現代のレンガの様式、ほかは集合住宅の様式
  const flat = b.tags['roof:shape'] === 'flat' || b.tags['roof:material'] === 'concrete';
  if (!old && !b.oldTown && flat && mat !== 'stone' && (lv >= 4 || h >= 11)) {
    if (mat === 'brick') return STYLE.brickGrid;
    const r = hash01(b.id, 21);
    return r < 0.45 ? STYLE.residence : r < 0.8 ? whiteStyle(b) : STYLE.modern;
  }
  // 旧市街の外の、壁がコンクリート・ブロック（IGN の 3x・5x）の 5〜6 階で、階の高さが戦後の低い階（1 階あたり 3.2 m まで）の建物は
  // 戦後の集合住宅（写真帖 30 枚: K07-281 Rue des Fontaines・N11-070・K07-314・K16-136・O08-116 などほぼ全部が漆喰とバルコニーの
  // 1950〜80 年代の棟。屋根が少し傾いていて陸屋根の規則に入らず、19 世紀の家の様式で描かれていた。4 階は 19 世紀の家も多いので除く）
  if (!old && midRisePostwar(b)) {
    const r = hash01(b.id, 21);
    return r < 0.4 ? STYLE.residence : r < 0.8 ? STYLE.modern : whiteStyle(b);
  }
  // 郊外（suburban: 中心から SUBURB_R m より外と、西の街並みのサン・シプリアンの外）の、2 階建てまで（8 m まで）の家は郊外の様式（材料が
  // レンガ・石と分かっている家は除く）
  if (!b.oldTown && mat !== 'brick' && mat !== 'stone' && suburban(b) && (lv || 1) <= 2 && (h || 6) <= 8) {
    let r = hash01(b.id, 21);
    for (const [style, p] of STYLE_MIX.suburb) if ((r -= p) < 0) return style;
    return STYLE.cream;
  }
  // 1940 年より前のコンクリート・ブロックの壁（ファイル・フォンシエの記入の誤りか、後の改修）は、材料の分からない建物の扱い
  const key = mat === 'sandstone' || mat === 'limestone' ? 'stone' : mat === 'plaster' || mat === 'render' || (old && mat === 'concrete') ? 'other' : mat;
  let mix = (b.oldTown && (key === 'brick' || !STYLE_MIX[key]) ? (b.leftBank ? STYLE_MIX.leftBank : STYLE_MIX.oldTown) : STYLE_MIX[key]) || STYLE_MIX.other;
  if (!b.oldTown && mat === 'brick') {
    mix = b.leftBank ? STYLE_MIX.leftBank : (lv || 1) > 3 || (h || 7) > 10 ? STYLE_MIX.brickTown : suburban(b) ? STYLE_MIX.brickSuburb : STYLE_MIX.brickHouse;
  }
  // 西の街並みのサン・シプリアンの外の、材料の分からない建物も郊外のレンガの家の割合（STYLE_MIX.other は半分近くがむき出しのレンガ）
  if (!b.oldTown && b.westQuarter && !b.leftBank && mix === STYLE_MIX.other) mix = STYLE_MIX.brickSuburb;
  let r = hash01(b.id, 21);
  for (const [style, p] of mix) {
    if ((r -= p) < 0) return style;
  }
  return mix[0][0];
}
// 建てられた年（IGN の date_d_apparition → ign.js の start_date。OSM の start_date も "1965" や "1965-05" の形）。分からなければ 0
export function buildYear(b) {
  const y = parseInt(String(b.tags?.start_date || ''), 10);
  return y > 1000 && y < 2100 ? y : 0;
}
// 1950 年以降に建った建物。旧市街の中は、壁がコンクリート・ブロックの建物と、高さ 20 m 以上で面積 400 m² 以上の大きな棟だけ
// （写真帖: 旧市街で 2000 年以降とされた材料の分からない建物や、1970 年とされたレンガの建物の多くは 19 世紀の家並み。年は改修や
// 登録の年らしい。J08-185 Allée du Niger の 2000〜2002 年の 8〜9 階の集合住宅〔レンガ造り〕は現代の棟。旧市街でこの大きさの
// 1950 年以降の棟は 14 棟）
// 左岸のサン・シプリアン（leftBank）は、5 階以上で階の高さが戦後の低い階（1 階あたり 2.9 m まで）の棟も（写真帖 M09-465〜469
// Rue Peyrolade の 1978 年の 7 階・17.8 m の白い棟、L09-442・K08-229・L09-062・M09-110・K09-300 の 1990〜2000 年代の棟。
// 19 世紀の家は 1 階あたり 3.3 m 以上ある。右岸は IGN の階数の多すぎる 19 世紀の建物〔J11-238 Alsace-Lorraine・K10-248
// Gambetta〕が多いので使わない）
export function builtPostwar(b) {
  if (!(buildYear(b) >= 1950)) return false;
  const h = b.info?.height || 0, lv = b.info?.levels || 0;
  if (b.leftBank && lv >= 5 && h > 0 && h / lv <= 2.9) return true;
  return !b.oldTown || b.tags['building:material'] === 'concrete' || (h >= 20 && (b.info?.area || 0) >= 400);
}
// 1950 年以降の建物の様式: 3 階以上（9 m 以上）は集合住宅・事務所（レンガは現代のレンガの様式。背の高い棟は半分強がサーモン色の
// 漆喰と白いバルコニーの帯）、2 階建てまでの家は漆喰（crépi）のクリーム色・黄土色・サーモン色・灰褐色と、巻き上げシャッターの現代の家
function postwarStyle(b, mat, lv, h) {
  let r = hash01(b.id, 21);
  if ((lv || 1) <= 2 && (h || 6) < 9) {
    for (const [style, p] of STYLE_MIX.postwarHouse) if ((r -= p) < 0) return style;
    return STYLE.pavillon;
  }
  // レンガ造り（IGN の壁の構造）も写真帖の 15 枚では 4 分の 3 が漆喰塗り（K07-292 の 1975 年の棟、L08-464・H13-147・K06-123）。
  // むき出しのレンガ（I12-263 の 1991 年の棟など）は 4 分の 1
  // 1985 年以降の棟は、レンガ色の壁に白いベランダのものが多い（写真帖の 24 枚で 8 枚: K06-213・N11-087・I07-376・J12-534・N09-132・
  // H06-078・L07-215・L08-463。IGN の壁の材料にかかわらず）
  if (buildYear(b) >= 1985 && hash01(b.id, 28) < (mat === 'brick' ? 0.42 : 0.26)) return STYLE.brickModern;
  if (mat === 'brick' && hash01(b.id, 26) < 0.25) return STYLE.brickGrid;
  if (b.oldTown ? lv >= 8 && h >= 25 : lv >= 7 || h >= 20) return r < 0.55 ? STYLE.residence : r < 0.85 ? whiteStyle(b) : STYLE.modern;
  return r < 0.4 ? STYLE.residence : r < 0.8 ? STYLE.modern : whiteStyle(b);
}
// 白い漆喰の戦後・現代の集合住宅: 4 割は 1 階が店（大通りの棟。写真帖 K07-281）、6 割は店のない住宅の棟（K06-105・H15-122）
function whiteStyle(b) {
  return hash01(b.id, 27) < 0.4 ? STYLE.whiteModern : STYLE.whiteHome;
}
export function midRisePostwar(b) {
  if (b.oldTown || b.tags['building:material'] !== 'concrete') return false;
  const lv = b.info?.levels || 0, h = b.info?.height || 0;
  return lv >= 5 && lv <= 6 && h >= 12 && h / lv <= 3.2;
}
// 1 階を上の階と同じ窓の並びにする建物: 病院などの大きな建物（landmarkfacades.js）と、郊外（suburban）の 2 階建てまで
// （8 m まで）の店でない家（写真帖 G10-158・H10-257・G08-199: 郊外の家の 1 階は窓と玄関・車庫の扉で、半円アーチの大きな馬車門や
// 店のガラスの列はない）
export function plainGroundFloor(b) {
  if (b.plainGround) return true;
  if (b.tags.building === 'commercial') return false;
  const lv = b.info?.levels || 0, h = b.info?.height || 0;
  const house = (lv || 1) <= 2 && (h || 6) <= 8;
  if (house && builtPostwar(b)) return true; // 1950 年以降の家（旧市街の中はコンクリート・ブロックの家）
  if (b.oldTown || !suburban(b)) return false;
  return house;
}
// ファサードの色はテクスチャに描いてあるので、頂点カラーは建物ごとのわずかな明るさの違いだけ
export function facadeTint(b) {
  const [k, warm] = facadeColor(b, 0);
  return [k, k * (1 - warm * 0.5), k * (1 - warm)];
}
// 窓のあるファサードの頂点カラー: （明るさ, 暖かさ, 軒の高さ）。シェーダーで色合いと軒下の陰にする（facades.js の useFacadeAtlas）
export function facadeColor(b, eave) {
  return [0.9 + hash01(b.id, 22) * 0.14, hash01(b.id, 23) * 0.04, eave];
}

const SLATE = ['#5f646b', '#686c70', '#73787e'];

// material: 'tile' | 'slate' | 'flat'（roofPlan）
function roofColor(b, material) {
  const tag = colorFromTag(b.tags['roof:colour']);
  if (tag) return tag;
  return paletteColor(material === 'flat' ? FLAT_ROOF : material === 'slate' ? SLATE : ROOF_TILE, b.id, 5);
}

// 屋根の形と材料を決める。
//   shape: 'flat'（陸屋根）| 'pitched'（ストレートスケルトンの寄棟・切妻）| 'pyramidal' など（頂点 1 つの尖った屋根）
//   material: 'tile'（丸瓦）| 'slate'（スレート・亜鉛: 灰色）| 'flat'（陸屋根の防水・砂利）
//   height: 屋根の高さ（m、軒から。分からなければ 0 で、勾配から決める）
// トゥールーズの旧市街は、IGN の屋根の最高点と最低点の差がある建物（9 割近く）がほぼすべて低い勾配の丸瓦屋根。
// 灰色の陸屋根は、コンクリートの屋根・IGN が平らとする屋根・大きな工場や商業施設だけにする
const BIG_FLAT_KINDS = /^(industrial|warehouse|retail|supermarket|parking|hangar|garages|greenhouse|service|office)$/;
const POINTY = new Set(['pyramidal', 'dome', 'onion', 'cone', 'round']);
const MODERN_STYLES = new Set([STYLE.residence, STYLE.whiteModern, STYLE.whiteHome, STYLE.modern, STYLE.glass, STYLE.brickGrid, STYLE.brickModern]);
export function roofPlan(b) {
  const info = b.info, t = b.tags;
  const mat = t['roof:material'];
  const colour = colorFromTag(t['roof:colour']);
  // 色が灰色（彩度が低い）か、材料がスレート・金属ならスレート・亜鉛の屋根
  const greyish = colour && Math.max(...colour) - Math.min(...colour) < 0.08;
  const slate = /^(slate|metal|zinc|copper|tin)$/.test(mat || '') || greyish;
  let shape = info.roofShape;
  if (info.kind === 'roof' || info.kind === 'carport' || mat === 'concrete' || mat === 'glass') shape = 'flat';
  else if (POINTY.has(shape)) {
    if (!isConvex(b.outer) || b.holes.length) shape = 'pitched';
  } else if (shape === 'flat') {
    // IGN で屋根の高低差が 0.5 m 以下でも、瓦の屋根は平らにはできないので低い瓦屋根にする
    if (mat && /tile/.test(mat)) return { shape: 'pitched', material: 'tile', height: 0.5 };
  } else if (shape === 'auto') {
    // 屋根の高さが分かっていれば傾斜屋根。情報がなければ、教会・小さな建物は傾斜屋根、大きな建物・工場・商業施設は陸屋根
    if (info.roofHeight > 0 || info.isChurch || (info.area < 2500 && !BIG_FLAT_KINDS.test(info.kind) && !(info.roofHeight === 0))) shape = 'pitched';
    else shape = 'flat';
    // 背の高い戦後の集合住宅・現代の建物（ファサードが戦後・現代の様式になる建物）は陸屋根。IGN の屋根の高低差（0.7〜3.5 m）は
    // 胸壁・階段室・機械室の分で、傾斜屋根ではない（航空写真: アレーヌの曲がった建物・半円の事務所、サン・シプリアンの高い
    // 集合住宅の屋根は白や灰色の平らな屋根。寄棟の瓦・スレートの屋根が載っていた）。瓦の材料の分かる屋根は除く
    if (shape === 'pitched' && !info.isChurch && !(mat && /tile|slate/.test(mat)) && !(info.roofHeight > 3.5) && MODERN_STYLES.has(facadeStyle(b))) shape = 'flat';
  } else {
    shape = 'pitched'; // gabled・hipped・half-hipped・mansard など
  }
  if (shape === 'flat') {
    // 材料の分からない小さな平らな屋根（中庭の離れなど）は瓦の色、それ以外は灰色の陸屋根
    const small = mat == null && !colour && info.area < 600 && !BIG_FLAT_KINDS.test(info.kind) && !/^(commercial|school|university|roof|carport)$/.test(info.kind);
    return { shape, material: small ? 'tile' : 'flat', height: 0 };
  }
  return { shape, material: slate ? 'slate' : 'tile', height: info.roofHeight > 0 ? info.roofHeight : 0 };
}

// 屋根の勾配の範囲（高さ / 水平距離）: 丸瓦は 18〜42%（10〜23°。IGN の屋根の高さが低い古い屋根は 20% 前後まで下げ、
// それより低い所だけ平らな terrasson にする）、スレート・亜鉛はもっと急、教会は 40〜80%、塔（キャピトルの主塔など）は尖った急な屋根
function slopeRange(b, plan) {
  if (b.info.kind === 'tower') return { minSlope: 0.8, maxSlope: 1.6, slope: 1.2, maxHeight: 10 };
  if (b.info.isChurch) return { minSlope: 0.4, maxSlope: 0.8, slope: 0.6, maxHeight: 12 };
  if (plan.material === 'slate') return { minSlope: 0.3, maxSlope: 1, slope: 0.6, maxHeight: 6 };
  return { minSlope: 0.18, maxSlope: 0.42, slope: 0.33, maxHeight: 4 };
}

const EXPOSED_MIN = 6; // 隣より上に出た壁を窓のある正面にする高さ（m、2 階分。1 階分の差は旧市街の家並みの窓のない境の壁のまま）

function outwardSign(ring) {
  return signedArea(ring) > 0 ? 1 : -1;
}

// 隣の建物と接する壁（境界の壁）を見つけるための索引。
// 壁の辺ごとに、ほぼ同じ線上（0.8 m 以内・平行）にある別の建物の辺と、その建物の高さを返す
export function makePartyIndex(list) {
  const grid = new Grid(20);
  const segs = [];
  for (const b of list) {
    if (b.info.minHeight > 1 || b.info.kind === 'roof') continue; // 浮いているパーツ・屋根だけの構造物は隣の壁を隠さない
    for (const ring of [b.outer, ...b.holes]) {
      for (let i = 0; i < ring.length; i++) {
        const p = ring[i], q = ring[(i + 1) % ring.length];
        const sl = Math.sqrt((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2);
        if (sl < 0.3) continue;
        grid.insertSegment(p[0], p[1], q[0], q[1], segs.length);
        segs.push({ p, q, b, ux: (q[0] - p[0]) / sl, uz: (q[1] - p[1]) / sl, seen: 0 });
      }
    }
  }
  const TOL = 0.8;
  let query = 0; // 同じ辺を 2 度数えないための印（問い合わせごとに増やす）
  // 辺 a→c のうち、隣の建物に接している区間 [t0, t1]（m）と、そこを隠す高さ
  return (b, a, c) => {
    const L = Math.sqrt((c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2);
    if (L < 0.3) return [];
    const ux = (c[0] - a[0]) / L, uz = (c[1] - a[1]) / L;
    const out = [];
    const mark = ++query;
    grid.query(Math.min(a[0], c[0]) - TOL, Math.min(a[1], c[1]) - TOL, Math.max(a[0], c[0]) + TOL, Math.max(a[1], c[1]) + TOL, (k) => {
      const s = segs[k];
      if (s.seen === mark) return;
      s.seen = mark;
      if (s.b === b || Math.abs(s.ux * ux + s.uz * uz) < 0.97) return;
      const dp = Math.abs((s.p[0] - a[0]) * -uz + (s.p[1] - a[1]) * ux), dq = Math.abs((s.q[0] - a[0]) * -uz + (s.q[1] - a[1]) * ux);
      if (dp > TOL || dq > TOL) return;
      const tp = (s.p[0] - a[0]) * ux + (s.p[1] - a[1]) * uz, tq = (s.q[0] - a[0]) * ux + (s.q[1] - a[1]) * uz;
      const t0 = Math.max(0, Math.min(tp, tq)), t1 = Math.min(L, Math.max(tp, tq));
      // 隠す高さは、土台の高さの違いを足した b からの相対（坂の上下で隣り合う建物）
      if (t1 - t0 > 0.3) out.push([t0, t1, s.b.info.height + (s.b.terrainBase || 0) - (b.terrainBase || 0)]);
    });
    return out;
  };
}

// 辺を、隣の建物に隠れる高さが同じ区間に分ける: [[t0, t1, 隠れる高さ], ...]
function coverIntervals(L, covers) {
  if (!covers.length) return [[0, L, 0]];
  const cuts = [...new Set([0, L, ...covers.flatMap(([t0, t1]) => [t0, t1])])].sort((x, y) => x - y);
  const out = [];
  for (let i = 0; i + 1 < cuts.length; i++) {
    const t0 = cuts[i], t1 = cuts[i + 1];
    if (t1 - t0 < 0.05) continue;
    const m = (t0 + t1) / 2;
    let h = 0;
    for (const [c0, c1, ch] of covers) if (m > c0 && m < c1) h = Math.max(h, ch);
    const last = out[out.length - 1];
    if (last && last[2] === h) last[1] = t1;
    else out.push([t0, t1, h]);
  }
  return out;
}

const STONE_CHOIR = [0.7, 0.65, 0.59]; // 石の内陣の壁（風雨にさらされた灰色がかったベージュの石灰岩 #b3a696）

// covers: 辺ごとの、隣の建物に接している区間（makePartyIndex の結果）
// 屋根だけの構造物（building=roof。バスターミナルの上屋など）の柱: 外形の角と、辺に沿って POST_STEP m ごとに、地面から屋根の下まで
const POST_STEP = 6, POST_W = 0.12;
function writePosts(W, ring, y0, color) {
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const a = ring[i], c = ring[(i + 1) % n], L = Math.hypot(c[0] - a[0], c[1] - a[1]);
    if (L < 0.05) continue;
    const k = Math.max(1, Math.round(L / POST_STEP));
    for (let j = 0; j < k; j++) {
      const x = a[0] + ((c[0] - a[0]) * j) / k, z = a[1] + ((c[1] - a[1]) * j) / k, w = POST_W;
      const V = [[x - w, z - w], [x + w, z - w], [x + w, z + w], [x - w, z + w]];
      for (let m = 0; m < 4; m++) {
        const p = V[m], q = V[(m + 1) % 4], nx = q[1] - p[1], nz = -(q[0] - p[0]), nl = Math.hypot(nx, nz) || 1;
        W.plain.quad([p[0], 0, p[1]], [q[0], 0, q[1]], [q[0], y0, q[1]], [p[0], y0, p[1]], [nx / nl, 0, nz / nl], [0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1], color);
      }
    }
  }
}

function writeWalls(W, ring, sign, b, plainColor, facade, covers = null) {
  const info = b.info;
  const y0 = info.minHeight;
  const y1 = info.height;
  if (y1 - y0 < 0.3) return;
  if (info.kind === 'roof') {
    // 上屋の縁と柱は屋根の色（暗い灰色の鉄。CANOPY_ZONES）。色の指定がなければ壁の色
    plainColor = colorFromTag(b.tags['roof:colour']) || plainColor;
    if (y0 > 1.5) writePosts(W, ring, y0, plainColor);
  }
  const floorH = info.floorHeight;
  const groundH = Math.max(3.4, floorH * 1.15);
  const bayShift = Math.floor(hash01(b.id, 9) * 4);
  const sv = facadeStyle(b) * 1000; // v に様式の番号を入れる（facades.js）
  const plainGround = plainGroundFloor(b); // 1 階も上の階と同じ窓の並び（大きな建物・郊外の家）
  const curtain = facadeStyle(b) === STYLE.glass;
  // 隣より 2 階分以上上に出た壁を窓のある正面にする建物（旧市街の外か、戦後・現代の様式の建物。旧市街の古い家並みの高い家の
  // 横の壁は、窓のない境の壁のまま）
  const exposedWindows = !b.oldTown || MODERN_STYLES.has(facadeStyle(b));
  const tint = facadeTint(b);
  const fc = facadeColor(b, y1);
  let along = 0;
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const a = ring[i], c = ring[(i + 1) % n];
    const dx = c[0] - a[0], dz = c[1] - a[1];
    const L = Math.hypot(dx, dz);
    if (L < 0.05) continue;
    const nrm = [(dz / L) * sign, 0, (-dx / L) * sign];
    const A = (y) => [a[0], y, a[1]];
    const C = (y) => [c[0], y, c[1]];
    const span = facade ? facadeSpan(facade, a, c, nrm, facade.building !== b) : null;
    if (span) {
      const top = Math.max(y1, y0 + facade.height);
      W.capitole.quad(A(y0), C(y0), C(top), A(top), nrm, [span[0], 0], [span[1], 0], [span[1], (top - y0) / facade.height], [span[0], (top - y0) / facade.height]);
      if (y0 < 0.5 && W.contact) writeContact(W.contact, A(0), C(0), nrm);
      continue;
    }
    // 隣の建物に接する所: 隣の高さまでは隠れるので作らず、それより上は窓のない壁（境界の壁）
    const parts = coverIntervals(L, covers?.[i] || []);
    for (const [t0, t1, cover] of parts) {
      if (cover >= y1 - 0.2) continue;
      const P = (t, y) => [a[0] + (dx / L) * t, y, a[1] + (dz / L) * t];
      const l = t1 - t0;
      if (cover > y0 + 0.3) {
        const yc = cover;
        if (curtain && L >= 1.6) {
          // ガラスのカーテンウォールの建物は、隣より上もガラス（窓のない壁にしない）
          const nb = L / BAY, e0 = (bayShift + 0.5 - nb / 2) / 4, u0 = e0 + t0 / BAY / 4, u1 = e0 + t1 / BAY / 4, v0 = (yc - y0) / floorH, v1 = (y1 - y0) / floorH;
          W.upper.quad(P(t0, yc), P(t1, yc), P(t1, y1), P(t0, y1), nrm, [u0, sv + v0], [u1, sv + v0], [u1, sv + v1], [u0, sv + v1], fc);
          continue;
        }
        if (exposedWindows && L >= 1.6 && l >= 3 && !info.isChurch && !b.blank && info.kind !== 'roof' && y1 - yc >= EXPOSED_MIN && y1 - y0 >= 18) {
          // 背の高い建物の、低い隣（別棟・低い店）より 2 階分以上上に出た所は窓のある正面（航空写真: Allées Charles de Fitte の
          // 14 階の集合住宅の長い面が、隣の 16 m の棟より上をまるごと窓のない壁にされていた）。窓の段は 1 階の上からそろえる
          const nb = L / BAY, e0 = (bayShift + 0.5 - nb / 2) / 4, u0 = e0 + t0 / BAY / 4, u1 = e0 + t1 / BAY / 4;
          const gb = y0 < 0.5 ? y0 + groundH : y0, va = sv + (yc - gb) / floorH, vb = sv + (y1 - gb) / floorH;
          W.upper.quad(P(t0, yc), P(t1, yc), P(t1, y1), P(t0, y1), nrm, [u0, va], [u1, va], [u1, vb], [u0, vb], fc);
          continue;
        }
        W.plain.quad(P(t0, yc), P(t1, yc), P(t1, y1), P(t0, y1), nrm, [t0 / 4, yc / 4], [t1 / 4, yc / 4], [t1 / 4, y1 / 4], [t0 / 4, y1 / 4], plainColor);
        continue;
      }
      if (y0 < 0.5 && W.contact && l >= 1.5 && info.kind !== 'roof') writeContact(W.contact, P(t0, 0), P(t1, 0), nrm);
      if (info.isChurch && L >= 1.6) {
        // 教会の壁: 地面からの高さで窓の段がそろう。石の内陣（landmarkfacades.js の stoneFrom）の壁は灰色がかった石の色
        const s0 = (along + t0) / CHURCH_TILE.w, s1 = (along + t1) / CHURCH_TILE.w;
        const sf = b.stoneFrom;
        if (sf && (((a[0] + c[0]) / 2) * sf.e[0] + ((a[1] + c[1]) / 2) * sf.e[1]) >= sf.s0) {
          // 石の壁（尖頭アーチの窓と控え壁は monuments.js の choir）
          W.plain.quad(P(t0, y0), P(t1, y0), P(t1, y1), P(t0, y1), nrm, [t0 / 4, y0 / 4], [t1 / 4, y0 / 4], [t1 / 4, y1 / 4], [t0 / 4, y1 / 4], STONE_CHOIR);
          continue;
        }
        W.church.quad(P(t0, y0), P(t1, y0), P(t1, y1), P(t0, y1), nrm, [s0, y0 / CHURCH_TILE.h], [s1, y0 / CHURCH_TILE.h], [s1, y1 / CHURCH_TILE.h], [s0, y1 / CHURCH_TILE.h], tint);
        continue;
      }
      if (info.isChurch || L < 1.6 || info.kind === 'roof' || l < 1.2 || b.blank) {
        W.plain.quad(P(t0, y0), P(t1, y0), P(t1, y1), P(t0, y1), nrm, [t0 / 4, y0 / 4], [t1 / 4, y0 / 4], [t1 / 4, y1 / 4], [t0 / 4, y1 / 4], plainColor);
        continue;
      }
      const nb = L / BAY;
      const e0 = (bayShift + 0.5 - nb / 2) / 4;
      const u0 = e0 + t0 / BAY / 4, u1 = e0 + t1 / BAY / 4;
      let yb = y0;
      if (y0 < 0.5) {
        const gt = Math.min(y1, y0 + groundH);
        const v1 = (gt - y0) / groundH;
        // 病院などの大きな建物（landmarkfacades.js の BRICK_SITES）の 1 階は、店や馬車門でなく上の階と同じ窓の並び
        (plainGround ? W.upper : W.ground).quad(P(t0, y0), P(t1, y0), P(t1, gt), P(t0, gt), nrm, [u0, sv], [u1, sv], [u1, sv + v1], [u0, sv + v1], fc);
        yb = gt;
      }
      if (y1 > yb + 0.05) {
        const v1 = (y1 - yb) / floorH;
        W.upper.quad(P(t0, yb), P(t1, yb), P(t1, y1), P(t0, y1), nrm, [u0, sv], [u1, sv], [u1, sv + v1], [u0, sv + v1], fc);
      }
    }
    along += L;
  }
}

// 坂に建つ建物の台座: 外形の各辺に、高さ foot（負）から 0 までの壁
function writePlinth(w, ring, sign, foot, color) {
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i], c = ring[(i + 1) % ring.length];
    const dx = c[0] - a[0], dz = c[1] - a[1], L = Math.hypot(dx, dz);
    if (L < 0.05) continue;
    const n = [(dz / L) * sign, 0, (-dx / L) * sign];
    w.quad([a[0], foot, a[1]], [c[0], foot, c[1]], [c[0], 0, c[1]], [a[0], 0, a[1]], n, [0, foot / 4], [L / 4, foot / 4], [L / 4, 0], [0, 0], color);
  }
}

const CONTACT_W = 1.1; // 壁際の地面の陰の幅（m）

// 壁際の地面の陰（空が半分ふさがれて暗い）: 壁の足元から外へ CONTACT_W m の帯。濃さは UV の v（0 = 壁際）で決める
function writeContact(w, a, c, nrm) {
  const ox = nrm[0] * CONTACT_W, oz = nrm[2] * CONTACT_W;
  // 一段高い歩道の上では歩道の面に載せる（w.groundAt: 歩道の高さ）
  const y = (x, z) => (w.groundAt ? w.groundAt(x, z) : 0) + 0.02;
  const ya = y(a[0] + ox * 0.3, a[2] + oz * 0.3), yc = y(c[0] + ox * 0.3, c[2] + oz * 0.3);
  const yc2 = y(c[0] + ox * 0.9, c[2] + oz * 0.9), ya2 = y(a[0] + ox * 0.9, a[2] + oz * 0.9);
  w.quad([a[0], ya, a[2]], [c[0], yc, c[2]], [c[0] + ox, yc2, c[2] + oz], [a[0] + ox, ya2, a[2] + oz], [0, 1, 0], [0.5, 0], [0.5, 0], [0.5, 1], [0.5, 1]);
}

// 傾斜した屋根の三角形。法線を計算し、瓦が勾配方向に流れるよう UV を合わせる
function roofTri(w, a, b, c, color) {
  const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
  const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
  let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
  const len = Math.hypot(nx, ny, nz) || 1;
  nx /= len; ny /= len; nz /= len;
  if (ny < 0) { nx = -nx; ny = -ny; nz = -nz; }
  let gx = nx, gz = nz;
  const gl = Math.hypot(gx, gz);
  if (gl < 1e-4) { gx = 1; gz = 0; } else { gx /= gl; gz /= gl; }
  const rx = -gz, rz = gx;
  const uv = (p) => [(p[0] * rx + p[2] * rz) / 1.6, (p[0] * gx + p[2] * gz) / 2.0 - p[1] / 2.0];
  w.tri(a, b, c, [nx, ny, nz], uv(a), uv(b), uv(c), color);
}

// 辺の重み（roofs.js）: 隣の建物（自分の軒の高さ − 3 m 以上の高さ）と接している長さが辺の半分以上なら 0（切妻の壁）
const PARTY_DROP = 3;
export function edgeWeights(b, rings, covers) {
  return rings.map((ring, ri) => ring.map((a, i) => {
    const c = ring[(i + 1) % ring.length];
    const L = Math.hypot(c[0] - a[0], c[1] - a[1]);
    let cov = 0;
    for (const [t0, t1, h] of covers[ri][i]) if (h >= b.info.height - PARTY_DROP) cov += t1 - t0;
    return cov >= 0.5 * L ? 0 : 1;
  }));
}

// 尖った屋根（ピラミッド・円錐など、凸形の建物だけ）
function writePointyRoof(W, ring, b, rColor) {
  const info = b.info;
  const top = info.height;
  const c = centroid(ring);
  const size = Math.sqrt(info.area);
  let rh = info.roofHeight;
  if (!(rh > 0)) rh = info.roofShape === 'pyramidal' ? Math.min(6, size * 0.35) : Math.min(14, size * 0.6);
  const apex = [c[0], top + rh, c[1]];
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i], d = ring[(i + 1) % ring.length];
    roofTri(W.roof, [a[0], top, a[1]], [d[0], top, d[1]], apex, rColor);
  }
}

// 大きな建物で、IGN の屋根の高さを屋根全体に広げると勾配がこれより緩いもの（工場・商業施設・病院などの金属の低い屋根や、
// 屋上の設備の分だけ高低差がある陸屋根）は、瓦ではなく灰色の陸屋根にする
const LOW_PITCH = 0.08;
const LOW_PITCH_AREA = 2000;

// 屋根を書く。rings: [外周, ...穴]（壁と同じ輪）、covers: 辺ごとの隣と接する区間。
// 傾斜屋根が作れなければ（外形が乱れているなど）、軒の高さの陸屋根にする。
// 返り値: 'pitched'（傾斜屋根）| 'flat'（陸屋根）| 'fallback'（傾斜屋根を作れず陸屋根）
function writeRoof(W, rings, b, plainColor, covers, plan) {
  const info = b.info;
  const top = info.height;
  const [outer, ...holes] = rings;
  const tile = plan.material === 'tile';
  const rColor = roofColor(b, plan.material);
  if (plan.shape === 'flat') {
    if (tile) writeFlatPolygon(W.roof, outer, holes, top, 1.8, rColor);
    else writeFlatPolygon(W.flat, outer, holes, top, 4, rColor);
    return 'flat';
  }
  if (POINTY.has(plan.shape)) {
    writePointyRoof(W, outer, b, rColor);
    return 'pitched';
  }
  const w = tile ? W.roof : W.flat;
  let weights = edgeWeights(b, rings, covers);
  // 切妻（OSM の roof:shape=gabled）の四角形: 短い 2 辺を切妻の壁にする
  if (info.roofShape === 'gabled' && outer.length === 4 && !holes.length) {
    const len = (i) => Math.hypot(outer[(i + 1) % 4][0] - outer[i][0], outer[(i + 1) % 4][1] - outer[i][1]);
    const s = len(0) + len(2) < len(1) + len(3) ? 0 : 1;
    weights = [weights[0].map((x, i) => (i % 2 === s ? 0 : x))];
  }
  let roof = null;
  try {
    if (ringsSimple(rings)) roof = buildRoof(outer, holes, { weights, height: plan.height, ...slopeRange(b, plan) });
  } catch (err) {
    console.warn(`建物 ${b.id} の屋根を作れませんでした`, err); // 想定外の外形でも、タイル全体は止めない
  }
  if (!roof) {
    writeFlatPolygon(w, outer, holes, top, tile ? 1.8 : 4, rColor);
    return 'fallback';
  }
  if (tile && plan.height > 0 && info.area > LOW_PITCH_AREA && !info.isChurch && !b.tags['roof:material'] && plan.height < LOW_PITCH * roof.reach) {
    writeFlatPolygon(W.flat, outer, holes, top, 4, roofColor(b, 'flat'));
    return 'flat';
  }
  const R = roof.roof;
  const at = (arr, i) => [arr[i], top + arr[i + 1], arr[i + 2]];
  // 伝統的な家は軒の génoise と軒の出（屋根の軒の頂点を外へ動かして屋根面を延ばす）
  const eave = traditionalHouse(b, plan) ? houseEave(b, rings, roof, covers) : null;
  const atR = eave ? (arr, i) => (arr[i + 1] < 1e-6 && eave.corner(arr[i], arr[i + 2])) || at(arr, i) : at;
  for (let i = 0; i < R.length; i += 9) roofTri(w, atR(R, i), atR(R, i + 3), atR(R, i + 6), rColor);
  const T = roof.top;
  if (T.length) {
    // 上限で平らになった上面（terrasson）: 広ければ亜鉛・防水の灰色、狭ければ屋根の続き
    let area = 0;
    for (let i = 0; i < T.length; i += 9) area += Math.abs((T[i + 3] - T[i]) * (T[i + 8] - T[i + 2]) - (T[i + 6] - T[i]) * (T[i + 5] - T[i + 2])) / 2;
    const flat = area > 60;
    const tc = flat ? paletteColor(FLAT_ROOF, b.id, 6) : rColor;
    for (let i = 0; i < T.length; i += 9) {
      const p0 = at(T, i), p1 = at(T, i + 3), p2 = at(T, i + 6);
      if (flat) W.flat.tri(p0, p1, p2, [0, 1, 0], [p0[0] / 4, -p0[2] / 4], [p1[0] / 4, -p1[2] / 4], [p2[0] / 4, -p2[2] / 4], tc);
      else roofTri(w, p0, p1, p2, tc);
    }
  }
  if (tile) writeRoofDetail(W, b, roof, rColor, eave);
  // 切妻の壁（重み 0 の辺の上の三角形）: 隣の建物より高い所だけ、窓のない壁で埋める
  for (const g of roof.gables) {
    const ring = rings[g.ring];
    const sign = g.ring === 0 ? outwardSign(ring) : -outwardSign(ring);
    const dx = g.b[0] - g.a[0], dz = g.b[1] - g.a[1];
    const L = Math.hypot(dx, dz);
    const nrm = [(dz / L) * sign, 0, (-dx / L) * sign];
    for (const [t0, t1, cover] of coverIntervals(L, covers[g.ring][g.edge])) {
      const poly = clipGable(g.pts, t0, t1, Math.max(0, cover - top));
      if (!poly) continue;
      const idx = triangulate2(poly);
      const P = (q) => [g.a[0] + (dx / L) * q[0], top + q[1], g.a[1] + (dz / L) * q[0]];
      const U = (q) => [q[0] / 4, (top + q[1]) / 4];
      for (let i = 0; i < idx.length; i += 3) {
        const p0 = poly[idx[i]], p1 = poly[idx[i + 1]], p2 = poly[idx[i + 2]];
        W.plain.tri(P(p0), P(p1), P(p2), nrm, U(p0), U(p1), U(p2), plainColor);
      }
    }
  }
  return 'pitched';
}

// génoise・煙突をつける建物: 旧市街・フォーブールのレンガ・漆喰の家（瓦の傾斜屋根）。1 階が店の家（BD TOPO では commercial）も含める。
// 教会・塔・名所（決まった様式）・現代的な様式・高い集合住宅・大きな工場や商業施設・物置や車庫・浮いたパーツは除く
const NOT_HOUSE = /^(school|university|roof|carport|church|cathedral|chapel|tower|hospital|stadium|train_station|transportation|shed|garage|hut)$/;
export function traditionalHouse(b, plan) {
  const info = b.info;
  if (plan.material !== 'tile' || info.isChurch || b.style != null || info.minHeight > 0.5) return false;
  if (info.height < 3 || info.height > 22 || info.area > 2500) return false;
  if (BIG_FLAT_KINDS.test(info.kind) || NOT_HOUSE.test(info.kind)) return false;
  if (info.kind === 'commercial' && info.area > 800) return false; // 大きな商業施設
  const st = facadeStyle(b);
  return !MODERN_STYLES.has(st) || st === STYLE.residence;
}

// 頂点の座標の鍵（屋根の三角形の頂点と外形の頂点を突き合わせる）
const vkey = (x, z) => `${Math.round(x * 1000)},${Math.round(z * 1000)}`;

// 伝統的な家の軒: 外周の軒の辺のうち、隣の建物が軒より 1.5 m 以上低い区間（génoise が見え、隣の屋根にめり込まない所）に
// génoise を並べ、軒の辺の頂点を外へ ext だけずらす（軒の出）。中庭の軒は省く（通りから見えない）。
// 返り値: { runs, rows, ext, corner(x, z): 外形の頂点を軒の出で動かした位置 [x, y, z]（動かさない頂点は null） }
function houseEave(b, rings, roof, covers) {
  const top = b.info.height;
  const outer = rings[0];
  const sign = outwardSign(outer);
  const spans = outer.map(() => null), isEave = outer.map(() => false);
  for (const { ring, edge } of roof.eaves) {
    if (ring !== 0) continue;
    isEave[edge] = true;
    const a = outer[edge], c = outer[(edge + 1) % outer.length];
    const L = Math.hypot(c[0] - a[0], c[1] - a[1]);
    const sp = [];
    for (const [t0, t1, h] of coverIntervals(L, covers[0][edge])) {
      if (h > top - 1.5) continue;
      const last = sp[sp.length - 1];
      if (last && t0 - last[1] < 0.06) last[1] = t1;
      else sp.push([t0, t1]);
    }
    spans[edge] = sp;
  }
  // 段数: 小さな家は 2 段のことが多く、ほかは 3 段。軒の出 = いちばん上の段の迫り出し + 瓦の端の出（0.22〜0.30 m）
  const rows = b.info.height < 7 && hash01(b.id, 43) < 0.6 ? 2 : 3;
  const ext = rows * GENOISE.step + GENOISE.lip;
  const shift = new Map();
  eaveShifts(outer, sign, isEave).forEach((m, i) => m && shift.set(vkey(outer[i][0], outer[i][1]), m));
  const corner = (x, z) => {
    const m = shift.get(vkey(x, z));
    return m ? [x + m[0] * ext, top - m[2] * ext * roof.slope, z + m[1] * ext] : null;
  };
  // 小口: 角の向こうの辺（切妻・境の壁）に軒の高さ近くまで隣の家が接していれば、隣の家の軒に隠れるのでふさがない
  const n = outer.length;
  const hidden = (edge, t) => covers[0][edge].some(([c0, c1, h]) => c0 < t + 0.3 && c1 > t - 0.3 && h >= top - 0.5);
  const len = (i) => Math.hypot(outer[(i + 1) % n][0] - outer[i][0], outer[(i + 1) % n][1] - outer[i][1]);
  const runs = eaveRuns(outer, sign, spans, 2.5);
  for (const r of runs) {
    const pe = (r.edge - 1 + n) % n, ne = (r.edge + 1) % n;
    if (r.capA && hidden(pe, len(pe))) r.capA = false;
    if (r.capB && hidden(ne, 0)) r.capB = false;
  }
  return { runs, rows, ext, corner };
}

// 屋根の細部（roofdetail.js）: 伝統的な家だけ、軒の génoise・煙突と、3 m 以上の棟・隅棟の棟瓦
function writeRoofDetail(W, b, roof, rColor, eave) {
  if (!eave) return;
  const top = b.info.height;
  const { rows } = eave;
  // いちばん上の段の上端が、壁から rows × step の所の屋根の下面に接する（その先へ瓦の端が lip だけ出る）
  const base = top - rows * GENOISE.step * roof.slope - rows * GENOISE.rowH;
  const k = 0.88 + hash01(b.id, 44) * 0.12;
  const gColor = [k, k * 0.98, k * 0.95];
  for (const run of eave.runs) writeGenoise(W.genoise, run, base, rows, gColor);
  const chimneys = placeChimneys(roof, b.id, b.info.area);
  if (chimneys.length) {
    const brick = paletteColor(CHIMNEY_BRICK, b.id, 45);
    const render = paletteColor(CHIMNEY_RENDER, b.id, 46);
    const cap = paletteColor(FLAT_ROOF, b.id, 47);
    const rTri = (p, q, r) => roofTri(W.roof, p, q, r, rColor);
    for (const c of chimneys) writeChimney(W.plain, rTri, c, top, c.render ? render : brick, cap);
  }
  // 棟瓦: 屋根とほぼ同じ色で、ほんの少し暗くくすむ（漆喰で固めた上瓦）。大きな屋根・高い建物・現代的な建物には載せない
  // （遠くからしか見えないので三角形を節約する）
  const rc = [rColor[0] * 0.91, rColor[1] * 0.9, rColor[2] * 0.89];
  writeRidgeTiles(W.roof, roof.ridges, top, eave.corner, rc);
}

export function createBuildingMaterials(tex) {
  const std = (map, extra = {}) => new THREE.MeshStandardMaterial({ map, vertexColors: true, roughness: 0.92, metalness: 0, ...extra });
  return {
    upper: useFacadeAtlas(std(tex.upper)),
    ground: useFacadeAtlas(std(tex.shopfront)),
    plain: useContactShade(std(tex.plain)),
    // キャピトルの正面（屋上の手すりの上は透明）。夜はライトアップ（v = 0 が地面、1 が 24 m の軒）
    capitole: useFloodlight(std(tex.capitole, { alphaTest: 0.5 }), 'mix(1.0, 0.4, clamp(v, 0.0, 1.0))'),
    tower: useFloodlight(std(tex.tower), '0.55'), // サン・セルナン・ジャコバンの八角形の鐘楼（夜はライトアップ）
    // 名所の専用モデル（monuments.js）: レンガ・ルーバーなどの区画のテクスチャ、金属（ドーム・屋根・鉄柵・庇）、
    // 広場に埋め込んだブロンズ（地面より手前に出して描く。低い視点で暗い空を映して黒く見えないよう、金属感は控えめ）
    monument: useFloodlight(std(tex.monument, { roughness: 0.88 }), '0.45'), // 夜はライトアップ（サン・セルナンなど）
    monumentMetal: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.42, metalness: 0.55 }),
    monumentInlay: new THREE.MeshStandardMaterial({
      vertexColors: true, roughness: 0.55, metalness: 0.25, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -8,
    }),
    // 教会の壁（石の縞・控え壁・半円アーチの窓）。夜はライトアップ（v × 16 m が壁の足元からの高さ）
    church: useFloodlight(useContactShade(std(tex.church)), 'mix(1.0, 0.35, smoothstep(0.0, 1.6, v))'),
    enclosureBrick: std(tex.enclosureBrick, { roughness: 0.95 }), // 敷地の塀（レンガ）
    enclosureRender: std(tex.enclosureRender, { roughness: 0.95 }), // 敷地の塀（漆喰）
    enclosureConcrete: std(tex.enclosureConcrete, { roughness: 0.95 }), // 堤防の壁（打ち放しのコンクリート）
    hedge: std(tex.hedge, { roughness: 1 }), // 庭の塀の上の生け垣（葉の模様）
    // 庭の低い塀の上の鉄の格子柵（透過の 1 枚の面。両面を描く）
    grille: new THREE.MeshStandardMaterial({ map: tex.grille, vertexColors: true, alphaTest: 0.5, side: THREE.DoubleSide, roughness: 0.6, metalness: 0.3 }),
    roof: std(tex.roof, { roughness: 0.85 }),
    genoise: std(tex.genoise, { roughness: 0.9 }), // 軒の génoise（漆喰に丸瓦の端の列）
    flat: std(tex.flatRoof),
    // 壁際の地面の陰（半透明の黒。川の上には描かない: 地面と同じステンシル）
    contact: new THREE.MeshBasicMaterial({
      color: '#1c1610', alphaMap: tex.contact, transparent: true, depthWrite: false,
      polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -8,
      stencilWrite: true, stencilRef: 1, stencilFunc: THREE.NotEqualStencilFunc,
      stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.KeepStencilOp,
    }),
  };
}

const nextFrame = () => new Promise((r) => setTimeout(r, 0));
const now = () => globalThis.performance?.now() ?? Date.now();
const YIELD_MS = 30; // これだけ続けて計算したらフレームを譲る

// context: 隣のタイルの建物（作らないが、接する壁を見分けるのに使う）、towers: 八角形の鐘楼（towers.js）、
// skip: 描かない建物（名所の専用モデル monuments.js が代わりに建つ。当たり判定は呼び出し側で元の外形のまま）
// terrain: 地形。建物ごとに土台の高さ（外形の中のいちばん高い地面の少し下）を決めて、建物全体（壁・屋根・塔）をその高さに建てる。
// 坂の下側は、壁の下に地面まで台座を足す
export async function buildBuildings(parsed, materials, onProgress, facade = null, { context = [], towers = [], groundAt = null, skip = null, terrain = null } = {}) {
  const group = new THREE.Group();
  group.name = 'buildings';
  const chunks = new Map();
  const T = terrain && !terrain.flat ? terrain : null;
  // 壁際の地面の陰はエリア（タイル）でひとつにまとめる。ぼけた陰なので、地面との差 8 cm までは切らずに 10 cm 浮かせる
  const contact = new MeshWriter({ drape: T, lift: 0.1, tol: 0.08 });
  contact.groundAt = groundAt;
  const getChunk = (x, z) => {
    const key = `${Math.floor(x / CHUNK)},${Math.floor(z / CHUNK)}`;
    let c = chunks.get(key);
    if (!c) {
      c = { upper: new MeshWriter(), ground: new MeshWriter(), plain: new MeshWriter(), capitole: new MeshWriter(), church: new MeshWriter(), tower: new MeshWriter(), roof: new MeshWriter(), genoise: new MeshWriter(), flat: new MeshWriter(), contact };
      chunks.set(key, c);
    }
    return c;
  };

  const skipped = skip ? [...skip] : [];
  const keep = (b) => !skip?.has(b) && !(b.hasParent && skipped.some((q) => pointInRing(b.inside[0], b.inside[1], q.outer)));
  const list = parsed.buildings.filter((b) => !b.hasParts).concat(parsed.parts).filter(keep);
  // ms: 組み立ての計算時間（フレームを譲って待った時間は除く）
  const stats = { total: list.length, OSM: 0, IGN: 0, 'OSM（階数）': 0, 推定: 0, roofs: { pitched: 0, flat: 0, fallback: 0 }, ms: 0 };
  let lastYield = now();
  if (T) {
    // 土台の高さ。建物のパーツ（building:part）は、それを含む建物の土台に揃える
    const all = parsed.buildings.concat(context);
    const parents = new Grid(40);
    all.forEach((b, k) => b.hasParts && parents.insertBounds(b.bounds.minX, b.bounds.minZ, b.bounds.maxX, b.bounds.maxZ, k));
    for (const b of all.concat(parsed.parts)) {
      const r = T.range(b.outer);
      b.terrainRange = r;
      // 土台: 坂の上側の壁（入口・窓）が埋まらないように、いちばん高い地面の 0.3 m 下（ただし下から 2 割の高さ + 4 m まで。
      // 坂のとても長い建物だけ上側が少し埋まる）。下側は台座で地面まで
      b.terrainBase = Math.max(r.p20, Math.min(r.max - 0.3, r.p20 + 4));
    }
    for (const p of parsed.parts) {
      parents.queryPoint(p.inside[0], p.inside[1], 0, (k) => {
        if (pointInRing(p.inside[0], p.inside[1], all[k].outer)) p.terrainBase = all[k].terrainBase;
      });
    }
  }
  const party = makePartyIndex(list.concat(context.filter((b) => !b.hasParts)));
  const KEYS = ['upper', 'ground', 'plain', 'capitole', 'church', 'tower', 'roof', 'genoise', 'flat'];
  const setBase = (W, y) => {
    for (const k of KEYS) W[k].yOffset = y;
  };
  for (const t of towers) {
    const W = getChunk(t.x, t.z);
    setBase(W, T ? (t.building?.terrainBase ?? T.h(t.x, t.z)) : 0);
    writeTower(t, W.tower);
    setBase(W, 0);
  }
  for (let i = 0; i < list.length; i++) {
    const b = list[i];
    stats[b.info.heightSource] = (stats[b.info.heightSource] || 0) + 1;
    const W = getChunk(b.inside[0], b.inside[1]);
    // 外形のとげ・重なった頂点を除く（頂点を間引くだけなので、壁と屋根の両方にこの輪を使う）
    const outer = cleanRing(b.outer);
    const rings = outer ? [outer, ...b.holes.map((h) => cleanRing(h)).filter(Boolean)] : [b.outer, ...b.holes];
    // 八角形の鐘楼（towers.js のモデル）の中にある塔の外形は、尖った屋根をかけない（モデルの冠が見えるように）
    const inTower = towers.some((t) => t.building !== b && Math.hypot(b.inside[0] - t.x, b.inside[1] - t.z) < t.radius + 1);
    const plan = !outer ? { shape: 'flat', material: 'flat', height: 0 } : inTower ? { shape: 'flat', material: 'tile', height: 0 } : roofPlan(b);
    // 辺ごとの、隣の建物と接する区間（壁・屋根の切妻で使う）
    const covers = rings.map((ring) => ring.map((a, k) => party(b, a, ring[(k + 1) % ring.length])));
    const color = wallColor(b);
    if (T) {
      setBase(W, b.terrainBase ?? 0);
      // 坂の下側の台座（壁の下から、外形の中のいちばん低い地面の 0.2 m 下まで）
      const drop = b.terrainBase - (b.terrainRange?.min ?? b.terrainBase);
      if (b.info.minHeight < 0.5 && drop > 0.05) {
        const pc = color.map((c) => c * 0.82);
        writePlinth(W.plain, rings[0], outwardSign(rings[0]), -drop - 0.2, pc);
        for (let k = 1; k < rings.length; k++) writePlinth(W.plain, rings[k], -outwardSign(rings[k]), -drop - 0.2, pc); // 中庭の壁の下も
      }
    }
    writeWalls(W, rings[0], outwardSign(rings[0]), b, color, facade, covers[0]);
    for (let k = 1; k < rings.length; k++) writeWalls(W, rings[k], -outwardSign(rings[k]), b, color, null, covers[k]); // 中庭の壁は内向き
    if (b.info.minHeight > 0.5) {
      // 浮いているパーツ（張り出しなど）の底面。上屋（building=roof）の裏は屋根の色（暗い灰色の鉄の骨組み）
      const under = b.info.kind === 'roof' ? colorFromTag(b.tags['roof:colour'])?.map((c) => c * 0.8) || color : color;
      writeFlatPolygon(W.plain, rings[0], rings.slice(1), b.info.minHeight, 4, under, false);
    }
    stats.roofs[writeRoof(W, rings, b, color, covers, plan)]++;
    if (T) setBase(W, 0);
    // 組み立てが長くなったら 1 フレーム譲る（走行中のタイルの読み込みでカクつかないように）
    const busy = now() - lastYield;
    if (busy > YIELD_MS) {
      stats.ms += busy;
      onProgress?.(i / list.length);
      await nextFrame();
      lastYield = now();
    }
  }

  for (const c of chunks.values()) {
    for (const key of ['upper', 'ground', 'plain', 'capitole', 'church', 'tower', 'roof', 'genoise', 'flat']) {
      if (c[key].empty) continue;
      const mesh = new THREE.Mesh(c[key].toGeometry(), materials[key]);
      mesh.castShadow = key !== 'genoise'; // 軒の génoise は細かいので影の地図には描かない
      mesh.receiveShadow = true;
      mesh.matrixAutoUpdate = false;
      group.add(mesh);
    }
  }
  if (!contact.empty && materials.contact) {
    const mesh = new THREE.Mesh(contact.toGeometry(), materials.contact);
    mesh.renderOrder = ORDER.marking + 0.5;
    mesh.matrixAutoUpdate = false;
    mesh.name = 'contact-shade';
    group.add(mesh);
  }
  stats.ms += now() - lastYield;
  onProgress?.(1);
  return { group, stats };
}
