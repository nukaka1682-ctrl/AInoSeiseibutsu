// 郊外の家の前の低い塀と門（街路写真帖 E12-126 Rue de la Dordogne・G08-258 Rue Nicolas Poussin・F08-031 など）:
// 歩道（車道の端から 1.6〜2.2 m）の後ろに、高さ 1 m 前後の漆喰の塀が家ごとに続き、上は生け垣か鉄の格子柵。
// 家の正面には人の通る門（約 1 m）と、半分ほどの家には車の門（約 3 m）があり、門の両脇に漆喰の柱が立つ。
// LiDAR の高さ（data/walls.js）には 1 m 前後の塀と格子柵がほとんど写らない（E12-126 の周りでは、通りに面した敷地の境の
// 6 割が地面の高さ、0.3〜1.6 m は 1 割）ので、家の外形と道の中心線から作る。
// 返り値は enclosures.js の塀の区間: 塀 [ax, az, bx, bz, h, 'garden']（h が 1.3 m を超えると、半分は上に生け垣、
// 3 分の 1 強は格子柵）と門 [ax, az, bx, bz, h, 'gate', { color }]
import { Grid, closestOnSegment, hash01, pointInPolygon, signedArea } from '../geo.js';
import { CAR_ROADS } from './parse.js';

const HOUSE_LV = 2, HOUSE_H = 9, HOUSE_AREA = 260; // 一戸建て（2 階建てまで、高さ 9 m まで、260 m² まで）
const REACH = 30; // 家の中心から道の中心線まで
const WALK = [1.6, 2.2]; // 歩道の幅（車道の端から塀まで。道の区間・側ごとに決める）
const GARDEN = 1.5; // 塀から家の壁までの前庭の最小の奥行き（これより近い家は塀なし: 歩道が家の壁まで）
const SETBACK = 14; // 車道の端から家の壁までの最大（それより奥の家は道に面していない）
const SIDE = 3; // 家の両脇へ延ばす長さ（横の庭・車の入口）
const FILL = 6; // 隣の家の塀とのすき間がこれ以下ならつなぐ
const CORNER = 2.5; // ほかの道の車道の端からこの幅には塀を置かない（交差点の角の歩道）
const NEAR_WALL = 1.5; // LiDAR の塀からこの距離の所には置かない（同じ塀を 2 重にしない）
const PILLAR = 0.4; // 門の柱の幅
export const GATE_COLORS = [[0.12, 0.12, 0.13], [0.14, 0.14, 0.15], [0.3, 0.32, 0.34], [0.15, 0.25, 0.18], [0.85, 0.86, 0.84], [0.42, 0.3, 0.2]];

function isHouse(b) {
  if (b.tags?.building !== 'yes' || !b.outer || b.outer.length < 3) return false;
  const lv = b.info?.levels || 0, h = b.info?.height || 0;
  return (lv || 1) <= HOUSE_LV && (h || 6) <= HOUSE_H && Math.abs(signedArea(b.outer)) <= HOUSE_AREA;
}

// buildings: 建物（外形はローカル座標）、roadnet: game/roadnet.js の道の網、
// inOld(x, z): 旧市街（塀を作らない）、existing: すでにある塀の区間（LiDAR）、bounds: この範囲に中点が入る区間だけ返す
export function frontWalls(buildings, roadnet, { inOld = () => false, existing = [], bounds = null } = {}) {
  const bgrid = new Grid(20);
  buildings.forEach((b, i) => b.bounds && bgrid.insertBounds(b.bounds.minX - 0.3, b.bounds.minZ - 0.3, b.bounds.maxX + 0.3, b.bounds.maxZ + 0.3, i));
  const inBuilding = (x, z) => {
    let hit = false;
    bgrid.queryPoint(x, z, 0.3, (k) => {
      if (hit) return;
      const b = buildings[k];
      if (pointInPolygon(x, z, b)) hit = true;
      else for (let i = 0, j = b.outer.length - 1; i < b.outer.length && !hit; j = i++) {
        if (closestOnSegment(x, z, b.outer[j][0], b.outer[j][1], b.outer[i][0], b.outer[i][1]).d2 < 0.09) hit = true;
      }
    });
    return hit;
  };
  const wgrid = new Grid(10);
  existing.forEach((w, i) => wgrid.insertSegment(w[0], w[1], w[2], w[3], i));
  const nearWall = (x, z) => {
    let hit = false;
    wgrid.queryPoint(x, z, NEAR_WALL, (k) => {
      const w = existing[k];
      if (!hit && closestOnSegment(x, z, w[0], w[1], w[2], w[3]).d2 < NEAR_WALL * NEAR_WALL) hit = true;
    });
    return hit;
  };
  const carRoad = (s) => CAR_ROADS.has(s.road.type) || s.road.type === 'living_street';

  // 家ごとに、いちばん近い車道の区間と、その区間に沿った家の範囲 [t0, t1]・壁までの距離
  const groups = [new Map(), new Map()]; // 側（左・右）ごとに、区間 → 家の並び
  for (const b of buildings) {
    if (!isHouse(b)) continue;
    const [cx, cz] = b.inside || b.outer[0];
    if (inOld(cx, cz)) continue;
    const near = roadnet.nearestSegment(cx, cz, REACH, carRoad);
    if (!near) continue;
    const s = near.seg, L = Math.hypot(s.bx - s.ax, s.bz - s.az);
    if (L < 4) continue;
    const ux = (s.bx - s.ax) / L, uz = (s.bz - s.az) / L;
    const side = Math.sign((cx - s.ax) * -uz + (cz - s.az) * ux) || 1;
    const nx = -uz * side, nz = ux * side;
    let t0 = Infinity, t1 = -Infinity, d = Infinity;
    for (const [x, z] of b.outer) {
      const t = (x - s.ax) * ux + (z - s.az) * uz, a = (x - s.ax) * nx + (z - s.az) * nz;
      t0 = Math.min(t0, t);
      t1 = Math.max(t1, t);
      d = Math.min(d, a);
    }
    const edge = s.road.width / 2;
    const walk = WALK[0] + hash01(Math.round(s.ax * 7 + s.az * 13) + side, 41) * (WALK[1] - WALK[0]);
    const line = edge + 0.2 + walk; // 縁石の幅 0.2 m
    if (d - line < GARDEN || d - edge > SETBACK || t1 < 0 || t0 > L) continue;
    const bySide = groups[side > 0 ? 0 : 1];
    let g = bySide.get(s);
    if (!g) bySide.set(s, (g = { s, L, ux, uz, nx, nz, line, houses: [] }));
    g.houses.push({ b, t0, t1 });
  }

  const out = [];
  const emit = (g, a, c, h, kind, extra) => {
    const P = (t) => [g.s.ax + g.ux * t + g.nx * g.line, g.s.az + g.uz * t + g.nz * g.line];
    const [ax, az] = P(a), [bx, bz] = P(c);
    if (bounds) {
      const mx = (ax + bx) / 2, mz = (az + bz) / 2;
      if (!(mx >= bounds.minX && mx < bounds.maxX && mz >= bounds.minZ && mz < bounds.maxZ)) return;
    }
    out.push(extra ? [ax, az, bx, bz, h, kind, extra] : [ax, az, bx, bz, h, kind]);
  };
  // 線の上の点が塀を置ける所か
  const free = (g, t) => {
    const x = g.s.ax + g.ux * t + g.nx * g.line, z = g.s.az + g.uz * t + g.nz * g.line;
    if (inBuilding(x, z) || nearWall(x, z)) return false;
    if (roadnet.onRoad(x, z, 0.3)) return false;
    return !roadnet.onRoad(x, z, CORNER, (o) => o.road !== g.s.road && carRoad(o));
  };
  for (const g of [...groups[0].values(), ...groups[1].values()]) {
    const hs = g.houses.sort((p, q) => p.t0 + p.t1 - q.t0 - q.t1);
    // 家ごとの塀の範囲: 両脇へ SIDE m。隣とのすき間が FILL m 以下ならつなぎ、重なれば家と家の中ほどで分ける
    const span = hs.map((h) => [Math.max(0, h.t0 - SIDE), Math.min(g.L, h.t1 + SIDE)]);
    for (let i = 0; i + 1 < hs.length; i++) {
      const A = span[i], B = span[i + 1];
      if (B[0] - A[1] <= FILL) {
        const m = Math.min(Math.max((hs[i].t1 + hs[i + 1].t0) / 2, A[0]), B[1]);
        A[1] = Math.max(A[0], m);
        B[0] = Math.min(B[1], m);
      }
    }
    hs.forEach((h, i) => {
      const [s0, s1] = span[i];
      if (s1 - s0 < 2) return;
      const id = typeof h.b.id === 'number' ? h.b.id : Math.round(h.t0 * 131 + g.line * 17);
      // 門: 人の門は家の正面のあたり、車の門は家の端か脇（半分ほどの家）
      const gates = [];
      const wPed = 1 + 2 * PILLAR, wCar = 3 + 2 * PILLAR;
      const tc = (h.t0 + h.t1) / 2 + (hash01(id, 42) - 0.5) * 0.4 * (h.t1 - h.t0);
      if (tc - wPed / 2 > s0 + 0.5 && tc + wPed / 2 < s1 - 0.5) gates.push([tc - wPed / 2, tc + wPed / 2]);
      if (hash01(id, 43) < 0.55) {
        const right = hash01(id, 44) < 0.5;
        const c = right ? Math.min(s1 - 0.5 - wCar / 2, h.t1 + 0.6) : Math.max(s0 + 0.5 + wCar / 2, h.t0 - 0.6);
        const G = [c - wCar / 2, c + wCar / 2];
        if (G[0] > s0 + 0.3 && G[1] < s1 - 0.3 && !gates.some((o) => o[0] < G[1] + 0.8 && G[0] < o[1] + 0.8)) gates.push(G);
      }
      gates.sort((p, q) => p[0] - q[0]);
      const ok = (a, c) => {
        for (let t = a; t <= c + 1e-6; t += 0.5) if (!free(g, Math.min(t, c))) return false;
        return true;
      };
      const hWall = 1.35 + hash01(id, 45) * 0.6; // 1.0 m の漆喰の塀の上に、生け垣・格子柵（enclosures.js の 'garden'）
      const color = GATE_COLORS[Math.floor(hash01(id, 46) * GATE_COLORS.length)];
      let t = s0;
      const pieces = [];
      for (const G of gates) {
        if (ok(G[0], G[1])) {
          pieces.push([t, G[0]]);
          emit(g, G[0], G[1], 1.25 + hash01(id, 47) * 0.3, 'gate', { color });
          t = G[1];
        }
      }
      pieces.push([t, s1]);
      // 塀: 置けない所（建物・道・角・LiDAR の塀）で切る
      for (const [a, c] of pieces) {
        let run = -1;
        for (let k = 0, n = Math.max(1, Math.round((c - a) / 0.5)); k <= n; k++) {
          const tt = a + ((c - a) * k) / n, good = free(g, tt);
          if (good && run < 0) run = tt;
          if ((!good || k === n) && run >= 0) {
            const end = good ? tt : a + ((c - a) * (k - 1)) / n;
            if (end - run >= 0.3) emit(g, run, end, hWall, 'garden');
            run = -1;
          }
        }
      }
    });
  }
  return out;
}
