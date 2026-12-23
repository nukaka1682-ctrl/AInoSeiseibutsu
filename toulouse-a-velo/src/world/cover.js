// 地面の覆い（data/cover.js で 1 m ごとに分類したもの）を描く。タイル（またはブロック）ごとに 1 枚の板で、
// 種類の格子を「種類ごとの重み」の RGBA テクスチャ（R = 公道・広場、G = 敷地の中の地面、B = 芝生、A = 木の下）にして、
// シェーダーで種類ごとの繰り返しテクスチャを混ぜる。境目は 1 m の格子が見えないよう、ノイズでずらして柔らかくぼかす。
// - 公道・広場: 旧市街の広場（地図の広場の中）はばら色がかった花崗岩・石灰岩の石畳、旧市街のそれ以外（広い交差点・地図にない
//   小さな広場など、通りの石畳の帯のあいだ）は通り（streets.js）と同じ小舗石で、帯とすき間が一続きの面に見えるように。外は明るい灰色の舗装
// - 敷地の中の地面（中庭・車寄せ・駐車場・新しい街区の道・工場の敷地・墓地）: ほとんどは灰色のアスファルトとコンクリートで、
//   ところどころ（2 割ほど）ベージュの砂利。旧市街の中庭は石畳が多い
// - 芝生: 緑〜夏に乾いた黄緑
// - 木の下: 暗い草と土
// - 舗石（読み込むときに足す種類 PAVED: 並木道の下・並木道の広場。data/cover.js の stampCover・paveAllees）:
//   灰色のコンクリートの舗石（20 × 10 cm、互い違い）。テクスチャでは R だけ半分の値にして、4 つの合計の不足分から割合を戻す
// 地面の板（ground.js）の上、緑地・道路の下に、地面の板と同じステンシル（川の穴）で描く。
import * as THREE from 'three';
import { PAVED, coverStamps, decodeCover, greenVerges, markAreas, paveAllees, railBanks, stampCover } from '../data/cover.js';
import { sandParks } from './parks.js';
import { wildGround } from './riverbank.js';

const SEG = 20; // 板の分割数（頂点ごとの「旧市街か」を補間するため）

// 掛け合わせる色（テクスチャの色に掛ける）。写真: キャピトル広場のばら色の花崗岩 #a39283〜#b18e71（石畳のテクスチャは
// 目地が暗いので、旧市街では白に 25 % 寄せてから掛ける）、歩道の灰色の舗装、中庭・駐車場の灰色のアスファルト（歩道の
// テクスチャを暗くしたもの）とコンクリート、並木道の灰色のコンクリートの舗石。old は覆いのない所の旧市街の広場（ground.js）にも使う
export const COVER_COLORS = {
  old: '#f2dcc6', public: '#c6c0b8', asphalt: '#a4a4a6', gravel: '#d6d0c6', concrete: '#f2f3f5',
  lawn: '#c9d6a6', dry: '#e6dba0', shade: '#7f8a62', earth: '#a08d78', pavers: '#d8d5cf',
  setts: '#ffeee4', // 旧市街の通りの小舗石（streets.js の頂点カラー warm と同じ）
  sand: '#ffffff', // 公園の固めた砂（園路の砂利のテクスチャそのまま。ground.js の roadStyle）
};
const SETT_TILE = 2.56; // 小舗石のテクスチャ 1 枚の大きさ（m。streets.js と同じ）
// 舗石のマスの R の値（他の 3 つは 0）。合計が 1 に足りない分 ×1/(1 − 値) が舗石の割合（線形補間・ミップマップでも成り立つ）
export const PAVED_LEVEL = 128;

// 共有のテクスチャと色（main.js の textures から）。order: 描く順番（ground.js の ORDER.cover）
export function createCoverShared(tex, order) {
  const u = {
    tPaving: { value: tex.paving }, tSidewalk: { value: tex.sidewalk }, tGravel: { value: tex.gravel },
    tGround: { value: tex.ground }, tGrass: { value: tex.grass }, tSetts: { value: tex.setts },
  };
  for (const [k, hex] of Object.entries(COVER_COLORS)) u[`c_${k}`] = { value: new THREE.Color(hex) };
  return { uniforms: u, order };
}

// 種類の格子 → 重みの RGBA テクスチャ（ミップマップで遠くは平均の色になる）。舗石（PAVED）は R = PAVED_LEVEL だけ
export function coverTexture({ cols, rows, data }) {
  const px = new Uint8Array(cols * rows * 4);
  for (let i = 0; i < data.length; i++) {
    if (data[i] === PAVED) px[i * 4] = PAVED_LEVEL;
    else px[i * 4 + Math.min(3, data[i])] = 255;
  }
  const t = new THREE.DataTexture(px, cols, rows, THREE.RGBAFormat, THREE.UnsignedByteType);
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
  t.anisotropy = 4;
  t.needsUpdate = true;
  return t;
}

// 印のテクスチャ（2 バイト / マス）: R = 旧市街の広場の中（公道を花崗岩の石畳に）、G = 砂の地面の公園の中（parks.js。
// 公道・敷地の中の地面を園路と同じ砂に）。どちらもない板は共有の真っ黒な 1 × 1
function maskTexture(plaza, sand, cols, rows) {
  const data = new Uint8Array(cols * rows * 2);
  for (let i = 0; i < cols * rows; i++) {
    data[2 * i] = plaza ? plaza[i] : 0;
    data[2 * i + 1] = sand ? sand[i] : 0;
  }
  const t = new THREE.DataTexture(data, cols, rows, THREE.RGFormat, THREE.UnsignedByteType);
  t.unpackAlignment = 1;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
  t.needsUpdate = true;
  return t;
}
const NO_PLAZA = maskTexture(null, null, 1, 1);

// 右岸の細い下の段の、壁沿いのコンクリートの遊歩道の幅（m。写真帖 L10-120・K10-057: 3〜4 m と縁）
export const QUAY_PATH = 4.5;

const NOISE = /* glsl */ `
varying vec2 vCoverPos;
varying float vOldTown;
varying float vSlab;
varying float vPlain;
varying float vWall;
uniform sampler2D coverMap, plazaMap, tPaving, tSidewalk, tGravel, tGround, tGrass, tSetts;
uniform vec4 coverRect;
uniform vec3 c_old, c_public, c_asphalt, c_gravel, c_concrete, c_lawn, c_dry, c_shade, c_earth, c_pavers, c_setts, c_sand;
float cvHash(vec2 p) {
  // sin を使わない格子点のハッシュ（大きな座標でも GPU ごとの差が出にくい）
  p = 50.0 * fract(p * 0.3183099 + vec2(0.71, 0.113));
  return fract(p.x * p.y * (p.x + p.y));
}
float cvNoise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(cvHash(i), cvHash(i + vec2(1.0, 0.0)), f.x), mix(cvHash(i + vec2(0.0, 1.0)), cvHash(i + vec2(1.0, 1.0)), f.x), f.y);
}
`;

const FRAGMENT = /* glsl */ `
{
  vec2 cp = vCoverPos;
  // 境目をずらす（1 m の格子の角を消す）
  vec2 wv = vec2(cvNoise(cp * 0.6), cvNoise(cp * 0.6 + 31.7)) - 0.5;
  vec2 cuv = (cp + wv * 1.5 - coverRect.xy) * coverRect.zw;
  vec4 w = texture2D(coverMap, cuv);
  // 舗石の割合: 4 つの合計の不足分から（PAVED_LEVEL = 128）
  float pav = clamp((1.0 - dot(w, vec4(1.0))) * (255.0 / 127.0), 0.0, 1.0);
  w.r = max(w.r - pav * (128.0 / 255.0), 0.0);
  w = smoothstep(0.2, 0.8, w);
  pav = smoothstep(0.2, 0.8, pav);
  float wsum = max(dot(w, vec4(1.0)) + pav, 1e-3);
  w /= wsum;
  pav /= wsum;
  // 河岸の下の段の石の板の所: 覆いの芝・木の下の土も石の板にする（航空写真の緑の斑が敷石の上に出ない。利用者の写真 NCM_0137）
  w.r += (w.b + w.a) * vSlab;
  w.b *= 1.0 - vSlab;
  w.a *= 1.0 - vSlab;
  float big = cvNoise(cp * 0.07 + 5.3);
  float mid = cvNoise(cp * 0.23 + 11.1);
  vec3 grass = texture2D(tGrass, cp / 6.0).rgb;
  vec3 gravel = texture2D(tGravel, cp / 3.0).rgb;
  vec3 paving = mix(texture2D(tPaving, cp / 4.0).rgb, vec3(1.0), 0.25) * c_old;
  vec3 sidewalk = texture2D(tSidewalk, cp / 4.0).rgb;
  // 旧市街: 地図の広場の中は花崗岩の石畳、ほかは通りと同じ小舗石
  vec3 setts = texture2D(tSetts, cp / ${SETT_TILE.toFixed(2)}).rgb * c_setts;
  vec2 marks = texture2D(plazaMap, cuv).rg;
  vec3 pub = mix(sidewalk * c_public, mix(setts, paving, marks.r), vOldTown);
  // 河岸の下の段・ポン・ヌフの橋のたもと: 大きな花崗岩の板（利用者の写真 NCM_0136・0137・210627）
  // 板の色は旧市街のばら色を掛けない灰色（橋の歩道の続き・Place du Pont-Neuf の灰色の花崗岩と色をそろえる。写真 211242・NCM_0136）
  vec3 slab = mix(texture2D(tPaving, cp / 4.0).rgb, vec3(1.0), 0.25) * vec3(0.8, 0.81, 0.83);
  pub = mix(pub, slab, vSlab);
  // 敷地の中: アスファルト → コンクリート → ところどころ砂利（big の大きい所）
  vec3 priv = mix(sidewalk * c_asphalt, texture2D(tGround, cp / 6.0).rgb * c_concrete, smoothstep(0.42, 0.52, big));
  priv = mix(priv, gravel * c_gravel, smoothstep(0.64, 0.7, big));
  priv = mix(priv, paving * 0.92, vOldTown * smoothstep(0.25, 0.45, mid));
  // 砂の地面の公園（parks.js）: 植物でない地面は園路と同じ固めた砂
  vec3 sand = gravel * c_sand;
  pub = mix(pub, sand, marks.g);
  priv = mix(priv, sand, marks.g);
  vec3 lawn = grass * mix(c_lawn, c_dry, smoothstep(0.35, 0.9, cvNoise(cp * 0.05 + 7.0)) * 0.7 + mid * 0.2);
  vec3 under = mix(grass * c_shade, gravel * c_earth, smoothstep(0.3, 0.75, mid));
  // 並木道の舗石: 20 × 10 cm の互い違い。目地は遠くでは消す（細かい線のちらつきを防ぐ）、舗石ごとに少し明るさを変える
  vec2 pb = cp * vec2(5.0, 10.0);
  pb.x += 0.5 * mod(floor(pb.y), 2.0);
  vec2 pf = abs(fract(pb) - 0.5), pw = fwidth(pb);
  float jt = max(smoothstep(0.44 - pw.x, 0.44 + pw.x, pf.x), smoothstep(0.42 - pw.y, 0.42 + pw.y, pf.y));
  jt *= 1.0 - smoothstep(0.15, 0.45, max(pw.x, pw.y));
  vec3 pavers = sidewalk * c_pavers * (0.93 + 0.14 * cvHash(floor(pb))) * (1.0 - 0.35 * jt);
  // 河岸の下の段・ポン・ヌフの橋のたもとの石の板の所: 舗石の歩道も同じ灰色の花崗岩の板に（橋の歩道の続きと色をそろえる）
  pavers = mix(pavers, slab, vSlab);
  vec3 col = pub * w.r + priv * w.g + lawn * w.b + under * w.a + pavers * pav;
  // 右岸の細い下の段（config.js の PLAIN_QUAYS）: 壁沿いの白っぽいコンクリートの遊歩道、その先は水際まで芝（木の下は土）
  // （写真帖 2026 年 5 月: L10-110〜L10-135・K10-057。暗い灰色の舗装に見えていた）
  float qPath = vPlain * (1.0 - smoothstep(${(QUAY_PATH - 0.5).toFixed(1)}, ${(QUAY_PATH + 0.5).toFixed(1)}, vWall));
  vec3 qConc = mix(texture2D(tGround, cp / 6.0).rgb * c_concrete, vec3(0.86, 0.84, 0.8), 0.35) * (0.96 + 0.08 * mid);
  col = mix(col, mix(lawn, under, w.a), vPlain - qPath);
  col = mix(col, qConc, qPath);
  diffuseColor.rgb *= col;
}
`;

function onBeforeCompile(uniforms) {
  return (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float oldTown;\nattribute float quaySlab;\nattribute float quayPlain;\nattribute float quayWall;\nvarying vec2 vCoverPos;\nvarying float vOldTown;\nvarying float vSlab;\nvarying float vPlain;\nvarying float vWall;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvCoverPos = (modelMatrix * vec4(transformed, 1.0)).xz;\nvOldTown = oldTown;\nvSlab = quaySlab;\nvPlain = quayPlain;\nvWall = quayWall;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${NOISE}`)
      .replace('#include <map_fragment>', FRAGMENT);
  };
}

// 駅の構内（ホーム・側線）: 線路の脇でも芝にしない（railBanks）。[緯度, 経度, 半径 m]
const STATION_YARDS = [
  [43.6112, 1.4537, 420], // Matabiau（ホームと北の操車場）
  [43.5940, 1.4171, 110], // Saint-Cyprien – Arènes（航空写真: ホームは Boulevard Gabriel Koenigs の橋の西 180 m）
  [43.5797, 1.4489, 130], // Saint-Agne
  [43.5708, 1.4827, 130], // Montaudran
];
const yardCache = new WeakMap();
function stationYard(proj) {
  if (!proj) return null;
  if (!yardCache.has(proj)) {
    const c = STATION_YARDS.map(([la, lo, r]) => [...proj.project(la, lo), r * r]);
    yardCache.set(proj, (x, z) => c.some(([cx, cz, r2]) => (x - cx) ** 2 + (z - cz) ** 2 < r2));
  }
  return yardCache.get(proj);
}

// 岸壁の下の段の地面の種類を調べる関数（ローカル座標）: false・'slab'（灰色の板の河岸・灰色の広場）・
// { wall: 壁からの距離 m }（config.js の PLAIN_QUAYS の所）。小舗石の岸壁（setts）と段差 2 m 以下は除く。skip(x, z): 除く所（写真で決める庭）
export function quayGroundTest(terrain, inGreySquare, inPavedQuay, skip = () => false) {
  return (x, z) => {
    if (skip(x, z)) return false;
    if (inGreySquare(x, z)) return 'slab';
    const q = terrain.quayBelow?.(x, z, 40);
    if (q == null || q.drop <= 2 || q.setts) return false;
    const k = inPavedQuay(x, z);
    return k === 'plain' ? { wall: q.d } : k;
  };
}

// 1 枚の板: bounds（ローカル座標の範囲）を覆う。cover: { cols, rows, rle }、inOldTown(x, z): 旧市街か、
// parsed: 地図（広場と並木道の名前で覆いを補正する。data/cover.js の coverStamps）
// geometry: 地形のタイルの地面（terrainmesh.js。頂点はワールド座標）。あればそれに重ねて描く（同じ三角形なので地面とぴったり重なる）
// lowQuay(x, z): 岸壁の下の段の地面（quayGroundTest）。'slab'（true も同じ）は小舗石ではなく大きな灰色の花崗岩の板
// （利用者の写真: ラ・ドラードの下の段・ポン・ヌフの橋のたもと）、{ wall } は壁沿いのコンクリートの遊歩道と芝（config.js の PLAIN_QUAYS）
export function buildCoverMesh(cover, bounds, shared, inOldTown = () => false, parsed = null, geometry = null, lowQuay = null, steep = null, terrain = null) {
  const grid = decodeCover(cover);
  const w = bounds.maxX - bounds.minX, h = bounds.maxZ - bounds.minZ;
  let cx = (bounds.minX + bounds.maxX) / 2, cz = (bounds.minZ + bounds.maxZ) / 2;
  let g = geometry;
  if (g) cx = cz = 0;
  else {
    g = new THREE.PlaneGeometry(w, h, SEG, SEG);
    g.rotateX(-Math.PI / 2);
    g.deleteAttribute('uv');
  }
  const pos = g.attributes.position;
  const old = new Float32Array(pos.count), slab = new Float32Array(pos.count), plain = new Float32Array(pos.count), wall = new Float32Array(pos.count).fill(99);
  let anyOld = false;
  for (let i = 0; i < pos.count; i++) {
    const x = cx + pos.getX(i), z = cz + pos.getZ(i), low = lowQuay ? lowQuay(x, z) : false;
    slab[i] = low === 'slab' || low === true ? 1 : 0;
    if (low && low.wall != null) { plain[i] = 1; wall[i] = low.wall; } // 右岸の細い下の段: 壁からの距離で遊歩道と芝に分ける
    if ((old[i] = inOldTown(x, z) && !low ? 1 : 0)) anyOld = true;
  }
  // 下の段の縁の三角形（岸壁の上の段・遠くの川床の頂点）: 壁の側の頂点も遊歩道（壁からの距離 0。旧市街の小舗石にしない）、
  // 川の側は遠く（芝）として、壁の足元に芝・小舗石の細い筋が出ないようにする
  const idx = g.index ? g.index.array : null, nt = idx ? idx.length : pos.count, near = new Float32Array(pos.count).fill(Infinity);
  for (let k = 0; k + 2 < nt; k += 3) {
    const a = idx ? idx[k] : k, b = idx ? idx[k + 1] : k + 1, c = idx ? idx[k + 2] : k + 2;
    const n = plain[a] + plain[b] + plain[c];
    if (n === 0 || n === 3) continue;
    const m = Math.min(plain[a] ? wall[a] : Infinity, plain[b] ? wall[b] : Infinity, plain[c] ? wall[c] : Infinity);
    for (const v of [a, b, c]) if (!plain[v]) near[v] = Math.min(near[v], m);
  }
  for (let i = 0; i < pos.count; i++) {
    if (plain[i] || !(near[i] < QUAY_PATH + 1)) continue;
    plain[i] = 1;
    wall[i] = 0;
    old[i] = 0;
  }
  g.setAttribute('oldTown', new THREE.BufferAttribute(old, 1));
  g.setAttribute('quaySlab', new THREE.BufferAttribute(slab, 1));
  g.setAttribute('quayPlain', new THREE.BufferAttribute(plain, 1));
  g.setAttribute('quayWall', new THREE.BufferAttribute(wall, 1));
  // 旧市街にかかる板だけ、広場の中の印（公道を花崗岩の石畳にする所）を作る
  const mask = parsed && anyOld ? new Uint8Array(grid.cols * grid.rows) : null;
  if (parsed) stampCover(grid, bounds, coverStamps(parsed), mask, inOldTown);
  paveAllees(grid);
  if (parsed) railBanks(grid, bounds, (parsed.rails || []).filter((r) => r.type === 'rail' && !r.bridge), parsed.roads, parsed.areas, stationYard(parsed.proj));
  if (parsed) greenVerges(grid, bounds, parsed.roads.concat((parsed.rails || []).map((r) => ({ pts: r.pts || r, width: 5, type: r.type === 'rail' ? 'rail' : undefined }))), parsed.areas, inOldTown, 9, steep); // 道から離れた公道（盛り土・法面）は芝
  if (terrain?.shore) wildGround(grid, bounds, terrain.shore, terrain.dykeAt, parsed?.roads || []); // 川岸の茂みの下
  // 砂の地面の公園の中の印（公園にかかる板だけ）
  const parks = parsed ? sandParks(parsed.areas).filter((a) => a.bounds.maxX > bounds.minX && a.bounds.minX < bounds.maxX && a.bounds.maxZ > bounds.minZ && a.bounds.minZ < bounds.maxZ) : [];
  let sand = null;
  if (parks.length) {
    sand = new Uint8Array(grid.cols * grid.rows);
    markAreas(sand, grid, bounds, parks, 255);
  }
  const map = coverTexture(grid);
  const plaza = mask || sand ? maskTexture(mask, sand, grid.cols, grid.rows) : NO_PLAZA;
  const uniforms = {
    ...shared.uniforms,
    coverMap: { value: map },
    plazaMap: { value: plaza },
    coverRect: { value: new THREE.Vector4(bounds.minX, bounds.minZ, 1 / w, 1 / h) },
  };
  const mat = new THREE.MeshLambertMaterial({
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -1,
    polygonOffsetUnits: -4,
    stencilWrite: true,
    stencilRef: 1,
    stencilFunc: THREE.NotEqualStencilFunc,
    stencilFail: THREE.KeepStencilOp,
    stencilZFail: THREE.KeepStencilOp,
    stencilZPass: THREE.KeepStencilOp,
  });
  mat.onBeforeCompile = onBeforeCompile(uniforms);
  mat.userData.cover = { grid, bounds }; // テスト・調べもの用（地面の覆いの種類の格子）
  mat.customProgramCacheKey = () => 'ground-cover';
  const m = new THREE.Mesh(g, mat);
  m.position.set(cx, 0, cz);
  m.updateMatrix();
  m.matrixAutoUpdate = false;
  m.renderOrder = shared.order;
  m.receiveShadow = true;
  m.name = 'ground-cover';
  m.userData.dispose = () => {
    map.dispose();
    if (plaza !== NO_PLAZA) plaza.dispose();
    mat.dispose();
  };
  return m;
}
