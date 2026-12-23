// 街路樹・公園の木（InstancedMesh で数千本を 2 回の描画コールで描く）。
// OSM に登録されている木（natural=tree / tree_row）に加え、木の少ない公園には木を補う。
// 樹冠は木ごとに違うこぶのある形（シェーダーで作る）、幹は途中で 2 本に分かれ、街路・運河沿いのプラタナスはまだらな樹皮。
import * as THREE from 'three';
import { mergeGeometries, mergeVertices } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { Grid, closestOnSegment, hash01, mulberry32, pointInPolygon, pointInRing } from '../geo.js';
import { CAR_ROADS } from './parse.js';
import { LEAF_TILE, makeBarkTexture, makeLeafTexture } from './textures.js';

const MAX_TREES = 16000;

// 木の登録が少ない公園に木を補う。isFree(x,z) が false の場所（道・水・建物）には置かない
export function fillParkTrees(areas, mappedTrees, isFree) {
  const out = [];
  const grid = new Grid(30);
  mappedTrees.forEach((p, i) => grid.insertPoint(p[0], p[1], i));
  for (const a of areas) {
    if (a.type !== 'grass' && a.type !== 'forest') continue;
    if (a.area < 600) continue;
    const spacing = a.type === 'forest' ? 7 : 13;
    let existing = 0;
    grid.query(a.bounds.minX, a.bounds.minZ, a.bounds.maxX, a.bounds.maxZ, (i) => {
      const p = mappedTrees[i];
      if (pointInPolygon(p[0], p[1], a)) existing++;
    });
    if (existing > a.area / (spacing * spacing * 3)) continue; // すでに十分登録されている
    const rnd = mulberry32(Math.abs(a.id) % 2147483647);
    for (let x = a.bounds.minX + spacing / 2; x < a.bounds.maxX; x += spacing) {
      for (let z = a.bounds.minZ + spacing / 2; z < a.bounds.maxZ; z += spacing) {
        if (rnd() < 0.35) continue;
        const px = x + (rnd() - 0.5) * spacing * 0.8, pz = z + (rnd() - 0.5) * spacing * 0.8;
        if (pointInPolygon(px, pz, a) && isFree(px, pz)) out.push([px, pz]);
      }
    }
  }
  return out;
}

// 並木道: 個々の木のデータがないとき（IGN データ）に、名前から並木道と分かる通りの両側に木を植える。
// トゥールーズの Allées・Boulevard・Cours・Port（運河沿い）はプラタナス並木が多い
export const TREE_LINED = /^(Allées?|Boulevard|Cours|Port)\b/;

export function streetTrees(roads, isFree, spacing = 11) {
  const out = [];
  for (const r of roads) {
    if (r.bridge || r.tunnel || !TREE_LINED.test(r.name)) continue;
    const off = r.width / 2 + 1.4; // 歩道の上
    let acc = 6;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1];
      const len = Math.hypot(bx - ax, bz - az);
      if (len < 0.01) continue;
      const ux = (bx - ax) / len, uz = (bz - az) / len;
      for (; acc < len; acc += spacing) {
        const px = ax + ux * acc, pz = az + uz * acc;
        for (const side of [1, -1]) {
          const x = px - uz * off * side, z = pz + ux * off * side;
          if (isFree(x, z)) out.push([x, z]);
        }
      }
      acc -= len;
    }
  }
  return out;
}

// プラタナスにする場所: 車道の端から 6 m 以内（街路樹）か、川・運河の岸から 15 m 以内（運河・河岸の並木）
export function planeTreeTest(roadnet, inWater) {
  const car = (s) => CAR_ROADS.has(s.road.type);
  return (x, z) => {
    const s = roadnet.nearestSegment(x, z, roadnet.maxHalfWidth + 6, car);
    if (s && Math.sqrt(s.d2) < s.seg.road.width / 2 + 6) return true;
    return inWater(x + 15, z) || inWater(x - 15, z) || inWater(x, z + 15) || inWater(x, z - 15);
  };
}

// 常緑のタイサンボク（Magnolia grandiflora）の並木（利用者の Street View: Allées Roosevelt の 2 列）。通りの中心線から
// MAGNOLIA_REACH m 以内の木。樹冠は低く（下枝 2.5 m 前後）、密で、つやのある暗い緑。幹は細く滑らかな灰色
const MAGNOLIA_STREETS = /^All[ée]es du Pr[ée]sident Franklin Roosevelt$/i;
const MAGNOLIA_REACH = 16;
export function magnoliaTest(roads) {
  const segs = [];
  for (const r of roads) {
    if (!MAGNOLIA_STREETS.test(r.name || '')) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) segs.push([...r.pts[i], ...r.pts[i + 1]]);
  }
  if (!segs.length) return () => false;
  return (x, z) => segs.some(([ax, az, bx, bz]) => {
    const dx = bx - ax, dz = bz - az, L2 = dx * dx + dz * dz || 1;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / L2));
    return (ax + dx * t - x) ** 2 + (az + dz * t - z) ** 2 < MAGNOLIA_REACH ** 2;
  });
}

// 岸壁の上の並木（利用者の写真 NCM_0106・0109・0125: ラ・ドラードの河岸のプラタナスは上の段の岸壁の縁に立ち、樹冠が
// 下の段の上に張り出す）。LiDAR の木の位置は樹冠の真ん中なので、下の段の壁から QUAY_TREE_REACH m 以内の木は、壁の
// 上の段の側（壁から 2.2 m 奥）へ移す。木のてっぺんの高さはそのまま（段差の分だけ低い木にする）
const QUAY_TREE_REACH = 7;
export function liftQuayTrees(points, terrain) {
  if (!terrain?.quayBelow) return points;
  return points.map((p) => {
    if (p.x == null || !(p.h > 0) || p.abs) return p;
    const q = terrain.quayBelow(p.x, p.z, QUAY_TREE_REACH);
    if (!q || q.drop < 2.5 || p.h - q.drop < 5) return p;
    return { ...p, x: q.x - q.nx * 2.2, z: q.z - q.nz * 2.2, h: p.h - q.drop };
  });
}

// 木のない広場（利用者の写真: キャピトル広場には木がない。LiDAR が街灯・日よけ・パラソルを木と見てしまう）
const TREELESS_PLAZAS = /^Place du Capitole$/i;
export function treelessTest(areas) {
  const rings = areas.filter((a) => a.type === 'plaza' && TREELESS_PLAZAS.test(a.name || '')).map((a) => a.outer);
  return (x, z) => rings.some((r) => pointInRing(x, z, r));
}

// 墓地の中（地図の墓地の外形）。墓地の木は糸杉（写真帖 I14-093〜J14-032 Terre-Cabade・M08-038・M08-188 Saint-Cyprien:
// 塀の上に細い円柱の濃い緑の糸杉が並ぶ）
export function cemeteryTest(areas) {
  const cems = areas.filter((a) => a.type === 'cemetery');
  return (x, z) => cems.some((a) => x >= a.bounds.minX && x <= a.bounds.maxX && z >= a.bounds.minZ && z <= a.bounds.maxZ && pointInRing(x, z, a.outer));
}

// ---------------------------------------------------------------- 木の形
// LiDAR の「木」は、数本の木の樹冠がつながった塊のことがある（半径 9 m・高さ 6 m など）。そのまま作ると平たい板になるので、
// 樹冠は「高さ（半分）が半径の CROWN_ASPECT 倍以上」（写真の街路のプラタナスは幅と同じくらいの高さの樹冠）の形に限り、その形が木の高さ（幹の下枝の高さより上）に収まる
// 半径まで抑える（crownLimit）。抑えた半径の 1.4 倍より横に広い塊は、塊の向き（分からないので種から決める）に沿って
// 2〜3 本の木に分ける。canPlace(x, z) が false の場所（道路・水・建物）には分けた木を置かない。
// 返す木: { x, z, y, r: 樹冠の半径, crownH: 樹冠の高さの半分, crownY: 樹冠の中心の高さ, trunkH, seed }
export const CROWN_ASPECT = 1;

// 高さ h の木の、下枝の高さ（bottom）と樹冠の半径の上限（rmax）
export function crownLimit(h) {
  // 下枝の高さ: 高さの 4 割弱、高い木ほど高く（利用者の写真: 街路・河岸の高さ 15〜20 m のプラタナスは下枝が 6〜8 m で、
  // 樹冠の下に通りの家並みと空が見える）
  const bottom = Math.max(1.6, Math.min(h * 0.36 + Math.max(0, h - 14) * 0.15, 8.5));
  return { bottom, rmax: Math.max(1.5, Math.min(0.45 * h + 1, (h - bottom) / (2 * CROWN_ASPECT))) };
}

// プラタナスの樹冠は葉の塊に分けるので、平たい板にならない。街路写真帖の並木（Boulevard d'Arcole・Lazare Carnot）の樹冠は
// 高さより幅が広いので、高さ（半分）が半径の PLANE_ASPECT 倍まで横に広げる
export const PLANE_ASPECT = 0.75;
export function planeCrownLimit(h) {
  const { bottom } = crownLimit(h);
  return { bottom, rmax: Math.max(1.5, Math.min(0.5 * h + 1, (h - bottom) / (2 * PLANE_ASPECT))) };
}

// groundH(x, z): 地面の高さ（地形）。abs の付いた点（川岸の土手の木）は y がそのまま高さ。isPlane(x, z): プラタナスにする場所
export function shapeTrees(points, canPlace = () => true, groundH = null, isPlane = null) {
  const out = [];
  for (const t of points) {
    const x = t.x ?? t[0], z = t.z ?? t[1], y = t.abs ? t.y : (t.y ?? 0) + (groundH ? groundH(x, z) : 0);
    const seed = treeSeed(x, z);
    if (t.shrub) {
      // 川岸の低木（riverbank.js）: 地面まで葉のある塊。下の 2 割は土の中（根元が見えない）
      out.push({ x, z, y, r: t.r, crownH: t.h * 0.6, crownY: t.h * 0.42, trunkH: 0, shrub: true, seed });
      continue;
    }
    if (t.wild) {
      // 川辺の林の木: 根元近くから葉が茂る。道に張り出す木（low）は下枝を高く
      const bottom = Math.min(t.low ?? 0.5 + hash01(seed, 9) * 0.9, t.h * 0.5), crownH = (t.h - bottom) / 2;
      out.push({ x, z, y, r: Math.max(1.8, Math.min(t.r * 1.05, crownH * 1.2)), crownH, crownY: bottom + crownH, trunkH: bottom + crownH * 0.6, wild: true, seed });
      continue;
    }
    if (!(t.h > 0) || !(t.r > 0)) {
      // 大きさの分からない木（OSM・並木道・公園に補った木）
      const r = 2.4 + hash01(seed, 1) * 2.4;
      const trunkH = 3.4 + hash01(seed, 2) * 2.4;
      const crownH = r * (1 + hash01(seed, 4) * 0.25);
      out.push({ x, z, y, r, crownH, crownY: trunkH + crownH * 0.9, trunkH, seed });
      continue;
    }
    const R = t.r * 1.05;
    const plane = !!isPlane?.(x, z), limit = plane ? planeCrownLimit : crownLimit, aspect = plane ? PLANE_ASPECT : CROWN_ASPECT;
    const { rmax } = limit(t.h);
    const n = R > 2.2 * rmax ? 3 : R > 1.4 * rmax ? 2 : 1;
    const ang = hash01(seed, 8) * Math.PI;
    const ux = Math.cos(ang), uz = Math.sin(ang);
    let placed = 0;
    for (let k = 0; k < n; k++) {
      const off = n === 1 ? 0 : ((2 * k + 1) / n - 1) * R; // 塊の直径を n 等分した中心
      let px = x + ux * off, pz = z + uz * off;
      if (off !== 0 && !canPlace(px, pz)) {
        if (k < n - 1 || placed) continue;
        [px, pz] = [x, z]; // 1 本も置けなければ元の位置に 1 本
      }
      const h = t.h * (n === 1 || off === 0 ? 1 : 0.85 + hash01(seed, 10 + k) * 0.15);
      const lim = limit(h);
      const r = Math.max(1.5, Math.min(n === 1 ? R : Math.max((R / n) * 1.3, lim.rmax * 0.75), lim.rmax));
      // 樹冠は下枝の高さより上。細長くなりすぎないように（そのぶん幹が伸びる）
      const crownH = Math.max(aspect * r, Math.min((h - lim.bottom) / 2, r * 1.3));
      const crownY = Math.max(crownH * 0.75, h - crownH);
      out.push({ x: px, z: pz, y, r, crownH, crownY, trunkH: crownY - crownH * 0.4, seed: seed + k * 7919 });
      placed++;
    }
  }
  return out;
}

const treeSeed = (x, z) => Math.floor(x * 7.13) * 31 + Math.floor(z * 3.71);

// 樹冠の土台: 球の表面を少しでこぼこにした形（葉の塊らしく）。木ごとの大きなこぶはシェーダーで付ける（LUMPS_GLSL）
function lumpyCrown() {
  let g = new THREE.IcosahedronGeometry(1, 1); // 80 面（1 万本で 80 万面）
  g.deleteAttribute('normal');
  g.deleteAttribute('uv');
  g = mergeVertices(g); // 頂点を共有させて滑らかな陰影にする
  const pos = g.attributes.position;
  const v = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i);
    const n = Math.sin(v.x * 5.1 + v.y * 2.3) * Math.cos(v.z * 4.7 - v.y * 3.1) + Math.sin(v.x * 3.7 - v.z * 4.3) * 0.5;
    v.multiplyScalar(0.92 * (1 + n * 0.07)); // こぶの分だけ小さく
    if (v.y < 0) v.y *= 0.95; // 下側はほんの少し平ら（平らすぎると下から見て板のよう）
    pos.setXYZ(i, v.x, v.y, v.z);
  }
  g.computeVertexNormals();
  return g;
}

// 糸杉の樹冠（写真帖 I14-093・J14-032）: 下が少し細く、中ほどが一番太く、上へ尖る紡錘形。y は -1〜1（樹冠の中心からの高さの
// 半分で拡大）、半径は最大 1。葉の重なりの縦の筋とでこぼこは頂点で付ける（丸い樹冠の大きなこぶは、縦に引き伸ばすと
// 先が細い旗のように飛び出したので使わない）
function cypressCrown() {
  const prof = [[0.5, -1], [0.85, -0.75], [1, -0.3], [0.95, 0.15], [0.78, 0.5], [0.5, 0.78], [0.22, 0.94], [0, 1]];
  const pts = prof.map(([r, y]) => new THREE.Vector2(r, y));
  let g = new THREE.LatheGeometry(pts, 12);
  g.deleteAttribute('normal');
  g.deleteAttribute('uv');
  g = mergeVertices(g);
  const pos = g.attributes.position;
  const v = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i);
    const a = Math.atan2(v.z, v.x);
    const k = 1 + Math.sin(a * 4 + v.y * 7.3) * 0.07 + Math.sin(a * 7 - v.y * 11.1) * 0.05;
    pos.setXYZ(i, v.x * k, v.y, v.z * k);
  }
  g.computeVertexNormals();
  return g;
}

// 幹: 高さの 6 割ほどで 2 本に分かれる（プラタナスのように）。高さ 1 に正規化（木ごとに幹の高さで拡大するので、
// 太さも高さに比例する: 高さ 8 m で直径約 0.45 m）。UV: u = 幹の周り、v = 高さ（約 1 m で 1 周の樹皮の模様）
function forkedTrunk() {
  const parts = [];
  const main = new THREE.CylinderGeometry(0.021, 0.028, 0.62, 5, 1, true);
  main.translate(0, 0.31, 0);
  parts.push(main.toNonIndexed());
  for (const s of [1, -1]) {
    const b = new THREE.CylinderGeometry(0.011, 0.018, 0.48, 4, 1, true);
    b.translate(0, 0.24, 0);
    b.rotateZ(s * 0.34);
    b.rotateY(s > 0 ? 0.3 : -0.2);
    b.translate(0, 0.56, 0);
    parts.push(b.toNonIndexed());
  }
  const g = mergeGeometries(parts);
  const uv = g.attributes.uv, pos = g.attributes.position;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * 1.5, pos.getY(i) * 8);
  return g;
}

// 木ごとの大きなこぶ（3〜5 個）を、樹冠の頂点を法線の向きに押し出して作る。こぶの向き・大きさは、
// 木の位置（インスタンスの行列の平行移動）から作る種で決まるので、同じ形の木が並ばない。
// 法線もこぶに合わせて傾けるので、こぶの日の当たらない側は暗くなる。影（customDepthMaterial）も同じ形にする
const LUMPS_GLSL = `
  float lumpHash(vec2 p, float k) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + k * 37.719) * 43758.5453); }
  vec3 crownLumps(vec3 p, vec3 n, out vec3 nOut) {
    #ifdef USE_INSTANCING
      vec2 sd = floor(instanceMatrix[3].xz * 4.0) * 0.25;
    #else
      vec2 sd = vec2(0.0);
    #endif
    sd = mod(sd, 997.0);
    float f = 0.0;
    vec3 g = vec3(0.0);
    float count = 3.0 + floor(lumpHash(sd, 1.0) * 2.99);
    for (int i = 0; i < 5; i++) {
      float fi = float(i);
      if (fi >= count) break;
      float az = lumpHash(sd, fi + 2.0) * 6.2832;
      float el = mix(-0.25, 1.0, lumpHash(sd, fi + 9.0));
      vec3 d = vec3(cos(az) * cos(el), sin(el), sin(az) * cos(el));
      float a = mix(0.09, 0.22, lumpHash(sd, fi + 17.0));
      float c = max(0.0, dot(n, d));
      f += a * c * c;
      g += a * 2.0 * c * (d - dot(n, d) * n);
    }
    nOut = normalize(n - g * 0.6);
    return p + n * f;
  }
`;

// 葉の塊のまだら模様と、樹冠の下側の陰（UV を使わず、樹冠の中の位置から 3D ノイズで作る）。
// lumps: false なら大きなこぶは付けない（糸杉の紡錘形。縦に伸ばした樹冠のこぶは先が旗のように飛び出す）
// 葉の描き方: 遠くは 3D ノイズの濃淡と縁の穴、近く（約 45 m まで）は葉のテクスチャ（textures.js の makeLeafTexture）を木の大きさに
// よらず同じ寸法で三方向から投影する（ノイズだけでは、目の前の茂みが滑らかな岩のように見えた）
const LEAF_VERT = `
  #ifdef USE_INSTANCING
    vLeafW = vLeafPos * vec3(length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz), length(instanceMatrix[2].xyz)) + fract(instanceMatrix[3].xzx * vec3(0.371, 0.513, 0.917)) * ${LEAF_TILE.toFixed(1)};
  #else
    vLeafW = vLeafPos;
  #endif
  vLeafN = objectNormal;`;
let leafTexture = null;
function leafShading(material, { lumps = true } = {}) {
  if (typeof document !== 'undefined') leafTexture ||= makeLeafTexture();
  material.onBeforeCompile = (shader) => {
    shader.uniforms.leafMap = { value: leafTexture };
    shader.uniforms.leafMean = { value: leafTexture?.userData.mean ?? 0.4 };
    const vary = 'varying vec3 vLeafPos;\nvarying vec3 vLeafW;\nvarying vec3 vLeafN;';
    shader.vertexShader = lumps
      ? shader.vertexShader
        .replace('#include <common>', `#include <common>\n${vary}\n${LUMPS_GLSL}`)
        .replace('#include <beginnormal_vertex>', '#include <beginnormal_vertex>\nvec3 lumpN;\nvec3 lumpP = crownLumps(position, objectNormal, lumpN);\nobjectNormal = lumpN;')
        .replace('#include <begin_vertex>', `#include <begin_vertex>\ntransformed = lumpP;\nvLeafPos = lumpP;\n${LEAF_VERT}`)
      : shader.vertexShader
        .replace('#include <common>', `#include <common>\n${vary}`)
        .replace('#include <begin_vertex>', `#include <begin_vertex>\nvLeafPos = position;\n${LEAF_VERT}`);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>
        ${vary}
        uniform sampler2D leafMap;
        uniform float leafMean;
        float leafHash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
        float leafNoise(vec3 x) {
          vec3 i = floor(x), f = fract(x);
          f = f * f * (3.0 - 2.0 * f);
          return mix(mix(mix(leafHash(i), leafHash(i + vec3(1, 0, 0)), f.x), mix(leafHash(i + vec3(0, 1, 0)), leafHash(i + vec3(1, 1, 0)), f.x), f.y),
                     mix(mix(leafHash(i + vec3(0, 0, 1)), leafHash(i + vec3(1, 0, 1)), f.x), mix(leafHash(i + vec3(0, 1, 1)), leafHash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
        }
        float leafSpray(vec3 p, vec3 n) {
          vec3 w = pow(abs(n), vec3(6.0));
          w /= w.x + w.y + w.z + 1e-4;
          p /= ${LEAF_TILE.toFixed(1)};
          return texture2D(leafMap, p.zy).r * w.x + texture2D(leafMap, p.xz + 0.37).r * w.y + texture2D(leafMap, p.xy + 0.71).r * w.z;
        }`)
      .replace('#include <color_fragment>', `#include <color_fragment>
        float leaf = leafNoise(vLeafPos * 5.0) * 0.55 + leafNoise(vLeafPos * 13.0) * 0.45;
        float spray = leafSpray(vLeafW, vLeafN), clump = leafNoise(vLeafW * 1.7) - 0.5, sprayD = spray - leafMean + clump * 0.45; // 約 60 cm の枝の塊
        diffuseColor.rgb *= (0.72 + leaf * 0.56) * (0.74 + 0.26 * smoothstep(-0.9, 0.6, vLeafPos.y));
        // 手前の葉は明るく黄み、奥は暗く青み
        diffuseColor.rgb *= max(vec3(0.16), vec3(1.0) + sprayD * vec3(1.5, 1.4, 1.1));`)
      // 樹冠の縁（面が視線と平行に近い所）は葉の塊のすき間から向こうが見える: 3D ノイズ・葉の重なりの低い所で穴をあけ、輪郭をぎざぎざに
      .replace('#include <normal_fragment_begin>', `#include <normal_fragment_begin>
        float facing = abs(dot(normal, normalize(vViewPosition)));
        float leafNear = 1.0 - smoothstep(18.0, 45.0, length(vViewPosition));
        float gaps = mix(leafNoise(vLeafPos * 8.0) * 0.6 + leafNoise(vLeafPos * 19.0) * 0.4, spray + 0.5 - leafMean + clump * 0.9, leafNear);
        if (gaps < (mix(0.6, 0.72, leafNear) - facing) * 1.9) discard;
        // 樹冠の中にも小さなすき間（街路写真帖のプラタナス: 葉の間から空が点々と見える）
        if (gaps < mix(0.16, -0.12, leafNear)) discard;`);
  };
  material.customProgramCacheKey = () => 'leaf-shading-v5';
}

// 樹冠の影の形もこぶに合わせる
function lumpyDepthMaterial() {
  const m = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
  m.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\n${LUMPS_GLSL}`)
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvec3 lumpN;\ntransformed = crownLumps(position, normal, lumpN);');
  };
  m.customProgramCacheKey = () => 'leaf-depth';
  return m;
}

// 葉の色: プラタナス（街路・運河・河岸）は黄みのオリーブ色、公園などの木はいろいろな緑（写真の樹冠は #414c1f〜#645731）
const LEAF = {
  // 街路写真帖の並木のプラタナス（Boulevard Lazare Carnot・Allées Jules Guesde）は日の当たる葉が明るい黄緑
  plane: ['#6d8239', '#788c41', '#647935', '#829648', '#71863e'],
  other: ['#5b7034', '#667a3a', '#52682f', '#6d7c3d', '#587036', '#5f7440', '#737c37', '#4f6033'],
  magnolia: ['#46552a', '#4f5e2c', '#5a6630', '#4a5928'], // 写真 #4f5a2a〜#7e784d（日なたの上は黄緑）
  cypress: ['#2f3d24', '#34432a', '#2a3822', '#3a4a2c'], // 糸杉の濃い緑
  // 川辺の林と低木（写真帖 M09-042・N09-051・K08-008 と航空写真: 暗い緑のポプラ・ハンノキに、灰色がかった柳が交じる）
  wild: ['#4c5e31', '#566b35', '#61753a', '#445429', '#6d7d49', '#5a6d3c', '#748152'],
};
// 幹の色（樹皮の模様に掛ける）: プラタナスはまだらな樹皮をそのまま、ほかの木は暗い灰褐色
// （プラタナスは街路写真帖の並木の幹: 灰緑とクリーム色のまだらで、白っぽすぎない）
const BARK_TINT = { plane: '#c8c4b2', other: '#7a6c5e', magnolia: '#85837e', cypress: '#6e6158', wild: '#6f665a' };

let barkTexture = null;
const CYPRESS_MAX_R = 4.5; // Terre-Cabade の LiDAR の木の 9 割（数本の糸杉がつながった塊も糸杉に）

// points: [x, z]（大きさは推定）か { x, z, y, h, r }（LiDAR で測った高さと枝の広がり）。
// isPlane(x, z): プラタナス（まだらな樹皮・オリーブ色の葉）にする場所、canPlace(x, z): 塊を分けた木を置ける場所。
// group.userData.trunks に、実際に幹を立てた位置（当たり判定用）を入れる
export function buildTrees(points, { isPlane = () => false, isMagnolia = () => false, isCypress = () => false, canPlace = () => true, groundH = null } = {}) {
  const src = points.length > MAX_TREES ? points.filter((_, i) => i % Math.ceil(points.length / MAX_TREES) === 0) : points;
  const trees = shapeTrees(src, canPlace, groundH, isPlane);
  const n = trees.length;
  const group = new THREE.Group();
  group.name = 'trees';
  group.userData.points = src;
  group.userData.trunks = trees.filter((t) => !t.shrub).map((t) => [t.x, t.z]);
  if (!n) return group;

  if (typeof document !== 'undefined') barkTexture ||= makeBarkTexture(); // Node（テストの自動走行）ではテクスチャなし
  const trunkMat = new THREE.MeshLambertMaterial({ map: barkTexture });
  const crownMat = new THREE.MeshLambertMaterial({ color: '#ffffff' });
  leafShading(crownMat);
  const nTrunks = group.userData.trunks.length;
  const trunks = new THREE.InstancedMesh(forkedTrunk(), trunkMat, Math.max(1, nTrunks));
  trunks.count = nTrunks;
  // 墓地の木は糸杉。ただし横に広い木（樹冠の半径 CYPRESS_MAX_R m 超: 写真帖 M08-004・I14-099 の杉・松・葉の落ちた大木）はそのまま
  const kinds = trees.map((t) => (t.shrub || t.wild ? 'wild' : t.r <= CYPRESS_MAX_R && isCypress(t.x, t.z) ? 'cypress' : isMagnolia(t.x, t.z) ? 'magnolia' : isPlane(t.x, t.z) ? 'plane' : 'other'));
  // プラタナスは樹冠を数個の葉の塊（planeLobes）に分け、太い枝で幹とつなぐ
  // 川辺の木は、上の塊のまわりに低い塊を重ねる（wildLobes）
  const lobes = trees.map((t, i) => (kinds[i] === 'plane' ? planeLobes(t) : t.wild ? wildLobes(t) : null));
  const nCyp = kinds.filter((k) => k === 'cypress').length; // 糸杉は専用の紡錘形の樹冠
  const nCrowns = lobes.reduce((a, l) => a + (l ? l.length : 1), 0) - nCyp;
  const nLimbs = lobes.reduce((a, l, i) => a + (l && kinds[i] === 'plane' ? l.length - 1 : 0), 0);
  const crowns = new THREE.InstancedMesh(lumpyCrown(), crownMat, nCrowns);
  crowns.customDepthMaterial = lumpyDepthMaterial();
  const limbs = nLimbs ? new THREE.InstancedMesh(limbGeometry(), trunkMat, nLimbs) : null;
  let cyps = null;
  if (nCyp) {
    const cypMat = new THREE.MeshLambertMaterial({ color: '#ffffff' });
    leafShading(cypMat, { lumps: false });
    cyps = new THREE.InstancedMesh(cypressCrown(), cypMat, nCyp);
    cyps.name = 'cypress-crowns';
  }
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const s = new THREE.Vector3();
  const p = new THREE.Vector3();
  const col = new THREE.Color();
  const Y = new THREE.Vector3(0, 1, 0);
  const dir = new THREE.Vector3();
  const ql = new THREE.Quaternion();
  let ci = 0, li = 0, yi = 0, ti = 0;
  for (let i = 0; i < n; i++) {
    const t = trees[i];
    const kind = kinds[i];
    if (kind === 'magnolia') {
      // 低い下枝（2.6 m）から木の高さまでの、細めの卵形の樹冠
      const top = t.crownY + t.crownH;
      t.r = Math.min(t.r, 3.4);
      t.crownH = Math.max(t.r, (top - 2.6) / 2);
      t.crownY = top - t.crownH;
      t.trunkH = Math.max(1.2, t.crownY - t.crownH * 0.6);
    }
    if (kind === 'cypress') {
      // 糸杉: 根元近く（0.6 m）から木の高さ（8 m 以上）までの、半径 0.8〜1.3 m の細い円柱の樹冠
      const top = Math.max(t.crownY + t.crownH, 8 + hash01(t.seed, 8) * 4);
      t.r = 0.8 + hash01(t.seed, 9) * 0.5;
      t.crownH = (top - 0.6) / 2;
      t.crownY = 0.6 + t.crownH;
      t.trunkH = 0.6;
    }
    q.setFromAxisAngle(Y, hash01(t.seed, 3) * Math.PI * 2);
    // 幹は分かれ目が樹冠の中に隠れる高さまで。太さは木ごとに少し変える
    const th = t.trunkH + t.crownH * 0.55;
    const thick = (0.85 + hash01(t.seed, 6) * 0.4) * (kind === 'plane' ? 0.95 : kind === 'magnolia' ? 0.75 : kind === 'cypress' ? 0.3 : 1);
    if (!t.shrub) {
      m.compose(p.set(t.x, t.y, t.z), q, s.set(th * thick, th, th * thick));
      trunks.setMatrixAt(ti, m);
      trunks.setColorAt(ti++, col.set(BARK_TINT[kind]));
    }
    const greens = LEAF[kind];
    if (lobes[i]) {
      // 葉の塊（色も塊ごとに少し変える）と、幹の分かれ目（幹の高さの 6 割）から横の塊の中ほどへ延びる太い枝
      const fork = [t.x, t.y + th * 0.6, t.z];
      lobes[i].forEach((L, k) => {
        m.compose(p.set(t.x + L.dx, t.y + L.y, t.z + L.dz), q.setFromAxisAngle(Y, L.rot), s.set(L.rx, L.ry, L.rz));
        crowns.setMatrixAt(ci, m);
        crowns.setColorAt(ci++, col.set(greens[Math.floor(hash01(t.seed, 30 + k) * greens.length)]));
        if (k === 0 || kind !== 'plane') return;
        const to = [t.x + L.dx * 0.8, t.y + L.y - L.ry * 0.15, t.z + L.dz * 0.8];
        dir.set(to[0] - fork[0], to[1] - fork[1], to[2] - fork[2]);
        const len = dir.length();
        ql.setFromUnitVectors(Y, dir.normalize());
        const rad = th * 0.014 * thick;
        m.compose(p.set(...fork), ql, s.set(rad, len, rad));
        limbs.setMatrixAt(li, m);
        limbs.setColorAt(li++, col.set(BARK_TINT.plane));
      });
      continue;
    }
    if (kind === 'cypress') {
      m.compose(p.set(t.x, t.y + t.crownY, t.z), q, s.set(t.r, t.crownH, t.r));
      cyps.setMatrixAt(yi, m);
      cyps.setColorAt(yi++, col.set(greens[Math.floor(hash01(t.seed, 5) * greens.length)]));
      continue;
    }
    // 樹冠は木ごとに少し楕円に（向きは幹と同じく種で回す）
    const squash = (hash01(t.seed, 7) - 0.5) * 0.2;
    m.compose(p.set(t.x, t.y + t.crownY, t.z), q, s.set(t.r * (1 + squash), t.crownH, t.r * (1 - squash)));
    crowns.setMatrixAt(ci, m);
    crowns.setColorAt(ci++, col.set(greens[Math.floor(hash01(t.seed, 5) * greens.length)]));
  }
  trunks.castShadow = crowns.castShadow = true;
  trunks.receiveShadow = crowns.receiveShadow = true;
  trunks.computeBoundingSphere();
  crowns.computeBoundingSphere();
  group.add(trunks, crowns);
  if (limbs) {
    limbs.castShadow = limbs.receiveShadow = true;
    limbs.computeBoundingSphere();
    group.add(limbs);
  }
  if (cyps) {
    cyps.castShadow = cyps.receiveShadow = true;
    cyps.computeBoundingSphere();
    group.add(cyps);
  }
  return group;
}

// 川辺の林の木の葉の塊: 真ん中の高い塊と、そのまわりの低い 2〜3 個の塊（下の端は元の樹冠と同じ高さ）。1 つの楕円では風船に見える
export function wildLobes(t) {
  const h = (k) => hash01(t.seed, k), n = t.r > 3.2 ? 3 : 2, base = t.crownY - t.crownH;
  const out = [{ dx: 0, dz: 0, y: base + t.crownH * 1.12, rx: t.r * 0.72, ry: t.crownH * 0.9, rz: t.r * 0.72, rot: h(40) * 6.28 }];
  const a0 = h(41) * Math.PI * 2;
  for (let k = 0; k < n; k++) {
    const a = a0 + ((k + h(42 + k) * 0.5) / n) * Math.PI * 2, r = t.r * (0.5 + h(46 + k) * 0.16), ry = t.crownH * (0.5 + h(50 + k) * 0.24);
    out.push({ dx: Math.cos(a) * (t.r - r), dz: Math.sin(a) * (t.r - r), y: base + ry, rx: r, ry, rz: r * 0.9, rot: h(54 + k) * 6.28 });
  }
  return out;
}

// プラタナスの樹冠（街路写真帖の並木: 高い幹が 3〜5 本の太い枝に分かれ、枝ごとの葉の塊が不規則に重なって、塊のあいだと下に
// 枝と空が見える。1 つの丸い樹冠では「棒付きの飴」に見えた）: 真ん中の上の塊と、まわりに 2〜4 個の塊。全体の外形は元の樹冠
// （半径 r・高さの半分 crownH・中心 crownY）にほぼ収まり、下の端は元より高い（下枝の高い並木）。
// 返す塊: { dx, dz: 幹からの横のずれ, y: 中心の高さ（根元から）, rx, ry, rz: 半径, rot: 回転 }。先頭が真ん中の塊
export function planeLobes(t) {
  const h = (k) => hash01(t.seed, 40 + k);
  const K = t.r > 4 ? 5 : t.r > 2.8 ? 4 : 3;
  const out = [{ dx: (h(0) - 0.5) * 0.3 * t.r, dz: (h(1) - 0.5) * 0.3 * t.r, y: t.crownY + t.crownH * 0.32, rx: t.r * 0.68, ry: t.crownH * 0.66, rz: t.r * 0.64, rot: h(2) * 6.28 }];
  const a0 = h(3) * Math.PI * 2;
  for (let k = 1; k < K; k++) {
    const a = a0 + (k * Math.PI * 2) / (K - 1) + (h(4 + k) - 0.5) * 0.7, off = t.r * (0.38 + 0.16 * h(10 + k));
    const rr = t.r * (0.54 + 0.12 * h(16 + k));
    out.push({
      dx: Math.cos(a) * off, dz: Math.sin(a) * off,
      y: t.crownY + t.crownH * (-0.15 + 0.32 * h(22 + k)),
      rx: rr, ry: t.crownH * (0.55 + 0.12 * h(28 + k)), rz: rr * (0.85 + 0.2 * h(34 + k)), rot: h(46 + k) * 6.28,
    });
  }
  return out;
}

// 太い枝: 根元が原点、+Y へ長さ 1、半径 1 から先で 0.55（行列で太さと長さを決める）。UV は幹と同じ樹皮の模様
function limbGeometry() {
  const g = new THREE.CylinderGeometry(0.55, 1, 1, 5, 1, true);
  g.translate(0, 0.5, 0);
  const uv = g.attributes.uv, pos = g.attributes.position;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * 1.5, pos.getY(i) * 3);
  return g;
}

// 車道・小道の上に立つ木を道の外へ寄せる。LiDAR の木の位置は樹冠のてっぺんで、歩道に立つ街路樹は樹冠が車道の上へ
// 張り出すので、幹が車道の中に立ってしまう（利用者の指摘: 車道に街路樹が立っている）。
// 車道（CAR_ROADS・生活道路・サービス道路）の縁から CURB_IN m 以内に立つ木は、近い側の縁石の外 CURB_OUT m（歩道の上）へ、
// 自転車道・歩道・小道の上の木は道の縁の外 0.6 m へ動かす。動かした先がほかの道の上・ok(x, z) が false（水・建物）なら
// 反対側を試し、だめなら捨てる。動かした木がほかの木と GAP m 以内に重なるときも捨てる。
// roadnet: RoadNetwork（nearestSegment・maxHalfWidth）。返り値は新しい配列（動かさない木は同じ物）
const CURB_IN = 0.9, CURB_OUT = 1.1, MOVED_GAP = 2.5;
const DRIVE = new Set([...CAR_ROADS, 'living_street', 'service', 'motorway', 'motorway_link']);
export function curbTrees(points, roadnet, ok = () => true) {
  const live = (s) => !s.road.tunnel && !s.road.bridge && (s.road.layer || 0) >= 0 && s.road.type !== 'steps' && s.road.type !== 'pedestrian'; // 歩行者の通り・広場の木はそのまま
  const margin = (road) => (DRIVE.has(road.type) ? CURB_IN : 0.4);
  // 動かした先が、どれかの道（隣の歩道・自転車道も）の上か
  const blocked = (x, z) => roadnet.onRoad(x, z, CURB_IN - 0.05, (s) => live(s) && DRIVE.has(s.road.type)) || roadnet.onRoad(x, z, 0.35, live);
  const kept = [], moved = [];
  for (const p of points) {
    if (p.x == null || p.abs) {
      kept.push(p);
      continue;
    }
    // 木がかかっている道のうち、いちばん深く入っているもの（中心線が近いとは限らない: 広い車道の脇の細い歩道）
    let n = null, deep = 0;
    roadnet.segGrid.queryPoint(p.x, p.z, roadnet.maxHalfWidth + 1.2, (i) => {
      const sg = roadnet.segs[i];
      if (!live(sg)) return;
      const c = closestOnSegment(p.x, p.z, sg.ax, sg.az, sg.bx, sg.bz), pen = sg.road.width / 2 + margin(sg.road) - Math.sqrt(c.d2);
      if (pen > deep) {
        deep = pen;
        n = { seg: sg, ...c };
      }
    });
    if (!n) {
      kept.push(p);
      continue;
    }
    const road = n.seg.road, half = road.width / 2;
    const s = n.seg, L = Math.hypot(s.bx - s.ax, s.bz - s.az) || 1;
    let nx = -(s.bz - s.az) / L, nz = (s.bx - s.ax) / L;
    const side = (p.x - n.x) * nx + (p.z - n.z) * nz;
    if (side < 0 || (side === 0 && treeSeed(p.x, p.z) % 2)) [nx, nz] = [-nx, -nz];
    const out = half + (DRIVE.has(road.type) ? CURB_OUT : 0.6);
    let placed = null;
    for (const sg of [1, -1]) {
      const x = n.x + nx * out * sg, z = n.z + nz * out * sg;
      if (!blocked(x, z) && ok(x, z)) {
        placed = { ...p, x, z };
        break;
      }
    }
    if (placed) moved.push(placed);
  }
  if (!moved.length) return kept;
  const grid = new Grid(8);
  for (const p of kept) if (p.x != null) grid.insertPoint(p.x, p.z, p);
  for (const p of moved) {
    let near = false;
    grid.queryPoint(p.x, p.z, MOVED_GAP, (q) => {
      if (!near && Math.hypot(q.x - p.x, q.z - p.z) < MOVED_GAP) near = true;
    });
    if (near) continue;
    grid.insertPoint(p.x, p.z, p);
    kept.push(p);
  }
  return kept;
}

// 橋面の下（橋の幅の中）か。河岸から生えた木の幹が橋面を突き抜けて、橋の上の当たり判定になるのを防ぐ（Pont Saint-Pierre の
// 西の端で、橋の下の木の幹に自転車が止められた）
export function underDeck(terrain, x, z) {
  return !!(terrain && !terrain.flat && ((terrain.deckGrid && terrain.deck(x, z) != null) || terrain.rail?.inDeck(x, z)));
}

// 橋の縁に並ぶ偽の木か。事前取得の木は「表面の高さ − 地面の高さ」の山から見つけるので、道の線の幅より広い橋では、橋の縁（欄干・街灯）が
// 高さ 5〜15 m の木に見えていた（3 km 以内に約 250 本。Pont Neuf の南の縁・Pont Pompidou・運河の橋）。橋面から r m 以内に
// 立ち、根元が橋面より 2 m 以上低く、てっぺんが橋面の高さ（−1〜+3 m）のものを除く
export function deckEdgeTree(terrain, { x, z, h }, r = 4) {
  if (!terrain || terrain.flat || !terrain.deckGrid || !(h < 25)) return false;
  const g = terrain.top(x, z);
  for (const f of [0.4, 1]) {
    for (let k = 0; k < 8; k++) {
      const a = (k * Math.PI) / 4, y = terrain.deck(x + Math.cos(a) * r * f, z + Math.sin(a) * r * f);
      if (y != null && g < y - 2 && g + h > y - 1 && g + h < y + 3) return true;
    }
  }
  return false;
}

// 写真で決まる木（LiDAR で見つからなかった並木）。[緯度, 経度]、h: 高さ m、r: 樹冠の半径 m。
// Place Intérieure Saint-Cyprien の南北の広場のプラタナス（航空写真 2024・利用者の Street View 210226）
const PHOTO_TREES = [
  { h: 12, r: 4, at: [[43.598133, 1.431365], [43.598149, 1.431449], [43.598158, 1.431527], [43.59817, 1.431594], [43.598101, 1.43146], [43.598085, 1.431382], [43.598113, 1.431544], [43.598141, 1.4317], [43.598202, 1.431761], [43.598222, 1.431834], [43.59819, 1.431672], [43.597822, 1.431477], [43.597786, 1.431583], [43.597802, 1.431655], [43.59781, 1.431728], [43.597879, 1.431789], [43.597838, 1.431895], [43.597855, 1.431973], [43.59791, 1.431956], [43.597762, 1.431499], [43.597826, 1.431817]] },
];
// treePts に、range(x, z) の中の写真の木を足す（すでに gap m 以内に木がある所は足さない）
export function addPhotoTrees(treePts, proj, range = () => true, gap = 4) {
  if (!proj) return treePts;
  const out = treePts.slice();
  for (const g of PHOTO_TREES) {
    for (const ll of g.at) {
      const [x, z] = proj.project(...ll);
      if (!range(x, z) || out.some((t) => Math.hypot((t.x ?? t[0]) - x, (t.z ?? t[1]) - z) < gap)) continue;
      out.push({ x, z, y: 0, h: g.h, r: g.r });
    }
  }
  return out;
}
