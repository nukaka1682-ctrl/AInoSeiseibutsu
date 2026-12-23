// 地面まわりのメッシュ: 地面、公園・広場・駐車場、道路と歩道、路面標示、線路、水面と河岸の壁、橋。
//
// 地面と同じ高さ (y=0) に重なる面は、深度を書かずに renderOrder の順に塗り重ねる（Z ファイティング防止）。
// 一段高い歩道と縁石（streets.js）は深度を書き、平らな面をすべて塗った後に描く（下に隠れた車道は描かれない）。
// 川や運河は地面より低い位置に水面を置き、ステンシルで地面に「穴」をあけて見せる。
// 地形（terrain.js）があるときは、地面はタイルごとの高さの格子（terrainmesh.js）で、平らな面・歩道・縁石は地形に載せる
// （MeshWriter の drape。y は地面からの高さ）。水面は本当の水面の高さ、岸は本当の岸の高さから水面まで（bankY）。
import * as THREE from 'three';
import { MeshWriter, triangulate, writeFlatPolygon } from './meshwriter.js';
import { gridPieces } from './gridpoly.js';
import { COVER_COLORS, createCoverShared } from './cover.js';
import { Grid, centroid, clipPolylineToRect, clipRingToRect, closestOnSegment, freeRects, hash01, pointInPolygon, ringBounds, signedArea } from '../geo.js';
import { ramblasLayout } from './ramblas.js';
import { metzBeds } from './metz.js';
import { gardenPlazaRings, squaresLocal } from './squares.js';
import { sandPlazaRings } from './parks.js';
import { LOCKS, lockFrame } from './locks.js';
import { RaisedIndex, oldTownBase, planStreets, streetSteps, writePrism } from './streets.js';
import { CAR_ROADS } from './parse.js';
import { TRAM_PAVED, catenaryStations, mergeIntervals, slicePolyline, subtract, tramCrossCuts, tramPavedRuns } from './markings.js';
import { CONCRETE_CAP, PONT_NEUF_HALF, bridgeGroups, buildAbutments, buildBridges, conditionUnderpasses, pontNeufApproaches, raiseBridgeEnds, setupDecks, writeBandedConcrete } from './bridges.js';
import { buildRailWorks, finishRail, groundTracks, nearRailWall, prepareRail, projectTrenchFences, railHold, railLines, writeRailMasts } from './railbridges.js';
import { clipDykes, dykeLocator, dykeOpenings, dykeSegs, dykeTest, dykeTin, projectDykes } from './dykedata.js';
import { bankShrubs, wildShore, wildTest } from './riverbank.js';
import { buildDykes } from './dykes.js';
import { writeEdgeRailing } from './decks.js';
import { wallsUnderDecks } from './deckpatch.js';
import { buildUnderpasses } from './underpass.js';
import { projectUnderpasses } from './underpassdata.js';
import { buildFloodWalls, findFloodWalls, floodSegments, onFloodWall } from './floodwalls.js';
import { DRAPE_LIFT, FLAT_TERRAIN } from './terrain.js';
import { ASHLAR } from './textures.js';
import { pitchKind, pitchLines, photoSurfaceFor, trackParts } from './pitches.js';
import { buildFarTerrain, createTerrainMaterials, splitGeometry, TERRAIN_ORDER } from './terrainmesh.js';
import { conditionRoads, despike, sharpenQuays, sinkRiverBeds, SMOOTH_ZONES, smoothZones, WALK_DEF } from './terraincond.js';
import { MANUAL_QUAYS, fillManualHeights, flattenManualQuays, linkQuayEnds, manualChains, manualLawns, nearManualQuay, quayChains, quaySegments } from './quays.js';
import { buildMetroEntrances, chooseEntrances, createMetroMaterials, fillMetroPits, orientRamps, projectEntrances, writeEntranceMasks } from './metro.js';

export const ORDER = {
  waterMask: -50,
  ground: -40,
  oldTown: -39.5, // 旧市街の地面の下地（小舗石。通り・広場・緑地の下。地面の覆いのない所だけ）
  cover: -39, // 地面の覆い（cover.js）
  water: -35,
  green: -30,
  parking: -29,
  plaza: -28,
  sidewalk: -27,
  footway: -26,
  service: -25,
  pedestrian: -24.3, // 歩行者の通りは交差する車道の下（車道が交差点を通り抜ける）
  road: -24,
  cycleway: -22,
  rail: -21,
  marking: -20,
  route: -19,
  raised: -15, // 一段高い歩道・縁石（深度を書く）
};

const c3 = (hex, k = 1) => {
  const c = new THREE.Color(hex);
  return [c.r * k, c.g * k, c.b * k];
};

const GREEN_COLOR = {
  grass: c3('#ffffff'), forest: c3('#c9d8b8'), cemetery: c3('#d7dccb'), pitch: c3('#e6f2d6'),
};

// 競技場の面（pitches.js の pitchKind の surface）: テクスチャと、テクスチャの地の色に掛けて目当ての色になる色
const onTex = (target, base) => {
  const t = new THREE.Color(target), b = new THREE.Color(base);
  return [t.r / b.r, t.g / b.g, t.b / b.b];
};
const ASPHALT_BASE = '#5f5b57', GRAVEL_BASE = '#c9b999'; // textures.js の makeAsphaltTexture・砂利の地の色
const PITCH_SURFACES = {
  grass: { tex: 'grass', uv: 6, color: GREEN_COLOR.pitch },
  hard: { tex: 'asphalt', uv: 6, color: onTex('#7d9584', ASPHALT_BASE) }, // 灰緑の樹脂のテニスコート
  clay: { tex: 'gravel', uv: 3, color: onTex('#c47a56', GRAVEL_BASE) }, // 赤土
  blue: { tex: 'asphalt', uv: 6, color: onTex('#557fa8', ASPHALT_BASE) },
  tartan: { tex: 'asphalt', uv: 6, color: onTex('#a6604e', ASPHALT_BASE) }, // 赤茶のトラック
  cinder: { tex: 'gravel', uv: 3, color: onTex('#9e9584', GRAVEL_BASE) },
  asphalt: { tex: 'asphalt', uv: 4, color: onTex('#8e8f8a', ASPHALT_BASE) },
  concrete: { tex: 'asphalt', uv: 4, color: onTex('#b9b9b3', ASPHALT_BASE) },
  sand: { tex: 'gravel', uv: 3, color: onTex('#e0d6bf', GRAVEL_BASE) },
  water: { tex: 'plain', uv: 4, color: c3('#5fc3cf') }, // プールの水
};
const PITCH_LINE = c3('#eeeeea');
const POOL_EDGE = c3('#f4f1ea'); // プールサイドの石（舗石のテクスチャに掛ける）

// 広場の舗装。覆いのあるタイルでは、名前で決まった舗装の広場のほかは描かない（広場は覆いの公道になり、広場の中の
// 芝生・木の下も見える。data/cover.js の stampCover）。覆いのない所では、旧市街の広場（キャピトル広場など）は覆いの公道と
// 同じばら色がかった石畳。名前で決まった舗装の広場: Place Olivier は赤みがかった黄土色の固めた砂利・樹脂舗装（利用者の
// 写真 #a07f62 前後。砂利のテクスチャの平均 #c7b898 に掛けてその色になる色）
const PLAZA_SURFACES = [
  { match: /^Place Olivier$/i, tex: 'gravel', uv: 3, color: c3('#cdb0a4') },
  // メディアテーク南の広場（航空写真・利用者の写真 NCM_0101）: テラコッタ色の舗石
  { match: /^Place de l'Ordre des Palmes Acad[ée]miques$/i, tex: 'paving', uv: 4, color: c3('#d99a82') },
  // キャピトル広場: 灰色の小舗石に淡い石の斜めの帯（textures.js の makeCapitoleSquareTexture）
  { match: /^Place du Capitole$/i, tex: 'capitole', uv: 8, color: c3('#ffffff') },
];
const namedSurface = (area) => PLAZA_SURFACES.find((p) => p.match.test(area.name || ''));
// 壁から壁まで石の板の並木道（利用者の Street View 212222・212248: Allées Roosevelt は車の通らない、淡いばら色がかった
// ベージュの石の板 #d8c8bb〜#e8dfd6 の広場。真ん中の道は streets.js で同じ石の板）。中心線から half m の帯
const SLAB_ALLEES = [{ name: /^All[ée]es du Pr[ée]sident Franklin Roosevelt$/i, half: 14, color: c3('#f0e2d8') }];
// 河岸の遊歩道と水際のあいだの丸い川石の石畳の斜面（利用者の写真 NCM_0104・0138: Pont Saint-Pierre の下流の右岸は、遊歩道
// Promenade Henri Martin から水際まで灰色〜茶色がかった丸い川石 galets を敷き詰めた斜面がゆるく水へ下りる。ラ・ドラードの前
// （east [緯度, 経度] より東）は石の板の河岸）。遊歩道の中心から水の側へ from〜to m の帯（水に沈む分は水面に隠れる）
const PEBBLE_BEACHES = [{ name: /^Promenade Henri Martin$/i, east: [43.6020, 1.43764], from: 1.6, to: 16, color: c3('#ffffff') }];
// ポン・ヌフの両端の歩道（利用者の指摘: 橋の付け根・歩道との際が雑。航空写真: 両岸とも橋の淡い花崗岩の歩道がそのまま街の
// 歩道へ続き、縁石は丸い角で曲がる）。取り付け道路（bridges.js の pontNeufApproaches）の両側に、橋の歩道と同じ幅
// （車道の縁 PN_ROAD_HALF m から欄干の線 PONT_NEUF_HALF m まで）・同じ花崗岩の板と縁の濃い帯を敷き、先の縁石を半径 PN_KERB_R m で
// 外へ丸める。東の端（Place du Pont-Neuf）は交差点の横断歩道の手前まで（北 6 m・南 9 m）、西の端（Rue de la République）は
// Cours Dillon の角まで取り付け道路いっぱい
const PONT_NEUF_APRONS = { east: { north: 6, south: 9 }, west: { north: Infinity, south: Infinity } };
const PN_ROAD_HALF = 4.5, PN_KERB_R = 3, PN_GRANITE = c3('#b4b5b4'), PN_EDGE = c3('#8f908f');
function writePontNeufAprons(w, edge, approaches, clip) {
  const up = [0, 1, 0];
  for (const ap of approaches) {
    const { pts, end } = ap;
    if (end[0] < clip.minX || end[0] >= clip.maxX || end[1] < clip.minZ || end[1] >= clip.maxZ) continue; // 橋の端のある区画だけで作る
    const cum = [0];
    for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
    const at = (s) => {
      let i = 0;
      while (i < pts.length - 2 && cum[i + 1] < s) i++;
      const l = cum[i + 1] - cum[i] || 1, t = Math.min(1, Math.max(0, (s - cum[i]) / l));
      const T = [(pts[i + 1][0] - pts[i][0]) / l, (pts[i + 1][1] - pts[i][1]) / l];
      return { C: [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t], T };
    };
    const d0 = at(0).T, n0 = [-d0[1], d0[0]];
    const uv = (p) => [((p[0] - end[0]) * d0[0] + (p[1] - end[1]) * d0[1]) / 2.4, ((p[0] - end[0]) * n0[0] + (p[1] - end[1]) * n0[1]) / 2.4];
    const cfg = PONT_NEUF_APRONS[ap.east ? 'east' : 'west'];
    for (const sg of [1, -1]) {
      const side = sg * n0[1] < 0 ? 'north' : 'south';
      const L = Math.min(cfg[side], cum[cum.length - 1]);
      if (L < 1) continue;
      const R = Math.min(PN_KERB_R, L * 0.5), hi = PN_ROAD_HALF, ho = PONT_NEUF_HALF;
      const off = (s, o) => {
        const { C, T } = at(s);
        return [C[0] - T[1] * sg * o, C[1] + T[0] * sg * o];
      };
      // 縁石の線（車道の縁、先は外へ丸める）と、外の縁（欄干の線）
      const kerb = [];
      for (let s = 0; s < L - R - 1e-6; s += 1) kerb.push({ p: off(s, hi), n: (() => { const { T } = at(s); return [-T[1] * sg, T[0] * sg]; })() });
      const { T: Tq } = at(L - R), Nq = [-Tq[1] * sg, Tq[0] * sg], Q = off(L - R, hi + R);
      for (let k = 0; k <= 6; k++) {
        const f = (k / 6) * (Math.PI / 2), dir = [-Nq[0] * Math.cos(f) + Tq[0] * Math.sin(f), -Nq[1] * Math.cos(f) + Tq[1] * Math.sin(f)];
        kerb.push({ p: [Q[0] + dir[0] * R, Q[1] + dir[1] * R], n: [-dir[0], -dir[1]] });
      }
      const outer = [];
      for (let s = L; s > 1e-6; s -= 1) outer.push(off(s, ho));
      outer.push(off(0, ho));
      const ring = [...kerb.map((k) => k.p), ...outer];
      const { points, indices } = triangulate(ring, []);
      for (let i = 0; i < indices.length; i += 3) {
        const [A, B, C] = [0, 1, 2].map((j) => points[indices[i + j]]);
        w.tri([A[0], 0, A[1]], [B[0], 0, B[1]], [C[0], 0, C[1]], up, uv(A), uv(B), uv(C), PN_GRANITE);
      }
      // 縁石の濃い帯（0.35 m）
      for (let k = 0; k + 1 < kerb.length; k++) {
        const a = kerb[k], b = kerb[k + 1];
        const a2 = [a.p[0] + a.n[0] * 0.35, a.p[1] + a.n[1] * 0.35], b2 = [b.p[0] + b.n[0] * 0.35, b.p[1] + b.n[1] * 0.35];
        edge.quad([a.p[0], 0, a.p[1]], [b.p[0], 0, b.p[1]], [b2[0], 0, b2[1]], [a2[0], 0, a2[1]], up, uv(a.p), uv(b.p), uv(b2), uv(a2), PN_EDGE);
      }
    }
  }
}
export function plazaSurface(area, inOldTown = () => false) {
  const s = namedSurface(area);
  if (s) return s;
  const [x, z] = centroid(area.outer);
  return inOldTown(x, z) ? { tex: 'paving', uv: 4, color: c3(COVER_COLORS.old) } : { tex: 'paving', uv: 4, color: c3('#ffffff') };
}

export function createGroundMaterials(tex) {
  const flat = (map, extra = {}) => new THREE.MeshLambertMaterial({
    map, vertexColors: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4, ...extra,
  });
  const waterNormal = tex.waterNormal;
  const mats = {
    flat: {
      asphalt: flat(tex.asphalt),
      paving: flat(tex.paving),
      sidewalk: flat(tex.sidewalk),
      setts: flat(tex.setts),
      // 旧市街の地面の下地: 地面と同じく水面の穴（ステンシル）には描かない
      settsBase: flat(tex.setts, { stencilWrite: true, stencilRef: 1, stencilFunc: THREE.NotEqualStencilFunc, stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.KeepStencilOp }),
      slabs: flat(tex.slabs),
      alsace: flat(tex.alsace),
      gutter: flat(tex.gutter),
      grass: flat(tex.grass),
      gravel: flat(tex.gravel),
      galets: flat(tex.galets),
      granite: flat(tex.granite),
      capitole: flat(tex.capitoleSquare),
      dyke: flat(tex.dyke), // 堤の斜面のコンクリートの板（dykes.js）
      plain: flat(null),
      marks: flat(tex.marks, { alphaTest: 0.5 }), // 路面の絵（自転車・矢印・BUS・30）のアトラス
    },
    // 一段高い歩道と縁石。角で重なる所は、縁石 → えんじ色の歩道 → 灰色の歩道の順に手前に出す
    raised: {
      curb: new THREE.MeshLambertMaterial({ map: tex.curb, vertexColors: true, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -3 }),
      sidewalkRed: new THREE.MeshLambertMaterial({ map: tex.sidewalk, vertexColors: true, polygonOffset: true, polygonOffsetFactor: -0.5, polygonOffsetUnits: -1.5 }),
      sidewalk: new THREE.MeshLambertMaterial({ map: tex.sidewalk, vertexColors: true }),
      post: new THREE.MeshLambertMaterial({ vertexColors: true }), // 横断歩道の脇の黒い車止め
    },
    ground: new THREE.MeshLambertMaterial({
      map: tex.ground,
      stencilWrite: true,
      stencilRef: 1,
      stencilFunc: THREE.NotEqualStencilFunc,
      stencilFail: THREE.KeepStencilOp,
      stencilZFail: THREE.KeepStencilOp,
      stencilZPass: THREE.KeepStencilOp,
    }),
    // 水の穴（ステンシル）。地形があるときは地面のあとに深度テスト付きで描き、手前の土手・岸壁に隠れた所には穴をあけない
    // （地面と同じ面なので少し手前に出す）
    waterMask: new THREE.MeshBasicMaterial({
      colorWrite: false,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -1,
      polygonOffsetUnits: -4,
      stencilWrite: true,
      stencilRef: 1,
      stencilFunc: THREE.AlwaysStencilFunc,
      stencilZPass: THREE.ReplaceStencilOp,
    }),
    water: waterMaterial(waterNormal),
    // 岸壁の際の水面の陰（岸壁の影と、暗い岸壁の映り込み）
    waterEdge: new THREE.MeshBasicMaterial({
      color: '#141a12', alphaMap: tex.contact, transparent: true, opacity: 0.85, depthWrite: false,
      polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4,
    }),
    quai: new THREE.MeshStandardMaterial({ map: tex.plain, vertexColors: true, roughness: 0.95 }),
    // 切石積みの壁（石の岸壁・橋台・石の橋の橋脚。横 6 m × 縦 4 m で 1 周）
    ashlar: new THREE.MeshStandardMaterial({ map: tex.ashlar || tex.plain, vertexColors: true, roughness: 0.95 }),
    // 鉄道の擁壁（打ち放しのコンクリート）と、鉄道の橋の上のバラスト（railbridges.js）
    concrete: new THREE.MeshLambertMaterial({ map: tex.enclosureConcrete || null, vertexColors: true }),
    ballast: new THREE.MeshLambertMaterial({ map: tex.gravel, vertexColors: true }),
    // 運河の石積み・水面の段差の壁・土手の袖壁（敷石のテクスチャは壁では市松模様に見えるので、無地の壁のテクスチャに色を掛ける）
    quaiStone: new THREE.MeshStandardMaterial({ map: tex.plain, vertexColors: true, roughness: 0.95 }),
    // 岸壁の上の歩道の板（淡い花崗岩の敷石。橋の歩道と同じテクスチャ。地面の下に隠れる所があるので深度はずらさない）
    quayWalk: new THREE.MeshStandardMaterial({ map: tex.granite, vertexColors: true, roughness: 0.9 }),
    // 草の土手（運河・街の外れの川岸の斜面）
    bank: new THREE.MeshLambertMaterial({ map: tex.grass, vertexColors: true }),
    deck: new THREE.MeshStandardMaterial({ map: tex.asphalt, vertexColors: true, roughness: 0.95, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -6 }),
    // 近代の橋の一段高い歩道・縁石・トラムの帯（decks.js。街の歩道と同じ細かいざらつき）
    deckPave: new THREE.MeshLambertMaterial({ map: tex.sidewalk, vertexColors: true, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -6 }),
    // 石の橋の歩道（淡い花崗岩の板）と、橋面の標示（線も絵もアトラス 1 枚で）
    deckWalk: new THREE.MeshStandardMaterial({ map: tex.granite, vertexColors: true, roughness: 0.9, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -6 }),
    deckMarks: new THREE.MeshLambertMaterial({ map: tex.marks, vertexColors: true, alphaTest: 0.5, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -8 }),
    // 車道の絵（Pont Saint-Pierre。decks.js の writeDeckMural）
    deckMural: new THREE.MeshLambertMaterial({ map: tex.mural, vertexColors: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -7 }),
    bridge: new THREE.MeshStandardMaterial({ map: tex.plain, vertexColors: true, roughness: 0.9 }),
    cover: createCoverShared(tex, ORDER.cover),
  };
  mats.terrain = createTerrainMaterials(mats.ground);
  mats.metro = createMetroMaterials(tex);
  // 地面の上の面（道路・歩道・縁石など）は、水とメトロの吹き抜けの穴（ステンシル 1）には描かない
  const holeTest = { stencilWrite: true, stencilRef: 1, stencilFunc: THREE.NotEqualStencilFunc, stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.KeepStencilOp };
  // （立っている物〔raised.post: 車止め・柵・架線柱〕は除く。後ろに水が見える所で消えて、運河沿いの柵の根元が青い筋になっていた）
  for (const m of [...Object.values(mats.flat), ...Object.values(mats.raised)]) if (m !== mats.raised.post) Object.assign(m, holeTest);
  return mats;
}

// 水面: 色は頂点カラーで付ける（WATER_COLOR）。
// 波の法線マップは 6 m ごとに繰り返し、大きさと向きの違う 2 枚を別々に流して、同じ模様の繰り返しを見えなくする。
// 波は弱く（流れのゆるい川面）、少し粗くして空の映り込みをぼかす。空の映り込みは物理どおり真上からはほとんど映らず、
// 斜めから見るほど強い（強さは main.js で水だけ別に決める）。にごった水に映る空は少しくすむので、映り込みの色を
// 少し灰色に寄せて水の色を少し掛ける
// 運河の港 Port Saint-Sauveur（利用者の写真 NCM_0183・0184）: 広い水面の両岸は草の土手ではなく、垂直の石の岸壁。
// 中心（緯度・経度）から東西 ±hx m・南北 ±hz m の中の運河の岸
const PORT_SAUVEUR = { latlon: [43.59634, 1.4564], hx: 70, hz: 270 };
// 港のように岸が石の壁の区間（Port Saint-Sauveur と、その北の Port Saint-Étienne。航空写真と街路写真帖 L12・K12: 両岸とも垂直の
// 壁で、上の縁に白っぽい鉄の手すり。その北の Riquet の区間は木の茂る草の土手）
const CANAL_PORTS = [PORT_SAUVEUR, { latlon: [43.5994, 1.4562], hx: 60, hz: 185 }];
const RAIL_COLOR = c3('#d4d6d2');
// 運河 Canal de Brienne（利用者の写真 NCM_0186）: 両岸とも水際から並木道まで約 3 m の草の斜面（壁はない）。この線から 30 m 以内の岸
// （運河の芯線に沿った折れ線。閘門の上で北へ曲がってから北西へ）
const BRIENNE = { line: [[43.604413, 1.434409], [43.604811, 1.434372], [43.605083, 1.434089], [43.605282, 1.433639], [43.606512, 1.430163]], reach: 30 };
// 閘門より上流のブリエンヌ運河の水面（標高 m）。水面の格子は閘門の下のガロンヌ川と同じ高さ（132.5 m）になっていて、
// 写真（NCM_0186: 曳舟道から水面まで 1 m たらず）より低かった。運河の水域のうち閘門の上流の扉より上だけをこの高さにする
// （岸の土手は水面 + 0.3 m より下げない: bankY）
const BRIENNE_LEVEL = 133.3;
const JGARDEN_POND = [43.6119432, 1.4318864];
// 閘門の上の船だまり（利用者の写真 NCM_0185・航空写真）: 両岸は垂直の石の岸壁で、上は平らな河岸。閘門の運河の側の端から
// LOCK_BASIN m 以内の運河の岸。地形モデルは水面を V 字に補間するので、岸から BASIN_REACH m の陸の格子点を岸の上の高さ
// （岸から BASIN_OUT m 先の地面）まで上げ、水の中の格子点を水面より下げて、水の縁に岸壁（sharpenQuays の岸壁と同じ形）を立てる
const LOCK_BASIN = 80, BASIN_REACH = 14, BASIN_OUT = 18;
const QUAY_BACK = 5.5; // 岸壁の裏で下の段の高さにする幅（格子 1 マス。岸壁の上の歩道の板 WALK_DEF m より狭く）
function lockBasinTest(proj) {
  const ends = LOCKS.map((l) => {
    const f = lockFrame(proj.project(...l.a), proj.project(...l.b));
    return { f, end: f.at(f.L, 0) };
  });
  return (x, z) => ends.some(({ f, end }) => Math.hypot(x - end[0], z - end[1]) < LOCK_BASIN && f.uv(x, z)[0] > f.L - 1);
}
// 写真で決まる岸壁（sharpenQuays が見つけない所）: line の折れ線 [緯度, 経度] に壁、low（低い側の点）の側が下の段。
// 下の段は水面から lowAbove m の平らな面（壁から lowReach m まで）、上の段は壁から 6 m まで岸の上の高さにそろえる。
// Port Saint-Pierre（利用者の写真 NCM_0103・航空写真）: 並木の上の段（約 140 m）の縁から約 5.5 m 下に、幅 5〜6 m の平らな
// 石畳の下の段（水面から約 1.8 m、川の側は垂直の縁）。地形モデルでは川へ傾いた斜面
// setts: 下の段は大きな石の板でなく小舗石（写真）
// cut: 水辺でなく線路の切り通しの縁（下の段は水面からでなく lowY の高さ。下の段の地面はそのまま、壁の裏の車道は触らない）。
// concrete: 'plain'（打ち放しのコンクリート。北へ続く線路の擁壁 railbridges.js と同じ）。メディアテーク南の広場 Place de l'Ordre des Palmes Académiques（利用者の写真 NCM_0101・航空写真）:
// 広場の西の縁は約 6 m 下の線路の切り通しへの垂直の壁（地形モデルでは 5 m の格子のなまりで斜面になり、広場の端が坂だった）
const FIXED_QUAYS = [
  { line: [[43.603782, 1.434159], [43.603425, 1.434934]], low: [43.603541, 1.43436], lowAbove: 1.8, lowReach: 9, setts: true },
  { line: [[43.609802, 1.455031], [43.60974, 1.45513], [43.609641, 1.455254], [43.609533, 1.45539]], low: [43.609596, 1.454882], lowY: 0.2, lowReach: 6, cut: true, concrete: 'plain' },
];
// 閘門より上流のブリエンヌ運河の水面の高さ（その外は null）
function brienneLevel(water, proj, datum) {
  const ref = proj.project(...BRIENNE.line[2]);
  const canal = water.find((a) => a.kind === 'canal' && pointInPolygon(ref[0], ref[1], a));
  if (!canal) return null;
  const locks = LOCKS.map((l) => lockFrame(proj.project(...l.a), proj.project(...l.b)));
  const y = BRIENNE_LEVEL - datum, b = canal.bounds;
  return (x, z) => (x >= b.minX && x <= b.maxX && z >= b.minZ && z <= b.maxZ && locks.every((f) => f.uv(x, z)[0] > f.L) && pointInPolygon(x, z, canal) ? y : null);
}

export function fixedQuayWalls(T, proj, inWater) {
  const out = [];
  const g = T.near, D = g.data, DAT = T.datum;
  for (const fq of FIXED_QUAYS) {
    const P = fq.line.map((ll) => proj.project(...ll)), [lx, lz] = proj.project(...fq.low);
    const lowAt = (x, z) => (fq.lowY != null ? fq.lowY : T.waterLevel(x, z) + fq.lowAbove);
    const segs = [];
    for (let i = 0; i + 1 < P.length; i++) {
      const [ax, az] = P[i], [bx, bz] = P[i + 1], L = Math.hypot(bx - ax, bz - az);
      let nx = -(bz - az) / L, nz = (bx - ax) / L;
      if ((lx - ax) * nx + (lz - az) * nz < 0) [nx, nz] = [-nx, -nz]; // 下の段の側
      const k = Math.ceil(L / 4);
      for (let j = 0; j < k; j++) segs.push({ ax: ax + ((bx - ax) * j) / k, az: az + ((bz - az) * j) / k, bx: ax + ((bx - ax) * (j + 1)) / k, bz: az + ((bz - az) * (j + 1)) / k, nx, nz });
    }
    for (const sq of segs) {
      sq.at = T.h(sq.ax - sq.nx * 6, sq.az - sq.nz * 6);
      sq.bt = T.h(sq.bx - sq.nx * 6, sq.bz - sq.nz * 6);
    }
    const R = Math.max(fq.lowReach, 6) + 1;
    let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
    for (const [x, z] of P) [x0, z0, x1, z1] = [Math.min(x0, x), Math.min(z0, z), Math.max(x1, x), Math.max(z1, z)];
    const c0 = Math.max(0, Math.floor(g.ax * (x0 - R) + g.bx)), c1 = Math.min(g.cols - 1, Math.ceil(g.ax * (x1 + R) + g.bx));
    const r0 = Math.max(0, Math.floor(g.az * (z0 - R) + g.bz)), r1 = Math.min(g.rows - 1, Math.ceil(g.az * (z1 + R) + g.bz));
    const writes = [];
    for (let r = r0; r <= r1; r++) {
      const z = (r - g.bz) / g.az;
      for (let c = c0; c <= c1; c++) {
        const x = (c - g.bx) / g.ax, k = r * g.cols + c;
        if (Number.isNaN(D[k])) continue;
        let best = null;
        for (const sq of segs) {
          const cs = closestOnSegment(x, z, sq.ax, sq.az, sq.bx, sq.bz);
          if (!best || cs.d2 < best.cs.d2) best = { sq, cs };
        }
        const { sq, cs } = best;
        if (((sq === segs[0] && cs.t <= 0) || (sq === segs[segs.length - 1] && cs.t >= 1)) && cs.d2 > 1) continue; // 線の両端の外は触らない
        // 壁は下の段の格子点の上に立つ（sharpenQuays と同じ）: 壁の裏の 1 マス（QUAY_BACK m）も下の段の高さにし、その先の斜面は
        // 岸壁の上の歩道の板（buildQuayWalls）で隠す。そのさらに裏は岸の上の高さ
        const d = (x - cs.x) * sq.nx + (z - cs.z) * sq.nz;
        if (fq.cut && d <= 0 && T.roadW?.[k] >= 0.99) continue; // 切り通しの上を通る車道
        if (d > -QUAY_BACK && d < fq.lowReach && !inWater(x, z)) writes.push([k, lowAt(x, z) + DAT]);
        else if (d <= -QUAY_BACK && d > -QUAY_BACK - 6) {
          const top = sq.at + (sq.bt - sq.at) * cs.t;
          if (D[k] < top + DAT) writes.push([k, top + DAT]);
        }
      }
    }
    for (const [k, y] of writes) D[k] = y;
    for (const sq of segs) {
      const ya = lowAt(sq.ax, sq.az), yb = lowAt(sq.bx, sq.bz);
      // 切り通しの下（線路）は河岸の石の板にしない（setts と同じく岸壁の下の段の舗装から外す）
      out.push({ ax: sq.ax, az: sq.az, at: sq.at, ab: ya, bx: sq.bx, bz: sq.bz, bt: sq.bt, bb: yb, nx: sq.nx, nz: sq.nz, wa: WALK_DEF, wb: WALK_DEF, setts: !!(fq.setts || fq.cut), stone: !!fq.stone, concrete: fq.concrete || false });
    }
  }
  return out;
}

export function lockBasinWalls(T, water, proj, inWater) {
  const inBasin = lockBasinTest(proj);
  const segs = [];
  for (const a of water) {
    if (a.kind !== 'canal' || a.patch) continue;
    const ring = a.outer, sg = signedArea(ring) > 0 ? 1 : -1;
    for (let i = 0; i < ring.length; i++) {
      const p = ring[i], q = ring[(i + 1) % ring.length], L = Math.hypot(q[0] - p[0], q[1] - p[1]);
      if (L < 0.5 || !inBasin((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)) continue;
      // 水の側の向き（外周の内向き）
      const nx = (-(q[1] - p[1]) / L) * sg, nz = ((q[0] - p[0]) / L) * sg;
      const k = Math.ceil(L / 4);
      for (let j = 0; j < k; j++) segs.push({ ax: p[0] + ((q[0] - p[0]) * j) / k, az: p[1] + ((q[1] - p[1]) * j) / k, bx: p[0] + ((q[0] - p[0]) * (j + 1)) / k, bz: p[1] + ((q[1] - p[1]) * (j + 1)) / k, nx, nz });
    }
  }
  if (!segs.length) return [];
  // 閘室の両脇も平らな河岸にする（地面を上げるだけ。閘室の壁は monuments.js の writeLock）
  const raise = segs.slice();
  for (const l of LOCKS) {
    const f = lockFrame(proj.project(...l.a), proj.project(...l.b)), hw = l.width / 2 + 0.4;
    for (const sd of [-1, 1]) {
      const n = Math.max(1, Math.ceil((f.L - l.from) / 4));
      for (let j = 0; j < n; j++) {
        const [ax, az] = f.at(l.from + ((f.L - l.from) * j) / n, sd * hw), [bx, bz] = f.at(l.from + ((f.L - l.from) * (j + 1)) / n, sd * hw);
        raise.push({ ax, az, bx, bz, nx: -f.v[0] * sd, nz: -f.v[1] * sd, lockSide: true });
      }
    }
  }
  // 岸の上の高さ: 岸から陸へ BASIN_OUT m 先の地面（手直しの前の高さ）
  const topAt = (x, z, nx, nz) => T.h(x - nx * BASIN_OUT, z - nz * BASIN_OUT);
  for (const sq of raise) {
    sq.at = topAt(sq.ax, sq.az, sq.nx, sq.nz);
    sq.bt = topAt(sq.bx, sq.bz, sq.nx, sq.nz);
  }
  const g = T.near, D = g.data, DAT = T.datum;
  let x0 = Infinity, z0 = Infinity, x1 = -Infinity, z1 = -Infinity;
  for (const sq of raise) {
    x0 = Math.min(x0, sq.ax, sq.bx);
    z0 = Math.min(z0, sq.az, sq.bz);
    x1 = Math.max(x1, sq.ax, sq.bx);
    z1 = Math.max(z1, sq.az, sq.bz);
  }
  const R = BASIN_REACH;
  const c0 = Math.max(0, Math.floor(g.ax * (x0 - R) + g.bx)), c1 = Math.min(g.cols - 1, Math.ceil(g.ax * (x1 + R) + g.bx));
  const r0 = Math.max(0, Math.floor(g.az * (z0 - R) + g.bz)), r1 = Math.min(g.rows - 1, Math.ceil(g.az * (z1 + R) + g.bz));
  const writes = [];
  for (let r = r0; r <= r1; r++) {
    const z = (r - g.bz) / g.az;
    for (let c = c0; c <= c1; c++) {
      const x = (c - g.bx) / g.ax, k = r * g.cols + c;
      if (Number.isNaN(D[k])) continue;
      let best = null;
      for (const sq of raise) {
        const cs = closestOnSegment(x, z, sq.ax, sq.az, sq.bx, sq.bz);
        if (cs.d2 < R * R && (!best || cs.d2 < best.cs.d2)) best = { sq, cs };
      }
      if (!best) continue;
      const { sq, cs } = best, top = sq.at + (sq.bt - sq.at) * cs.t;
      const d = (x - cs.x) * sq.nx + (z - cs.z) * sq.nz; // 岸壁から水の側へ
      // 閘室の脇: 閘室の側（法線の側）の格子点はそのまま（閘室の切り抜き）
      if (sq.lockSide && d > 0) continue;
      if (!sq.lockSide && (inWater(x, z) || d > -QUAY_BACK)) {
        // 水の中と岸壁の裏の 1 マス: 水面より 1 m 下（岸壁の前に土の斜面を出さない。裏は岸壁の上の歩道の板で隠す）
        const wl = T.waterLevel(x, z) - 1;
        if (D[k] > wl + DAT) writes.push([k, wl + DAT]);
      } else if (D[k] < top + DAT) writes.push([k, top + DAT]);
    }
  }
  for (const [k, y] of writes) D[k] = y;
  return segs.map((sq) => {
    const wa = T.waterLevel(sq.ax, sq.az), wb = T.waterLevel(sq.bx, sq.bz);
    return { ax: sq.ax, az: sq.az, at: sq.at, ab: wa, bx: sq.bx, bz: sq.bz, bt: sq.bt, bb: wb, nx: sq.nx, nz: sq.nz, wa: WALK_DEF, wb: WALK_DEF, stone: true };
  });
}
 // 日本庭園（Jardin japonais Pierre Baudis）の池の中心のあたり
const WATER_TILE = 6; // 波の法線マップ 1 枚の大きさ（m）
// 利用者の写真では、晴れた日の川と運河の港は空を映して青みがかった灰色（ガロンヌ川 #3e5f86 前後、Port Saint-Sauveur
// #5c7189〜#a0afbe）。水の色は灰緑から青灰色に寄せ、映り込みの空の青も半分ほど残す
// fountain: 公園の噴水の浅い水盤（parks.js。航空写真の Grand Rond の水盤は淡い青緑 #d5e1cb）
const WATER_COLOR = { river: c3('#4a5856'), canal: c3('#46555a'), pond: c3('#4a5548'), fountain: c3('#94a596') };
function waterMaterial(normalMap) {
  const m = new THREE.MeshStandardMaterial({
    color: '#ffffff', vertexColors: true, roughness: 0.13, metalness: 0,
    normalMap, normalScale: new THREE.Vector2(0.035, 0.035), // 利用者の写真では川も運河もほとんど鏡のよう
  });
  m.userData.time = { value: 0 };
  m.onBeforeCompile = (shader) => {
    shader.uniforms.waterTime = m.userData.time;
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform float waterTime;')
      .replace('vec3 mapN = texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0;', `
        // 細かいさざ波（ガロンヌ川の流れる北へ流す）と、2.7 倍の大きさで 40° 回したうねり（ゆっくり別の向きに）
        vec2 uvA = vNormalMapUv + vec2(0.011, -0.043) * waterTime;
        const mat2 ROT = mat2(0.766, 0.643, -0.643, 0.766);
        vec2 uvB = ROT * vNormalMapUv * 0.37 + vec2(-0.017, 0.006) * waterTime;
        vec3 nA = texture2D( normalMap, uvA ).xyz * 2.0 - 1.0;
        vec3 nB = texture2D( normalMap, uvB ).xyz * 2.0 - 1.0;
        nB.xy = transpose(ROT) * nB.xy;
        vec3 mapN = normalize(vec3(nA.xy + nB.xy * 1.3, nA.z * nB.z));`)
      .replace('#include <lights_fragment_maps>', `#include <lights_fragment_maps>
        #if defined( USE_ENVMAP ) && defined( RE_IndirectSpecular )
          radiance = mix(vec3(dot(radiance, vec3(0.2126, 0.7152, 0.0722))), radiance, 0.6) * vec3(0.92, 0.98, 1.0);
        #endif`);
  };
  m.customProgramCacheKey = () => 'water-two-layers';
  return m;
}

// 折れ線の左右のオフセット（マイター結合、長さ制限付き）
export function offsets(pts, half) {
  const n = pts.length;
  const L = [], R = [];
  for (let i = 0; i < n; i++) {
    const p = pts[i];
    let dx = 0, dz = 0;
    if (i > 0) {
      const l = Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) || 1;
      dx += (p[0] - pts[i - 1][0]) / l;
      dz += (p[1] - pts[i - 1][1]) / l;
    }
    if (i < n - 1) {
      const l = Math.hypot(pts[i + 1][0] - p[0], pts[i + 1][1] - p[1]) || 1;
      dx += (pts[i + 1][0] - p[0]) / l;
      dz += (pts[i + 1][1] - p[1]) / l;
    }
    const dl = Math.hypot(dx, dz) || 1;
    dx /= dl;
    dz /= dl;
    let nx = -dz, nz = dx;
    let scale = 1;
    if (i > 0 && i < n - 1) {
      const l = Math.hypot(pts[i + 1][0] - p[0], pts[i + 1][1] - p[1]) || 1;
      const sx = (pts[i + 1][0] - p[0]) / l, sz = (pts[i + 1][1] - p[1]) / l;
      const cos = Math.abs(nx * -sz + nz * sx);
      scale = Math.min(2.5, 1 / Math.max(cos, 0.2));
    }
    L.push([p[0] + nx * half * scale, p[1] + nz * half * scale]);
    R.push([p[0] - nx * half * scale, p[1] - nz * half * scale]);
  }
  return { L, R };
}

function writeRibbon(w, pts, half, y, color, uvScale = 4) {
  if (pts.length < 2) return;
  const { L, R } = offsets(pts, half);
  const up = [0, 1, 0];
  const uv = (p) => [p[0] / uvScale, -p[1] / uvScale];
  for (let i = 0; i + 1 < pts.length; i++) {
    const a = L[i], b = R[i], c = R[i + 1], d = L[i + 1];
    w.quad([a[0], y, a[1]], [b[0], y, b[1]], [c[0], y, c[1]], [d[0], y, d[1]], up, uv(a), uv(b), uv(c), uv(d), color);
  }
}

function writeDisc(w, p, r, y, color, uvScale = 4, seg = 10) {
  const up = [0, 1, 0];
  const uv = (q) => [q[0] / uvScale, -q[1] / uvScale];
  for (let i = 0; i < seg; i++) {
    const a0 = (i / seg) * Math.PI * 2, a1 = ((i + 1) / seg) * Math.PI * 2;
    const q0 = [p[0] + Math.cos(a0) * r, p[1] + Math.sin(a0) * r];
    const q1 = [p[0] + Math.cos(a1) * r, p[1] + Math.sin(a1) * r];
    w.tri([p[0], y, p[1]], [q0[0], y, q0[1]], [q1[0], y, q1[1]], up, uv(p), uv(q0), uv(q1), color);
  }
}

// トラムの架線柱と架線（地面からの高さで書く）。柱の位置は線の始点からの距離で決め、範囲 clip の中の柱だけ書く。
// cutsFor(t): 線 t が車道・横断歩道を横切る区間（tramCrossCuts）。柱はその中に立てない（catenaryStations）。戻り値: 柱の位置（当たり判定）
// 柱は路面電車（幅 2.4 m、半幅 1.2 m＋揺れ）にかからない所: 複線（隣のトラムの線が 2〜5.5 m 横）は 2 本の線の真ん中に
// 1 本（腕を両側へ。2 本のうち一覧で先の線が立てる）、単線は右へ 2.2 m（芝の帯の外の縁）
const CAT_STEP = 35, CAT_SIDE = 2.2, WIRE_Y = 5.8;
export function writeCatenary(rails, clip, w, cutsFor = () => []) {
  const trams = rails.filter((r) => r.type === 'tram' && !r.bridge);
  const grey = c3('#8b9094'), wire = c3('#2a2c2e');
  const inClip = (x, z) => x >= clip.minX && x < clip.maxX && z >= clip.minZ && z < clip.maxZ;
  // 隣のトラムの線（横のずれ d、+ = 右）と、その線の一覧での順番
  const neighbour = (ti, x, z, nx, nz) => {
    let best = null;
    trams.forEach((t, k) => {
      if (k === ti) return;
      const b = t.bounds;
      if (b && (x < b[0] - 6 || x > b[2] + 6 || z < b[1] - 6 || z > b[3] + 6)) return;
      for (let i = 0; i + 1 < t.pts.length; i++) {
        const c = closestOnSegment(x, z, t.pts[i][0], t.pts[i][1], t.pts[i + 1][0], t.pts[i + 1][1]);
        if (c.d2 > 5.5 * 5.5) continue;
        const d = (c.x - x) * nx + (c.z - z) * nz;
        if (Math.abs(d) >= 2 && Math.abs(d) * Math.abs(d) > c.d2 * 0.8 && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, k };
      }
    });
    return best;
  };
  const poles = [];
  for (const t of trams) {
    if (!t.bounds) t.bounds = t.pts.reduce((a, [x, z]) => [Math.min(a[0], x), Math.min(a[1], z), Math.max(a[2], x), Math.max(a[3], z)], [Infinity, Infinity, -Infinity, -Infinity]);
  }
  trams.forEach((t, ti) => {
    const b = t.bounds;
    if (b[2] < clip.minX - 10 || b[0] > clip.maxX + 10 || b[3] < clip.minZ - 10 || b[1] > clip.maxZ + 10) return;
    let total = 0;
    for (let i = 0; i + 1 < t.pts.length; i++) total += Math.hypot(t.pts[i + 1][0] - t.pts[i][0], t.pts[i + 1][1] - t.pts[i][1]);
    const stations = catenaryStations(total, cutsFor(t), CAT_STEP);
    let acc = 0, si = 0;
    for (let i = 0; i + 1 < t.pts.length && si < stations.length; i++) {
      const [ax, az] = t.pts[i], [bx, bz] = t.pts[i + 1];
      const L = Math.hypot(bx - ax, bz - az);
      if (L < 1e-6) continue;
      const ux = (bx - ax) / L, uz = (bz - az) / L, nx = -uz, nz = ux;
      for (; si < stations.length && stations[si] <= acc + L; si++) {
        const x = ax + ux * (stations[si] - acc), z = az + uz * (stations[si] - acc);
        if (!inClip(x, z)) continue;
        const nb = neighbour(ti, x, z, nx, nz);
        if (nb && nb.k < ti) continue; // 複線の真ん中の柱は隣の線が立てる
        const off = nb ? nb.d / 2 : CAT_SIDE;
        const px = x + nx * off, pz = z + nz * off;
        writePrism(w, px, pz, ux, uz, 0.11, 0.11, 0, 7.5, grey);
        // 腕: 柱から線の上へ（複線は両方の線の上まで）
        const a0 = nb ? Math.min(0, nb.d) : 0, a1 = nb ? Math.max(0, nb.d) : off;
        writePrism(w, x + nx * (a0 + a1) / 2, z + nz * (a0 + a1) / 2, nx, nz, (a1 - a0) / 2 + 0.1, 0.04, WIRE_Y + 0.35, WIRE_Y + 0.45, grey);
        writePrism(w, x, z, nx, nz, 0.03, 0.03, WIRE_Y, WIRE_Y + 0.4, grey); // 吊り金具
        if (nb) writePrism(w, x + nx * nb.d, z + nz * nb.d, nx, nz, 0.03, 0.03, WIRE_Y, WIRE_Y + 0.4, grey);
        poles.push([px, pz]);
      }
      acc += L;
    }
    // 架線: 線の上の細い黒い帯（縦と横の 2 枚）
    for (const pts of clipPolylineToRect(t.pts, clip.minX, clip.minZ, clip.maxX, clip.maxZ)) {
      for (let i = 0; i + 1 < pts.length; i++) {
        const [ax, az] = pts[i], [bx, bz] = pts[i + 1];
        const L = Math.hypot(bx - ax, bz - az);
        if (L < 1e-6) continue;
        const nx = -(bz - az) / L * 0.012, nz = (bx - ax) / L * 0.012;
        w.quad([ax - nx, WIRE_Y, az - nz], [bx - nx, WIRE_Y, bz - nz], [bx + nx, WIRE_Y, bz + nz], [ax + nx, WIRE_Y, az + nz], [0, -1, 0], [0, 0], [0, 0], [0, 0], [0, 0], wire);
        w.quad([ax, WIRE_Y, az], [bx, WIRE_Y, bz], [bx, WIRE_Y + 0.03, bz], [ax, WIRE_Y + 0.03, az], [nx / 0.012, 0, nz / 0.012], [0, 0], [0, 0], [0, 0], [0, 0], wire);
      }
    }
  });
  return poles;
}

export function roadStyle(road) {
  const t = road.type;
  const s = road.surface;
  const paved = /^(paving_stones|sett|cobblestone|unhewn_cobblestone|bricks|stone)$/.test(s);
  const loose = /^(gravel|fine_gravel|compacted|dirt|ground|earth|grass|sand|pebblestone|unpaved)$/.test(s);
  // 自転車道: トゥールーズは赤茶色の舗装（ユーザーの写真 6・33。灰色のアスファルトのテクスチャに掛けて赤茶に見える色）
  if (t === 'cycleway') return { order: ORDER.cycleway, tex: 'asphalt', color: [2.05, 0.8, 0.6] };
  // 旧市街の外の歩行者の道（parse.js の markPlainPedestrian）: 歩道と同じアスファルトか、砂利か、白っぽいコンクリート
  if (t === 'pedestrian' && road.plainPed) return loose ? { order: ORDER.pedestrian, tex: 'gravel', color: c3('#ffffff') } : { order: ORDER.pedestrian, tex: 'sidewalk', color: s === 'concrete' ? [1.85, 1.82, 1.74] : c3('#efebe5') };
  // 団地・病院・大学・駐車場の中の「関係者のみ通行」の道（parse.js の markAsphaltAccess）
  if (t === 'living_street' && road.asphalt) return { order: ORDER.service, tex: 'asphalt', color: c3('#e6e6e6') };
  if (t === 'pedestrian' || t === 'living_street') return { order: ORDER.pedestrian, tex: 'paving', color: c3('#ffffff') };
  if (t === 'footway' || t === 'path' || t === 'bridleway' || t === 'track' || t === 'steps') {
    if (loose) return { order: ORDER.footway, tex: 'gravel', color: c3('#ffffff') };
    if (paved) return { order: ORDER.footway, tex: 'paving', color: c3('#f0ece4') };
    // コンクリートの遊歩道（河岸の下の段。写真帖 L10-120）: 下の段の覆いの遊歩道（cover.js の qConc）と同じ白っぽい色
    if (s === 'concrete' && t !== 'steps') return { order: ORDER.footway, tex: 'sidewalk', color: [1.85, 1.82, 1.74] };
    return { order: ORDER.footway, tex: 'sidewalk', color: c3(t === 'steps' ? '#d8d2c8' : '#efebe5') };
  }
  if (paved) return { order: ORDER.road, tex: 'paving', color: c3('#d9d1c4') };
  if (t === 'service') return { order: ORDER.service, tex: 'asphalt', color: c3('#e6e6e6') };
  return { order: ORDER.road, tex: 'asphalt', color: c3('#ffffff') };
}

// 水の上かどうかの判定（当たり判定用。描画とは独立）
export function makeWaterTest(areas) {
  const water = areas.filter((a) => a.type === 'water');
  const grid = new Grid(50);
  water.forEach((a, i) => grid.insertBounds(a.bounds.minX, a.bounds.minZ, a.bounds.maxX, a.bounds.maxZ, i));
  return (x, z) => {
    let hit = false;
    grid.queryPoint(x, z, 0, (i) => {
      if (!hit && pointInPolygon(x, z, water[i])) hit = true;
    });
    return hit;
  };
}

// 水の穴の三角形が地面より下に沈んでいないか調べる点（重心座標）
const MASK_SAMPLES = [[1 / 3, 1 / 3], [0.15, 0.15], [0.7, 0.15], [0.15, 0.7], [0.45, 0.1], [0.1, 0.45], [0.45, 0.45]]; // 三角形の中の点（辺の上は edge で調べる）
const MASK_EDGE = 0.12; // 水の穴の面を岸の線で浮かせる高さ（m）
const MASK_MIN = 1.6; // いちばん細かく分けた辺（m）

// 地図から生成する地面（エリア全体をまとめて作る）
export function buildGround(parsed, rect, mats, opts = {}) {
  const base = buildGroundBase(parsed, rect, mats, opts.terrain, opts.layout);
  if (opts.terrain?.abutments?.length) base.group.add(buildAbutments(opts.terrain.abutments, mats)); // 高架の下の擁壁
  if (opts.terrain?.rail) base.group.add(buildRailWorks(opts.terrain, mats, (x, z) => base.waterDepthAt(x, z) > 0)); // 鉄道の擁壁・橋・柵
  const pad = 120;
  const detail = buildGroundDetail(parsed, { minX: rect.minX - pad, minZ: rect.minZ - pad, maxX: rect.maxX + pad, maxZ: rect.maxZ + pad }, mats, base.waterDepthAt, opts);
  base.group.add(detail.group);
  return { ...base, bridges: detail.bridges, heightAt: detail.heightAt, posts: detail.posts, curbs: detail.streetStats.curbs };
}

// 岸の形: ガロンヌ川は旧市街のまわり（バザクルからポン・サン・ミシェルの先まで）だけ高いレンガの岸壁、その外は草の土手。
// 運河は草の斜面か、草の土手の下に低い石積み（高さ約 1 m、笠石 #9c7c56）。橋・閘門の近くだけ高さいっぱいの石の壁
// 岸壁の範囲の中心（ポン・ヌフの少し西、緯度・経度）。エリアごとに原点が違うので、そのエリアの投影で座標にする
const QUAY_LATLON = [43.5994, 1.4364], QUAY_RADIUS = 1250;
const NATURAL_SOUTH = 43.5984; // これより南（上流）で、陸の側に岸壁のない川岸は自然の岸
const BANK = {
  // 岸壁のレンガ（写真の日なた #b89676〜#bb7d4f）、明るい石の根石（#ccc3b4）と笠石。白っぽいテクスチャに掛けるので少し明るく
  brickA: c3('#b89676', 1.16), brickB: c3('#bb7d4f', 1.16), quayBase: c3('#ccc3b4', 1.16), quayCoping: c3('#c9bfae', 1.16), quayWalk: c3('#d6d0c4', 1.0),
  // 運河の石積み・段差の壁（切石のテクスチャ（敷石と同じ）に掛ける色。仕上がりが #a8957a・笠石 #9c7c56 ほど）
  canalStone: c3('#c9c1b5'), canalCoping: c3('#bd9f7b'), canalLow: c3('#b3ab9c'), drop: c3('#bfb7aa'),
  // 草の土手（緑のテクスチャ #6f8f45 に掛ける色。写真の土手はくすんだオリーブ色 #4f5338〜#58544d、水際は土）。
  // 緑と黄を抑えて青を足し、仕上がりを灰色がかったオリーブにする（チャンネルごとの掛け算なので 1 を超えてよい）
  grass: [0.62, 0.4, 1.0], grassLow: [0.56, 0.37, 0.92], earth: [0.9, 0.42, 1.15],
};

// 街の外れの川岸の土手の断面（幅 W に対する割合, 深さ d に対する割合）: 上の斜面、途中の小段、下の斜面、水際のゆるい土の斜面
// 上の縁は 2 段に分けて丸める
const NATURAL = [[0, 0], [0.05, 0.02], [0.13, 0.12], [0.3, 0.4], [0.45, 0.45], [0.75, 0.82], [1, 1]];
const naturalY = (f, d) => (f >= 1 ? -d - 0.3 : -d * f);

// 頂点ごとの土手の幅。両側が土手なら両側の辺の小さい方。土手と壁の岸（岸壁・橋台・段差の壁）の境目でも細くせず、
// 土手の切り口は石の袖壁でふさぐ（細くすると、隣の辺の全体が切り立った草の崖になる）。
// prof: 辺ごとの岸の形（null は岸なし）、wid: 辺ごとの土手の幅。頂点 i は辺 i - 1 と辺 i の間
export function bankVertexWidths(prof, wid) {
  const n = prof.length;
  return wid.map((W, i) => {
    const j = (i + n - 1) % n, k0 = prof[j], k1 = prof[i];
    if (k0 === 'natural' && k1 === 'natural') return Math.min(W, wid[j]);
    return k0 === 'natural' ? wid[j] : W;
  });
}

// 岸を作る前に、長い辺を maxLen m 以下に分ける（岸の形・土手の幅を短い区間ごとに決められるように）
export function subdivideRing(ring, maxLen = 10) {
  const out = [];
  for (let i = 0; i < ring.length; i++) {
    const p = ring[i], q = ring[(i + 1) % ring.length];
    const k = Math.max(1, Math.ceil(Math.hypot(q[0] - p[0], q[1] - p[1]) / maxLen));
    for (let j = 0; j < k; j++) out.push([p[0] + ((q[0] - p[0]) * j) / k, p[1] + ((q[1] - p[1]) * j) / k]);
  }
  return out;
}

// 土手の断面で、岸からの割合 f の所の高さ
export function naturalHeight(f, d) {
  for (let k = 0; k + 1 < NATURAL.length; k++) {
    const [f0, g0] = NATURAL[k], [f1, g1] = NATURAL[k + 1];
    if (f <= f1) return naturalY(g0 + ((g1 - g0) * (f - f0)) / (f1 - f0 || 1), d);
  }
  return naturalY(1, d);
}

// 土手の切り口の断面（岸からの距離, 高さ）。垂直の壁の岸は null。W: 街の外れの川岸の土手の幅
function bankSection(kind, d, W = 16) {
  if (kind === 'natural') return [[0, -d - 0.3], ...NATURAL.map(([f, g]) => [f * W, naturalY(g, d)])];
  if (kind === 'slope') return [[0, -d - 0.25], [0, 0], [3.6, -d - 0.25]];
  if (kind === 'step') return [[0, -d - 0.3], [0, 0], [2.0, -(d - 1)], [2.4, -(d - 1)], [2.4, -d - 0.3]];
  return null;
}

// 岸壁の線のすき間をふさぐ壁 [始点, 終点]（緯度・経度）。終点は岸壁の線の端で、高さと向きはその壁から写す
// ポン・ヌフの北の欄干の端 → ドラード河岸の岸壁の端（利用者のストリートビュー 2026-10-17 210627: 橋の欄干がそのまま河岸の
// 手すり壁に続く。地形の格子の岸壁の線は橋の 3 m 手前で切れ、下の段と川が見えていた）
// fill: 壁の上の段の高さに敷く歩道の板（橋のたもとの角の、格子の斜面の 1 マスを隠す）
const QUAY_LINKS = [{
  wall: [[43.5996839, 1.4403807], [43.5997144, 1.4403683]],
  fill: [[43.5996893, 1.4403733], [43.5996893, 1.4404365], [43.5996632, 1.4404365], [43.5996632, 1.4403832]],
}];
export function quayLinks(walls, proj) {
  const out = [];
  for (const { wall: [la, lb], fill } of QUAY_LINKS) {
    const [ax, az] = proj.project(...la), [bx, bz] = proj.project(...lb);
    let best = null;
    for (const q of walls) {
      for (const [x, z, t, b] of [[q.ax, q.az, q.at, q.ab], [q.bx, q.bz, q.bt, q.bb]]) {
        const d = Math.hypot(x - bx, z - bz);
        if (d < 1.5 && (!best || d < best.d)) best = { d, q, t, b };
      }
    }
    if (!best) continue;
    const { q, t, b } = best;
    out.push({ ax, az, at: t, ab: b, bx, bz, bt: t, bb: b, nx: q.nx, nz: q.nz, wa: q.wa, wb: q.wb, fill: fill?.map((ll) => proj.project(...ll)) });
  }
  return out;
}

// 旧市街のまわりの岸壁（terraincond.js の sharpenQuays の線）: 上の河岸から下の遊歩道まで垂直のレンガの壁と手すり壁、
// 壁の上から河岸の車道の縁までの歩道の板（壁の裏の 1 マスの斜面を隠す）
const QUAY_PARAPET = 1.0; // 岸壁の上のレンガの手すり壁の高さ（m）
// 石の岸壁（利用者の写真 NCM_0111・0112: ポン・ヌフの南の左岸、Cours Dillon の下の岸壁は、レンガでなく淡い灰色の
// 切石の壁と手すり壁）。[緯度, 経度, 半径 m] の円の中の岸壁
// アレーヌの駅前の切り通しの擁壁は淡いコンクリート（航空写真）
const STONE_QUAYS = [[43.598547, 1.437515, 55], [43.59360, 1.41908, 40]];
const STONE_QUAY = c3('#c6bca8', 1.16);
// 橋のたもとの大通りの台（quays.js の coping）のレンガ: 1 色の、くすんだ灰茶（写真帖 J08-220・425・K08-314・315 の壁の色の比
// 1 : 0.85 : 0.76）。上の手すり壁は少し赤い
export const PLATFORM_BRICK = c3('#ac9d8f', 1.16);
const PLATFORM_CAP = c3('#ab9284', 1.12);
export function buildQuayWalls(list, mats, proj = null) {
  const stoneDiscs = proj ? STONE_QUAYS.map(([lat, lon, r]) => [...proj.project(lat, lon), r]) : [];
  const stoneAt = (x, z) => stoneDiscs.some(([cx, cz, r]) => Math.hypot(x - cx, z - cz) < r);
  const w = new MeshWriter(), walk = new MeshWriter(), con = new MeshWriter(), ash = new MeshWriter(); // con: 打ち放しのコンクリートの壁、ash: 切石の壁
  // 端の点の向き: まわり NEAR_N m の壁の向き（n）の長さの重みの平均（壁の線は格子の三角形の辺の階段なので、1 本ずつの向きは
  // 45° ずつ違う。つながる壁で同じ向きを使うので、手すり壁・歩道の板の角もすき間なく合い、板の外の縁もなめらかになる）
  const NEAR_N = 7;
  const key = (x, z) => `${Math.round(x * 100)},${Math.round(z * 100)}`;
  const mid = new Grid(10);
  list.forEach((q, i) => mid.insertPoint((q.ax + q.bx) / 2, (q.az + q.bz) / 2, i));
  const vn = new Map();
  const dirAt = (x, z) => {
    const k = key(x, z);
    if (vn.has(k)) return vn.get(k);
    let sx = 0, sz = 0;
    mid.queryPoint(x, z, NEAR_N, (i) => {
      const q = list[i];
      if (Math.hypot((q.ax + q.bx) / 2 - x, (q.az + q.bz) / 2 - z) > NEAR_N) return;
      const L = Math.hypot(q.bx - q.ax, q.bz - q.az);
      sx += q.nx * L;
      sz += q.nz * L;
    });
    const l = Math.hypot(sx, sz), v = l > 1e-6 ? [sx / l, sz / l] : null;
    vn.set(k, v);
    return v;
  };
  for (const q of list) {
    let { ax, az, at, ab, bx, bz, bt, bb, wa: ka = WALK_DEF, wb: kb = WALK_DEF } = q;
    const { nx, nz } = q;
    // 表の面（反時計回り）が n を向く並び: 辺の向き (dx, dz) に対して (-dz, 0, dx) が n の側
    if ((bx - ax) * nz - (bz - az) * nx < 0) [ax, az, at, ab, ka, bx, bz, bt, bb, kb] = [bx, bz, bt, bb, kb, ax, az, at, ab, ka];
    const L = Math.hypot(bx - ax, bz - az), h0 = ab - 0.4, ha = at - h0, hb = bt - h0;
    const t = hash01(Math.round(ax * 7 + az * 13), 3);
    // 石の岸壁: 切石のテクスチャ（ashlar）。段は水平で、つながる壁で高さがそろう（縦の位置は世界の高さから、横は壁の向きへの
    // 射影から）。us・vs: テクスチャの横・縦の 1 m あたり
    const stone = q.stone || stoneAt((ax + bx) / 2, (az + bz) / 2), us = stone ? 1 / ASHLAR.u : 0.25, vs = stone ? 1 / ASHLAR.v : 0.25;
    const uo = stone ? ((ax * (bx - ax) + az * (bz - az)) / (L || 1)) * us : 0, vo = stone ? h0 * vs : 0, sw = stone ? ash : w;
    const brick = stone ? STONE_QUAY : q.coping ? PLATFORM_BRICK : BANK.brickA.map((c, j) => c * (1 - t) + BANK.brickB[j] * t), cap = q.coping && !stone ? PLATFORM_CAP : brick;
    // 端の点の向き（手すり壁の厚さは壁の面に垂直に保つので、向きの違いの分だけ 1.6 倍まで伸ばす）
    const [aex, aez] = dirAt(ax, az) || [nx, nz], [bex, bez] = dirAt(bx, bz) || [nx, nz];
    const am = Math.min(1.6, 1 / Math.max(0.3, aex * nx + aez * nz)), bm = Math.min(1.6, 1 / Math.max(0.3, bex * nx + bez * nz));
    const [anx, anz, bnx, bnz] = [aex * am, aez * am, bex * bm, bez * bm];
    // 壁の面は上の河岸の高さ + 胸壁（QUAY_PARAPET m）まで（写真: ドラード河岸・トゥニ河岸は上の歩道の縁にレンガの手すり壁）
    // noParapet: 手すり壁なし（橋面の下の橋台の壁。壁の面は上の段の高さまで。高架の橋面の下〔deck〕は 0.3 m 低くし、
    // 上の路面に笠の筋が出ないように。隙間は桁の側面に隠れる）
    // railing: 手すり壁の代わりに、低い縁の上の鉄の手すり（下でまとめて書く）。gap: トンネルの口（まぐさから上だけ。underpass.js）
    const P = q.deck ? -0.3 : q.noParapet ? 0 : q.railing ? RAIL_LIP : QUAY_PARAPET, ta = at + P, tb = bt + P;
    if (q.concrete) {
      // 高速道路の下の切り通し（bridges.js の擁壁と同じ、細いテラコッタの帯のあるコンクリート。利用者のストリートビュー 225619）
      const T = 0.4, A = [ax - anx * T, az - anz * T], B = [bx - bnx * T, bz - bnz * T], C = [0.02, 0.6];
      // 'plain' は帯のない灰色（線路の切り通しの壁）
      writeBandedConcrete(con, [ax, az], [bx, bz], ta, tb, h0, h0, [nx, 0, nz], q.concrete !== 'plain');
      if (P > 0) con.quad([B[0], bt - 0.3, B[1]], [A[0], at - 0.3, A[1]], [A[0], ta, A[1]], [B[0], tb, B[1]], [-nx, 0, -nz], C, C, C, C, CONCRETE_CAP);
      con.quad([ax, ta, az], [A[0], ta, A[1]], [B[0], tb, B[1]], [bx, tb, bz], [0, 1, 0], C, C, C, C, CONCRETE_CAP);
      continue;
    }
    const hq = q.gap ?? h0, dv = (hq - h0) * vs;
    if (q.coping && P > 0 && !stone) {
      sw.quad([ax, hq, az], [bx, hq, bz], [bx, bt, bz], [ax, at, az], [nx, 0, nz], [0, dv], [L * us, dv], [L * us, hb * vs], [0, ha * vs], brick);
      sw.quad([ax, at, az], [bx, bt, bz], [bx, tb, bz], [ax, ta, az], [nx, 0, nz], [0, ha * vs], [L * us, hb * vs], [L * us, (hb + P) * vs], [0, (ha + P) * vs], cap);
    } else sw.quad([ax, hq, az], [bx, hq, bz], [bx, tb, bz], [ax, ta, az], [nx, 0, nz], [uo, vo + dv], [uo + L * us, vo + dv], [uo + L * us, vo + (hb + P) * vs], [uo, vo + (ha + P) * vs], brick);
    // 手すり壁の内側の面と上面（厚さ 0.45 m、レンガの笠）
    const T = 0.45, pax = ax - anx * T, paz = az - anz * T, pbx = bx - bnx * T, pbz = bz - bnz * T;
    if (P > 0) sw.quad([pbx, bt, pbz], [pax, at, paz], [pax, ta, paz], [pbx, tb, pbz], [-nx, 0, -nz], [0, 0], [L * us, 0], [L * us, P * vs], [0, P * vs], cap);
    if (P > 0) sw.quad([ax, ta, az], [pax, ta, paz], [pbx, tb, pbz], [bx, tb, bz], [0, 1, 0], [uo, 0], [uo, T * vs], [uo + L * us, T * vs], [uo + L * us, 0], cap.map((c) => c * (stone ? 0.95 : 0.85)));
    // coping: 手すり壁の上の淡い笠石と、その下（上の段の高さ）の少し出たレンガの帯（写真帖 J08-303・304・425・K08-306〜315:
    // 橋のたもとの大通りの台）。足元の石積みの帯はない
    if (q.coping && P > 0) {
      const O = 0.06, H = 0.13, e = [[ax + anx * O, az + anz * O], [bx + bnx * O, bz + bnz * O], [pbx - bnx * O, pbz - bnz * O], [pax - anx * O, paz - anz * O]], F = FIT_UV;
      const cq = (n, i, j, y0, y1) => w.quad([e[i][0], (i === 0 || i === 3 ? ta : tb) + y0, e[i][1]], [e[j][0], (j === 0 || j === 3 ? ta : tb) + y0, e[j][1]], [e[j][0], (j === 0 || j === 3 ? ta : tb) + y1, e[j][1]], [e[i][0], (i === 0 || i === 3 ? ta : tb) + y1, e[i][1]], n, F, F, F, F, BANK.quayCoping);
      cq([nx, 0, nz], 0, 1, -0.01, H);
      cq([-nx, 0, -nz], 2, 3, -0.01, H);
      w.quad([e[0][0], ta + H, e[0][1]], [e[1][0], tb + H, e[1][1]], [e[2][0], tb + H, e[2][1]], [e[3][0], ta + H, e[3][1]], [0, 1, 0], F, F, F, F, BANK.quayCoping);
    }
    if (q.coping) {
      const O = 0.07, y0 = -0.14, y1 = 0.1, C = brick.map((c) => c * 0.86), x0 = ax + anx * O, z0 = az + anz * O, x1 = bx + bnx * O, z1 = bz + bnz * O;
      if (at + y0 > hq && bt + y0 > hq) {
        w.quad([x0, at + y0, z0], [x1, bt + y0, z1], [x1, bt + y1, z1], [x0, at + y1, z0], [nx, 0, nz], [0, 0], [L / 4, 0], [L / 4, 0.06], [0, 0.06], C);
        w.quad([ax, at + y1, az], [bx, bt + y1, bz], [x1, bt + y1, z1], [x0, at + y1, z0], [0, 1, 0], [0, 0], [L / 4, 0], [L / 4, 0.02], [0, 0.02], brick);
        w.quad([ax, at + y0, az], [bx, bt + y0, bz], [x1, bt + y0, z1], [x0, at + y0, z0], [0, -1, 0], [0, 0], [L / 4, 0], [L / 4, 0.02], [0, 0.02], C);
      }
    }
    if (q.gap != null) continue;
    // 足元の石積みの帯（遊歩道から 1.3 m。写真では淡い石の切石の土台の上にレンガが積まれている）。壁の面より 3 cm 手前
    const sa = Math.min(at, ab + 1.3), sb = Math.min(bt, bb + 1.3), ox = nx * 0.03, oz = nz * 0.03;
    if (!stone && !q.coping && sa > h0 + 0.5 && sb > h0 + 0.5) w.quad([ax + ox, h0, az + oz], [bx + ox, h0, bz + oz], [bx + ox, sb, bz + oz], [ax + ox, sa, az + oz], [nx, 0, nz], [0, 0], [L / 2, 0], [L / 2, (sb - h0) / 2], [0, (sa - h0) / 2], BANK.quayBase);
    // 手すり壁の内側から河岸の車道の縁までの歩道の板（淡い花崗岩。写真: 河岸の上の歩道。壁の裏の 1 マスの斜面と、並木の下の
    // 航空写真の緑を隠す。上の段の地面より 2 cm 下なので、平らな所では地面の下に隠れる）。板の先の縁は 3 m 下まで垂らす
    const cy = (y) => y - 0.02;
    const uax = ax - aex * ka, uaz = az - aez * ka, ubx = bx - bex * kb, ubz = bz - bez * kb;
    if (ka + kb < 0.01) continue; // 焼き込んだ岸壁の線（地面が線の所で切れている）は板が要らない
    walk.quad([pax, cy(at), paz], [uax, cy(at), uaz], [ubx, cy(bt), ubz], [pbx, cy(bt), pbz], [0, 1, 0], [pax / 2.4, paz / 2.4], [uax / 2.4, uaz / 2.4], [ubx / 2.4, ubz / 2.4], [pbx / 2.4, pbz / 2.4], BANK.quayWalk);
    walk.quad([ubx, cy(bt) - 3, ubz], [uax, cy(at) - 3, uaz], [uax, cy(at), uaz], [ubx, cy(bt), ubz], [-nx, 0, -nz], [0, 0], [L / 2.4, 0], [L / 2.4, 1.25], [0, 1.25], BANK.quayWalk);
    if (q.fill) {
      const F = q.fill.map(([x, z]) => [x, cy(at), z]);
      for (let i = 1; i + 1 < F.length; i++) walk.tri(F[0], F[i], F[i + 1], [0, 1, 0], [F[0][0] / 2.4, F[0][2] / 2.4], [F[i][0] / 2.4, F[i][2] / 2.4], [F[i + 1][0] / 2.4, F[i + 1][2] / 2.4], BANK.quayWalk);
    }
  }
  writeQuayFittings(w, list.filter((q) => !q.concrete && !q.coping));
  if (proj) writePlatformPosts(ash, list.filter((q) => q.coping), proj);
  writeWallRailings(w, list.filter((q) => q.railing));
  const g = new THREE.Group();
  g.name = 'quay-walls';
  for (const [writer, mat] of [[w, mats.quai], [walk, mats.quayWalk], [con, mats.concrete || mats.quai], [ash, mats.ashlar || mats.quai]]) {
    if ((writer === con || writer === ash) && writer.empty) continue;
    const m = new THREE.Mesh(writer.toGeometry(), mat);
    m.castShadow = writer !== walk;
    m.receiveShadow = true;
    g.add(m);
  }
  return g;
}

// 台の壁の石の付け柱（幅 1 m、壁から 0.1 m 出て、足元から手すり壁の下の帯まで）と、角の石の柱（0.95 m 角。手すり壁より 0.35 m 高く、
// 笠石が載る）。MANUAL_QUAYS の pilasters・piers（写真帖 J08-303・425）
function writePlatformPosts(w, list, proj) {
  const box = (o, u, n, hw, d0, d1, y0, y1, color) => { // u: 壁に沿う向き、n: 表の向き
    const V = (m, d, y) => [o[0] + u[0] * m + n[0] * d, y, o[1] + u[1] * m + n[1] * d];
    const f = (no, uv, ...p) => w.quad(...p, no, ...p.map(uv), color), s = (v) => (v[0] * u[0] + v[2] * u[1]) / ASHLAR.u, t = (v) => (v[0] * n[0] + v[2] * n[1]) / ASHLAR.u;
    f([n[0], 0, n[1]], (v) => [s(v), v[1] / ASHLAR.v], V(-hw, d1, y0), V(hw, d1, y0), V(hw, d1, y1), V(-hw, d1, y1));
    f([-n[0], 0, -n[1]], (v) => [s(v), v[1] / ASHLAR.v], V(-hw, d0, y0), V(hw, d0, y0), V(hw, d0, y1), V(-hw, d0, y1));
    for (const sg of [-1, 1]) f([u[0] * sg, 0, u[1] * sg], (v) => [t(v), v[1] / ASHLAR.v], V(hw * sg, d0, y0), V(hw * sg, d1, y0), V(hw * sg, d1, y1), V(hw * sg, d0, y1));
    f([0, 1, 0], (v) => [s(v), t(v)], V(-hw, d0, y1), V(hw, d0, y1), V(hw, d1, y1), V(-hw, d1, y1));
  };
  for (const m of MANUAL_QUAYS) {
    for (const [ll, pier] of [...(m.pilasters || []).map((p) => [p, false]), ...(m.piers || []).map((p) => [p, true])]) {
      const [x, z] = proj.project(...ll);
      let best = null;
      for (const q of list) {
        const h = closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz);
        if (h.d2 < (best?.d2 ?? 4)) best = { ...h, q };
      }
      if (!best) continue;
      const { q, t } = best, L = Math.hypot(q.bx - q.ax, q.bz - q.az) || 1, u = [(q.bx - q.ax) / L, (q.bz - q.az) / L], n = [q.nx, q.nz];
      const o = [q.ax + (q.bx - q.ax) * t, q.az + (q.bz - q.az) * t], top = q.at + (q.bt - q.at) * t, bot = q.ab + (q.bb - q.ab) * t - 0.4;
      if (!pier) box(o, u, n, 0.5, 0, 0.1, bot, top - 0.13, STONE_QUAY);
      else {
        box(o, u, n, 0.47, -0.7, 0.25, bot, top + 1.3, STONE_QUAY);
        box(o, u, n, 0.57, -0.8, 0.35, top + 1.3, top + 1.48, STONE_QUAY.map((c) => c * 1.06));
      }
    }
  }
}

// 壁の上の低い縁に立つ鉄の手すり（MANUAL_QUAYS の railing。続く線分をつないで、柱の間隔をそろえる）
const RAIL_LIP = 0.12;
function writeWallRailings(w, list) {
  const key = (x, z) => `${Math.round(x * 100)},${Math.round(z * 100)}`, starts = new Map(list.map((q) => [key(q.ax, q.az), q])), ends = new Set(list.map((q) => key(q.bx, q.bz)));
  for (const first of list) {
    if (ends.has(key(first.ax, first.az))) continue;
    const pts = [[first.ax - first.nx * 0.2, first.az - first.nz * 0.2, first.at + RAIL_LIP]];
    for (let q = first; q; q = starts.get(key(q.bx, q.bz))) pts.push([q.bx - q.nx * 0.2, q.bz - q.nz * 0.2, q.bt + RAIL_LIP]);
    writeEdgeRailing(w, pts, first.railing);
  }
}

// 高い岸壁の金物（利用者の写真 NCM_0109: ドラード河岸の高いレンガの岸壁には、下の遊歩道の上に腕木に吊った鉄の角灯が並び、
// 足元近くに水抜きの小さな穴の列）。壁に沿った座標（壁の向きへの射影）で 24 m ごとに灯り、4.8 m ごとに水抜きを置く
// （短い壁の切れ端が続いても間隔がそろう）。灯りは下の段から 3.6 m 以上の壁だけ
const FIT_UV = [0.5, 0.5]; // 壁のテクスチャの 1 点（模様のない色の面）
const QUAY_IRON = c3('#2b2c2d', 1.16), QUAY_GLASS = c3('#eadcae', 1.16), QUAY_HOLE = c3('#3b3129', 1.16);
function fitBox(w, o, ex, ey, ez, color) {
  const V = (a, b, c) => [o[0] + ex[0] * a + ey[0] * b + ez[0] * c, o[1] + ex[1] * a + ey[1] * b + ez[1] * c, o[2] + ex[2] * a + ey[2] * b + ez[2] * c];
  const N = (v, s) => {
    const l = Math.hypot(...v) || 1;
    return [(v[0] / l) * s, (v[1] / l) * s, (v[2] / l) * s];
  };
  const f = (a, b, c, d, n) => w.quad(a, b, c, d, n, FIT_UV, FIT_UV, FIT_UV, FIT_UV, color);
  f(V(1, -1, -1), V(1, 1, -1), V(1, 1, 1), V(1, -1, 1), N(ex, 1));
  f(V(-1, -1, 1), V(-1, 1, 1), V(-1, 1, -1), V(-1, -1, -1), N(ex, -1));
  f(V(-1, 1, -1), V(-1, 1, 1), V(1, 1, 1), V(1, 1, -1), N(ey, 1));
  f(V(-1, -1, 1), V(-1, -1, -1), V(1, -1, -1), V(1, -1, 1), N(ey, -1));
  f(V(1, -1, 1), V(1, 1, 1), V(-1, 1, 1), V(-1, -1, 1), N(ez, 1));
  f(V(-1, -1, -1), V(-1, 1, -1), V(1, 1, -1), V(1, -1, -1), N(ez, -1));
}
function writeQuayFittings(w, list) {
  for (const q of list) {
    const L = Math.hypot(q.bx - q.ax, q.bz - q.az);
    if (L < 0.5) continue;
    const ux = (q.bx - q.ax) / L, uz = (q.bz - q.az) / L, { nx, nz } = q, s0 = q.ax * ux + q.az * uz;
    const U = (h) => [ux * h, 0, uz * h], Y = (h) => [0, h, 0], N = (h) => [nx * h, 0, nz * h];
    for (const [step, lamp] of [[24, true], [4.8, false]]) {
      for (let k = Math.ceil(s0 / step); k * step < s0 + L; k++) {
        const t = k * step - s0;
        if (t < 0.3 || t > L - 0.3) continue;
        const x = q.ax + ux * t, z = q.az + uz * t, yb = q.ab + ((q.bb - q.ab) * t) / L, yt = q.at + ((q.bt - q.at) * t) / L;
        const at = (o, y) => [x + nx * o, y, z + nz * o];
        if (!lamp) {
          if (yt - yb > 2.4) fitBox(w, at(0.01, yb + 1.7), U(0.08), Y(0.08), N(0.01), QUAY_HOLE);
          continue;
        }
        if (yt - yb < 3.6) continue;
        // 壁の板・腕木・笠・ガラスの角灯・下の受け
        const yl = yb + Math.min(3.4, yt - yb - 0.7);
        fitBox(w, at(0.03, yl + 0.3), U(0.07), Y(0.17), N(0.03), QUAY_IRON);
        fitBox(w, at(0.26, yl + 0.42), U(0.025), Y(0.025), N(0.23), QUAY_IRON);
        fitBox(w, at(0.46, yl + 0.21), U(0.15), Y(0.035), N(0.15), QUAY_IRON);
        fitBox(w, at(0.46, yl + 0.03), U(0.11), Y(0.15), N(0.11), QUAY_GLASS);
        fitBox(w, at(0.46, yl - 0.14), U(0.08), Y(0.025), N(0.08), QUAY_IRON);
        fitBox(w, at(0.46, yl + 0.3), U(0.012), Y(0.06), N(0.012), QUAY_IRON);
      }
    }
  }
}

// 地面の板と水（エリア全体で 1 回だけ作る）。地形があるときは、平らな板の代わりに遠くの地面（読み込んだタイルの中は
// タイルの地面 terrainmesh.js の buildTerrainTile が描く。layout: タイルの並び。far.setTile で印を付ける）
export function buildGroundBase(parsed, rect, mats, terrain = FLAT_TERRAIN, layout = null) {
  const group = new THREE.Group();
  group.name = 'ground';
  const T = terrain || FLAT_TERRAIN;
  let far = null;

  // ---- 地面（水面部分はステンシルで抜く） ----
  // 1 枚の巨大な三角形だと深度の補間の誤差で上に重ねた道路の面が隠れることがあるので、約 250 m ごとに分ける
  if (T.flat) {
    const big = 3000;
    const sw = rect.maxX - rect.minX + big * 2, sh = rect.maxZ - rect.minZ + big * 2;
    const g = new THREE.PlaneGeometry(sw, sh, Math.ceil(sw / 250), Math.ceil(sh / 250));
    g.rotateX(-Math.PI / 2);
    const uv = g.attributes.uv;
    const sx = (rect.maxX - rect.minX + big * 2) / 6, sz = (rect.maxZ - rect.minZ + big * 2) / 6;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * sx, uv.getY(i) * sz);
    const ground = new THREE.Mesh(g, mats.ground);
    ground.position.set((rect.minX + rect.maxX) / 2, 0, (rect.minZ + rect.maxZ) / 2);
    ground.receiveShadow = true;
    ground.renderOrder = ORDER.ground;
    ground.name = 'ground-plane';
    group.add(ground);
  }
  // ---- 水 ----
  const water = parsed.areas.filter((a) => a.type === 'water');
  const waterGrid = new Grid(50);
  water.forEach((a, i) => waterGrid.insertBounds(a.bounds.minX, a.bounds.minZ, a.bounds.maxX, a.bounds.maxZ, i));
  const inWater = (x, z) => {
    let hit = false;
    waterGrid.queryPoint(x, z, 0, (i) => {
      if (!hit && pointInPolygon(x, z, water[i])) hit = true;
    });
    return hit;
  };
  const waterDepthAt = (x, z) => {
    let d = 0;
    waterGrid.queryPoint(x, z, 0, (i) => {
      if (water[i].depth > d && pointInPolygon(x, z, water[i])) d = water[i].depth;
    });
    return d;
  };
  // 地形の手直し（エリアで 1 回だけ。地面・道路・橋を作る前に）: 車道の縦断面でならし、旧市街のまわりの岸壁を段差に戻す
  if (!T.flat && !T.conditioned) {
    T.conditioned = true;
    T.passages = parsed.proj && T.quayLines ? projectUnderpasses(parsed.proj) : []; // 大通りの台の下のトンネル（下の道の面は T.under）
    T.levelOverride = parsed.proj ? brienneLevel(water, parsed.proj, T.datum) : null;
    // メトロの出入口: 地形モデルに写った吹き抜けの穴を周りの高さで埋める（穴は下でステンシルにして、中に階段を作る）
    // 狭い通りの車道の中に落ちたメトロの階段は捨てる（LiDAR の穴の見誤り。利用者の写真 NCM_0095: Rue Bertrand de l'Isle の車道の
    // 真ん中に階段ができていた）。駐車場の坂は車道から下りるので残す。広い通り・並木道は真ん中の遊歩道に出入口があるので見ない
    const carSegs = [];
    for (const r of parsed.roads) {
      if (!CAR_ROADS.has(r.type) || r.bridge || r.tunnel || r.width > 5) continue;
      for (let i = 0; i + 1 < r.pts.length; i++) carSegs.push([...r.pts[i], ...r.pts[i + 1], r.width / 2]);
    }
    const inCarriageway = (x, z) => carSegs.some(([ax, az, bx, bz, h]) => x > Math.min(ax, bx) - h && x < Math.max(ax, bx) + h && z > Math.min(az, bz) - h && z < Math.max(az, bz) + h && closestOnSegment(x, z, ax, az, bx, bz).d2 < h * h);
    // 代わりの出入口（data/metro.js の placeEntrance）は、メトロのゲーム（T.metroWalk）で本物の出入口が残らない駅にだけ使う
    // OpenStreetMap の階段から作った出入口（e.src。メトロのゲーム）は車道の判定をしない（LiDAR の見誤りではない）
    T.metro = chooseEntrances(projectEntrances(T.metroRaw, T.proj).filter((e) => !inWater(e.x, e.z) && !(e.kind === 'metro' && !e.src && inCarriageway(e.x, e.z))), !!T.metroWalk);
    T.metroPrepare?.(T.metro); // メトロのゲーム: ホームが浅い駅の出入口を長くする・反対側に足す
    orientRamps(T.metro, parsed.roads);
    // 工事中に測った所などの細かいでこぼこをならす（terraincond.js の SMOOTH_ZONES。出入口の穴は中央値でほぼ消え、残りは下で埋める）
    if (parsed.proj) smoothZones(T, SMOOTH_ZONES, parsed.proj);
    // OpenStreetMap の出入口に替えた駅の LiDAR の吹き抜け（metro.js の mergeOsmBouches の kind: 'fill'）は、地形の穴を埋めるだけ
    const fills = projectEntrances((T.metroRaw || []).filter((e) => e.kind === 'fill').map((e) => ({ ...e, kind: 'metro' })), T.proj);
    fillMetroPits(T, T.metro.concat(fills));
    T.metroAdjust?.(T.metro); // メトロのゲーム: 出入口の階段の深さを駅の改札階にそろえる
    // 写真で決めた盛り土（early。Pont Saint-Pierre の取り付けの高架）: 道路をならす前に埋める（道の縦断面が地形モデルの穴を
    // なぞらない・橋の端を盛り上げない）。壁の段は下の setCliffs の前にもう一度書き直す
    const early = T.quayLines && parsed.proj ? manualChains(parsed.proj).filter((c) => c.spec.early) : [];
    if (early.length) flattenManualQuays(T, early, inWater);
    // ブリエンヌ運河の岸は草の土手（利用者の写真 NCM_0186）。地形の段を岸壁にしない
    const brienne = parsed.proj ? BRIENNE.line.map((ll) => parsed.proj.project(...ll)) : [];
    const inBasin0 = parsed.proj ? lockBasinTest(parsed.proj) : () => false; // 船だまりの岸壁は lockBasinWalls
    const onBrienne = (x, z) => brienne.some((p, i) => i + 1 < brienne.length && closestOnSegment(x, z, ...p, ...brienne[i + 1]).d2 < 25 * 25);
    // 焼き込んだ岸壁・擁壁の線（下の setCliffs と同じ線。道が横切る所は切れている）を越えて、道の高さを地面に広げない
    let barrier = [];
    // ガロンヌ川の堤（dykes.js）。地形モデルからなぞった壁の線は、堤の上では使わない
    T.dykes = parsed.proj ? clipDykes(projectDykes(parsed.proj, T.datum), rect) : [];
    const onDyke = dykeTest(T.dykes);
    if (T.quayLines && parsed.proj) {
      const photo0 = manualChains(parsed.proj);
      barrier = quaySegments(quayChains(T.quayLines, parsed.proj), parsed.roads, { skip: (x, z) => onBrienne(x, z) || inBasin0(x, z) || onDyke(x, z) || nearManualQuay(photo0, x, z) })
        .concat(quaySegments(photo0, parsed.roads));
    }
    // 鉄道の擁壁と橋（railbridges.js）: 5 m の格子でなまった壁の両側を先に本当の高さへ戻し（道の縦断面が壁の下の段をなぞらない・
    // 橋の端を盛り上げない）、道の高さは壁を越えず、線路の上にも広げない（hold）
    // トンネルの上の台の中（地形モデルの溝の縁をなぞった壁）には立てない
    const platforms = early.filter((c) => c.spec.mouths);
    const rail = parsed.proj ? prepareRail(T.railRaw, parsed.proj, parsed.roads, parsed.rails, { avoid: barrier, skip: (x, z) => nearManualQuay(platforms, x, z) }) : null, hold = rail ? railHold(T, parsed.rails) : null;
    T.rail = rail;
    if (rail) T.setCliffs(rail.segs);
    // 橋の端の地面を測った橋面の高さに（bridges.js。地形より橋面を信じる）。写真で決めた盛り土の端は除く
    const mounds = raiseBridgeEnds(T, parsed.roads, parsed.proj, { skip: early.length ? (x, z) => nearManualQuay(early, x, z) : null, hold });
    conditionRoads(T, parsed.roads, inWater, { barrier: rail ? barrier.concat(rail.segs) : barrier, hold });
    // 盛り上げた橋の端（raiseBridgeEnds）の縁を岸壁にしたもののうち、橋の下を横切る壁は作らない（橋の上の当たり判定になる）
    const bridgeWays = mounds.length ? parsed.roads.filter((r) => r.bridge && r.pts.length >= 2) : [];
    const underRaisedEnd = (x, z) => mounds.some((m) => Math.hypot(x - m.x, z - m.z) < 24)
      && bridgeWays.some((r) => r.pts.some((p, i) => i + 1 < r.pts.length && closestOnSegment(x, z, ...p, ...r.pts[i + 1]).d2 < (r.width / 2 + 3) ** 2));
    if (T.quayLines && parsed.proj) {
      // 事前取得で 0.5 m の地形モデルから見つけた岸壁の線（data/quaybake.js）: 地面を線の所で上の段と下の段に切り（terrain.js の
      // setCliffs）、その線にまっすぐな壁を立てる。手で決めた岸壁（船だまり・Port Saint-Pierre）の近くとブリエンヌ運河の岸は除く
      const basin = lockBasinWalls(T, water, parsed.proj, inWater);
      const fixedQ = fixedQuayWalls(T, parsed.proj, inWater);
      const manual = basin.concat(fixedQ);
      // 写真で決めた岸壁（ドラード河岸）: まわりの地形を写真どおりに書き直し、地形モデルからなぞった線はそこでは使わない
      const photo = manualChains(parsed.proj);
      fillManualHeights(T, photo);
      flattenManualQuays(T, photo, inWater, (k) => !(T.roadW && T.roadW[k] > 0.99));
      const skip = (x, z) => onBrienne(x, z) || inBasin0(x, z) || onDyke(x, z) || nearManualQuay(photo, x, z) || manual.some((q) => closestOnSegment(x, z, q.ax, q.az, q.bx, q.bz).d2 < 100);
      const tin = T.dykes.length ? dykeTin(T.dykes) : null; // 堤の斜面と天端の面（格子ではなまる）
      const segs = linkQuayEnds(quaySegments(quayChains(T.quayLines, parsed.proj), parsed.roads, { skip }).concat(quaySegments(photo, parsed.roads)), parsed.roads).concat(rail ? rail.segs : [], tin ? tin.walls : []);
      if (tin) T.setTin(tin.tris, tin.soft, tin.inner);
      T.setCliffs(segs);
      if (!T.quayMask) T.quayMask = new Uint8Array(T.near.cols * T.near.rows);
      for (const k of T.cliffLevels.keys()) T.quayMask[k] = 1; // despike が段の縁の点を「とげ」として戻さないように
      for (const k of T.tinNodes()) T.quayMask[k] = 1;
      // 壁の上端・下端は、切れた地面の両側の高さ（端へ向けてすぼむ）。壁の上の歩道の板は要らない（wa = wb = 0）
      T.solveCliffs();
      const cliffs = segs.map((q) => ({
        ax: q.ax, az: q.az, bx: q.bx, bz: q.bz, nx: q.nx, nz: q.nz, wa: 0, wb: 0, cliff: true, wet: q.wet, stone: q.stone, concrete: q.concrete, setts: q.plain, noParapet: q.noParapet, deck: q.deck, rail: q.rail, gap: q.gap, railing: q.railing, coping: q.coping,
        at: T.wallEnd(q, 0, -1), ab: T.wallEnd(q, 0, 1), bt: T.wallEnd(q, 1, -1), bb: T.wallEnd(q, 1, 1),
      }));
      T.pieces = null; // 下で格子を書き直してから決め直す
      T.setQuayWalls(cliffs.filter((q) => !q.rail).concat(manual));
      if (rail) finishRail(rail, cliffs.filter((q) => q.rail)); // 鉄道の擁壁は railbridges.js が描く
    } else {
      const quays = sharpenQuays(T, parsed.proj ? parsed.proj.project(...QUAY_LATLON) : [-250, 0], QUAY_RADIUS + 150, { inWater, paths: parsed.roads })
        .filter((q) => !onBrienne((q.ax + q.bx) / 2, (q.az + q.bz) / 2) && !inBasin0((q.ax + q.bx) / 2, (q.az + q.bz) / 2) && !underRaisedEnd((q.ax + q.bx) / 2, (q.az + q.bz) / 2));
      const basin = parsed.proj ? lockBasinWalls(T, water, parsed.proj, inWater) : [];
      const fixedQ = parsed.proj ? fixedQuayWalls(T, parsed.proj, inWater) : [];
      T.setQuayWalls(parsed.proj ? quays.concat(quayLinks(quays, parsed.proj), basin, fixedQ) : quays);
      if (rail) finishRail(rail, rail.segs);
    }
    despike(T);
    conditionUnderpasses(T, parsed.roads, inWater, { skip: rail ? nearRailWall(rail) : null }); // 高架の下の擁壁の足元を道の高さに（bridges.js）
    // 水の中の、岸から延ばした地面の尾根（水面に芝の細い三角形が見えた）を水面のすぐ上まで下げる。噴水の水盤は小さいので触らない
    sinkRiverBeds(T, water.filter((a) => a.kind !== 'fountain'));
    T.solveCliffs(); // 崖の通るマスの地面（区画ごとの高さ）を、直し終わった格子から決める
  }
  if (!T.flat) {
    setupDecks(T, parsed.roads, parsed.proj || T.proj, waterDepthAt, parsed.rails); // 橋の縦断面・橋面のつぎ目
    wallsUnderDecks(T); // 橋面の下に隠れる岸壁・擁壁の手すり壁を外す
    if (T.rail) finishRail(T.rail, T.rail.walls); // 擁壁の上の柵も、橋の口を横切らないように決め直す
  }
  if (!T.flat && T.quayWalls.length) group.add(buildQuayWalls(T.quayWalls, mats, parsed.proj));
  if (!T.flat && T.tin && T.dykes?.length) {
    for (const d of T.dykes) d.open = dykeOpenings(d, parsed.roads, parsed.proj);
    T.dykeSegs = dykeSegs(T.dykes, parsed.proj); // 手すり壁と柵の当たり判定
    group.add(buildDykes(T.dykes, mats, parsed.proj));
  }
  if (!T.flat && T.passages?.length) {
    const u = buildUnderpasses(T.passages, parsed.proj, mats);
    T.passageSegs = u.segs; // 外階段の当たり判定
    group.add(u.group);
  }
  if (!T.flat && (T.metro.length || T.voids?.length)) {
    // メトロの出入口の吹き抜け: 水と同じステンシルの穴（地面のあとに深度テスト付きで印を付け、その所の深度を一番奥に戻す）
    const hole = new MeshWriter();
    writeEntranceMasks(hole, T.metro.concat(T.voids || []), (x, z) => T.h(x, z)); // T.voids: 高架の駅の建物の中（メトロのゲーム）
    const geo = hole.toGeometry();
    const m = new THREE.Mesh(geo, mats.waterMask);
    m.renderOrder = TERRAIN_ORDER.mask;
    m.name = 'metro-mask';
    const r = new THREE.Mesh(geo, mats.terrain.maskReset);
    r.renderOrder = TERRAIN_ORDER.maskReset;
    r.name = 'metro-mask-reset';
    group.add(m, r, buildMetroEntrances(T.metro, mats.metro, { open: !!T.metroWalk })); // メトロのゲームでは下の扉を開けて地下の通路へ
  }
  // 運河の水面より低い掘割りの道と水のあいだの壁（floodwalls.js）
  const floods = T.flat || !parsed.proj ? [] : findFloodWalls(T, water, parsed.roads, waterDepthAt, { fences: projectTrenchFences(parsed.proj) });
  const onFlood = onFloodWall(floods);
  T.floodSegs = floodSegments(floods);
  if (floods.length) group.add(buildFloodWalls(floods, mats));
  const bankTrees = []; // 街の外れの土手に植える木 { x, z, y, h, r }
  const shoreEdges = []; // 自然の川岸の辺（川岸の茂み: riverbank.js）
  {
    // 地形があるとき: 水面は本当の水面の高さ（堰・閘門の段差の所だけ細かく分ける）。岸は、相対の高さ（陸 0、水面 −d）を
    // 本当の岸の高さ（地面）から水面までに引き延ばす（水面より下はそのまま）
    let cur = null;
    const bankY = (x, y, z) => {
      const d = cur.depth, wl = T.waterLevel(x, z, cur), ht = Math.max(T.h(x, z), wl + 0.3);
      return y >= -d ? wl + ((y + d) * (ht - wl)) / d : wl + (y + d);
    };
    const tf = !T.flat;
    const bankOpts = tf ? { map: bankY, maxEdge: 8 } : {};
    // 水の穴の形: 地面（川の上は岸から延ばしたなめらかな面）から少し浮かせた面。多角形を 15 m の升目で切って（gridpoly.js）、
    // 地面が面より上に出る所（岸・堰の近く）だけ、辺 MASK_MIN まで細かく分ける。浮かせる高さは岸の線で MASK_EDGE、岸から 4 m で
    // 0.5 m（岸の線で 0.5 m 浮かせると、低い目の高さから見て面の下をくぐり、水際の地面が見えたまま土手が隠れた。向こう岸では
    // 岸の道が消えた）
    const rings = tf ? new Grid(8) : null, ringSegs = [];
    if (tf) for (const a of water) for (const r of [a.outer, ...a.holes]) for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      rings.insertSegment(r[j][0], r[j][1], r[i][0], r[i][1], ringSegs.length);
      ringSegs.push([r[j][0], r[j][1], r[i][0], r[i][1]]);
    }
    // 穴の面の高さ。y = -1 は岸の線に立てる縁の下の端（水際を低い目の高さから見ても、面の下をくぐらない）
    const maskY = (x, y, z) => {
      if (y < -0.5) return T.h(x, z) - 0.4;
      let d2 = 16;
      rings.queryPoint(x, z, 4, (i) => {
        const g = ringSegs[i], c = closestOnSegment(x, z, g[0], g[1], g[2], g[3]);
        if (c.d2 < d2) d2 = c.d2;
      });
      return T.h(x, z) + MASK_EDGE + ((0.5 - MASK_EDGE) * Math.sqrt(d2)) / 4;
    };
    const above = (x, z, y) => T.h(x, z) + 0.03 > y; // 地面が穴の面より上に出る
    const mask = new MeshWriter(tf ? {
      map: maskY, maxEdge: MASK_MIN,
      edge: (p, q) => {
        const yp = maskY(p[0], 0, p[2]), yq = maskY(q[0], 0, q[2]), n = Math.max(2, Math.ceil(Math.hypot(q[0] - p[0], q[2] - p[2]) / 1.6));
        for (let k = 1; k < n; k++) if (above(p[0] + ((q[0] - p[0]) * k) / n, p[2] + ((q[2] - p[2]) * k) / n, yp + ((yq - yp) * k) / n)) return true;
        return false;
      },
      face: (A, B, C) => {
        if (Math.abs((B[0] - A[0]) * (C[2] - A[2]) - (B[2] - A[2]) * (C[0] - A[0])) < 2 * MASK_MIN * MASK_MIN) return false;
        const ya = maskY(A[0], 0, A[2]), yb = maskY(B[0], 0, B[2]), yc = maskY(C[0], 0, C[2]);
        return MASK_SAMPLES.some(([u, v]) => above(A[0] * (1 - u - v) + B[0] * u + C[0] * v, A[2] * (1 - u - v) + B[2] * u + C[2] * v, ya * (1 - u - v) + yb * u + yc * v));
      },
    } : {});
    const surface = new MeshWriter(tf ? {
      // 60 m の升目で切り、堰・閘門の段差の所だけ細かく分ける（下流の流れる区間のゆるい傾きは三角形の平面のままでよい）
      map: (x, y, z) => T.waterLevel(x, z, cur), maxEdge: 6,
      edge: (p, q) => {
        const a = T.waterLevel(p[0], p[2], cur), b = T.waterLevel(q[0], q[2], cur);
        if (Math.abs(a - b) > 0.5) return true;
        for (let k = 1; k < 8; k++) if (Math.abs(T.waterLevel(p[0] + ((q[0] - p[0]) * k) / 8, p[2] + ((q[2] - p[2]) * k) / 8, cur) - a - ((b - a) * k) / 8) > 0.15) return true;
        return false;
      },
    } : {});
    // 1 つの水域の穴の面と、岸の線に立てる縁（陸の側から見える向き）、水面
    const writeWater = (a) => {
      const color = WATER_COLOR[a.kind] || WATER_COLOR.canal, uv = [0, 0];
      if (!tf) {
        writeFlatPolygon(mask, a.outer, a.holes, 0, 10);
        writeFlatPolygon(surface, a.outer, a.holes, -a.depth, WATER_TILE, color);
        return;
      }
      for (const g of gridPieces(a.outer, a.holes, 15)) {
        writeFlatPolygon(mask, g.outer, g.holes, 0, 10);
        for (const r of [g.outer, ...g.holes]) for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
          const p = r[j], q = r[i], L = Math.hypot(q[0] - p[0], q[1] - p[1]);
          if (L < 1e-3 || p[0] === q[0] || p[1] === q[1]) continue; // 升目の境
          mask.quad([p[0], -1, p[1]], [q[0], -1, q[1]], [q[0], 0, q[1]], [p[0], 0, p[1]], [(q[1] - p[1]) / L, 0, -(q[0] - p[0]) / L], uv, uv, uv, uv);
        }
      }
      for (const g of gridPieces(a.outer, a.holes, 60)) writeFlatPolygon(surface, g.outer, g.holes, -a.depth, WATER_TILE, color);
    };
    const walls = new MeshWriter(bankOpts);
    const stoneWalls = new MeshWriter(bankOpts);
    const bank = new MeshWriter(bankOpts);
    const quayCentre = parsed.proj ? parsed.proj.project(...QUAY_LATLON) : [-250, 0];
    const ports = parsed.proj ? CANAL_PORTS.map((pt) => ({ ...pt, c: parsed.proj.project(...pt.latlon) })) : [];
    const inPort = (x, z) => ports.some((pt) => Math.abs(x - pt.c[0]) < pt.hx && Math.abs(z - pt.c[1]) < pt.hz);
    const rails = new MeshWriter(bankOpts);
    const brienne = parsed.proj ? BRIENNE.line.map((ll) => parsed.proj.project(...ll)) : null;
    const inBrienne = (x, z) => brienne && brienne.some((p, i) => i + 1 < brienne.length && closestOnSegment(x, z, ...p, ...brienne[i + 1]).d2 < BRIENNE.reach ** 2);
    const jg = parsed.proj ? parsed.proj.project(...JGARDEN_POND) : null;
    const inJGarden = (x, z) => jg && Math.hypot(x - jg[0], z - jg[1]) < 45;
    // 閘門の閘室（monuments.js の writeLock が石の壁を作る）の岸には土手を作らない
    const locks = parsed.proj ? LOCKS.map((l) => ({ l, f: lockFrame(parsed.proj.project(...l.a), parsed.proj.project(...l.b)) })) : [];
    const inLockBasin = parsed.proj ? lockBasinTest(parsed.proj) : () => false;
    const inLock = (x, z) => locks.some(({ l, f }) => {
      const [u, v] = f.uv(x, z);
      return u > l.from - 2 && u < f.L + 2 && Math.abs(v) < l.width / 2 + 4;
    });
    const edge = new MeshWriter(bankOpts);
    const onRectEdge = (p, q) => {
      const e = 0.01;
      return (Math.abs(p[0] - rect.minX) < e && Math.abs(q[0] - rect.minX) < e) ||
        (Math.abs(p[0] - rect.maxX) < e && Math.abs(q[0] - rect.maxX) < e) ||
        (Math.abs(p[1] - rect.minZ) < e && Math.abs(q[1] - rect.minZ) < e) ||
        (Math.abs(p[1] - rect.maxZ) < e && Math.abs(q[1] - rect.maxZ) < e);
    };
    const quaiColor = (a) => (a.kind === 'river' ? c3('#b47c64') : c3('#b3aa9a'));
    // 運河の岸は橋の近くだけ垂直の石の壁にする
    const bridgeGrid = new Grid(40);
    const bridgeSegs = [];
    for (const r of parsed.roads) {
      if (!r.bridge || r.tunnel) continue;
      for (let i = 0; i + 1 < r.pts.length; i++) {
        bridgeGrid.insertSegment(r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1], bridgeSegs.length);
        bridgeSegs.push([r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1], r.width / 2]);
      }
    }
    const nearBridge = (x, z, d) => {
      let hit = false;
      bridgeGrid.queryPoint(x, z, d + 10, (i) => {
        const [ax, az, bx, bz, h] = bridgeSegs[i];
        if (!hit && closestOnSegment(x, z, ax, az, bx, bz).d2 < (d + h) ** 2) hit = true;
      });
      return hit;
    };
    // 堤の川の側（足元の道から先）は、岸壁ではなく木の茂る低い自然の岸
    const dykeNear = T.dykes?.length ? dykeLocator(T.dykes, 110) : () => null;
    const belowDyke = (x, z) => {
      const m = dykeNear(x, z);
      return !!m && m.d < -m.run && m.out < 25;
    };
    // Pont Neuf より上流（航空写真: Prairie des Filtres・ラミエ島の西岸・右岸の Halage の堰の下）で、陸の側 45 m に岸壁のない岸も
    // 自然の岸（旧市街のまわりの円の中なので、レンガの岸壁の細い線が引かれていた）
    const upstream = parsed.proj ? parsed.proj.project(NATURAL_SOUTH, QUAY_LATLON[1])[1] : Infinity;
    const wildSide = (x, z, nx, nz) => z > upstream && ![T.quayBelow?.(x - nx * 1.5, z - nz * 1.5, 45), T.quayBelow?.(x + nx * 0.8, z + nz * 0.8, 4)].some((q) => q && q.drop > 1.5);
    // 辺ごとの岸の形
    const profileOf = (a, mx, mz, chunk, isHole, nx, nz) => {
      // 中州（穴）の岸は草の土手
      // 橋の下とその両脇（橋の端から 9 m）は、土手ではなく垂直の石の橋台（端のアーチが土手に埋まらないように）
      if (a.kind === 'river' && a.depth >= 9) {
        const low = belowDyke(mx, mz);
        if (!isHole && !low && Math.hypot(mx - quayCentre[0], mz - quayCentre[1]) < QUAY_RADIUS && !wildSide(mx, mz, nx, nz)) return 'quay';
        return !low && nearBridge(mx, mz, 9) ? 'wall' : 'natural';
      }
      // 日本庭園の池は芝と石の自然な岸（利用者の写真 NCM_0122）
      if (a.kind === 'pond' && inJGarden(mx, mz)) return 'slope';
      if (a.kind === 'canal') {
        if (onFlood(mx, mz)) return null; // 掘割りの道との間の壁（floodwalls.js）
        if (inLock(mx, mz) || inLockBasin(mx, mz)) return null; // 閘室と船だまりの岸は monuments.js・岸壁（lockBasinWalls）
        if (a.tags.water !== 'canal' || nearBridge(mx, mz, 14) || inPort(mx, mz)) return 'wall';
        if (inBrienne(mx, mz)) return 'slope';
        // 岸の形は 500 m ほどの区間ごとに（両岸で別々に決まる）
        return hash01(((a.id | 0) * 131 + chunk) | 0, 7) < 0.45 ? 'slope' : 'step';
      }
      return 'old';
    };
    // stepOnly: 橋の下を埋めたパッチ（陸との岸は作らず、隣の浅い水との段差の壁だけ）
    const writeQuai = (ring0, isHole, a, stepOnly = false) => {
      const ring = subdivideRing(ring0, tf ? 7 : 10);
      const s = signedArea(ring) > 0 ? 1 : -1;
      const d = a.depth, n = ring.length;
      // 辺ごとの水側の向き（外周なら内向き、島（穴）なら外向き）と、頂点ごとの斜めの向き（隣の辺の向きの平均）
      const nrm = [];
      for (let i = 0; i < n; i++) {
        const p = ring[i], q = ring[(i + 1) % n];
        const L = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
        const ox = ((q[1] - p[1]) / L) * s, oz = (-(q[0] - p[0]) / L) * s; // リング自身の外向き
        nrm.push(isHole ? [ox, oz] : [-ox, -oz]);
      }
      const miter = nrm.map((b, i) => {
        const a2 = nrm[(i + n - 1) % n];
        let mx = a2[0] + b[0], mz = a2[1] + b[1];
        const ml = Math.hypot(mx, mz);
        if (ml < 1e-6) return b;
        mx /= ml;
        mz /= ml;
        const k = 1 / Math.max(0.77, mx * b[0] + mz * b[1]); // 尖った角で土手が長く伸びないように 1.3 倍まで
        return [mx * k, mz * k];
      });
      // 1 回目: 辺ごとの岸の形と、街の外れの川岸の土手の幅
      const prof = [], wid = [], nds = [];
      let acc = 0;
      for (let i = 0; i < n; i++) {
        const p = ring[i], q = ring[(i + 1) % n];
        const L = Math.hypot(q[0] - p[0], q[1] - p[1]);
        const [nx, nz] = nrm[i];
        const cx = (p[0] + q[0]) / 2, cz = (p[1] + q[1]) / 2;
        const nd = waterDepthAt(cx - nx * 0.6, cz - nz * 0.6); // 岸の向こう側の水の深さ（陸なら 0）
        let kind = null;
        // 範囲の端・ごく短い辺・隣が同じ深さ以上の水（ポリゴンの継ぎ目）の辺には岸を作らない。隣が浅い水なら段差の壁
        if (!onRectEdge(p, q) && L >= 0.05 && nd < d - 0.01) {
          if (nd > 0) kind = 'drop';
          else if (!stepOnly) kind = profileOf(a, cx, cz, Math.floor(acc / 500), isHole, nx, nz);
        } else if (stepOnly && L >= 0.05 && nd > d + 0.01) {
          kind = 'rise'; // 運河の口のパッチの、深い川に面した縁: 川の水面まで下りる外向きの壁
        }
        let W = 16;
        if (kind === 'natural') {
          if (tf && a.kind === 'river') shoreEdges.push([p[0], p[1], q[0], q[1], nx, nz]);
          // 向こう岸（または中州）までの距離の 4 割まで（狭い流れで両岸の土手がぶつからないように）
          for (let t = 4; t <= 40; t += 4) {
            if (!inWater(cx + nx * t, cz + nz * t)) {
              W = Math.max(5, Math.min(16, 0.42 * t));
              break;
            }
          }
          // 水面からの高さの低い岸は細く（高さ 1.5 m の岸が、水の中へ 16 m 伸びる平らな芝の帯になっていた）
          if (tf) W = Math.min(W, Math.max(2.5, 1.6 * (T.h(cx, cz) - T.waterLevel(cx, cz, a)) + 1));
        }
        prof.push(kind);
        wid.push(W);
        nds.push(nd);
        acc += L;
      }
      const vw = bankVertexWidths(prof, wid);
      // 2 回目: 岸を作る
      acc = 0;
      let nextPilaster = 8 + hash01(a.id | 0, 3) * 20, nextTree = hash01(a.id | 0, 4) * 8;
      for (let i = 0; i < n; i++) {
        const p = ring[i], q = ring[(i + 1) % n];
        const dx = q[0] - p[0], dz = q[1] - p[1];
        const L = Math.hypot(dx, dz);
        const [nx, nz] = nrm[i];
        const kind = prof[i];
        if (!kind) {
          acc += L;
          continue;
        }
        const mp = miter[i], mq = miter[(i + 1) % n];
        const u0 = acc / 4, u1 = (acc + L) / 4;
        const at = (v, m, off, y) => [v[0] + m[0] * off, y, v[1] + m[1] * off];
        // 縦の帯（off: 岸からの水側への距離、y の関数）
        const band = (w, y0, y1, off0, off1, col, stone, nn = [nx, 0, nz]) => {
          const ku = stone ? 2 : 1, kv = stone ? 5 : 1;
          w.quad(at(p, mp, off0, y0), at(q, mq, off0, y0), at(q, mq, off1, y1), at(p, mp, off1, y1), nn,
            [u0 / ku, y0 / 4 / kv], [u1 / ku, y0 / 4 / kv], [u1 / ku, y1 / 4 / kv], [u0 / ku, y1 / 4 / kv], col);
        };
        // 水平の帯（y の高さで off0〜off1）
        const flat = (w, y, off0, off1, col, up = true) => w.quad(at(p, mp, off0, y), at(q, mq, off0, y), at(q, mq, off1, y), at(p, mp, off1, y), [0, up ? 1 : -1, 0],
          [u0, off0 / 4], [u1, off0 / 4], [u1, off1 / 4], [u0, off1 / 4], col);
        // 斜面（草の土手）。uv は地面と同じく真上から
        // （offQ0/offQ1: q の側の距離が違うとき）
        const slope = (y0, y1, off0, off1, col, offQ0 = off0, offQ1 = off1) => {
          const a0 = at(p, mp, off0, y0), b0 = at(q, mq, offQ0, y0), b1 = at(q, mq, offQ1, y1), a1 = at(p, mp, off1, y1);
          const h = y0 - y1, w2 = (off1 - off0 + offQ1 - offQ0) / 2, hl = Math.hypot(h, w2) || 1;
          const uv = (v) => [v[0] / 6, -v[2] / 6];
          // 頂点ごとに明るさと色味を少しゆらす（位置から決めるので、隣の辺と共有する頂点は同じ色）
          const tint = (v) => {
            const hs = (Math.round(v[0] * 4) * 73856093) ^ (Math.round(v[2] * 4) * 19349663);
            const k = 0.86 + hash01(hs | 0, 11) * 0.26, g = 0.94 + hash01(hs | 0, 12) * 0.12;
            return [col[0] * k, col[1] * k * g, col[2] * k];
          };
          bank.quad(a0, b0, b1, a1, [(nx * h) / hl, w2 / hl, (nz * h) / hl], uv(a0), uv(b0), uv(b1), uv(a1), [tint(a0), tint(b0), tint(b1), tint(a1)]);
        };
        let edge0 = 0, edge1 = null; // 水面の陰を始める岸からの距離（edge1: q の側が違うとき）
        if (kind === 'quay') {
          // レンガの高い岸壁（少し傾いて立つ）: 明るい石の根石、レンガ、石の笠石（8 cm 張り出す）、30〜40 m ごとの付け柱
          const H = d + 0.6, BAT = 0.35;
          const off = (y) => (BAT * -y) / H;
          const k = 0.94 + hash01(((a.id | 0) * 977 + Math.floor(acc / 40)) | 0, 5) * 0.1;
          const t = hash01(((a.id | 0) * 613 + Math.floor(acc / 90)) | 0, 9);
          const brick = BANK.brickA.map((c, j) => (c * (1 - t) + BANK.brickB[j] * t) * k);
          const lean = [nx, BAT / H, nz];
          band(walls, -H, -d + 1.1, off(-H), off(-d + 1.1), BANK.quayBase, true, lean);
          band(walls, -d + 1.1, -0.5, off(-d + 1.1), off(-0.5), brick, false, lean);
          band(walls, -0.5, 0, off(-0.5) + 0.08, 0.08, BANK.quayCoping, true);
          flat(walls, -0.5, off(-0.5), off(-0.5) + 0.08, BANK.quayCoping, false);
          flat(walls, 0, 0, 0.08, BANK.quayCoping);
          // 付け柱（幅 1.4 m、22 cm 張り出す）
          const ex = dx / (L || 1), ez = dz / (L || 1);
          while (nextPilaster < acc + L - 0.7) {
            if (nextPilaster < acc + 0.7) nextPilaster = acc + 0.7;
            if (nextPilaster > acc + L - 0.7) break;
            const tc = nextPilaster - acc;
            const c = [p[0] + ex * tc, p[1] + ez * tc];
            const y0 = -d + 1.1, y1 = -0.5;
            const P = (side, y, extra) => [c[0] + ex * side * 0.7 + nx * (off(y) + extra), y, c[1] + ez * side * 0.7 + nz * (off(y) + extra)];
            const pc = brick.map((v) => v * 1.06);
            walls.quad(P(-1, y0, 0.22), P(1, y0, 0.22), P(1, y1, 0.22), P(-1, y1, 0.22), lean, [0, y0 / 4], [0.35, y0 / 4], [0.35, y1 / 4], [0, y1 / 4], pc);
            for (const side of [-1, 1]) {
              walls.quad(P(side, y0, 0), P(side, y0, 0.22), P(side, y1, 0.22), P(side, y1, 0), [ex * side, 0, ez * side], [0, y0 / 4], [0.05, y0 / 4], [0.05, y1 / 4], [0, y1 / 4], pc);
            }
            nextPilaster += 36;
          }
          edge0 = off(-d);
        } else if (kind === 'natural') {
          // 街の外れの川岸: 幅 5〜16 m の草の斜面の土手（途中に小段、水際は土のゆるい斜面）。幅は頂点ごと
          const Wp = vw[i], Wq = vw[(i + 1) % n], last = NATURAL.length - 2;
          for (let k = 0; k <= last; k++) {
            const [f0, g0] = NATURAL[k], [f1, g1] = NATURAL[k + 1];
            slope(naturalY(g0, d), naturalY(g1, d), f0 * Wp, f1 * Wp, k === last ? BANK.earth : k === last - 1 ? BANK.grassLow : BANK.grass, f0 * Wq, f1 * Wq);
          }
          // 水面の陰は、頂点ごとの土手の幅から（隣の辺の陰と頂点でつながるように）
          const toe = 0.75 + (0.25 * 0.18 * d) / (0.18 * d + 0.3);
          edge0 = Wp * toe;
          edge1 = Wq * toe;
          // 土手の上の斜面と小段に、川辺の木（位置から決める。橋のそばには植えない）
          while (nextTree < acc + L) {
            const t = (nextTree - acc) / (L || 1);
            const x0 = p[0] + dx * t, z0 = p[1] + dz * t;
            const hs = ((Math.round(x0) * 73856093) ^ (Math.round(z0) * 19349663)) | 0;
            const f = 0.06 + hash01(hs, 2) * 0.36, Wt = Wp + (Wq - Wp) * t;
            const x = x0 + nx * f * Wt, z = z0 + nz * f * Wt;
            if (hash01(hs, 1) < 0.62 && Wt >= 6 && !nearBridge(x, z, 8)) {
              bankTrees.push({ x, z, y: tf ? bankY(x, naturalHeight(f, d), z) : naturalHeight(f, d), abs: tf, h: 10 + hash01(hs, 3) * 8, r: 2.8 + hash01(hs, 4) * 2 });
            }
            nextTree += 6 + hash01(hs, 5) * 6;
          }
        } else if (kind === 'slope') {
          // 運河: 水に直接入る草の斜面
          const W = 3.6, yb = -d - 0.25;
          slope(0, yb * 0.6, 0, W * 0.6, BANK.grass);
          slope(yb * 0.6, yb, W * 0.6, W, BANK.earth);
          edge0 = (W * d) / (d + 0.25);
        } else if (kind === 'step') {
          // 運河: 草の土手の下に、石の笠石を載せた高さ約 1 m の低い石積み
          const W1 = 2.0, yS = -(d - 1.0);
          slope(0, yS, 0, W1, BANK.grass);
          flat(stoneWalls, yS, W1, W1 + 0.45, BANK.canalCoping);
          band(stoneWalls, yS - 0.25, yS, W1 + 0.45, W1 + 0.45, BANK.canalCoping, false);
          flat(stoneWalls, yS - 0.25, W1 + 0.4, W1 + 0.45, BANK.canalCoping, false);
          band(stoneWalls, -d - 0.3, yS - 0.25, W1 + 0.4, W1 + 0.4, BANK.canalLow, false);
          edge0 = W1 + 0.4;
        } else if (kind === 'wall') {
          // 運河の橋・閘門の近く: 高さいっぱいの石の壁と笠石
          band(stoneWalls, -d - 0.3, -0.3, 0, 0, BANK.canalStone, false);
          band(stoneWalls, -0.3, 0, 0.06, 0.06, BANK.canalCoping, false);
          flat(stoneWalls, -0.3, 0, 0.06, BANK.canalCoping, false);
          flat(stoneWalls, 0, 0, 0.06, BANK.canalCoping);
          // 港の区間は笠石の上に鉄の手すり（高さ 1 m、上と中の横桟、2 m おきの支柱）。橋の上は橋の欄干
          const mx = (p[0] + q[0]) / 2, mz = (p[1] + q[1]) / 2;
          if (a.kind === 'canal' && inPort(mx, mz) && !nearBridge(mx, mz, 0.5)) {
            const o = 0.12, t = 0.035;
            const bar = (y0, y1, oa, ob, fa = 0, fb = 1) => {
              // 岸に沿った細い角材（fa〜fb の区間、水側からの距離 oa〜ob）
              const A = (f, off, y) => [p[0] + dx * f + mp[0] * off * (1 - f) + mq[0] * off * f, y, p[1] + dz * f + mp[1] * off * (1 - f) + mq[1] * off * f];
              const T = [0, 0];
              rails.quad(A(fa, oa, y0), A(fb, oa, y0), A(fb, oa, y1), A(fa, oa, y1), [nx, 0, nz], T, T, T, T, RAIL_COLOR);
              rails.quad(A(fb, ob, y0), A(fa, ob, y0), A(fa, ob, y1), A(fb, ob, y1), [-nx, 0, -nz], T, T, T, T, RAIL_COLOR);
              rails.quad(A(fa, ob, y1), A(fa, oa, y1), A(fb, oa, y1), A(fb, ob, y1), [0, 1, 0], T, T, T, T, RAIL_COLOR);
            };
            // 上の太い横桟・下の横桟・2 m おきの支柱と、そのあいだの 12 cm おきの細い縦の桟（街路写真帖 K12-171・L12-308）
            bar(0.96, 1.04, o - t, o + t);
            bar(0.1, 0.14, o - t * 0.6, o + t * 0.6);
            for (let s0 = (2 - (acc % 2)) % 2; s0 < L; s0 += 2) {
              const f = s0 / (L || 1), fw = 0.035 / (L || 1);
              bar(0, 1.0, o - t, o + t, Math.max(0, f - fw), Math.min(1, f + fw));
            }
            for (let s0 = (0.12 - (acc % 0.12)) % 0.12; s0 < L; s0 += 0.12) {
              const f = s0 / (L || 1), fw = 0.009 / (L || 1);
              bar(0.14, 0.96, o - 0.009, o + 0.009, Math.max(0, f - fw), Math.min(1, f + fw));
            }
          }
        } else if (kind === 'drop') {
          // 隣の浅い水（支流・運河の口・池）との水面の段差: 隣の水面から下の石の壁（堰のよう）
          band(stoneWalls, -d - 0.6, -nds[i], 0, 0, BANK.drop, false);
        } else if (kind === 'rise') {
          // 橋の下のパッチ（浅い水）から、隣の深い水の底まで下りる壁。深い水の側を向く
          band(stoneWalls, -nds[i] - 0.6, -d, 0, 0, BANK.drop, false, [-nx, 0, -nz]);
          acc += L;
          continue;
        } else {
          band(walls, -d - 0.6, 0, 0, 0, quaiColor(a), false);
        }
        // 岸の際の水面を暗く（幅は川で 7 m、運河・池で 3 m。v = 0 が岸の際）
        const w = a.kind === 'river' ? 7 : 3, yw = -d + 0.01;
        const e1 = edge1 ?? edge0;
        edge.quad(at(p, mp, edge0, yw), at(q, mq, e1, yw), [q[0] + mq[0] * e1 + nx * w, yw, q[1] + mq[1] * e1 + nz * w], [p[0] + mp[0] * edge0 + nx * w, yw, p[1] + mp[1] * edge0 + nz * w], [0, 1, 0],
          [0.5, 0], [0.5, 0], [0.5, 1], [0.5, 1]);
        acc += L;
      }
      // 岸の形が変わる頂点で、土手の斜面の切り口をふさぐ（両面）。川の土手は石の袖壁、運河の土手は土の色
      for (let i = 0; i < n; i++) {
        const k0 = prof[(i + n - 1) % n], k1 = prof[i];
        if (k0 === k1) continue;
        for (const kind of [k0, k1]) {
          const sec = bankSection(kind, d, vw[i]);
          if (!sec) continue;
          const v = ring[i], m = miter[i];
          const tx = -m[1], tz = m[0], tl = Math.hypot(tx, tz) || 1;
          const P = ([o, y]) => [v[0] + m[0] * o, y, v[1] + m[1] * o];
          const wing = kind === 'natural';
          for (let j = 1; j + 1 < sec.length; j++) {
            const T = ([o, y]) => [o / 4, y / 4];
            for (const sg of [1, -1]) {
              if (wing) stoneWalls.tri(P(sec[0]), P(sec[j]), P(sec[j + 1]), [(tx / tl) * sg, 0, (tz / tl) * sg], T(sec[0]), T(sec[j]), T(sec[j + 1]), BANK.drop);
              // 土の色で、法線を少し上に向けて明るく
              else bank.tri(P(sec[0]), P(sec[j]), P(sec[j + 1]), [(tx / tl) * sg * 0.7, 0.7, (tz / tl) * sg * 0.7], [0, 0], [0.2, 0], [0, 0.2], BANK.earth);
            }
          }
        }
      }
    };
    for (const a of water) {
      cur = a;
      writeWater(a);
      // 橋の下を埋めたパッチには岸壁を作らない（隣の浅い水との段差の壁だけ）
      if (a.patch) {
        writeQuai(a.outer, false, a, true);
        continue;
      }
      writeQuai(a.outer, false, a);
      for (const h of a.holes) writeQuai(h, true, a);
    }
    if (!mask.empty) {
      // 地形があるときは 500 m ごとに分ける（見えない所の水の穴・水面を描かない）
      const cells = (geo) => (tf ? splitGeometry(geo, 500) : [geo]);
      const hole = mask.toGeometry();
      for (const k of ['normal', 'uv', 'color']) hole.deleteAttribute(k); // 色を描かない面なので、位置だけでよい
      for (const geo of cells(hole)) {
        const m = new THREE.Mesh(geo, mats.waterMask);
        m.renderOrder = tf ? TERRAIN_ORDER.mask : ORDER.waterMask; // 地形があるときは地面のあと（terrainmesh.js）
        m.name = 'water-mask';
        group.add(m);
        if (tf) {
          // 見えている水の所の深度を一番奥に戻す（地形の深度を先に書いたので、そのままでは水面が隠れる）
          const r = new THREE.Mesh(geo, mats.terrain.maskReset);
          r.renderOrder = TERRAIN_ORDER.maskReset;
          r.name = 'water-mask-reset';
          group.add(r);
        }
      }
      for (const geo of cells(surface.toGeometry())) {
        const s = new THREE.Mesh(geo, mats.water);
        s.renderOrder = ORDER.water;
        s.receiveShadow = true;
        s.name = 'water';
        group.add(s);
      }
    }
    if (!walls.empty) {
      const m = new THREE.Mesh(walls.toGeometry(), mats.quai);
      m.renderOrder = ORDER.water;
      m.receiveShadow = true;
      group.add(m);
    }
    if (!rails.empty) {
      const m = new THREE.Mesh(rails.toGeometry(), new THREE.MeshLambertMaterial({ vertexColors: true }));
      m.castShadow = true;
      m.name = 'canal-rails';
      group.add(m);
    }
    if (!stoneWalls.empty) {
      const m = new THREE.Mesh(stoneWalls.toGeometry(), mats.quaiStone || mats.quai);
      m.renderOrder = ORDER.water;
      m.receiveShadow = true;
      m.name = 'stone-walls';
      group.add(m);
    }
    if (!bank.empty && mats.bank) {
      const m = new THREE.Mesh(bank.toGeometry(), mats.bank);
      m.renderOrder = ORDER.water;
      m.receiveShadow = true;
      m.name = 'banks';
      group.add(m);
    }
    if (!edge.empty && mats.waterEdge) {
      const m = new THREE.Mesh(edge.toGeometry(), mats.waterEdge);
      m.renderOrder = ORDER.water + 1;
      m.name = 'water-edge';
      group.add(m);
    }
  }

  if (!T.flat) {
    far = buildFarTerrain(T, rect, mats, layout, { inWater });
    group.add(far.group);
  }
  // 川岸の茂み（riverbank.js）: 自然の岸の線・植物の茂る所か・低木
  T.dykeAt = T.dykes?.length ? dykeLocator(T.dykes, 45) : null;
  T.shore = shoreEdges.length ? wildShore(shoreEdges, parsed.proj) : null;
  T.wildAt = T.shore ? wildTest(T.shore, T.dykeAt) : null;
  const shrubs = T.shore ? bankShrubs(T.shore, T.dykeAt) : [];
  return { group, water, inWater, waterDepthAt, bankTrees, shrubs, far };
}

// 緑地・広場・駐車場・道路・線路・橋を、範囲 clip の中だけ作る（広いエリアではタイルごとに呼ぶ）。
// 範囲をまたぐ緑地は切り取り、道路は範囲の端で切る。橋は中ほどの点が範囲に入るものだけ。
// opts.buildings / opts.walls（範囲の建物と隣の建物・塀）があれば、歩道を建物の壁まで延ばす。opts.inOldTown(x, z): 旧市街の判定
// （.ring があれば旧市街の地面の下地も、広場の舗装にも使う）。opts.covered: 地面の覆い（cover.js）のある矩形の配列。その中の緑地と
// 広場は描かない（芝生・木の下・広場の舗装は覆いの方が正確）。ただし運動場（人工芝は近赤外を返さず、覆いでは敷地の中の地面になる）と
// 名前で舗装の決まった広場は残す
export function buildGroundDetail(parsed, clip, mats, waterDepthAt, opts = {}) {
  const it = groundDetailSteps(parsed, clip, mats, waterDepthAt, opts);
  for (;;) {
    const r = it.next();
    if (r.done) return r.value;
  }
}

// buildGroundDetail と同じものを、budget ms ごとに pause() で描画のフレームに譲りながら作る（走行中のタイルの読み込み）
export async function buildGroundDetailAsync(parsed, clip, mats, waterDepthAt, opts, pause, budget = 8) {
  const it = groundDetailSteps(parsed, clip, mats, waterDepthAt, opts);
  let t = performance.now();
  for (;;) {
    const r = it.next();
    if (r.done) return r.value;
    if (performance.now() - t > budget) {
      await pause();
      t = performance.now();
    }
  }
}

function* groundDetailSteps(parsed, clip, mats, waterDepthAt, opts) {
  const covered = opts.covered || [];
  const inOldTown = opts.inOldTown || (() => false);
  const terrain = opts.terrain || FLAT_TERRAIN;
  const group = new THREE.Group();
  group.name = 'ground-detail';
  const writers = new Map();
  const W = (order, tex, set = 'flat') => {
    const k = `${order}|${tex}|${set}`;
    let w = writers.get(k);
    // 地形に載せる（平らな面は 2 cm 浮かせる。一段高い歩道・縁石は y がそのまま地面からの高さ）
    if (!w) writers.set(k, (w = { order, tex, set, w: new MeshWriter({ drape: terrain, lift: set === 'flat' ? DRAPE_LIFT : 0.03 }) }));
    return w.w;
  };
  const plan = planStreets(parsed, opts.inStreetOld || opts.inOldTown); // 通りの石畳（右岸の歴史的な中心）
  const clipRect = [clip.minX, clip.minZ, clip.maxX, clip.maxZ];
  const overlaps = (b) => b.maxX > clip.minX && b.minX < clip.maxX && b.maxZ > clip.minZ && b.minZ < clip.maxZ;

  const greenClips = freeRects(clip, covered); // 覆いのない所（緑地はここだけに描く）
  // ---- 旧市街の地面の下地（小舗石）: 通りの石畳の帯の間（広い交差点・地図にない小さな広場）が土のままにならないように。
  // 建物の中庭も石畳になるが、旧市街の中庭はたいてい舗装なのでよしとする。覆いのある所は覆い（公道・中庭の舗装）にまかせる
  for (const fr of greenClips) {
    for (const r of oldTownBase(opts.inOldTown?.ring, fr)) writeFlatPolygon(W(ORDER.oldTown, 'settsBase'), r, [], 0, 2.56, c3('#f4e2d6'));
  }
  // ---- 緑地・広場・駐車場 ----
  for (const a of parsed.areas) {
    if (a.type === 'water' || !overlaps(a.bounds)) continue;
    const green = a.type !== 'plaza' && a.type !== 'parking' && a.type !== 'pitch';
    const toCover = green || (a.type === 'plaza' && !namedSurface(a)); // 覆いのある所では覆いにまかせる
    for (const r of toCover ? greenClips : [clip]) {
      const b = a.bounds;
      if (!(b.maxX > r.minX && b.minX < r.maxX && b.maxZ > r.minZ && b.minZ < r.maxZ)) continue;
      let outer = a.outer, holes = a.holes;
      if (!(b.minX >= r.minX && b.maxX <= r.maxX && b.minZ >= r.minZ && b.maxZ <= r.maxZ)) {
        outer = clipRingToRect(outer, r.minX, r.minZ, r.maxX, r.maxZ);
        if (outer.length < 3) continue;
        holes = holes.map((h) => clipRingToRect(h, r.minX, r.minZ, r.maxX, r.maxZ)).filter((h) => h.length >= 3);
      }
      if (a.type === 'plaza') {
        const s = plazaSurface(a, inOldTown);
        writeFlatPolygon(W(ORDER.plaza, s.tex), outer, holes, 0, s.uv, s.color);
      } else if (a.type === 'parking') writeFlatPolygon(W(ORDER.parking, 'asphalt'), outer, holes, 0, 4, c3('#d0d0d0'));
      else if (a.type === 'pitch') {
        const k = pitchKind(a.tags, parsed.proj ? photoSurfaceFor(a.outer, (la, lo) => parsed.proj.project(la, lo)) : null);
        const s = PITCH_SURFACES[k.surface] || PITCH_SURFACES.grass;
        // 陸上競技場: トラックの帯と、内側の芝（ほかの競技場の下に描く。中のコートの穴は除く）
        const tp = k.infield ? trackParts(a.outer, a.holes) : null;
        const clipP = (f) => {
          const o = clipRingToRect(f.outer, r.minX, r.minZ, r.maxX, r.maxZ);
          return o.length < 3 ? null : { o, h: f.holes.map((h) => clipRingToRect(h, r.minX, r.minZ, r.maxX, r.maxZ)).filter((h) => h.length >= 3) };
        };
        if (tp) {
          for (const f of tp.band.map(clipP)) if (f) writeFlatPolygon(W(ORDER.green, s.tex), f.o, f.h, 0, s.uv, s.color);
          for (const f of tp.infield.map(clipP)) if (f) writeFlatPolygon(W(ORDER.green - 0.1, 'grass'), f.o, f.h, 0, 6, GREEN_COLOR.pitch);
          for (const line of tp.lanes) for (const pts of clipPolylineToRect(line, ...clipRect)) writeRibbon(W(ORDER.green + 0.5, 'plain'), pts, 0.04, 0, PITCH_LINE, 4);
        } else writeFlatPolygon(W(ORDER.green, s.tex), outer, holes, 0, s.uv, s.color);
        if (k.surface === 'water') {
          // プールサイド: 水の縁から外へ約 2.5 m の白っぽい石の床（水の面の下に描き、内側の半分は水が隠す）
          for (const pts of clipPolylineToRect([...a.outer, a.outer[0]], ...clipRect)) writeRibbon(W(ORDER.green - 0.3, 'paving'), pts, 2.5, 0, POOL_EDGE, 4);
        }
        const half = k.lines === 'tennis' || k.lines === 'court' ? 0.07 : 0.09; // 線の幅（実物は 5〜12 cm。遠くでも見えるように少し太く）
        for (const line of pitchLines(k.lines, a.outer)) {
          for (const pts of clipPolylineToRect(line, ...clipRect)) writeRibbon(W(ORDER.green + 0.5, 'plain'), pts, half, 0, PITCH_LINE, 4);
        }
      } else writeFlatPolygon(W(ORDER.green, 'grass'), outer, holes, 0, 6, GREEN_COLOR[a.type] || GREEN_COLOR.grass);
    }
  }
  // ---- 石の板の並木道 ----
  for (const road of parsed.roads) {
    const sa = !road.tunnel && !road.bridge && SLAB_ALLEES.find((a) => a.name.test(road.name || ''));
    if (!sa) continue;
    for (const pts of clipPolylineToRect(road.pts, ...clipRect)) {
      const w = W(ORDER.plaza, 'slabs');
      writeRibbon(w, pts, sa.half, 0, sa.color, 2.4);
      writeDisc(w, pts[0], sa.half, 0, sa.color, 2.4, 16);
      writeDisc(w, pts[pts.length - 1], sa.half, 0, sa.color, 2.4, 16);
    }
  }
  // ---- 河岸の小石の浜 ----
  for (const road of parsed.roads) {
    const pb = !road.bridge && !road.tunnel && PEBBLE_BEACHES.find((b) => b.name.test(road.name || ''));
    if (!pb) continue;
    const maxX = parsed.proj ? parsed.proj.project(...pb.east)[0] : Infinity; // エリアごとに原点が違うので緯度・経度から
    const pts = road.pts.filter(([x]) => x < maxX);
    if (pts.length < 2) continue;
    const m = pts.length >> 1, probe = offsets(pts, 12);
    const side = waterDepthAt(...probe.L[m]) > 0 ? 'L' : waterDepthAt(...probe.R[m]) > 0 ? 'R' : null;
    if (!side) continue;
    const ring = [...offsets(pts, pb.from)[side], ...offsets(pts, pb.to)[side].reverse()];
    if (!overlaps(ringBounds(ring))) continue;
    const outer = clipRingToRect(ring, clip.minX, clip.minZ, clip.maxX, clip.maxZ);
    if (outer.length >= 3) writeFlatPolygon(W(ORDER.plaza, 'galets'), outer, [], 0, 2, pb.color);
  }
  // ---- 写真で決めた岸壁の足元の芝の帯（ドラード河岸。quays.js の MANUAL_QUAYS）
  if (parsed.proj && terrain.quayLines) {
    for (const ring of manualLawns(parsed.proj)) {
      if (!overlaps(ringBounds(ring))) continue;
      const outer = clipRingToRect(ring, clip.minX, clip.minZ, clip.maxX, clip.maxZ);
      if (outer.length >= 3) writeFlatPolygon(W(ORDER.plaza + 0.2, 'grass'), outer, [], 0, 6, GREEN_COLOR.grass);
    }
  }
  // ---- ポン・ヌフの両端の歩道（橋の花崗岩の歩道の続き）
  writePontNeufAprons(W(ORDER.sidewalk, 'granite'), W(ORDER.sidewalk + 0.1, 'granite'), pontNeufApproaches(parsed.roads), clip);
  // ---- ジャン・ジョレス通りの遊歩道（ramblas.js）: 淡いベージュの固めた砂と、車道沿いの植え込みの帯（暗い土に低木）
  const rl = parsed.proj ? ramblasLayout(parsed.roads, parsed.proj) : null;
  if (rl) {
    const rb = ringBounds(rl.ring);
    if (overlaps(rb)) {
      const outer = clipRingToRect(rl.ring, clip.minX, clip.minZ, clip.maxX, clip.maxZ);
      if (outer.length >= 3) writeFlatPolygon(W(ORDER.plaza, 'gravel'), outer, [], 0, 3, c3('#f2eee8'));
    }
    for (const line of rl.beds) {
      for (const pts of clipPolylineToRect(line, ...clipRect)) writeRibbon(W(ORDER.plaza + 0.1, 'grass'), pts, rl.bedHalf, 0, c3('#8a7a5a'), 3);
    }
  }
  // ---- Rue de Metz の植え込み（metz.js）: 暗い土に、錆色の鋼の低い縁（通りの石の舗装の上に描く）
  const mb = parsed.proj ? metzBeds(parsed.roads, parsed.proj) : null;
  for (const line of mb ? mb.beds : []) {
    for (const pts of clipPolylineToRect(line, ...clipRect)) {
      writeRibbon(W(ORDER.marking + 0.6, 'grass'), pts, mb.half, 0, c3('#7a6a4c'), 3);
      const { L, R } = offsets(pts, mb.half);
      for (const edge of [L, R]) writeRibbon(W(ORDER.marking + 0.65, 'plain'), edge, 0.06, 0, c3('#7b4a33'));
    }
  }
  // ---- 広場の真ん中の庭（squares.js。Place Wilson）: 噴水と回転木馬のまわりの固めた砂の広場（園路と同じ砂。園路の下に描く）
  if (parsed.proj) {
    for (const sq of squaresLocal(parsed.proj)) {
      for (const ring of gardenPlazaRings(sq)) {
        if (!overlaps(ringBounds(ring))) continue;
        const outer = clipRingToRect(ring, clip.minX, clip.minZ, clip.maxX, clip.maxZ);
        if (outer.length >= 3) writeFlatPolygon(W(ORDER.footway - 0.2, 'gravel'), outer, [], 0, 4, c3('#ffffff'));
      }
    }
  }
  // ---- 公園の砂の広場（parks.js。Grand Rond の噴水のまわり）: 園路と同じ砂。園路の下に描く
  if (parsed.proj) {
    for (const ring of sandPlazaRings(parsed.proj)) {
      if (!overlaps(ringBounds(ring))) continue;
      const outer = clipRingToRect(ring, clip.minX, clip.minZ, clip.maxX, clip.maxZ);
      if (outer.length >= 3) writeFlatPolygon(W(ORDER.footway - 0.2, 'gravel'), outer, [], 0, 4, c3('#ffffff'));
    }
  }
  // 噴水の水盤の縁: 白っぽい石の縁石（航空写真の白い輪。幅 1 m。水の穴には描かないので外側の半分だけ見える）
  for (const a of parsed.areas) {
    if (a.type !== 'water' || a.kind !== 'fountain' || !overlaps(a.bounds)) continue;
    for (const pts of clipPolylineToRect([...a.outer, a.outer[0]], ...clipRect)) writeRibbon(W(ORDER.footway - 0.1, 'paving'), pts, 1.0, 0, POOL_EDGE, 4);
  }
  // ---- 道路 ----
  // 車道の面・中央の破線はここで、縁石・歩道・旧市街の石畳・横断歩道は streets.js で作る
  const bridges = [];
  const groups = bridgeGroups(parsed.roads);
  // 石畳の通り（shared・taur）に突き当たって終わる車道は、石畳の帯の手前で切り、端の丸い面も描かない
  // （石畳は車道の下に描くので、そのままでは交差点の石畳の上にアスファルトの丸い舌が出る）。
  // 同じ交差点からほかのアスファルトの車道が続く所は今まで通り
  const setts = (r) => {
    const k = plan.info.get(r)?.kind;
    return k === 'shared' || k === 'taur';
  };
  const trims = new Map();
  for (const n of plan.junctions) {
    const sa = n.arms.filter((a) => setts(a.road));
    if (!sa.length) continue;
    const band = Math.max(...sa.map((a) => plan.info.get(a.road).band));
    for (const a of n.arms) {
      if (!a.end || setts(a.road) || a.road.bridge || !plan.info.get(a.road)) continue;
      if (n.arms.some((b) => b.road !== a.road && !setts(b.road) && CAR_ROADS.has(b.road.type))) continue;
      const t = trims.get(a.road) || [0, 0];
      t[a.i === 0 ? 0 : 1] = band;
      trims.set(a.road, t);
    }
  }
  for (const road of parsed.roads) {
    if (road.tunnel) continue;
    if (road.bridge) {
      // 並んだ way は親の橋と同じタイルで作る（橋面とアーチ・橋脚が別々に読み込まれないように）
      const root = groups.get(road)?.root || road;
      const mid = root.pts[root.pts.length >> 1];
      if (mid[0] >= clip.minX && mid[0] < clip.maxX && mid[1] >= clip.minZ && mid[1] < clip.maxZ) bridges.push(road);
      continue;
    }
    const kind = plan.info.get(road)?.kind;
    if (kind === 'shared' || kind === 'taur') continue; // 旧市街の石畳は streets.js
    const trim = trims.get(road);
    let line = road.pts;
    if (trim) {
      const cum = plan.info.get(road).cum, total = cum[cum.length - 1];
      if (total - trim[0] - trim[1] < 0.5) continue;
      line = slicePolyline(road.pts, cum, trim[0], total - trim[1]);
    }
    const parts = clipPolylineToRect(line, ...clipRect);
    if (!parts.length) continue;
    const st = roadStyle(road);
    const half = road.width / 2;
    for (const pts of parts) {
      const w = W(st.order, st.tex);
      writeRibbon(w, pts, half, 0, st.color);
      // 端の丸い面: 切った端（石畳の帯の縁）には描かない
      if (!(trim && trim[0] && pts[0] === line[0])) writeDisc(w, pts[0], half, 0, st.color);
      if (!(trim && trim[1] && pts[pts.length - 1] === line[line.length - 1])) writeDisc(w, pts[pts.length - 1], half, 0, st.color);
    }
  }
  // なぞった橋のたもとの車道の面（deckshapes.js の aprons。道の線の幅だけでは埋まらない交差点）
  for (const a of terrain.deckAreas || []) {
    if (!a.apron || !overlaps(a.bounds)) continue;
    const st = roadStyle({ type: 'secondary' }), outer = clipRingToRect(a.outer, clip.minX, clip.minZ, clip.maxX, clip.maxZ);
    if (outer.length >= 3) writeFlatPolygon(W(st.order - 0.05, st.tex), outer, [], 0, 4, st.color);
  }
  // 縁石・一段高い歩道（建物の壁まで）・旧市街の石畳・側溝・横断歩道と停止線
  const raised = new RaisedIndex();
  const OUT = {
    asphalt: (road) => { // 車道の合流する所の切れ端（車道と同じ舗装）
      const st = roadStyle(road);
      return W(st.order - 0.05, st.tex);
    },
    setts: () => W(ORDER.road - 0.6, 'setts'),
    slabs: () => W(ORDER.road - 0.5, 'slabs'),
    alsace: () => W(ORDER.road - 0.5, 'alsace'),
    gutter: () => W(ORDER.road + 0.5, 'gutter'),
    marking: () => W(ORDER.marking, 'plain'),
    marks: () => W(ORDER.marking + 0.5, 'marks'),
    curb: () => W(ORDER.raised, 'curb', 'raised'),
    sidewalk: () => W(ORDER.raised, 'sidewalk', 'raised'),
    sidewalkRed: () => W(ORDER.raised + 0.1, 'sidewalkRed', 'raised'),
    post: () => W(ORDER.raised + 0.2, 'post', 'raised'),
  };
  yield;
  const streetStats = yield* streetSteps(parsed, plan, clip, { buildings: opts.buildings || [], walls: (opts.walls || []).concat(terrain?.rail ? railLines(terrain.rail, clip) : []), decks: terrain?.deckAreas, waterDepthAt }, (k, r) => OUT[k](r), raised);

  // ---- 線路（トラム・鉄道） ----
  // トラム（ユーザーの写真 4・5・31・32、Avenue de Grande-Bretagne）: 芝の軌道（線路の間と両側の 3.5 m の帯。複線では
  // 2 本の帯がつながる）、架線柱（灰色の細い柱を約 35 m おき、複線は 2 本の線の真ん中・単線は芝の帯の縁に立てて腕を線路の上へ。
  // 車道・横断歩道を横切る所には立てない）と架線（高さ 5.8 m）
  let near = null;
  const carRoads = () => near || (near = plan.roadsNear(clip, 30).filter((r) => CAR_ROADS.has(r.type) && r.type !== 'service' && !r.bridge && !r.tunnel));
  let decks = null;
  const deckRoads = () => decks || (decks = plan.roadsNear(clip, 30).filter((r) => r.bridge && (CAR_ROADS.has(r.type) || /^motorway/.test(r.type))));
  const nearXs = plan.crossings.filter((c) => c.x > clip.minX - 30 && c.x < clip.maxX + 30 && c.z > clip.minZ - 30 && c.z < clip.maxZ + 30);
  // 架線柱は車道・横断歩道を横切る所（芝を切る所と同じ区間）と高架の車道の下に立てない
  const tramPts = writeCatenary(parsed.rails, clip, W(ORDER.raised + 0.2, 'post', 'raised'), (t) => mergeIntervals(tramCrossCuts(t.pts, carRoads(), nearXs).concat(tramCrossCuts(t.pts, deckRoads()))));
  streetStats.postPts.push(...tramPts);
  // 舗装の軌道敷（TRAM_PAVED）か
  const pavedTram = (x, z) => {
    if (!parsed.proj) return false;
    const [la, lo] = parsed.proj.unproject(x, z);
    return TRAM_PAVED.some((b) => la > b[0] && lo > b[1] && la < b[2] && lo < b[3]);
  };
  for (const r of parsed.rails) {
    // 鉄道の橋の上の線路は桁の上に描く（railbridges.js）。橋の印の線の、盛り土の上の部分は地面に描く
    const lines = r.type === 'rail' && terrain && !terrain.flat ? groundTracks(terrain.rail, r, terrain) : r.bridge ? [] : [r.pts];
    for (const pts of lines.flatMap((l) => clipPolylineToRect(l, ...clipRect))) {
      // 鉄道のバラスト（枕木の外へ広がる肩まで。複線は 2 本の帯がつながる）
      // 写真帖 M07-136: 錆の染みた灰褐色の砕石（砂利の模様 #c9b999 に掛けて #857c72 ほど。それまでは赤茶色だった）と、
      // レールの下の淡い灰色のコンクリートの枕木の帯（幅 2.6 m）
      if (r.type === 'rail') {
        writeRibbon(W(ORDER.rail - 0.5, 'gravel'), pts, 2.2, 0, c3('#a9abbe'));
        writeRibbon(W(ORDER.rail - 0.3, 'gravel'), pts, 1.3, 0, c3('#b8c0dc'));
      }
      // トラムの芝の軌道は車道の標示（中央分離帯に重なる車線の線）より上に描き、線を隠す
      else if (r.type === 'tram') {
        // 車道・横断歩道を横切る所は芝を切る（路面のアスファルトと横断歩道が見える）。レールだけ通す
        const cum = pts.reduce((c, p, i) => (i ? [...c, c[i - 1] + Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1])] : [0]), []);
        // 高架の車道の下は芝でなくコンクリートの軌道敷（利用者の Street View 225619: A620 の下）
        const under = tramCrossCuts(pts, deckRoads());
        const cuts = mergeIntervals(tramCrossCuts(pts, carRoads(), nearXs).concat(under));
        const runs = tramPavedRuns(pts, cum, pavedTram);
        for (const [a, b] of subtract(0, cum[cum.length - 1], cuts)) {
          for (const [r0, r1, paved] of runs) {
            const lo = Math.max(a, r0), hi = Math.min(b, r1);
            if (hi - lo <= 0.3) continue;
            // 舗装の軌道敷は淡い灰色のコンクリート（歩道の舗装の模様に灰色を掛ける）
            if (paved) writeRibbon(W(ORDER.marking + 0.7, 'sidewalk'), slicePolyline(pts, cum, lo, hi), 1.75, 0, c3('#cfc8bc'));
            else writeRibbon(W(ORDER.marking + 0.7, 'grass'), slicePolyline(pts, cum, lo, hi), 1.75, 0, GREEN_COLOR.grass, 6);
          }
        }
        for (const [a, b] of under) {
          const lo = Math.max(0, a), hi = Math.min(cum[cum.length - 1], b);
          if (hi - lo > 0.3) writeRibbon(W(ORDER.marking + 0.7, 'plain'), slicePolyline(pts, cum, lo, hi), 1.75, 0, c3('#8e8c88'));
        }
      }
      const { L, R } = offsets(pts, 0.72);
      const ro = r.type === 'tram' ? ORDER.marking + 0.8 : ORDER.rail;
      writeRibbon(W(ro, 'plain'), L, 0.06, 0, c3('#55585c'));
      writeRibbon(W(ro, 'plain'), R, 0.06, 0, c3('#55585c'));
    }
  }

  for (const { order, tex, set, w } of writers.values()) {
    if (w.empty) continue;
    yield; // 面ごとに譲る（大きな面の toGeometry は重い）
    const m = new THREE.Mesh(w.toGeometry(), mats[set][tex]);
    m.renderOrder = order;
    m.receiveShadow = true;
    m.matrixAutoUpdate = false;
    group.add(m);
  }

  // 本線の架線柱と架線（門形の柱。railbridges.js）
  if (terrain?.rail) {
    const w = new MeshWriter();
    writeRailMasts(terrain.rail, clip, w, terrain);
    if (!w.empty) {
      const m = new THREE.Mesh(w.toGeometry(), mats.raised.post);
      m.renderOrder = ORDER.raised + 0.2;
      m.matrixAutoUpdate = false;
      m.name = 'rail-masts';
      group.add(m);
    }
  }

  // ---- 橋 ----
  const big = [clip.minX - 2000, clip.minZ - 2000, clip.maxX + 2000, clip.maxZ + 2000];
  group.add(buildBridges(bridges, parsed.roads, mats, waterDepthAt, big, terrain, parsed.rails));

  // posts: 横断歩道の脇の車止めの位置（当たり判定に足す）
  return { group, bridges, heightAt: (x, z) => raised.heightAt(x, z), streetStats, raised, posts: streetStats.postPts };
}
