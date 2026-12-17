// 墓地の中の墓（写真帖 I14-093・J14-032 Terre-Cabade: 外周の塀の上に礼拝堂の屋根と十字、糸杉がのぞく。中は
// 墓石の列と通路）。地図の墓地の外形（parse.js の cemetery）の中に、外形の一番長い辺の向きの格子で並べる:
// - 列の間隔 TOMB_ROW m（墓の長さ 2.2 m と通路）、列の中の間隔 TOMB_STEP m（墓の幅 1 m とすき間）
// - 区画の CHAPEL_SHARE は家族の礼拝堂（高さ 2.6〜3.6 m と屋根・十字。塀の上から見える）、EMPTY_SHARE は空き
// - 外形の辺（塀）から EDGE m 以内、道・小道（中の通路）の上（墓の前後の端も）、建物・水の中、木の幹の近くには置かない
// 戻り値の墓・礼拝堂は furniture.js の小物と同じ形（{ x, y, z, a, sx, sy, color }）。墓は近くだけ描く（addTombs）。
// 当たり判定は列ごとに続いた墓をまとめた箱（runs: { x, z, ux, uz, hl, hw }）
import { closestOnSegment, hash01, pointInRing } from '../geo.js';

export const TOMB_STEP = 1.5, TOMB_ROW = 3.4, CHAPEL_SHARE = 0.07, EMPTY_SHARE = 0.08;
const EDGE = 2.5, TRUNK_GAP = 1.2;
const TOMB_COLORS = ['#8a8a8c', '#6e6e72', '#4a4a4e', '#a08a84', '#c4bdae', '#2f3034', '#9b968c'];
const CHAPEL_COLORS = ['#d2cbbb', '#c0b8a6', '#a9a59d', '#cfc4ae'];

// free(x, z): 墓を置いてよいか（道・建物・水の外）。groundH(x, z): 地面の高さ。trunks: 木の幹 [x, z]。bounds: タイル
export function planTombs(areas, bounds, { free = () => true, groundH = () => 0, trunks = [] } = {}) {
  const out = { tombs: [], chapels: [], runs: [] };
  const trunkGrid = new Map();
  const key = (i, j) => i * 100003 + j;
  for (const [x, z] of trunks) {
    const k = key(Math.floor(x / 4), Math.floor(z / 4));
    if (!trunkGrid.has(k)) trunkGrid.set(k, []);
    trunkGrid.get(k).push([x, z]);
  }
  const nearTrunk = (x, z) => {
    const i0 = Math.floor(x / 4), j0 = Math.floor(z / 4);
    for (let i = i0 - 1; i <= i0 + 1; i++) for (let j = j0 - 1; j <= j0 + 1; j++) for (const [tx, tz] of trunkGrid.get(key(i, j)) || []) if (Math.hypot(tx - x, tz - z) < TRUNK_GAP) return true;
    return false;
  };
  for (const [ai, a] of areas.entries()) {
    if (a.type !== 'cemetery') continue;
    const b = a.bounds;
    if (bounds && (b.maxX < bounds.minX || b.minX > bounds.maxX || b.maxZ < bounds.minZ || b.minZ > bounds.maxZ)) continue;
    const r = a.outer;
    // 格子の向き: 一番長い辺
    let best = 0, ux = 1, uz = 0;
    for (let i = 0; i < r.length; i++) {
      const [px, pz] = r[i], [qx, qz] = r[(i + 1) % r.length];
      const L = Math.hypot(qx - px, qz - pz);
      if (L > best) [best, ux, uz] = [L, (qx - px) / L, (qz - pz) / L];
    }
    const vx = -uz, vz = ux;
    const [ox, oz] = r[0];
    let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
    for (const [px, pz] of r) {
      const u = (px - ox) * ux + (pz - oz) * uz, v = (px - ox) * vx + (pz - oz) * vz;
      [u0, u1, v0, v1] = [Math.min(u0, u), Math.max(u1, u), Math.min(v0, v), Math.max(v1, v)];
    }
    const edgeNear = (x, z) => {
      for (let i = 0; i < r.length; i++) {
        const [px, pz] = r[i], [qx, qz] = r[(i + 1) % r.length];
        if (closestOnSegment(x, z, px, pz, qx, qz).d2 < EDGE * EDGE) return true;
      }
      return false;
    };
    const ang = Math.atan2(vx, vz); // 墓の長い向き（模型の z。Y 軸まわりに a 回すと (sin a, cos a)）を v に
    for (let j = Math.ceil(v0 / TOMB_ROW); j * TOMB_ROW <= v1; j++) {
      let run = null;
      const flush = () => {
        if (run && run.n) {
          const hl = (run.u1 - run.u0) / 2;
          const um = (run.u0 + run.u1) / 2, v = j * TOMB_ROW;
          out.runs.push({ x: ox + ux * um + vx * v, z: oz + uz * um + vz * v, ux, uz, hl, hw: run.hw });
        }
        run = null;
      };
      for (let i = Math.ceil(u0 / TOMB_STEP); i * TOMB_STEP <= u1; i++) {
        const u = i * TOMB_STEP, v = j * TOMB_ROW;
        const x = ox + ux * u + vx * v, z = oz + uz * u + vz * v;
        const inTile = !bounds || (x >= bounds.minX && x < bounds.maxX && z >= bounds.minZ && z < bounds.maxZ);
        const seed = ai * 7919 + i * 131 + j * 977;
        const h = hash01(seed, 41);
        const ok = inTile && h >= EMPTY_SHARE && pointInRing(x, z, r) && !edgeNear(x, z) && free(x, z) && !nearTrunk(x, z);
        const chapel = ok && h < EMPTY_SHARE + CHAPEL_SHARE;
        // 墓の前後の端（長さ 2.2 m、礼拝堂は奥行き 2.6 m）も通路（小道）の上でないか見る
        const hl = chapel ? 1.3 : 1.1;
        if (!ok || !free(x + vx * hl, z + vz * hl) || !free(x - vx * hl, z - vz * hl)) {
          flush();
          continue;
        }
        const y = groundH(x, z);
        const flip = hash01(seed, 43) < 0.5 ? Math.PI : 0; // 墓石の向き（列の両側の通路のどちらか）
        if (chapel) {
          out.chapels.push({ x, y, z, a: ang + flip, sx: 0.85, sy: 0.9 + hash01(seed, 44) * 0.3, color: CHAPEL_COLORS[Math.floor(hash01(seed, 45) * CHAPEL_COLORS.length)] });
        } else {
          out.tombs.push({ x, y, z, a: ang + flip, sx: 0.9 + hash01(seed, 46) * 0.25, sy: 0.8 + hash01(seed, 47) * 0.5, color: TOMB_COLORS[Math.floor(hash01(seed, 48) * TOMB_COLORS.length)] });
        }
        if (!run) run = { u0: u - 0.5, u1: u + 0.5, n: 0, hw: 1.1 };
        run.u1 = u + (chapel ? 0.85 : 0.5);
        run.hw = Math.max(run.hw, chapel ? 1.3 : 1.1);
        run.n++;
      }
      flush();
    }
  }
  return out;
}
