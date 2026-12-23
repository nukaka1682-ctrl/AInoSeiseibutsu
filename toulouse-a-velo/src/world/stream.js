// 広いエリア（トゥールーズ全体・半径 5 km）の街。自転車の周りの 500 m タイルだけ建物・道路・木・塀を作り、
// 走るにつれてタイルを読み込み、遠ざかったら捨てる（遠くは霧に溶ける）。
// - 道路・水域・公園・名所はエリア全体を最初に読み込むので、ナビ・地図・通りの名前はどこでも使える
// - 地面の板と川はエリア全体で 1 つ。緑地・道路・線路・橋はタイルごとに切り分けて作る
// - 当たり判定は、読み込んだタイルのものを合わせて使う
import * as THREE from 'three';
import { Grid, pointInPolygon, pointInRing } from '../geo.js';
import { CAR_ROADS, parkPavilions, parseOsm } from './parse.js';
import { manualChains, nearManualQuay, quayChains, snapPathsToQuays, underBridgeLines } from './quays.js';
import { dykeTrees, dykeWallTest, offDykes, projectDykes } from './dykedata.js';
import { addThicket, markWild } from './riverbank.js';
let photoQuays = null;
const PHOTO_QUAYS = (proj) => (photoQuays && photoQuays.proj === proj ? photoQuays.list : (photoQuays = { proj, list: manualChains(proj) }).list);
const steepFn = (T) => (x, z) => Math.hypot(T.h(x + 2, z) - T.h(x - 2, z), T.h(x, z + 2) - T.h(x, z - 2)) > 0.45; // 急な斜面（assemble.js の steepAt と同じ）
// 岸から 8 m 以上離れた水の上か（川の真ん中に土手の木が並んでいた）
const offshore = (inWater, x, z) => inWater(x, z) && inWater(x + 8, z) && inWater(x - 8, z) && inWater(x, z + 8) && inWater(x, z - 8);
// 小道（車の走らない道）の区間
const PATH_SEG = (s) => s.bike && !CAR_ROADS.has(s.road.type) && s.road.type !== 'service' && s.road.type !== 'living_street' && s.road.type !== 'pedestrian';
import { loadTileData, tileAt, tileBounds, tileLayout } from '../data/tiles.js';
import { buildBuildings } from './buildings.js';
import { onRamblasCarriageway } from './ramblas.js';
import { buildTrees, fillParkTrees, planeTreeTest, streetTrees, treelessTest, magnoliaTest, cemeteryTest, liftQuayTrees, underDeck, deckEdgeTree, addPhotoTrees, curbTrees } from './trees.js';
import { buildEnclosures, cemeteryWalls, clearNamedAreas, clearRoads, fixedWalls, gardenWalls, projectTrees, projectWalls, tameWalls } from './enclosures.js';
import { frontWalls } from './frontwalls.js';
import { clearEntrances, entranceWalls, inEntrance } from './metro.js';
import { findCapitoleFacade, inheritYear, markBrickSites, markStreetStyles } from './landmarkfacades.js';
import { findTowers } from './towers.js';
import { addLiftKiosks, buildMonuments, findMonuments, monumentClearance, monumentSolid } from './monuments.js';
import { areaFrame, makeSurfaceAt } from './assemble.js';
import { buildGroundBase, buildGroundDetailAsync, makeWaterTest } from './ground.js';
import { POST_HIT, planStreets } from './streets.js';
import { greySquareTest, historicCoreTest, oldTownTest, pavedQuayTest } from '../config.js';
import { buildAbutments, makeDeckTest } from './bridges.js';
import { buildRailWorks, extendRailBridges, railWallChains, retainingWallTest } from './railbridges.js';
import { FLAT_TERRAIN, surfaceFns, waterPass } from './terrain.js';
import { buildTerrainTile } from './terrainmesh.js';
import { buildCoverMesh, quayGroundTest } from './cover.js';
import { photoGardenTest } from '../data/cover.js';
import { addTombs, buildFurniture } from './furniture.js';
import { planTombs } from './tombs.js';
import { CollisionWorld } from '../game/collision.js';
import { RoadNetwork } from '../game/roadnet.js';
import { resolveLandmarks } from '../game/landmarks.js';

export const NEAR = 650; // これより近いタイルを作る（m、タイルの端までの距離）
export const FAR = 1000; // これより遠いタイルは捨てる
const pause = () => new Promise((r) => setTimeout(r, 0));

// terrain: 地形（world/terrain.js。なければ平ら）。near・far: タイルを作る・捨てる距離（m。歩くゲームは小さく）
export async function assembleStreamWorld({ base, bbox, presetId, buildingMats, groundMats, progress = () => {}, terrain = FLAT_TERRAIN, near = NEAR, far = FAR }) {
  const { proj, rect } = areaFrame(bbox);
  const layout = tileLayout(rect);
  progress('道路・川・公園を解析中…', 0.05);
  await pause();
  const parsed = parseOsm(base.osm, proj, rect, []);
  addLiftKiosks(terrain.metroRaw); // メトロのエレベーターの地上の小屋（LiDAR で階段が見つからない駅）
  if (terrain.quayLines) snapPathsToQuays(parsed.roads, offDykes(quayChains(terrain.quayLines, proj), projectDykes(proj)).filter((c) => !c.pts.every((q) => nearManualQuay(PHOTO_QUAYS(proj), q.x, q.z))).concat(PHOTO_QUAYS(proj), railWallChains(terrain.railRaw, proj))); // 岸壁に沿う小道を壁のどちらか側へ（assemble.js と同じ）
  extendRailBridges(parsed.roads, terrain.railRaw, proj, terrain.profiles, { lines: terrain.quayLines ? underBridgeLines(PHOTO_QUAYS(proj)) : [] }); // 線路の切り通しをまたぐ橋の端を壁の外まで
  progress('道路網を作成中…', 0.3);
  await pause();
  const roadnet = new RoadNetwork(parsed.roads);
  const onRoad = (x, z) => roadnet.onRoad(x, z, 0.4);

  progress('地面と川…', 0.5);
  await pause();
  const group = new THREE.Group();
  group.name = 'stream-city';
  const ground = buildGroundBase(parsed, rect, groundMats, terrain, layout);
  group.add(ground.group);
  if (terrain.abutments?.length) group.add(buildAbutments(terrain.abutments, groundMats)); // 高架の下の擁壁
  if (terrain.rail) group.add(buildRailWorks(terrain, groundMats, (x, z) => ground.waterDepthAt(x, z) > 0)); // 鉄道の擁壁・橋・柵
  const inWater = makeWaterTest(parsed.areas);

  progress('名所を探しています…', 0.7);
  await pause();
  const landmarks = resolveLandmarks(parsed, proj, rect, roadnet);
  const surfaceAt = makeSurfaceAt(parsed, roadnet);
  const onDeck = makeDeckTest(parsed.roads); // 橋の上は欄干まで走れる
  const collision = new StreamCollision(rect, inWater, (x, z) => onRoad(x, z) || onDeck(x, z));
  const inOldTown = oldTownTest(proj);
  // 通りの石畳・段差のない通りは右岸の歴史的な中心だけ（利用者の写真: 左岸のサン・シプリアンの通りはアスファルト）
  const inCore = historicCoreTest(proj);
  const inGreySquare = greySquareTest(proj), inPavedQuay = pavedQuayTest(proj), inPhotoGarden = photoGardenTest(proj);
  planStreets(parsed, inCore); // 通りの種類・交差点・横断歩道（エリアで 1 回）
  // 並木道（IGN のデータには個々の木がないので、LiDAR の木がないタイルで使う）
  const avenues = parsed.roads.filter((r) => CAR_ROADS.has(r.type) || r.type === 'pedestrian');

  const streamer = new TileStreamer({
    presetId, bbox, rect, proj, layout, parsed, roadnet, inWater, onRoad, avenues, inOldTown, inCore, inGreySquare, inPavedQuay, inPhotoGarden,
    materials: buildingMats, groundMats, waterDepthAt: ground.waterDepthAt, bankTrees: ground.bankTrees || [], shrubs: ground.shrubs || [], collision, group,
    terrain, far: ground.far, quayCentre: proj.project(43.5994, 1.4364), near, farDist: far,
  });
  for (const lm of landmarks) lm.y = terrain.h(lm.x, lm.z);
  collision.terrain = terrain;
  // 一段高い歩道の高さ（読み込んだタイルの歩道から。歩道はタイルの境を少しはみ出すので、隣のタイルも見る）
  const liftAt = (x, z) => streamer.heightAt(x, z);
  const surf = surfaceFns(terrain, liftAt);

  return {
    proj, rect, parsed, roadnet, ground, collision, trees: null, landmarks, group, surfaceAt,
    heightAt: surf.heightAt, groundAt: surf.groundAt, rideY: surf.rideY, spawnY: (x, z, onBridge = false) => surf.spawnY(x, z, inWater, onBridge), liftAt, terrain, stream: streamer,
    stats: {
      buildings: { total: 0 },
      roads: parsed.roads.length,
      trees: 0,
      passages: 0,
      source: base.source,
      provider: 'ign',
      fetchedAt: base.fetchedAt,
      stream: true,
      tiles: layout.cols * layout.rows,
    },
  };
}

// ---------------------------------------------------------------- タイルの読み込み・組み立て・破棄
class TileStreamer {
  constructor(ctx) {
    Object.assign(this, ctx);
    this.tiles = new Map();
    this.loading = 0;
    this.focus = [0, 0];
    this.building = Promise.resolve(); // 組み立ては 1 枚ずつ（通信は並行）
    this.totals = { buildings: 0, trees: 0, walls: 0, triangles: 0, failed: 0, built: 0, buildMs: 0 };
  }

  key(i, j) {
    return `${i}_${j}`;
  }

  distTo(b, x, z) {
    const dx = Math.max(b.minX - x, 0, x - b.maxX), dz = Math.max(b.minZ - z, 0, z - b.maxZ);
    return Math.hypot(dx, dz);
  }

  // 自転車（カメラ）の位置に合わせて、必要なタイルを読み込み、遠いタイルを捨てる
  update(x, z) {
    this.focus = [x, z];
    const L = this.layout;
    const NEAR_ = this.near ?? NEAR, FAR_ = this.farDist ?? FAR;
    const reach = Math.ceil(NEAR_ / L.size) + 1;
    const c = tileAt(L, Math.min(Math.max(x, L.rect.minX), L.rect.maxX - 1), Math.min(Math.max(z, L.rect.minZ), L.rect.maxZ - 1));
    if (c) {
      for (let j = c[1] - reach; j <= c[1] + reach; j++) {
        for (let i = c[0] - reach; i <= c[0] + reach; i++) {
          if (i < 0 || j < 0 || i >= L.cols || j >= L.rows) continue;
          const key = this.key(i, j);
          if (this.tiles.has(key)) continue;
          const bounds = tileBounds(L, i, j);
          if (this.distTo(bounds, x, z) < NEAR_) this.tiles.set(key, { i, j, key, bounds, state: 'queued' });
        }
      }
    }
    for (const t of this.tiles.values()) {
      const d = this.distTo(t.bounds, x, z);
      if (d > FAR_ && t.state === 'ready') this.unload(t);
      else if (d > NEAR_ && t.state === 'queued') this.tiles.delete(t.key);
    }
    this.pump();
    // 街の小物は自転車の近くの物だけ描く
    for (const t of this.tiles.values()) if (t.state === 'ready') t.furniture?.cull(x, z);
  }

  pump() {
    while (this.loading < 2) {
      let next = null, best = Infinity;
      for (const t of this.tiles.values()) {
        if (t.state !== 'queued') continue;
        const d = this.distTo(t.bounds, this.focus[0], this.focus[1]);
        if (d < best) [next, best] = [t, d];
      }
      if (!next) return;
      next.state = 'loading';
      this.loading++;
      this.load(next).finally(() => {
        this.loading--;
        this.pump();
      });
    }
  }

  readyTileAt(x, z) {
    const c = tileAt(this.layout, x, z);
    const t = c && this.tiles.get(this.key(c[0], c[1]));
    return t?.state === 'ready' ? t : null;
  }

  // (x, z) のタイルが組み上がっているか（まだなら自転車を止めて待つ）
  readyAt(x, z) {
    return !tileAt(this.layout, x, z) || !!this.readyTileAt(x, z) || this.tiles.get(this.key(...tileAt(this.layout, x, z)))?.state === 'failed';
  }

  // (x, z) から radius m 以内のタイルがすべて組み上がるまで待つ（スタート地点・ワープ先）
  async ensure(x, z, radius, onProgress) {
    this.update(x, z);
    const want = [...this.tiles.values()].filter((t) => this.distTo(t.bounds, x, z) < radius);
    for (;;) {
      const done = want.filter((t) => t.state === 'ready' || t.state === 'failed').length;
      onProgress?.(done, want.length);
      if (done >= want.length) return;
      await new Promise((r) => setTimeout(r, 150));
    }
  }

  async load(t) {
    try {
      const data = await loadTileData({ presetId: this.presetId, areaBbox: this.bbox, layout: this.layout, i: t.i, j: t.j });
      if (t.state !== 'loading') return;
      // 組み立ては順番に（並行すると 1 フレームが長くなる）
      const job = this.building.then(() => this.build(t, data));
      this.building = job.catch(() => {});
      await job;
    } catch (err) {
      console.warn(`タイル ${t.key} を作れませんでした`, err);
      t.state = 'failed';
      this.totals.failed++;
    }
  }

  async build(t, data) {
    const t0 = performance.now();
    const B = t.bounds;
    const tp = parseOsm(data.osm, this.proj, this.rect, []);
    // 高架の駅の建物（メトロのゲームでは専用の形を置くので、輪郭が駅にかかる建物は作らない）
    const C = this.terrain.clearAt;
    const keep = (b) => !C || !(C((b.bounds.minX + b.bounds.maxX) / 2, (b.bounds.minZ + b.bounds.maxZ) / 2) || b.outer.some(([x, z], i) => {
      const [x1, z1] = b.outer[(i + 1) % b.outer.length], n = Math.max(1, Math.ceil(Math.hypot(x1 - x, z1 - z) / 3));
      for (let k = 0; k < n; k++) if (C(x + ((x1 - x) * k) / n, z + ((z1 - z) * k) / n)) return true;
      return false;
    }) || (this.terrain.clearPts || []).some(([px, pz]) => {
      // 駅がすっぽり入る大きな建物
      let inside = false;
      for (let i = 0, j = b.outer.length - 1; i < b.outer.length; j = i++) {
        const [xi, zi] = b.outer[i], [xj, zj] = b.outer[j];
        if (zi > pz !== zj > pz && px < ((xj - xi) * (pz - zi)) / (zj - zi) + xi) inside = !inside;
      }
      return inside;
    }));
    const buildings = (tp.buildings = tp.buildings.filter(keep));
    tp.parts = (tp.parts || []).filter(keep);
    const context = parseOsm(data.ctx, this.proj, this.rect, []).buildings.filter(keep);
    // 公園の中の高さのない建物は 1 階建て（公園の外形はエリア全体の地図にある。タイルの地図には建物だけ）
    parkPavilions(buildings, this.parsed.areas);
    parkPavilions(context, this.parsed.areas);
    const group = new THREE.Group();
    group.name = `tile-${t.key}`;
    // LiDAR は擁壁の段も高い塀に見えるので、擁壁（railbridges.js）のそばの塀は使わない
    const onWall = (this.retainingWall ||= retainingWallTest(this.terrain.railRaw, this.proj));
    const onDyke = (this.dykeWall ||= dykeWallTest(this.terrain.dykes)); // 堤の斜面と川辺の茂みは塀ではない
    const lidarWalls = gardenWalls(clearNamedAreas(clearEntrances(clearRoads(tameWalls(projectWalls(data.walls, this.proj), buildings.concat(context)), (x, z) => this.roadnet.onRoad(x, z, 0.3) || onWall(x, z) || onDyke(x, z)), this.terrain.metro || []), this.parsed.areas, this.proj), this.inOldTown);
    // 郊外の家の前の低い塀と門（LiDAR に写らない。隣のタイルの家も見て、中点がこのタイルに入る区間だけ）
    const front = frontWalls(buildings.concat(context), this.roadnet, { inOld: this.inOldTown, existing: lidarWalls, bounds: B });
    const walls = lidarWalls.concat(front, fixedWalls(this.proj, B), cemeteryWalls(this.parsed.areas, this.proj, B, (x, z) => this.roadnet.onRoad(x, z, 0.3)));

    // 地面（地面の覆い・緑地・道路・歩道・線路・橋）。覆いのあるタイルでは、緑地は覆い（芝生・木の下）にまかせる。
    // 歩道はこのタイルと隣のタイルの境近くの建物・塀の壁まで延ばす。歩道の計算は重いので、道ごとに区切ってフレームに譲りながら作る
    const T = this.terrain;
    const ground = await buildGroundDetailAsync(this.parsed, B, this.groundMats, this.waterDepthAt, { buildings: buildings.concat(context), walls, inOldTown: this.inOldTown, inStreetOld: this.inCore, covered: data.cover ? [B] : [], terrain: T }, pause);
    // 地形: タイルの地面（地面の覆いは同じ三角形に描く）
    const tile = T.flat ? null : buildTerrainTile(T, B, this.groundMats, { quayCentre: this.quayCentre, inWater: this.inWater });
    if (tile) ground.group.add(tile.group);
    // 岸壁の下の段（石の板の河岸。小舗石の岸壁 setts は除く）と灰色の広場
    // 写真で決める庭の芝（data/cover.js の PHOTO_GARDENS。Place de la Daurade）は除く
    const lowQuay = quayGroundTest(T, this.inGreySquare, this.inPavedQuay, this.inPhotoGarden);
    if (data.cover) ground.group.add(buildCoverMesh(data.cover, B, this.groundMats.cover, this.inOldTown, this.parsed, tile?.geometry, lowQuay, T.flat ? null : steepFn(T), T));
    group.add(ground.group);
    await pause();
    if (t.state !== 'loading') return disposeGroup(group);

    // 建物（キャピトルの正面・鐘楼は専用のモデル。隣のタイルの建物と接する壁は窓なし）
    const facade = findCapitoleFacade({ areas: this.parsed.areas, buildings });
    const towers = findTowers(this.proj, buildings);
    markBrickSites(this.proj, buildings, this.parsed.areas);
    inheritYear(buildings.concat(context)); // 年のない小さな棟は接する建物の年に（隣のタイルの建物も見る）
    markStreetStyles(buildings, this.parsed.roads);
    // 名所の専用モデル（シャトー・ドー・スタディアム・カバニス・雄鶏の像・オクシタン十字）。置き換える外形は描かない
    // （当たり判定は元の外形のまま。カバニスの中央の開口の下だけは通り抜けられる）
    const onCarRoad = (x, z) => this.roadnet.onRoad(x, z, 0.3);
    const monuments = findMonuments(this.proj, { buildings, areas: this.parsed.areas, roads: this.parsed.roads, facade, bounds: B, onRoad: onCarRoad });
    const tb = performance.now();
    const built = await buildBuildings(tp, this.materials, null, facade, { context, towers, groundAt: ground.heightAt, skip: new Set(monuments.flatMap((m) => m.replaced)), terrain: T });
    const buildingMs = performance.now() - tb;
    group.add(built.group);
    const mon = buildMonuments(monuments, this.materials, { groundAt: (x, z) => T.h(x, z) + ground.heightAt(x, z), onRoad: onCarRoad, waterAt: (x, z, area) => T.waterLevel(x, z, area) });
    group.add(mon.group);
    if (t.state !== 'loading') return disposeGroup(group);

    // 塀
    const cw = new CollisionWorld({ minX: B.minX - 80, maxX: B.maxX + 80, minZ: B.minZ - 80, maxZ: B.maxZ + 80 });
    group.add(buildEnclosures(walls, this.materials, cw, T));
    for (const [x, z] of ground.posts) if (!this.roadnet.onRoad(x, z, 0.3)) cw.addCircle(x, z, POST_HIT); // 横断歩道の脇の車止め（小道の線の上は見た目だけ）
    for (const q of [...(T.quayWalls || []), ...(T.abutments || []), ...(T.rail?.fenceSegs || []), ...(T.floodSegs || []), ...(T.passageSegs || []), ...(T.dykeSegs || [])]) {
      if (q.noParapet || q.gap != null) continue; // 手すり壁のない壁（橋面の下の橋台）・トンネルの口は当たり判定にしない（上の橋面を走る自転車を止めていた）
      const mx = (q.ax + q.bx) / 2, mz = (q.az + q.bz) / 2;
      if (mx >= B.minX && mx < B.maxX && mz >= B.minZ && mz < B.maxZ) cw.addSegment(q.ax, q.az, q.bx, q.bz); // 岸壁・高架の下の擁壁（タイルに中点が入る壁だけ）
    }
    for (const e of T.metro || []) {
      if (e.x >= B.minX && e.x < B.maxX && e.z >= B.minZ && e.z < B.maxZ) for (const s of entranceWalls(e, !!T.metroWalk)) cw.addSegment(...s); // メトロの出入口の吹き抜け（メトロのゲームでは階段を下りられる）
    }
    for (const c of mon.colliders) {
      if (c.length === 4) cw.addSegment(...c); // 像の台・塔の鉄柵（円 [x, z, r] か線分 [ax, az, bx, bz]）
      else cw.addCircle(...c);
    }

    // 木: LiDAR で見つけたもの（水の上・道路の真ん中・橋の上は除く）。なければ公園と並木道に植える
    const insideOf = (list) => {
      const grid = new Grid(30);
      list.forEach((b, k) => grid.insertBounds(b.bounds.minX, b.bounds.minZ, b.bounds.maxX, b.bounds.maxZ, k));
      return (x, z) => {
        let hit = false;
        grid.queryPoint(x, z, 0, (k) => {
          if (!hit && pointInRing(x, z, list[k].outer)) hit = true;
        });
        return hit;
      };
    };
    const insideBuilding = insideOf(buildings);
    // 建物の中（中庭は除く）か。木を植えない所（屋根を幹が突き抜ける。assemble.js と同じ）
    const solidOf = (list) => {
      const grid = new Grid(30);
      list.forEach((b, k) => grid.insertBounds(b.bounds.minX, b.bounds.minZ, b.bounds.maxX, b.bounds.maxZ, k));
      return (x, z) => {
        let hit = false;
        grid.queryPoint(x, z, 0, (k) => {
          if (!hit && pointInPolygon(x, z, list[k])) hit = true;
        });
        return hit;
      };
    };
    const inBuildingSolid = solidOf(buildings), inContextSolid = solidOf(context);
    const insideContext = insideOf(context); // 隣のタイルの、境の近くの建物
    const inB = (x, z) => x >= B.minX && x < B.maxX && z >= B.minZ && z < B.maxZ;
    const roadGap = (x, z) => this.roadnet.edgeGap(x, z, 9);
    let treePts;
    if (data.trees.length) {
      const dry = (x, z) => !underDeck(T, x, z) && !inEntrance(T.metro || [], x, z), free = (x, z) => !this.inWater(x, z) && dry(x, z);
      const river = (list) => markWild(list, T.shore, { dykeAt: T.dykeAt, inWater: this.inWater, waterY: (x, z) => T.waterLevel(x, z), roadGap });
      // 車道・小道の上に立つ木（樹冠のてっぺんが道の上）は縁石の外の歩道へ寄せる（assemble.js と同じ）
      const onRamblas = onRamblasCarriageway(this.parsed.roads); // ジャン・ジョレス通りの車道の際の古い並木は植えない（ramblas.js）
      treePts = curbTrees(river(dykeTrees(projectTrees(data.trees, this.proj), this.terrain.dykes)).filter((p) => (p.wild ? dry(p.x, p.z) : free(p.x, p.z)) && !onRamblas(p.x, p.z) && !deckEdgeTree(this.terrain, p)), this.roadnet, (x, z) => free(x, z) && !insideBuilding(x, z) && !insideContext(x, z));
    } else {
      const free = (x, z) => inB(x, z) && !this.roadnet.onRoad(x, z, 1.5) && !this.inWater(x, z) && !insideBuilding(x, z);
      const parks = this.parsed.areas.filter((a) => a.bounds.maxX > B.minX && a.bounds.minX < B.maxX && a.bounds.maxZ > B.minZ && a.bounds.minZ < B.maxZ);
      const roads = this.avenues.filter((r) => r.pts.some(([x, z]) => x > B.minX - 50 && x < B.maxX + 50 && z > B.minZ - 50 && z < B.maxZ + 50));
      treePts = fillParkTrees(parks, [], free).concat(streetTrees(roads, (x, z) => inB(x, z) && !this.roadnet.onRoad(x, z, 0.2) && !this.inWater(x, z) && !insideBuilding(x, z)));
    }
    // 街の外れの川岸の土手の木と、岸の低木の茂み（riverbank.js）
    const bankFree = (x, z) => !underDeck(T, x, z) && !insideBuilding(x, z) && !insideContext(x, z);
    treePts = addThicket(treePts, { bank: this.bankTrees.filter((t) => inB(t.x, t.z) && !offshore(this.inWater, t.x, t.z)), shrubs: this.shrubs.filter((t) => inB(t.x, t.z)), free: bankFree, roadGap, groundH: (x, z) => T.top(x, z) });
    treePts = addPhotoTrees(treePts, this.proj, inB); // 写真で決まる並木
    const clear = monumentClearance(monuments, this.proj);
    treePts = liftQuayTrees(treePts, T); // 岸壁の下の段の木は上の段へ
    this.treeless ||= treelessTest(this.parsed.areas);
    treePts = treePts.filter((p) => !clear(p.x ?? p[0], p.z ?? p[1]) && !this.treeless(p.x ?? p[0], p.z ?? p[1]) && !T.clearAt?.(p.x ?? p[0], p.z ?? p[1]) && !inBuildingSolid(p.x ?? p[0], p.z ?? p[1]) && !inContextSolid(p.x ?? p[0], p.z ?? p[1])); // 像・塔のまわり・木のない広場には植えない
    // 街路・運河沿いはプラタナス。横に広い LiDAR の塊を分けた木は、道路・水・建物の上には置かない
    const trees = buildTrees(treePts, {
      isPlane: planeTreeTest(this.roadnet, this.inWater),
      isMagnolia: (this.magnolia ||= magnoliaTest(this.parsed.roads)),
      isCypress: (this.cypress ||= cemeteryTest(this.parsed.areas)),
      canPlace: (x, z) => !this.roadnet.onRoad(x, z, 0.3) && !this.inWater(x, z) && !insideBuilding(x, z),
      groundH: (x, z) => T.top(x, z),
    });
    group.add(trees);

    // 当たり判定（建物の壁。道路が横切る所は通路として開ける。道路の上でない木の幹）
    const isPassage = (a, b) => this.roadnet.crossesRoad(a[0], a[1], b[0], b[1]);
    const passThrough = new Set(monuments.flatMap((m) => m.open || []));
    for (const b of buildings) {
      if (!b.info.collide || passThrough.has(b)) continue;
      cw.addRing(b.outer, isPassage);
      for (const h of b.holes) cw.addRing(h, isPassage);
    }
    for (const [x, z] of trees.userData.trunks) {
      if (!this.roadnet.onRoad(x, z, 0.3)) cw.addCircle(x, z, 0.3);
    }

    // 街の小物（街灯・車止め・路上駐車の車・ごみ箱）。縁石の区間はこのタイルの歩道から。遠い物は描かない。
    // 旧市街の小物（燭台形の街灯・駐車なし）は右岸の歴史的な中心だけ（左岸のサン・シプリアンは外と同じ）
    // 雄鶏の像の台・シャトー・ドーの柵の内側、隣のタイルの建物（タイルの境の歩道）には置かない
    const onMonument = monumentSolid(mon.keepOut);
    const furniture = buildFurniture({
      parsed: this.parsed, plan: planStreets(this.parsed, this.inCore), clip: B, curbs: ground.streetStats.curbs, inOldTown: this.inCore,
      heightAt: ground.heightAt, terrain: T, onRoad: (x, z, m) => this.roadnet.onRoad(x, z, m), onPath: (x, z, m) => this.roadnet.onRoad(x, z, m, PATH_SEG), solid: (x, z) => insideBuilding(x, z) || insideContext(x, z) || this.inWater(x, z) || onMonument(x, z), trunks: trees.userData.trunks,
    }, cw);
    furniture.addBridgeLamps(ground.group.getObjectByName('bridges')?.userData.lamps, B); // ポン・ヌフの街灯の夜の明かり（このタイルの物だけ）
    // 墓地の中の墓と礼拝堂（中の通路・建物・木の幹の上は除く）
    const tombs = planTombs(this.parsed.areas, B, { free: (x, z) => !this.roadnet.onRoad(x, z, 0.6) && !insideBuilding(x, z) && !this.inWater(x, z), groundH: (x, z) => T.top(x, z), trunks: trees.userData.trunks });
    addTombs(furniture, tombs, cw);
    furniture.cull(this.focus[0], this.focus[1], true);
    group.add(furniture.group);

    let tris = 0;
    group.traverse((o) => {
      if (o.isMesh && !o.isInstancedMesh && o.geometry.index == null) tris += o.geometry.attributes.position.count / 3;
    });
    if (t.state !== 'loading') return disposeGroup(group);
    // 組み立てにかかった時間（途中でフレームを譲った時間も含む）と三角形の数を記録する
    const ms = performance.now() - t0;
    const roofs = built.stats.roofs;
    console.info(`タイル ${t.key}: 建物 ${buildings.length} 棟（傾斜屋根 ${roofs.pitched}・陸屋根 ${roofs.flat}・作れず陸屋根 ${roofs.fallback}）・三角形 ${tris}・小物 ${furniture.count}（車 ${furniture.stats.cars}・街灯 ${furniture.stats.lights + furniture.stats.discs}・車止め ${furniture.stats.bollards}）・組み立て ${ms.toFixed(0)} ms（建物の計算 ${built.stats.ms.toFixed(0)} ms、待ちを含め ${buildingMs.toFixed(0)} ms）`);
    Object.assign(t, { group, cw, furniture, heightAt: ground.heightAt, buildingList: buildings, buildings: buildings.length, trees: treePts.length, walls: walls.length, triangles: tris, buildMs: ms, state: 'ready' });
    this.group.add(group);
    this.collision.add(cw);
    this.far?.setTile(t.i, t.j, true); // 遠くの地面はこのタイルの中を描かない
    this.onTileReady?.(t, buildings);
    this.totals.buildings += buildings.length;
    this.totals.trees += treePts.length;
    this.totals.walls += walls.length;
    this.totals.triangles += tris;
    this.totals.built++;
    this.totals.buildMs += ms;
  }

  unload(t) {
    t.state = 'gone';
    this.tiles.delete(t.key);
    this.group.remove(t.group);
    this.far?.setTile(t.i, t.j, false);
    disposeGroup(t.group);
    this.collision.remove(t.cw);
    this.totals.buildings -= t.buildings;
    this.totals.trees -= t.trees;
    this.totals.walls -= t.walls;
    this.totals.triangles -= t.triangles;
  }

  // 歩道は道の中心線のあるタイルが作り、横へ最大で車道の半分＋縁石＋SIDEWALK_MAX はみ出すので、その幅まで隣のタイルも見る
  heightAt(x, z) {
    let h = 0;
    const m = 22;
    for (const t of this.tiles.values()) {
      const b = t.bounds;
      if (t.state !== 'ready' || x < b.minX - m || x > b.maxX + m || z < b.minZ - m || z > b.maxZ + m) continue;
      h = Math.max(h, t.heightAt(x, z));
    }
    return h;
  }

  get readyCount() {
    let n = 0;
    for (const t of this.tiles.values()) if (t.state === 'ready') n++;
    return n;
  }
}

// タイルのメッシュを捨てる（共有のマテリアルは残す。木と地面の覆いのマテリアルはタイルごとなので捨てる）
function disposeGroup(group) {
  group.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    o.userData.dispose?.();
    if (o.isInstancedMesh) {
      o.dispose();
      o.material.dispose();
    }
  });
}

// ---------------------------------------------------------------- 当たり判定（読み込んだタイルを合わせる）
class StreamCollision {
  constructor(rect, inWater, onRoad) {
    this.rect = rect;
    this.inWater = inWater;
    this.onRoad = onRoad;
    this.parts = new Set();
  }

  add(cw) {
    this.parts.add(cw);
  }

  remove(cw) {
    this.parts.delete(cw);
  }

  // 水の上か（橋の上は通れる。地形があるときは、橋の面の高さ近くにいるときだけ。y: 自転車の高さ）
  blockedByWater(x, z, y = null) {
    if (!this.inWater(x, z)) return false;
    if (y == null || !this.terrain || this.terrain.flat) return !this.onRoad(x, z);
    return !waterPass(this.terrain, x, z, y, (px, pz) => this.onRoad(px, pz));
  }

  outOfBounds(x, z, margin = 15) {
    const r = this.rect;
    return x < r.minX + margin || x > r.maxX - margin || z < r.minZ + margin || z > r.maxZ - margin;
  }

  resolve(x, z, r) {
    let hit = false, nx = 0, nz = 0;
    for (const p of this.parts) {
      const b = p.rect;
      if (x < b.minX || x > b.maxX || z < b.minZ || z > b.maxZ) continue;
      const out = p.resolve(x, z, r);
      if (out.hit) {
        hit = true;
        nx += out.nx;
        nz += out.nz;
      }
      x = out.x;
      z = out.z;
    }
    const l = Math.hypot(nx, nz) || 1;
    return { x, z, hit, nx: nx / l, nz: nz / l };
  }

  raycast(ax, az, bx, bz) {
    let best = 1;
    for (const p of this.parts) {
      const b = p.rect;
      if (Math.max(ax, bx) < b.minX || Math.min(ax, bx) > b.maxX || Math.max(az, bz) < b.minZ || Math.min(az, bz) > b.maxZ) continue;
      best = Math.min(best, p.raycast(ax, az, bx, bz));
    }
    return best;
  }
}
