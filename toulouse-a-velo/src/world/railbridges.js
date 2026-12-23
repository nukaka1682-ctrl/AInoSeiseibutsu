// 鉄道の擁壁・通りの上を渡る橋・切り通しの縁の柵・本線の架線。
// 形は <エリア>-rail.json（data/railbake.js が LiDAR HD の 0.5 m の標高モデルから作る。リポジトリに同梱）、見た目は街路写真帖
// （H12-019 Bonnefoy、O12-044 Crampel、M13-037・N13-149 ミディ運河、N14-003 Saint-Exupéry、E11-151 Catellan、G12-242 Maltens、
// J13-289・K13-277 Denis Papin の柵）と航空写真（桁の縁の淡いコンクリート、線路をまたぐ門形の架線柱）から。
//
// - prepareRail: 緯度経度の線をローカル座標にし、道の中に入る壁を線路の側へ寄せて、崖の線（terrain.js の setCliffs）の線分にする
// - railHold: 道の高さを線路の上へ広げないための重み（terraincond.js の conditionRoads）
// - buildRailWorks: 擁壁の面・桁・橋脚・手すり・柵のメッシュ（エリアで 1 回、約 400 m ごとに分ける）
// - writeRailMasts: 本線の門形の架線柱と架線（タイルごと。ground.js の buildGroundDetail）
import * as THREE from 'three';
import { Grid, closestOnSegment, hash01, pointInRing } from '../geo.js';
import { MeshWriter } from './meshwriter.js';
import { DATUM } from './terrain.js';
import { CAR_ROADS } from './parse.js';
import { segmentsCross } from './terraincond.js';

const c3 = (hex, k = 1) => {
  const c = new THREE.Color(hex);
  return [c.r * k, c.g * k, c.b * k];
};
const smooth01 = (t) => {
  const u = Math.min(1, Math.max(0, t));
  return u * u * (3 - 2 * u);
};

// 橋ごとの見た目（中心がいちばん近い桁に当てる）。wall: 橋台と翼壁（brick: レンガと淡い石の隅石、grey・beige: コンクリート、
// stone: 切石）、beam: 桁の縁の色、rail: 手すりの色、ribs: 桁の下の縦の梁、arch: 石のアーチ、side: この距離（m）までの線路沿いの壁も
// 同じ材料、mural: 橋台の壁画の色
const BRIDGE_STYLES = [
  { at: [43.6158, 1.45282], wall: 'brick', beam: 'light', rail: 'light', ribs: true, side: 90 }, // Rue du Faubourg Bonnefoy（H12-019）
  { at: [43.62096, 1.4507], wall: 'grey', beam: 'light', rail: 'light', mural: ['#c8322b', '#2247a0', '#e8a81e', '#e9e4da', '#22242a'] }, // Rue de Maltens（G12-242）
  { at: [43.59126, 1.45951], wall: 'brick', beam: 'dark', rail: 'dark', ribs: true }, // ミディ運河と Boulevard Monplaisir（M13-037・N13-149）
  { at: [43.59064, 1.4608], wall: 'grey', beam: 'light', rail: 'dark' }, // Rue Joseph Roques
  { at: [43.58866, 1.45797], wall: 'brick', beam: 'light', rail: 'light' }, // Allée des Demoiselles
  { at: [43.62394, 1.44989], wall: 'stone', beam: 'stone', rail: 'dark', arch: true }, // Rue Michel Ange
  { at: [43.58573, 1.45577], wall: 'brick', beam: 'light', rail: 'light' }, // Avenue Crampel（O12-044）
  { at: [43.5847, 1.45499], wall: 'brick', beam: 'light', rail: 'light' }, // Rue du Midi
  { at: [43.62457, 1.45469], wall: 'grey', beam: 'grey', rail: 'light', ribs: true }, // Chemin de Lapujade（F12-047）
  { at: [43.62702, 1.44507], wall: 'brick', beam: 'pink', rail: 'dark', ribs: true, side: 60 }, // Rue Marie-Claire de Catellan（E11-151）
  { at: [43.62715, 1.44536], wall: 'brick', beam: 'pink', rail: 'dark', ribs: true, side: 60 },
  { at: [43.5867, 1.46311], wall: 'grey', beam: 'dark', rail: 'light', ribs: true, mural: ['#2f6f63', '#3f8f86', '#245248', '#5aa394'] }, // Avenue de Saint-Exupéry（N14-003）
  { at: [43.57936, 1.44985], wall: 'beige', beam: 'grey', rail: 'light', side: 140 }, // Avenue de l'URSS
];
const DEFAULT_STYLE = { wall: 'grey', beam: 'grey', rail: 'light', ribs: true };
// 掘割り（大通りが橋の下をくぐる所）の上の縁の柵。at から r m 以内の壁に使う（先に書いた方を優先。ほかは明るい灰色の手すり）。
//   slats: 白っぽいコンクリートの縦の板の柵、dark: 黒い金属の縦格子、parapet: 壁がそのまま立ち上がる腰壁
const TRENCH_FENCES = [
  { at: [43.59833, 1.45603], r: 36, kind: 'dark' }, // Port Saint-Sauveur の上の車道の側（L12-287）
  { at: [43.5995, 1.4564], r: 270, kind: 'slats' }, // Port Saint-Étienne〜Pont Montaudran の運河沿い（K13-093・120・531、L12-265）
  { at: [43.6161, 1.4369], r: 160, kind: 'dark' }, // Pont des Minimes（H09-208）
  { at: [43.5793, 1.4498], r: 100, kind: 'dark' }, // Avenue de l'URSS（P11-022）
  { at: [43.5842, 1.4355], r: 520, kind: 'dark' }, // スタジアムのまわりの斜路（O09-113）
  { at: [43.5874, 1.4607], r: 90, kind: 'parapet' }, // Pont Mendès France（N13-089）
];
export const WALL_COL = { grey: c3('#c4bfb5'), beige: c3('#d6c8b0'), stone: c3('#cbbda5'), brick: c3('#b0634a', 1.16) };
const BEAM_COL = { light: c3('#d8d4ca', 1.1), grey: c3('#aeaaa2', 1.1), dark: c3('#77736c', 1.1), pink: c3('#b98f78', 1.1), stone: c3('#c2b49c', 1.1) };
export const RAIL_COL = { light: c3('#b9bdbd'), dark: c3('#3b3e40') };
const QUOIN = c3('#d8ccb4', 1.12), COPING = c3('#d2cabc', 1.08), FENCE_COL = c3('#a39b8c'), SLAT_COL = c3('#dcd7ca'), STEEL = c3('#5c6164'), RAIL_STEEL = c3('#55585c');
const BALLAST = c3('#a9abbe'), SLEEPERS = c3('#b8c0dc'), WIRE = c3('#2a2c2e');
const FLAT_UV = [0.5, 0.5];

const STEP = 2.5; // 壁の線を分ける長さ（m。地形の格子の半分）
const CLAMP_MAX = 4; // 道の中に入る壁を線路の側へ寄せる最大（m）
const EDGE = 0.35; // 車道の縁と壁のあいだ（m）
const TAPER = 6; // 壁の端で段をすぼめる長さ（m）

// 線 pts（[{ x, z, … }]）の点 i での進む向き（前後の点から）
function dirAt(pts, i) {
  const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)], l = Math.hypot(b.x - a.x, b.z - a.z) || 1;
  return [(b.x - a.x) / l, (b.z - a.z) / l];
}

// 道の線分の索引 { grid, segs: [[ax, az, bx, bz, 半分の幅, 道, 橋につながる始点からの道のり, 橋につながる終点までの道のり]…] }
// （道のりは線分の近い方の端まで。橋につながらなければ Infinity）
function roadIndex(roads, keep) {
  const grid = new Grid(20), segs = [], ends = new Grid(20);
  for (const r of roads) if (r.bridge && r.pts?.length > 1) for (const p of [r.pts[0], r.pts[r.pts.length - 1]]) ends.insertPoint(p[0], p[1], p);
  const atBridge = (p) => {
    let hit = false;
    ends.queryPoint(p[0], p[1], 0.8, (q) => {
      if (Math.hypot(q[0] - p[0], q[1] - p[1]) < 0.8) hit = true;
    });
    return hit;
  };
  for (const r of roads) {
    if (!keep(r) || !r.pts || r.pts.length < 2) continue;
    const n = r.pts.length - 2, S = [0];
    for (let i = 0; i <= n; i++) S.push(S[i] + Math.hypot(r.pts[i + 1][0] - r.pts[i][0], r.pts[i + 1][1] - r.pts[i][1]));
    const e0 = !r.bridge && atBridge(r.pts[0]), e1 = !r.bridge && atBridge(r.pts[n + 1]);
    for (let i = 0; i <= n; i++) {
      grid.insertSegment(...r.pts[i], ...r.pts[i + 1], segs.length);
      segs.push([...r.pts[i], ...r.pts[i + 1], (r.width || 3) / 2, r, e0 ? S[i] : Infinity, e1 ? S[n + 1] - S[i + 1] : Infinity]);
    }
  }
  return { grid, segs };
}

// 壁の点を、低い側（切り通しの柵は高い側）を走る道の縁の外まで、線路の側へ寄せる。地図の道の中心線は 2〜3 m ずれることがあり、
// 壁が車道の中に立つ（Rue du Sergent Razat: 中心線は外側のレールから 8.9 m、実物の壁は 8.5 m）。
// 寄せきれない点（道が壁を横切る所）は cut を付ける
// 橋につながる道の端は、その先が橋（壁はその下を通る）なので、端より先には道がない。斜めに橋へ入る道は、端から幅の半分
// + 1.5 m までのあいだ、道の角が壁の線にかかる（Pont Montaudran の西の端: 壁が 28 m 切れて、道が 3 m 沈んでいた）
const atBridgeEnd = (s, c) => {
  const L = Math.hypot(s[2] - s[0], s[3] - s[1]);
  return Math.min(s[6] + c.t * L, s[7] + (1 - c.t) * L) <= s[4] + 1.5;
};
export function clampToRoads(pts, kind, index) {
  if (kind === 'road') return clampBetween(pts, index);
  const sg = kind === 'cut' ? 1 : -1; // 線路の側: 切り通しは低い側（右）、盛り土・橋台は高い側（左）
  const need = pts.map((p, i) => {
    const [ux, uz] = dirAt(pts, i), nx = -uz * sg, nz = ux * sg;
    const near = [];
    index.grid.queryPoint(p.x, p.z, 14, (k) => {
      const s = index.segs[k], c = closestOnSegment(p.x, p.z, s[0], s[1], s[2], s[3]);
      // 線路の側に 2.5 m より入った道は、別の高さの道（上の通り・線路の向こう）なので数えない
      if ((c.x - p.x) * nx + (c.z - p.z) * nz < 2.5 && !near.includes(s)) near.push(s);
    });
    for (let t = 0; t <= CLAMP_MAX; t += 0.25) {
      const x = p.x + nx * t, z = p.z + nz * t;
      if (near.every((s) => {
        const c = closestOnSegment(x, z, s[0], s[1], s[2], s[3]);
        return atBridgeEnd(s, c) || c.d2 >= (s[4] + EDGE) ** 2;
      })) return t;
    }
    return NaN;
  });
  const wide = need.map((_, i) => {
    let m = 0;
    for (let j = Math.max(0, i - 2); j <= Math.min(need.length - 1, i + 2); j++) if (need[j] > m) m = need[j];
    return m;
  });
  return pts.map((p, i) => {
    if (Number.isNaN(need[i])) return { ...p, cut: true };
    let s = 0, n = 0;
    for (let j = Math.max(0, i - 2); j <= Math.min(wide.length - 1, i + 2); j++) {
      s += wide[j];
      n++;
    }
    const t = Math.max(need[i], s / n);
    if (t < 0.05) return p;
    const [ux, uz] = dirAt(pts, i);
    return { ...p, x: p.x - uz * sg * t, z: p.z + ux * sg * t };
  });
}

// 掘割りの壁（road）は、下の段を走る道と上の段を走る道のあいだに立つ。中心線が低い側（右）にある道からは高い側へ、高い側に
// ある道からは低い側へ、道の縁の外まで寄せる。両方は満たせない所（地図の道が太すぎる・上の歩道が縁に張り出す）はまん中に置き、
// 切らない（Rue de la Chaussée: 上の歩道の線が壁の 0.5 m 裏にあり、6 m の壁が 73 m のうち 22 m しか残らなかった）
function clampBetween(pts, index) {
  const lim = pts.map((p, i) => {
    const [ux, uz] = dirAt(pts, i), nx = -uz, nz = ux;
    let lo = -Infinity, hi = Infinity;
    index.grid.queryPoint(p.x, p.z, 14, (k) => {
      const s = index.segs[k], c = closestOnSegment(p.x, p.z, s[0], s[1], s[2], s[3]), keep = s[4] + EDGE;
      if (c.d2 >= (keep + CLAMP_MAX) ** 2 || atBridgeEnd(s, c)) return;
      const e = (c.x - p.x) * nx + (c.z - p.z) * nz, along = Math.sqrt(Math.max(0, c.d2 - e * e));
      if (along >= keep) return; // 壁の先（端より前）にある道
      const need = Math.sqrt(keep * keep - along * along); // 道の端の点なら、丸い端の外まで
      if (e > 0) hi = Math.min(hi, e - need);
      else lo = Math.max(lo, e + need);
    });
    return [lo, hi];
  });
  const raw = lim.map(([lo, hi]) => Math.max(-CLAMP_MAX, Math.min(CLAMP_MAX, lo > hi ? (lo + hi) / 2 : Math.max(lo, Math.min(hi, 0)))));
  const mid = raw.map((_, i) => {
    const w = raw.slice(Math.max(0, i - 2), i + 3).sort((a, b) => a - b);
    return w[w.length >> 1];
  });
  return pts.map((p, i) => {
    const w = mid.slice(Math.max(0, i - 2), i + 3), av = w.reduce((s, v) => s + v, 0) / w.length, [lo, hi] = lim[i];
    const t = lo > hi ? av : Math.max(Math.max(lo, -CLAMP_MAX), Math.min(Math.min(hi, CLAMP_MAX), av));
    if (Math.abs(t) < 0.05) return p;
    const [ux, uz] = dirAt(pts, i);
    return { ...p, x: p.x - uz * t, z: p.z + ux * t };
  });
}

// 切り通し・掘割りをまたぐ道の橋の端が、地図では壁の内側（線路・下の道の高さの所）にあるとき、橋を壁の外まで延ばす（Pont Pompidou:
// 橋の節点が壁の 7 m 内側にあり、端の地面を橋の高さまで盛り上げて外側の 2 線を 5 m 埋めていた。Pont Montaudran: 節点が壁の際）。roads の点を書き換え、測った橋の縦断面
// （terrain.profiles）も同じだけ延ばす。返り値: 延ばした橋の端の数
// lines: ほかの擁壁の線（[[x, z, 上の高さ（分からなければ null）]…]、上の段が左。A620 の高架の下の壁。quays.js の underBridgeLines）
export function extendRailBridges(roads, raw, proj, profiles = [], { reach = 25, over = 0.8, lines = [] } = {}) {
  const walls = (raw?.walls || []).filter((w) => w.kind === 'cut' || w.kind === 'road').map((w) => w.pts.map(([lat, lon, top]) => [...proj.project(lat, lon), top - DATUM])).concat(lines);
  if (!walls.length) return 0;
  const same = (p, q, r = 0.8) => Math.hypot(p[0] - q[0], p[1] - q[1]) < r;
  const bridges = roads.filter((r) => r.bridge && !r.tunnel && r.pts?.length > 1);
  let count = 0;
  for (const r of roads) {
    if (r.bridge || r.tunnel || !r.pts || r.pts.length < 2) continue;
    for (const rev of [false, true]) {
      const end = r.pts[rev ? r.pts.length - 1 : 0], mates = bridges.filter((b) => same(b.pts[0], end) || same(b.pts[b.pts.length - 1], end));
      if (!mates.length) continue;
      // 橋の端からこの道に沿って、低い側から壁を横切る所
      const P = rev ? r.pts.slice().reverse() : r.pts;
      let s = 0, hit = null;
      for (let i = 0; i + 1 < P.length && s < reach && !hit; i++) {
        const [ax, az] = P[i], [bx, bz] = P[i + 1], L = Math.hypot(bx - ax, bz - az);
        for (const W of walls) for (let k = 0; k + 1 < W.length && !hit; k++) {
          const [cx, cz, ta] = W[k], [dx, dz, tb] = W[k + 1], ex = dx - cx, ez = dz - cz, den = (bx - ax) * ez - (bz - az) * ex;
          if (Math.abs(den) < 1e-9) continue;
          const t = ((cx - ax) * ez - (cz - az) * ex) / den, u = ((cx - ax) * (bz - az) - (cz - az) * (bx - ax)) / den;
          if (t < 0 || t > 1 || u < 0 || u > 1) continue;
          if ((bx - ax) * -ez + (bz - az) * ex > 0) continue; // 右（低い側）へ入る向き
          hit = { i, t: Math.min(1, t + over / (L || 1)), s: s + t * L + over, top: ta == null ? null : ta + (tb - ta) * u };
        }
        s += L;
      }
      if (!hit) continue;
      const a = P[hit.i], b = P[hit.i + 1], N = [a[0] + (b[0] - a[0]) * hit.t, a[1] + (b[1] - a[1]) * hit.t];
      const piece = P.slice(1, hit.i + 1).concat([N]); // 橋に足す点（端から外へ）
      for (const m of mates) {
        const first = same(m.pts[0], end), old = first ? m.pts[0] : m.pts[m.pts.length - 1];
        const prof = profiles.find((q) => [q.a, q.b].some((ll) => same(proj.project(...ll), old, 3)) && [q.a, q.b].some((ll) => same(proj.project(...ll), first ? m.pts[m.pts.length - 1] : m.pts[0], 3)));
        m.pts = first ? piece.slice().reverse().concat(m.pts) : m.pts.concat(piece);
        if (prof?.y?.length > 1) {
          const atA = same(proj.project(...prof.a), old, 3), y = atA ? prof.y : prof.y.slice().reverse(), step = 5, len = (y.length - 1) * step, n = Math.max(2, Math.ceil((len + hit.s) / step) + 1);
          const out = [], top = hit.top == null ? y[0] : hit.top + DATUM;
          for (let k = 0; k < n; k++) {
            const d = Math.min(len + hit.s, k * step) - hit.s;
            if (d < 0) out.push(top + (y[0] - top) * (1 + d / hit.s));
            else {
              const f = Math.min(y.length - 1, d / step), j = Math.min(y.length - 2, Math.floor(f));
              out.push(y[j] + (y[j + 1] - y[j]) * (f - j));
            }
          }
          const ll = proj.unproject(...N);
          prof.y = atA ? out : out.reverse();
          prof[atA ? 'a' : 'b'] = ll;
        }
        count++;
      }
      const rest = [N, ...P.slice(hit.i + 1)];
      r.pts = rev ? rest.reverse() : rest;
    }
  }
  return count;
}

// 壁の端を、ほかの壁につなぐ。橋台の壁と掘割りの壁は別々に見つけた線なので、端どうしが 1〜4 m 離れている。離れたままだと、
// 両側を上の段と下の段に切った地面が閉じず、地面に穴が開いて空の色が見えた（Avenue de l'URSS）。
// - 向かい合う端（終わり → はじまり。上の段がどちらも左なので、つないでも段の向きが合う）は LINK m まで、ほかの壁の途中の点は
//   4 m まで、まっすぐな壁でつなぐ。道が横切る所（通り抜ける小道・脇の通り）はつながない
// - つなぐ相手のない桁の下の端（翼壁のない橋台）は、壁の向きに TAPER m 延ばし、そこで段をすぼめる
// chains（[{ pts: [{ x, z, top, bot, on, cut }] }]）の点を足し、つながった端に link を付ける。返り値: つないだ数
const LINK = 6;
export function linkChains(chains, index) {
  const grid = new Grid(10), all = [];
  chains.forEach((c, i) => c.pts.forEach((p, k) => {
    grid.insertPoint(p.x, p.z, all.length);
    all.push([p, i, k]);
  }));
  const crossed = (a, b) => {
    let hit = false;
    index.grid.query(Math.min(a.x, b.x), Math.min(a.z, b.z), Math.max(a.x, b.x), Math.max(a.z, b.z), (k) => {
      const s = index.segs[k];
      if (hit || !segmentsCross(a.x, a.z, b.x, b.z, s[0], s[1], s[2], s[3])) return;
      const ex = b.x - a.x, ez = b.z - a.z, rx = s[2] - s[0], rz = s[3] - s[1];
      if (Math.abs(ex * rz - ez * rx) > 0.3 * Math.hypot(ex, ez) * Math.hypot(rx, rz)) hit = true; // 浅い角度は、壁に沿う小道のずれ
    });
    return hit;
  };
  const done = new Set(), adds = [];
  let count = 0;
  chains.forEach((c, i) => {
    for (const end of [1, 0]) {
      const n = c.pts.length - 1, p = c.pts[end ? n : 0];
      if (p.cut || done.has(`${i}/${end}`)) continue;
      let best = null;
      grid.queryPoint(p.x, p.z, LINK, (k) => {
        const [q, j, m] = all[k];
        if (j === i || q.cut) return;
        const face = m === (end ? 0 : chains[j].pts.length - 1) && !done.has(`${j}/${end ? 0 : 1}`), d = Math.hypot(q.x - p.x, q.z - p.z);
        if (d <= (face ? LINK : 4) && (!best || d - (face ? 2 : 0) < best.score)) best = { score: d - (face ? 2 : 0), d, q, j, face };
      });
      if (best && (best.d < 0.3 || !crossed(p, best.q))) {
        done.add(`${i}/${end}`);
        p.link = true;
        if (best.face) {
          done.add(`${best.j}/${end ? 0 : 1}`);
          best.q.link = true;
        }
        if (best.d >= 0.3) adds.push([i, end, { ...best.q, on: false, link: true }]);
        count++;
      } else if (p.on) {
        const [ux, uz] = dirAt(c.pts, end ? n : 0), s = end ? TAPER : -TAPER;
        adds.push([i, end, { ...p, x: p.x + ux * s, z: p.z + uz * s, on: false }]);
      }
    }
  });
  for (const [i, end, q] of adds) {
    if (end) chains[i].pts.push(q);
    else chains[i].pts.unshift(q);
  }
  return count;
}

// raw: <エリア>-rail.json。返り値: { segs, decks, fences, inDeck, deckAt, hold… }（なければ null）
// avoid: ほかに決めた壁の線分（岸壁。[{ ax, az, bx, bz }…]）。掘割りの壁（road）は、それと重なる所を使わない
export function prepareRail(raw, proj, roads = [], rails = [], { avoid = [], skip = null } = {}) {
  if (!raw || !(raw.walls?.length || raw.decks?.length)) return null;
  const styles = BRIDGE_STYLES.map((s) => ({ ...s, p: proj.project(...s.at) }));
  const styleNear = (x, z, r) => {
    let best = null, bd = r;
    for (const s of styles) {
      const d = Math.hypot(s.p[0] - x, s.p[1] - z);
      if (d < bd) {
        bd = d;
        best = s;
      }
    }
    return best;
  };
  const decks = (raw.decks || []).map((d, id) => {
    const P = ([lat, lon, y]) => [...proj.project(lat, lon), y - DATUM];
    const L = d.L.map(P), R = d.R.map(P), ring = [...L, ...R.slice().reverse()].map(([x, z]) => [x, z]);
    const cx = ring.reduce((s, p) => s + p[0], 0) / ring.length, cz = ring.reduce((s, p) => s + p[1], 0) / ring.length;
    const box = ring.reduce((b, [x, z]) => [Math.min(b[0], x), Math.min(b[1], z), Math.max(b[2], x), Math.max(b[3], z)], [Infinity, Infinity, -Infinity, -Infinity]);
    return { id, L, R, ring, cx, cz, box, low: d.low - DATUM, tracks: d.tracks, style: styleNear(cx, cz, 25) || DEFAULT_STYLE };
  });
  const ground = roadIndex(roads, (r) => !r.bridge && !r.tunnel && (r.layer || 0) >= 0);
  const cars = roadIndex(roads, (r) => CAR_ROADS.has(r.type) && !r.bridge && !r.tunnel && (r.layer || 0) >= 0);
  const over = roadIndex(roads, (r) => r.bridge && !r.tunnel);
  const other = new Grid(20);
  avoid.forEach((q, i) => other.insertSegment(q.ax, q.az, q.bx, q.bz, i));
  const onOther = (x, z) => {
    let hit = false;
    other.queryPoint(x, z, 5, (i) => {
      if (!hit && closestOnSegment(x, z, avoid[i].ax, avoid[i].az, avoid[i].bx, avoid[i].bz).d2 < 25) hit = true;
    });
    return hit;
  };
  // 壁の線: STEP m ごとの点にして、道の縁まで寄せる
  const chains = (raw.walls || []).map((w) => {
    const raw0 = w.pts.map(([lat, lon, top, bot, on]) => {
      const [x, z] = proj.project(lat, lon);
      return { x, z, top: top - DATUM, bot: bot - DATUM, on: !!on };
    });
    const pts = [raw0[0]];
    for (let i = 0; i + 1 < raw0.length; i++) {
      const a = raw0[i], b = raw0[i + 1], n = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.z - a.z) / STEP));
      for (let k = 1; k <= n; k++) {
        const t = k / n;
        pts.push({ x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t, top: a.top + (b.top - a.top) * t, bot: a.bot + (b.bot - a.bot) * t, on: a.on && b.on ? true : k === n ? b.on : false });
      }
    }
    const deck = w.deck != null ? decks[w.deck] : null;
    // 桁の下の橋台は動かさない（桁の端とずれないように）
    const moved = clampToRoads(pts, w.kind, w.kind === 'abut' ? cars : ground).map((p, i) => (pts[i].on ? pts[i] : p));
    if (w.kind === 'road') for (const p of moved) if ((avoid.length && onOther(p.x, p.z)) || skip?.(p.x, p.z)) p.cut = true;
    return { kind: w.kind, deck, pts: moved };
  });
  linkChains(chains, ground);
  // 線分にする: 車道が横切る所・寄せきれない所で切り、端は TAPER m かけて段をすぼめる（桁の下・ほかの壁につながる端はそのまま）
  const joined = (p) => !!p.link;
  const segs = [];
  chains.forEach((c, ci) => {
    const { pts } = c, S = [0], bad = [];
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = pts[i], b = pts[i + 1];
      S.push(S[i] + Math.hypot(b.x - a.x, b.z - a.z));
      let hit = a.cut || b.cut;
      if (!hit && !(a.on && b.on)) cars.grid.query(Math.min(a.x, b.x), Math.min(a.z, b.z), Math.max(a.x, b.x), Math.max(a.z, b.z), (k) => {
        const s = cars.segs[k];
        if (!hit && segmentsCross(a.x, a.z, b.x, b.z, s[0], s[1], s[2], s[3])) hit = true;
      });
      bad.push(hit);
    }
    const near = c.deck?.style || styleNear(...(pts.length ? [pts[pts.length >> 1].x, pts[pts.length >> 1].z] : [0, 0]), 200);
    const side = c.deck || (near && near.side && Math.hypot(near.p[0] - pts[pts.length >> 1].x, near.p[1] - pts[pts.length >> 1].z) < near.side);
    const wall = side ? near.wall : 'grey';
    for (let i = 0; i < bad.length; i++) {
      if (bad[i]) continue;
      let j = i;
      while (j + 1 < bad.length && !bad[j + 1]) j++;
      if (S[j + 1] - S[i] >= 4) {
        // 桁の下の区間（翼壁のすぼめは桁の外だけ）
        let on0 = Infinity, on1 = -Infinity;
        for (let k = i; k <= j + 1; k++) if (pts[k].on) {
          on0 = Math.min(on0, S[k]);
          on1 = Math.max(on1, S[k]);
        }
        const t0 = joined(pts[i]) ? 0 : Math.min(TAPER, Math.max(0, on0 - S[i])), t1 = joined(pts[j + 1]) ? 0 : Math.min(TAPER, Math.max(0, S[j + 1] - on1));
        const e = (s) => Math.min(1, t0 > 0.5 ? (s - S[i]) / t0 : 1, t1 > 0.5 ? (S[j + 1] - s) / t1 : 1);
        for (let k = i; k <= j; k++) {
          const a = pts[k], b = pts[k + 1], L = S[k + 1] - S[k];
          if (L < 1e-6) continue;
          segs.push({
            ax: a.x, az: a.z, bx: b.x, bz: b.z, nx: -(b.z - a.z) / L, nz: (b.x - a.x) / L,
            at: a.top, bt: b.top, ab: a.bot, bb: b.bot, ea: Math.max(0, e(S[k])), eb: Math.max(0, e(S[k + 1])),
            noParapet: true, rail: { kind: c.kind, wall, deck: c.deck, on: a.on && b.on, chain: ci, s: S[k], first: k === i, last: k === j },
          });
        }
      }
      i = j;
    }
  });
  const inBox = (d, x, z, m = 0) => x > d.box[0] - m && x < d.box[2] + m && z > d.box[1] - m && z < d.box[3] + m;
  const deckAt = (x, z) => decks.find((d) => inBox(d, x, z) && pointInRing(x, z, d.ring)) || null;
  const trenchFences = projectTrenchFences(proj);
  return { segs, decks, walls: segs, fences: [], fenceSegs: [], trenchFences, deckAt, inDeck: (x, z) => !!deckAt(x, z), index: { ground, cars, over }, rails: rails.filter((r) => r.type === 'rail') };
}

// 掘割り・切り通しの壁の線（quays.js の snapPathsToQuays に渡す形）。壁に沿う小道の線を、壁のどちらか側へ寄せるため
export const railWallChains = (raw, proj) => (raw?.walls || []).filter((w) => w.kind === 'road' || w.kind === 'cut').map((w) => ({
  pts: w.pts.map(([lat, lon, top, bot]) => {
    const [x, z] = proj.project(lat, lon);
    return { x, z, top: top - DATUM, bot: bot - DATUM };
  }),
}));

// 掘割りの柵の種類（TRENCH_FENCES をローカル座標に）と、点 (x, z) の種類（only: この種類だけを見る。なければ null）
export function projectTrenchFences(proj) {
  return TRENCH_FENCES.map(({ at, r, kind }) => {
    const [x, z] = proj.project(...at);
    return { x, z, r, kind };
  });
}
export function trenchFenceAt(list, x, z, only = null) {
  return list.find((f) => (!only || only.includes(f.kind)) && Math.hypot(f.x - x, f.z - z) < f.r)?.kind || null;
}

// 点 (x, z) が、線 segs（[[ax, az, bx, bz]…]）から r m 以内かを調べる関数
function nearSegments(segs, r) {
  const grid = new Grid(20);
  segs.forEach((q, i) => grid.insertSegment(...q, i));
  return (x, z) => {
    let hit = false;
    grid.queryPoint(x, z, r, (i) => {
      if (!hit && closestOnSegment(x, z, ...segs[i]).d2 < r * r) hit = true;
    });
    return hit;
  };
}

// 焼き込んだ擁壁の線のそばか（地形の手直しの前から使える）。LiDAR の塀の検出は擁壁の段も高い塀に見るので、そこには塀を重ねない
export function retainingWallTest(raw, proj, r = 3.5) {
  const segs = [];
  for (const { pts } of raw?.walls || []) for (let i = 0; i + 1 < pts.length; i++) segs.push([...proj.project(pts[i][0], pts[i][1]), ...proj.project(pts[i + 1][0], pts[i + 1][1])]);
  return nearSegments(segs, r);
}

// 点 (x, z) が、掘割り・橋台の壁から r m 以内か（bridges.js の conditionUnderpasses: 同じ所に別の擁壁を立てない）
export function nearRailWall(rail, r = 7) {
  return nearSegments(rail.segs.filter((q) => q.rail.kind === 'road' || q.rail.kind === 'abut').map((q) => [q.ax, q.az, q.bx, q.bz]), r);
}

// 地形の手直しが済んだあとの壁（at・ab などが両側の地面の高さ）を覚え、柵を立てる線を決める
export function finishRail(rail, walls) {
  rail.walls = walls;
  rail.fences = railFences(rail);
  rail.fenceSegs = rail.fences.flatMap(({ line }) => line.slice(1).map((b, i) => ({ ax: line[i][0], az: line[i][1], bx: b[0], bz: b[1] })));
}

// 範囲 clip の中の壁（[[ax, az, bx, bz]…]）。歩道を壁・柵の際まで延ばすのに使う（streets.js の makeObstacles）
export function railLines(rail, clip) {
  const m = 20;
  return rail.walls.filter((q) => Math.max(q.ax, q.bx) > clip.minX - m && Math.min(q.ax, q.bx) < clip.maxX + m && Math.max(q.az, q.bz) > clip.minZ - m && Math.min(q.az, q.bz) < clip.maxZ + m)
    .map((q) => [q.ax, q.az, q.bx, q.bz]);
}

// 桁の上（バラストの面）の高さ。縁の線 L・R の上のいちばん近い所から
export function deckTop(d, x, z) {
  let best = null;
  for (const line of [d.L, d.R]) {
    for (let i = 0; i + 1 < line.length; i++) {
      const a = line[i], b = line[i + 1], c = closestOnSegment(x, z, a[0], a[1], b[0], b[1]);
      if (!best || c.d2 < best.d2) best = { d2: c.d2, y: a[2] + (b[2] - a[2]) * c.t };
    }
  }
  return best.y;
}

// 道の高さを線路の上へ広げない重み（格子点ごと。線路の中心から 3 m までは 0、8 m で 1。橋の区間は除く）
export function railHold(terrain, rails) {
  const g = terrain.near, hold = new Float32Array(g.cols * g.rows).fill(1), R = 8;
  for (const r of rails) {
    if (r.type !== 'rail' || r.bridge) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1];
      const c0 = Math.max(0, Math.ceil(g.ax * (Math.min(ax, bx) - R) + g.bx)), c1 = Math.min(g.cols - 1, Math.floor(g.ax * (Math.max(ax, bx) + R) + g.bx));
      const r0 = Math.max(0, Math.ceil(g.az * (Math.min(az, bz) - R) + g.bz)), r1 = Math.min(g.rows - 1, Math.floor(g.az * (Math.max(az, bz) + R) + g.bz));
      for (let q = r0; q <= r1; q++) for (let c = c0; c <= c1; c++) {
        const d = Math.sqrt(closestOnSegment((c - g.bx) / g.ax, (q - g.bz) / g.az, ax, az, bx, bz).d2);
        if (d < R) hold[q * g.cols + c] = Math.min(hold[q * g.cols + c], smooth01((d - 3) / (R - 3)));
      }
    }
  }
  return hold;
}

// 線路 r のうち、地面に描く部分（桁の上・川の上を除く）。橋の印のない線路は、桁の輪郭の中だけを除く
export function groundTracks(rail, r, terrain) {
  if (!rail) return r.bridge ? [] : [r.pts];
  const near = rail.decks.filter((d) => r.pts.some(([x, z], i) => i && Math.max(x, r.pts[i - 1][0]) > d.box[0] && Math.min(x, r.pts[i - 1][0]) < d.box[2] && Math.max(z, r.pts[i - 1][1]) > d.box[1] && Math.min(z, r.pts[i - 1][1]) < d.box[3]));
  if (!near.length && !r.bridge) return [r.pts];
  const out = [], P = [];
  for (let i = 0; i + 1 < r.pts.length; i++) {
    const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az)));
    for (let k = i ? 1 : 0; k <= n; k++) P.push([ax + ((bx - ax) * k) / n, az + ((bz - az) * k) / n, k === 0 || k === n]);
  }
  const y0 = terrain.h(...r.pts[0]), y1 = terrain.h(...r.pts[r.pts.length - 1]);
  let cur = [];
  const flush = () => {
    if (cur.length > 2) out.push(cur.filter((p, i) => p[2] || i === 0 || i === cur.length - 1).map(([x, z]) => [x, z]));
    cur = [];
  };
  P.forEach((p, i) => {
    const on = near.some((d) => pointInRing(p[0], p[1], d.ring));
    // 橋の印のある線路: 桁が見つからなかった所は、地面が両端を結ぶ高さから 1.5 m 以上低ければ（川・道の上）描かない
    const low = r.bridge && terrain.h(p[0], p[1]) < y0 + ((y1 - y0) * i) / Math.max(1, P.length - 1) - 1.5;
    if (on || low) flush();
    else cur.push(p);
  });
  flush();
  return out;
}

// ---------------------------------------------------------------- メッシュ
// 断面が長方形の棒（a, b: 両端の中心 [x, y, z]、hw: 横の半幅、hh: 縦の半分）
function bar(w, a, b, hw, hh, color, { ends = false, top = true, bottom = true, tex = false } = {}) {
  const dx = b[0] - a[0], dz = b[2] - a[2], l = Math.hypot(dx, dz) || 1, nx = -dz / l, nz = dx / l;
  const P = (p, s, t) => [p[0] + nx * hw * s, p[1] + hh * t, p[2] + nz * hw * s];
  const L = Math.hypot(dx, b[1] - a[1], dz);
  const uv = (u0, v0, u1, v1) => (tex ? [[u0 / 4, v0 / 4], [u1 / 4, v0 / 4], [u1 / 4, v1 / 4], [u0 / 4, v1 / 4]] : [FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV]);
  w.quad(P(a, 1, -1), P(b, 1, -1), P(b, 1, 1), P(a, 1, 1), [nx, 0, nz], ...uv(0, 0, L, 2 * hh), color);
  w.quad(P(b, -1, -1), P(a, -1, -1), P(a, -1, 1), P(b, -1, 1), [-nx, 0, -nz], ...uv(0, 0, L, 2 * hh), color);
  if (top) w.quad(P(a, 1, 1), P(b, 1, 1), P(b, -1, 1), P(a, -1, 1), [0, 1, 0], ...uv(0, 0, L, 2 * hw), color);
  if (bottom) w.quad(P(b, 1, -1), P(a, 1, -1), P(a, -1, -1), P(b, -1, -1), [0, -1, 0], ...uv(0, 0, L, 2 * hw), color);
  if (ends) {
    w.quad(P(a, -1, -1), P(a, 1, -1), P(a, 1, 1), P(a, -1, 1), [-dx / l, 0, -dz / l], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
    w.quad(P(b, 1, -1), P(b, -1, -1), P(b, -1, 1), P(b, 1, 1), [dx / l, 0, dz / l], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
  }
}
// 縦の柱（中心 (x, z)、向き (ux, uz)、半分の幅 a・b、高さ y0〜y1）
function post(w, x, z, ux, uz, a, b, y0, y1, color, { top = true, tex = false } = {}) {
  const nx = -uz, nz = ux, C = [[1, 1], [-1, 1], [-1, -1], [1, -1]].map(([s, t]) => [x + ux * a * s + nx * b * t, z + uz * a * s + nz * b * t]);
  const N = [[nx, nz], [-ux, -uz], [-nx, -nz], [ux, uz]], W = [2 * a, 2 * b, 2 * a, 2 * b];
  for (let i = 0; i < 4; i++) {
    const p = C[i], q = C[(i + 1) % 4], uv = tex ? [[0, y0 / 4], [W[i] / 4, y0 / 4], [W[i] / 4, y1 / 4], [0, y1 / 4]] : [FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV];
    w.quad([q[0], y0, q[1]], [p[0], y0, p[1]], [p[0], y1, p[1]], [q[0], y1, q[1]], [N[i][0], 0, N[i][1]], ...uv, color);
  }
  if (top) w.quad([C[0][0], y1, C[0][1]], [C[1][0], y1, C[1][1]], [C[2][0], y1, C[2][1]], [C[3][0], y1, C[3][1]], [0, 1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, color);
}

// 線 pts（[[x, z, y]…]）を長さ s で引く
function along(pts) {
  const cum = [0];
  for (let i = 0; i + 1 < pts.length; i++) cum.push(cum[i] + Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]));
  return {
    length: cum[cum.length - 1],
    at(s) {
      let i = 0;
      while (i + 2 < pts.length && s > cum[i + 1]) i++;
      const a = pts[i], b = pts[i + 1], L = cum[i + 1] - cum[i] || 1, t = (s - cum[i]) / L;
      return { x: a[0] + (b[0] - a[0]) * t, z: a[1] + (b[1] - a[1]) * t, y: a[2] + (b[2] - a[2]) * t, ux: (b[0] - a[0]) / L, uz: (b[1] - a[1]) / L };
    },
  };
}

// 橋の縁の金属の手すり（高さ 1.1 m。写真帖 O12-044・E11-151: 柱と横の棒 3 本。暗い色の橋は縦の格子）
export function writeRailing(w, line, color, bars) {
  const f = along(line), n = Math.max(1, Math.round(f.length / 2));
  for (let i = 0; i <= n; i++) {
    const p = f.at((f.length * i) / n);
    post(w, p.x, p.z, p.ux, p.uz, 0.03, 0.03, p.y - 0.05, p.y + 1.1, color);
  }
  for (const h of bars ? [0.12, 1.08] : [0.38, 0.73, 1.08]) for (let i = 0; i + 1 < line.length; i++) bar(w, [line[i][0], line[i][2] + h, line[i][1]], [line[i + 1][0], line[i + 1][2] + h, line[i + 1][1]], 0.025, 0.025, color);
  if (bars) {
    const m = Math.max(1, Math.round(f.length / 0.2));
    for (let i = 0; i < m; i++) {
      const p = f.at((f.length * (i + 0.5)) / m);
      post(w, p.x, p.z, p.ux, p.uz, 0.009, 0.009, p.y + 0.12, p.y + 1.08, color, { top: false });
    }
  }
}

// 掘割りの縁の腰壁（壁の続きのコンクリート。厚さ 0.22 m、高さ 0.9 m）
function writeParapet(w, line) {
  for (let i = 0; i + 1 < line.length; i++) {
    const [a, b] = [line[i], line[i + 1]], t = 0.94 + hash01(Math.round(a[0] + a[1]), 43) * 0.08;
    bar(w, [a[0], a[2] + 0.37, a[1]], [b[0], b[2] + 0.37, b[1]], 0.11, 0.53, WALL_COL.grey.map((v) => v * t), { ends: true, bottom: false });
  }
}

// 切り通しの縁のコンクリートの柵（写真帖 J13-289・K13-277・J13-386: Rue Denis Papin・Rue Saint-Paul・Rue Gazan の線路側に続く。
// 低い基礎の上に約 2.4 m ごとの角柱、上の 2 本の横桟と縦の細い桟。高さ約 1.25 m、灰色に汚れたコンクリート）。
// slats: 運河沿いの掘割りの、白っぽく塗った幅の広い縦の板の柵（K13-531）
export function writeBalustrade(w, line, slats = false) {
  const f = along(line), n = Math.max(1, Math.round(f.length / 2.4));
  const tone = (s) => (slats ? SLAT_COL : FENCE_COL).map((v) => v * (slats ? 0.94 + hash01(Math.floor(s / 2.4), 41) * 0.08 : 0.86 + hash01(Math.floor(s / 2.4), 41) * 0.2));
  for (let i = 0; i <= n; i++) {
    const s = (f.length * i) / n, p = f.at(s);
    post(w, p.x, p.z, p.ux, p.uz, 0.09, 0.09, p.y - 0.3, p.y + 1.32, tone(s + 7));
    if (i === n) break;
    const q = f.at((f.length * (i + 1)) / n), c = tone(s);
    const seg = (h, hh, hw) => bar(w, [p.x, p.y + h, p.z], [q.x, q.y + h, q.z], hw, hh, c);
    seg(-0.05, 0.2, 0.11); // 基礎
    seg(0.24, 0.035, 0.045);
    if (!slats) seg(0.98, 0.035, 0.045);
    seg(1.2, slats ? 0.07 : 0.045, 0.06);
    const L = f.length / n, m = Math.max(2, Math.round(L / (slats ? 0.2 : 0.17)));
    for (let k = 1; k < m; k++) {
      const t = k / m, x = p.x + (q.x - p.x) * t, z = p.z + (q.z - p.z) * t, y = p.y + (q.y - p.y) * t;
      post(w, x, z, p.ux, p.uz, slats ? 0.05 : 0.027, 0.03, y + 0.26, y + (slats ? 1.14 : 0.97), c, { top: false });
    }
  }
}

// 桁の輪郭の、始めの端（割合 0）から終わりの端（1）までの割合 u での左右の点
function crossAt(d, u) {
  const l = d.fL || (d.fL = along(d.L)), r = d.fR || (d.fR = along(d.R));
  return [l.at(l.length * u), r.at(r.length * u)];
}

// 橋脚の列の位置（始めの端からの割合）。車道・水の上に立つ柱の少ない所を選び、径間は 16 m 前後まで
function pierRows(d, index, inWater) {
  const len = Math.min(d.fL.length, d.fR.length), M = Math.round(Math.max(d.fL.length, d.fR.length));
  if (Math.max(d.fL.length, d.fR.length) < 19) return [];
  const blocked = (x, z) => {
    let hit = false;
    index.cars.grid.queryPoint(x, z, 14, (k) => {
      const s = index.cars.segs[k];
      if (!hit && closestOnSegment(x, z, s[0], s[1], s[2], s[3]).d2 < (s[4] + 0.55) ** 2) hit = true;
    });
    return hit;
  };
  const cost = [];
  for (let i = 0; i <= M; i++) {
    const [l, r] = crossAt(d, i / M), W = Math.hypot(r.x - l.x, r.z - l.z), n = Math.max(2, Math.round(W / 3.4));
    let c = 0;
    for (let k = 0; k <= n; k++) {
      const t = 0.08 + (0.84 * k) / n, x = l.x + (r.x - l.x) * t, z = l.z + (r.z - l.z) * t;
      if (blocked(x, z)) c += 1;
      else if (inWater(x, z)) c += 0.35;
    }
    cost.push(c / (n + 1));
  }
  const span = len > 100 ? 30 : 15, rows = [], k = Math.max(1, Math.round(len / span) - (len < 24 ? 0 : 0));
  for (let j = 1; j < k; j++) {
    const c = (M * j) / k, reach = (M / k) * 0.42;
    let best = -1, bs = Infinity;
    for (let i = Math.ceil(c - reach); i <= c + reach; i++) {
      const s = cost[i] * 10 + Math.abs(i - c) / reach;
      if (s < bs) {
        bs = s;
        best = i;
      }
    }
    if (best > 0 && cost[best] < 0.75 && !rows.some((r) => Math.abs(r - best) < 5)) rows.push(best);
  }
  return rows.map((i) => ({ u: i / M, blocked }));
}

const DECK_H = (len) => (len < 13 ? 0.85 : len < 40 ? 1.1 : 1.6);

function writeDeck(W, d, rail, terrain, inWater) {
  const { conc, plain, gravel, iron } = W(d.cx, d.cz), st = d.style, col = BEAM_COL[st.beam] || BEAM_COL.grey, under = col.map((v) => v * 0.62);
  crossAt(d, 0);
  const len = Math.max(d.fL.length, d.fR.length), TH = DECK_H(len), K = d.L.length;
  // 端を 0.6 m ずつ橋台の中へ延ばす（橋台の面との間にすき間を作らない）
  const ext = (line) => {
    const q = line.map((p) => [...p]), e = (a, b, s) => {
      const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
      a[0] -= ((b[0] - a[0]) / l) * s;
      a[1] -= ((b[1] - a[1]) / l) * s;
    };
    e(q[0], q[1], 0.6);
    e(q[K - 1], q[K - 2], 0.6);
    return q;
  };
  const L = ext(d.L), R = ext(d.R);
  // 内側の線（縁の帯の幅 0.4 m）
  const inset = (A, B, w0) => A.map((a, i) => {
    const p = A[Math.max(0, i - 1)], q = A[Math.min(K - 1, i + 1)], l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
    let nx = -(q[1] - p[1]) / l, nz = (q[0] - p[0]) / l;
    if ((B[i][0] - a[0]) * nx + (B[i][1] - a[1]) * nz < 0) [nx, nz] = [-nx, -nz];
    return [a[0] + nx * w0, a[1] + nz * w0, a[2], nx, nz];
  });
  const Li = inset(L, R, 0.4), Ri = inset(R, L, 0.4);
  for (const [O, I] of [[L, Li], [R, Ri]]) {
    for (let i = 0; i + 1 < K; i++) {
      const a = O[i], b = O[i + 1], a2 = I[i], b2 = I[i + 1], n = [-a2[3], 0, -a2[4]];
      const top = 0.38;
      if (!st.arch) conc.quad([a[0], a[2] - TH, a[1]], [b[0], b[2] - TH, b[1]], [b[0], b[2] + 0.12, b[1]], [a[0], a[2] + 0.12, a[1]], n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, col);
      // 縁の上の帯（少し張り出す）
      const o = 0.07, cc = col.map((v) => Math.min(1.2, v * 1.08));
      const A = [a[0] + n[0] * o, a[1] + n[2] * o], B = [b[0] + n[0] * o, b[1] + n[2] * o];
      conc.quad([A[0], a[2] + 0.1, A[1]], [B[0], b[2] + 0.1, B[1]], [B[0], b[2] + top, B[1]], [A[0], a[2] + top, A[1]], n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, cc);
      conc.quad([A[0], a[2] + 0.1, A[1]], [B[0], b[2] + 0.1, B[1]], [b[0], b[2] + 0.1, b[1]], [a[0], a[2] + 0.1, a[1]], [0, -1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, under);
      conc.quad([A[0], a[2] + top, A[1]], [B[0], b[2] + top, B[1]], [b2[0], b[2] + top, b2[1]], [a2[0], a[2] + top, a2[1]], [0, 1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, cc);
      conc.quad([a2[0], a[2] - 0.1, a2[1]], [b2[0], b[2] - 0.1, b2[1]], [b2[0], b[2] + top, b2[1]], [a2[0], a[2] + top, a2[1]], [-n[0], 0, -n[2]], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, cc);
    }
    if (RAIL_COL[st.rail]) writeRailing(iron, O.map((p, i) => [p[0] + (I[i][0] - p[0]) * 0.3, p[1] + (I[i][1] - p[1]) * 0.3, p[2] + 0.38]), RAIL_COL[st.rail], st.rail === 'dark');
  }
  // バラスト・線路
  for (let i = 0; i + 1 < K; i++) {
    const v = (p) => [p[0], p[2] - 0.02, p[1]], uv = (p) => [p[0] / 4, -p[1] / 4];
    gravel.quad(v(Li[i]), v(Li[i + 1]), v(Ri[i + 1]), v(Ri[i]), [0, 1, 0], uv(Li[i]), uv(Li[i + 1]), uv(Ri[i + 1]), uv(Ri[i]), BALLAST);
  }
  for (const r of rail.rails) {
    let prev = null;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], l = Math.hypot(bx - ax, bz - az);
      if (l < 1e-6 || Math.max(ax, bx) < d.box[0] || Math.min(ax, bx) > d.box[2] || Math.max(az, bz) < d.box[1] || Math.min(az, bz) > d.box[3]) {
        prev = null;
        continue;
      }
      const n = Math.max(1, Math.ceil(l)), nx = -(bz - az) / l, nz = (bx - ax) / l;
      for (let k = 0; k <= n; k++) {
        const x = ax + ((bx - ax) * k) / n, z = az + ((bz - az) * k) / n;
        if (!pointInRing(x, z, d.ring)) {
          prev = null;
          continue;
        }
        const p = [x, deckTop(d, x, z), z];
        if (prev && k) {
          const strip = (w, off, h, y, color, tex) => {
            const P = (q, s) => [q[0] + nx * (off + h * s), q[1] + y, q[2] + nz * (off + h * s)], uv = (q) => (tex ? [q[0] / 4, -q[2] / 4] : FLAT_UV);
            const [a, b, c, e] = [P(prev, 1), P(p, 1), P(p, -1), P(prev, -1)];
            w.quad(a, b, c, e, [0, 1, 0], uv(a), uv(b), uv(c), uv(e), color);
          };
          strip(gravel, 0, 1.3, 0.02, SLEEPERS, true);
          for (const s of [-0.72, 0.72]) bar(iron, [prev[0] + nx * s, prev[1] + 0.09, prev[2] + nz * s], [p[0] + nx * s, p[1] + 0.09, p[2] + nz * s], 0.035, 0.07, RAIL_STEEL, { bottom: false });
        }
        prev = p;
      }
    }
  }
  if (st.arch) {
    writeArch(plain, conc, d, L, R);
    return;
  }
  // 下の面と縦の梁
  for (let i = 0; i + 1 < K; i++) {
    const v = (p) => [p[0], p[2] - TH, p[1]];
    conc.quad(v(L[i]), v(L[i + 1]), v(R[i + 1]), v(R[i]), [0, -1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, under);
  }
  const wide = Math.hypot(R[0][0] - L[0][0], R[0][1] - L[0][1]);
  if (st.ribs) {
    const m = Math.max(2, Math.round(wide / 1.8));
    for (let j = 0; j <= m; j++) {
      const t = 0.03 + (0.94 * j) / m;
      for (let i = 0; i + 1 < K; i++) {
        const p = (k) => [L[k][0] + (R[k][0] - L[k][0]) * t, L[k][2] - TH - 0.16, L[k][1] + (R[k][1] - L[k][1]) * t];
        bar(conc, p(i), p(i + 1), 0.2, 0.17, col.map((v) => v * 0.74), { top: false });
      }
    }
  }
  // 橋脚: 円くない角の柱と、上の横の梁
  const pc = (st.beam === 'dark' ? BEAM_COL.grey : col).map((v) => v * 0.9);
  for (const { u, blocked } of pierRows(d, rail.index, inWater)) {
    const [l, r] = crossAt(d, u), Wd = Math.hypot(r.x - l.x, r.z - l.z), vx = (r.x - l.x) / Wd, vz = (r.z - l.z) / Wd, n = Math.max(1, Math.round((Wd - 1.6) / 3.4));
    const yb = (l.y + r.y) / 2 - TH - (st.ribs ? 0.33 : 0);
    bar(conc, [l.x + vx * 0.4, yb - 0.3, l.z + vz * 0.4], [r.x - vx * 0.4, yb - 0.3, r.z - vz * 0.4], 0.38, 0.3, pc, { ends: true, top: false });
    for (let k = 0; k <= n; k++) {
      const s = 0.8 + ((Wd - 1.6) * k) / n, x = l.x + vx * s, z = l.z + vz * s;
      if (blocked(x, z)) continue;
      post(conc, x, z, vx, vz, 0.32, 0.32, Math.min(terrain.h(x, z), inWater(x, z) ? terrain.waterLevel(x, z) : Infinity) - 1, yb - 0.55, pc, { top: false });
    }
  }
}

// 石のアーチ（Rue Michel Ange）: 橋台のあいだの欠円アーチ。下の面・側面・縁の迫石
function writeArch(w, flat, d, L, R) {
  const N = 16, K = L.length, col = BEAM_COL.stone, dark = col.map((v) => v * 0.6);
  const at = (line, t) => {
    const f = along(line);
    return f.at(f.length * t);
  };
  const rise = (t) => 1 - (2 * t - 1) ** 2; // 0〜1
  const H = Math.min(2.4, (L[0][2] - d.low) * 0.42), CROWN = 0.95;
  const P = [];
  for (let i = 0; i <= N; i++) {
    const t = i / N, a = at(L, t), b = at(R, t), y = (p) => p.y - CROWN - H * (1 - rise(t));
    P.push({ a, b, ya: y(a), yb: y(b) });
  }
  for (let i = 0; i < N; i++) {
    const p = P[i], q = P[i + 1];
    w.quad([p.a.x, p.ya, p.a.z], [q.a.x, q.ya, q.a.z], [q.b.x, q.yb, q.b.z], [p.b.x, p.yb, p.b.z], [0, -1, 0], [0, i / 4], [0, (i + 1) / 4], [2, (i + 1) / 4], [2, i / 4], dark);
    for (const [s, k, y0, y1] of [['a', -1, p.ya, q.ya], ['b', 1, p.yb, q.yb]]) {
      const A = p[s], B = q[s], ex = P[0].b.x - P[0].a.x, ez = P[0].b.z - P[0].a.z, l = Math.hypot(ex, ez) || 1, n = [(ex / l) * k, 0, (ez / l) * k];
      w.quad([A.x, y0, A.z], [B.x, y1, B.z], [B.x, B.y + 0.12, B.z], [A.x, A.y + 0.12, A.z], n, [i / 5, y0 / 4], [(i + 1) / 5, y1 / 4], [(i + 1) / 5, B.y / 4], [i / 5, A.y / 4], col.map((v) => v * 0.92));
      // 迫石（少し手前、明るい石）
      const o = 0.04, c = QUOIN.map((v) => v * (i % 2 ? 0.94 : 1));
      flat.quad([A.x + n[0] * o, y0, A.z + n[2] * o], [B.x + n[0] * o, y1, B.z + n[2] * o], [B.x + n[0] * o, y1 + 0.45, B.z + n[2] * o], [A.x + n[0] * o, y0 + 0.45, A.z + n[2] * o], n, FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, c);
    }
  }
  return K;
}

// 壁の面。at・ab は手直しの済んだ地形の両側の高さ
function writeWall(W, q) {
  const { wall: conc, plain, conc: flat } = W((q.ax + q.bx) / 2, (q.az + q.bz) / 2);
  const { nx, nz, rail: { wall, kind, on, deck, s } } = q;
  let { ax, az, at, ab, bx, bz, bt, bb } = q, s0 = s;
  if (Math.max(at - ab, bt - bb) < 0.15) return;
  const L = Math.hypot(bx - ax, bz - az);
  let sg = 1;
  if ((bx - ax) * nz - (bz - az) * nx < 0) {
    [ax, az, at, ab, bx, bz, bt, bb] = [bx, bz, bt, bb, ax, az, at, ab];
    s0 = -(s + L);
    sg = -1;
  }
  const brick = wall === 'brick', w = brick ? plain : conc;
  const t = hash01(Math.floor(s / 5) + q.rail.chain * 31, 3), tone = WALL_COL[wall].map((v) => v * (0.94 + t * 0.1));
  const lo = (y) => y - 0.4, cap = !on && kind !== 'abut' ? 0.16 : 0.2;
  // 壁の上端は地面より少し上まで（笠石）。under: 通りの橋の橋面の下（deckpatch.js の wallsUnderDecks）は笠石なしで、路面より 0.3 m 下まで
  const lift = q.under ? -0.3 : on ? 0 : cap, ya = at + lift, yb = bt + lift;
  w.quad([ax, lo(ab), az], [bx, lo(bb), bz], [bx, yb, bz], [ax, ya, az], [nx, 0, nz], [s0 / 4, lo(ab) / 4], [(s0 + L) / 4, lo(bb) / 4], [(s0 + L) / 4, yb / 4], [s0 / 4, ya / 4], tone);
  if (!on && !q.under) {
    // 笠石（壁の面から 5 cm 出て、厚さ 0.35 m）
    const o = 0.05, T = 0.35, c = brick ? COPING : tone.map((v) => v * 1.04);
    const A = [ax + nx * o, az + nz * o], B = [bx + nx * o, bz + nz * o], A2 = [ax - nx * T, az - nz * T], B2 = [bx - nx * T, bz - nz * T];
    flat.quad([A[0], ya - cap, A[1]], [B[0], yb - cap, B[1]], [B[0], yb, B[1]], [A[0], ya, A[1]], [nx, 0, nz], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, c);
    flat.quad([A[0], ya, A[1]], [B[0], yb, B[1]], [B2[0], yb, B2[1]], [A2[0], ya, A2[1]], [0, 1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, c);
    flat.quad([B2[0], yb - 0.5, B2[1]], [A2[0], ya - 0.5, A2[1]], [A2[0], ya, A2[1]], [B2[0], yb, B2[1]], [-nx, 0, -nz], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, c);
  }
  // 壁画（橋の下の壁だけ）: 大きな色の三角・四角
  if (deck?.style.mural && kind === 'abut') {
    const M = deck.style.mural, o = 0.02, h0 = Math.max(ab, bb), h1 = Math.min(at, bt) - (on ? DECK_H(12) : 0.05);
    if (h1 - h0 > 1) {
      const k = Math.floor(hash01(Math.round(ax * 3 + az), 5) * 97), P = (f, y) => [ax + (bx - ax) * f + nx * o, h0 + (h1 - h0) * y, az + (bz - az) * f + nz * o], C = (i) => c3(M[(k + i) % M.length]);
      const m = 0.25 + hash01(k, 6) * 0.5, y = 0.3 + hash01(k, 7) * 0.4;
      for (const [A, B, D, i] of [[P(0, 0), P(1, 0), P(m, y), 0], [P(1, 0), P(1, 1), P(m, y), 1], [P(1, 1), P(0, 1), P(m, y), 2], [P(0, 1), P(0, 0), P(m, y), 3]]) flat.tri(A, B, D, [nx, 0, nz], FLAT_UV, FLAT_UV, FLAT_UV, C(i));
    }
  }
  return sg;
}

// 橋台の隅石（レンガの橋台の、橋の口の両脇。淡い切石を長短交互に積む。写真帖 H12-019・N13-149）
function writeQuoins(W, q, end) {
  const x = end ? q.bx : q.ax, z = end ? q.bz : q.az, y0 = end ? q.bb : q.ab, y1 = (end ? q.bt : q.at) + 0.2, L = Math.hypot(q.bx - q.ax, q.bz - q.az);
  const ux = (q.bx - q.ax) / L, uz = (q.bz - q.az) / L, { conc } = W(x, z), o = 0.06;
  for (let y = y0 - 0.3, i = 0; y < y1; y += 0.48, i++) {
    const h = i % 2 ? 0.62 : 0.42, top = Math.min(y1, y + 0.45), c = QUOIN.map((v) => v * (0.93 + hash01(i + Math.round(x), 9) * 0.12));
    const P = (s, yy, d) => [x + ux * s + q.nx * d, yy, z + uz * s + q.nz * d];
    conc.quad(P(-h, y, o), P(h, y, o), P(h, top, o), P(-h, top, o), [q.nx, 0, q.nz], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, c);
    for (const s of [-1, 1]) conc.quad(P(h * s, y, o), P(h * s, y, -0.02), P(h * s, top, -0.02), P(h * s, top, o), [ux * s, 0, uz * s], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, c);
  }
}

// 柵を立てる線（切り通し・掘割りの上を通りが走る所）。短い切れ端（short m 未満）には立てない。
// 返り値: [{ kind: 'concrete' | 'slats' | 'parapet' | 'dark' | 'light', line: [[x, z, y]…] }]
export function railFences(rail, { near = 9, minDrop = 1.2, short = 6 } = {}) {
  const out = [], { ground, over } = rail.index;
  let cur = null;
  const flush = () => {
    if (cur && cur.len >= short) out.push(cur);
    cur = null;
  };
  for (const q of rail.walls) {
    const { kind, chain } = q.rail;
    if (q.under || (kind !== 'cut' && kind !== 'road' && !(kind === 'abut' && !q.rail.on))) {
      flush();
      continue;
    }
    const mx = (q.ax + q.bx) / 2, mz = (q.az + q.bz) / 2;
    let street = false, bridge = false;
    ground.grid.queryPoint(mx, mz, near + 6, (k) => {
      const s = ground.segs[k];
      if (street || s[5].type === 'steps') return;
      const c = closestOnSegment(mx, mz, s[0], s[1], s[2], s[3]), up = -((c.x - mx) * q.nx + (c.z - mz) * q.nz);
      if (up > 0.5 && c.d2 < (s[4] + near - 3) ** 2) street = true;
    });
    over.grid.queryPoint(mx, mz, 16, (k) => {
      const s = over.segs[k];
      if (!bridge && closestOnSegment(mx, mz, s[0], s[1], s[2], s[3]).d2 < (s[4] + 1.6) ** 2) bridge = true;
    });
    const drop = Math.min(q.at - q.ab, q.bt - q.bb);
    // 盛り土の翼壁は、上が線路の斜面なので柵を立てない（上の通りが壁の上と同じ高さの所だけ）
    if (!street || bridge || drop < minDrop) {
      flush();
      continue;
    }
    const mode = kind === 'cut' ? 'concrete' : trenchFenceAt(rail.trenchFences || [], mx, mz) || 'light', o = 0.17, P = (x, z, y) => [x - q.nx * o, z - q.nz * o, y + 0.16];
    if (cur && (cur.chain !== chain || cur.kind !== mode || Math.hypot(cur.end[0] - q.ax, cur.end[1] - q.az) > 0.05)) flush();
    if (!cur) cur = { kind: mode, chain, len: 0, line: [P(q.ax, q.az, q.at)] };
    cur.line.push(P(q.bx, q.bz, q.bt));
    cur.len += Math.hypot(q.bx - q.ax, q.bz - q.az);
    cur.end = [q.bx, q.bz];
  }
  flush();
  return out;
}

// 擁壁・桁・柵のメッシュ（エリア全体で 1 回）。walls: 地形の手直しのあとの高さを入れた壁の線分
export function buildRailWorks(terrain, mats, inWater = () => false) {
  const rail = terrain.rail, group = new THREE.Group(), cells = new Map(), SIZE = 400;
  group.name = 'rail-works';
  if (!rail) return group;
  const W = (x, z) => {
    const k = `${Math.floor(x / SIZE)},${Math.floor(z / SIZE)}`;
    let c = cells.get(k);
    if (!c) cells.set(k, (c = { wall: new MeshWriter(), plain: new MeshWriter(), conc: new MeshWriter(), gravel: new MeshWriter(), iron: new MeshWriter() }));
    return c;
  };
  for (const q of rail.walls || []) writeWall(W, q);
  // 隅石: 桁の下の区間と翼壁の境
  (rail.walls || []).forEach((q, i, all) => {
    if (q.rail.kind !== 'abut' || q.rail.wall !== 'brick' || !q.rail.on) return;
    const p = all[i - 1], n = all[i + 1], same = (o) => o && o.rail.chain === q.rail.chain && o.rail.on;
    if (!same(p)) writeQuoins(W, q, 0);
    if (!same(n)) writeQuoins(W, q, 1);
  });
  for (const d of rail.decks) writeDeck(W, d, rail, terrain, inWater);
  for (const f of rail.fences) {
    const w = W(f.line[0][0], f.line[0][1]);
    if (f.kind === 'concrete' || f.kind === 'slats') writeBalustrade(w.conc, f.line, f.kind === 'slats');
    else if (f.kind === 'parapet') writeParapet(w.conc, f.line);
    else writeRailing(w.iron, f.line, RAIL_COL[f.kind] || RAIL_COL.light, true);
  }
  for (const c of cells.values()) {
    for (const [k, mat, shadow] of [['wall', mats.concrete, true], ['plain', mats.quai, true], ['conc', mats.raised.post, true], ['gravel', mats.ballast, false], ['iron', mats.raised.post, false]]) {
      if (c[k].empty) continue;
      const m = new THREE.Mesh(c[k].toGeometry(), mat);
      m.castShadow = shadow;
      m.receiveShadow = true;
      m.matrixAutoUpdate = false;
      m.name = `rail-${k}`;
      group.add(m);
    }
  }
  return group;
}

// ---------------------------------------------------------------- 架線
// 本線の門形の架線柱の位置（航空写真: 両脇の柱と、線路をまたぐ梁。約 60 m ごと）。並んだ線路はまとめて 1 つの門でまたぐ。
// 返り値: [{ x, z, nx, nz（線路に直角）, a, b（門の両脇の柱の位置、点からの距離）, t: [線路の位置…] }]
export function railPortals(rails, { step = 58, side = 2.75, gap = 14, half = 24 } = {}) {
  const grid = new Grid(30), segs = [];
  rails.forEach((r) => {
    for (let i = 0; i + 1 < r.pts.length; i++) {
      grid.insertSegment(...r.pts[i], ...r.pts[i + 1], segs.length);
      segs.push([...r.pts[i], ...r.pts[i + 1]]);
    }
  });
  const cand = [];
  for (const r of rails) {
    let s = 0, next = step * 0.3;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az);
      if (L < 1e-6) continue;
      const ux = (bx - ax) / L, uz = (bz - az) / L;
      for (; next <= s + L; next += 6) {
        const x = ax + ux * (next - s), z = az + uz * (next - s), nx = -uz, nz = ux, t = [0];
        const R = half + 2;
        grid.query(Math.min(x - nx * R, x + nx * R), Math.min(z - nz * R, z + nz * R), Math.max(x - nx * R, x + nx * R), Math.max(z - nz * R, z + nz * R), (k) => {
          const [cx, cz, dx, dz] = segs[k], ex = dx - cx, ez = dz - cz, den = nx * ez - nz * ex, l = Math.hypot(ex, ez);
          if (Math.abs(den) < 0.8 * l) return; // 平行に近い線路だけ
          const v = ((cx - x) * ez - (cz - z) * ex) / den, u = ((cx - x) * nz - (cz - z) * nx) / den;
          if (Math.abs(v) < half && u >= -1e-6 && u <= 1 + 1e-6 && !t.some((q) => Math.abs(q - v) < 1)) t.push(v);
        });
        t.sort((p, q) => p - q);
        let i0 = t.findIndex((v) => Math.abs(v) < 1e-6), i1 = i0;
        while (i0 > 0 && t[i0] - t[i0 - 1] < gap) i0--;
        while (i1 + 1 < t.length && t[i1 + 1] - t[i1] < gap) i1++;
        const own = t.slice(i0, i1 + 1);
        cand.push({ x, z, nx, nz, a: own[0] - side, b: own[own.length - 1] + side, t: own, s: next });
      }
      s += L;
    }
  }
  // 線路の多い所から順に、近くの門と重ならない所だけ
  const order = cand.map((c, i) => [c, i]).sort((p, q) => q[0].t.length - p[0].t.length || (p[0].s % step) - (q[0].s % step) || p[1] - q[1]);
  const kept = [], kg = new Grid(60);
  for (const [c] of order) {
    let clash = false;
    const cx = c.x + (c.nx * (c.a + c.b)) / 2, cz = c.z + (c.nz * (c.a + c.b)) / 2;
    kg.queryPoint(cx, cz, step + 30, (k) => {
      if (clash) return;
      const o = kept[k], ox = o.x + (o.nx * (o.a + o.b)) / 2, oz = o.z + (o.nz * (o.a + o.b)) / 2;
      const along0 = Math.abs((cx - ox) * o.nz - (cz - oz) * o.nx), across = Math.abs((cx - ox) * o.nx + (cz - oz) * o.nz);
      if (along0 < step * 0.86 && across < (c.b - c.a + o.b - o.a) / 2 - 2) clash = true;
    });
    if (clash) continue;
    kg.insertPoint(cx, cz, kept.length);
    kept.push(c);
  }
  return kept;
}

// 線路の上の高さ（桁の上なら桁、地面なら地形）
const trackY = (rail, terrain, x, z) => {
  const d = rail.deckAt(x, z);
  return d ? deckTop(d, x, z) : terrain.h(x, z);
};

// タイル（clip）の中の門形の柱と、線路の上の架線（トロリ線と、柱の間でたるむ吊架線）
export function writeRailMasts(rail, clip, w, terrain) {
  const portals = rail.portals || (rail.portals = railPortals(rail.rails));
  const inClip = (x, z) => x >= clip.minX && x < clip.maxX && z >= clip.minZ && z < clip.maxZ;
  for (const p of portals) {
    if (!inClip(p.x, p.z)) continue;
    const y = Math.max(...p.t.map((t) => trackY(rail, terrain, p.x + p.nx * t, p.z + p.nz * t)));
    const feet = [p.a, p.b].map((t) => {
      // 柱の足元: 切り通しの壁・法面の上へ出ないように、少しずつ内側へ
      const s = Math.sign(t) || 1, inner = t < p.t[0] ? p.t[0] - 1.9 : p.t[p.t.length - 1] + 1.9;
      for (let q = t; (t < inner ? q <= inner : q >= inner); q += t < inner ? 0.2 : -0.2) if (terrain.h(p.x + p.nx * q, p.z + p.nz * q) < y + 0.9) return q;
      return inner + s * 0;
    });
    const top = y + 7.3, [a, b] = feet, A = [p.x + p.nx * a, p.z + p.nz * a], B = [p.x + p.nx * b, p.z + p.nz * b];
    for (const [x, z] of [A, B]) {
      const d = rail.deckAt(x, z), yb = d ? deckTop(d, x, z) : terrain.h(x, z);
      post(w, x, z, p.nx, p.nz, 0.13, 0.11, Math.min(yb, y) - 0.4, top + 0.25, STEEL);
    }
    // 梁: 上下の弦材と斜材（ラチス）
    const wide = b - a, H = wide > 14 ? 0.75 : 0.5, n = Math.max(3, Math.round(wide / 1.1));
    const Q = (t, h) => [p.x + p.nx * (a + wide * t), top - H + h, p.z + p.nz * (a + wide * t)];
    bar(w, Q(0, 0), Q(1, 0), 0.05, 0.04, STEEL);
    bar(w, Q(0, H), Q(1, H), 0.05, 0.04, STEEL);
    for (let i = 0; i < n; i++) bar(w, Q(i / n, i % 2 ? 0 : H), Q((i + 1) / n, i % 2 ? H : 0), 0.02, 0.03, STEEL, { top: false, bottom: false });
    // 線路の上の吊り金具
    for (const t of p.t) {
      const x = p.x + p.nx * t, z = p.z + p.nz * t;
      post(w, x, z, p.nx, p.nz, 0.03, 0.03, y + 5.6, top - H, STEEL, { top: false });
    }
  }
  // 架線
  const pg = rail.portalGrid || (rail.portalGrid = portals.reduce((g, p, i) => (g.insertPoint(p.x, p.z, i), g), new Grid(80)));
  for (const r of rail.rails) {
    const P = [];
    let s = 0;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1], L = Math.hypot(bx - ax, bz - az), n = Math.max(1, Math.ceil(L / 8));
      if (Math.max(ax, bx) < clip.minX - 1 || Math.min(ax, bx) > clip.maxX + 1 || Math.max(az, bz) < clip.minZ - 1 || Math.min(az, bz) > clip.maxZ + 1) {
        P.push(null);
        s += L;
        continue;
      }
      for (let k = i && P[P.length - 1] ? 1 : 0; k <= n; k++) P.push({ x: ax + ((bx - ax) * k) / n, z: az + ((bz - az) * k) / n, s: s + (L * k) / n });
      s += L;
    }
    for (const q of P) {
      if (!q) continue;
      q.y = trackY(rail, terrain, q.x, q.z);
      // いちばん近い門までの線路に沿った距離 → 吊架線のたるみ
      let d = 30;
      pg.queryPoint(q.x, q.z, 40, (i) => {
        const o = portals[i], al = Math.abs((q.x - o.x) * o.nz - (q.z - o.z) * o.nx), ac = (q.x - o.x) * o.nx + (q.z - o.z) * o.nz;
        if (ac > o.a && ac < o.b) d = Math.min(d, al);
      });
      q.sag = Math.min(1, d / 30);
    }
    for (let i = 0; i + 1 < P.length; i++) {
      const a = P[i], b = P[i + 1];
      if (!a || !b || !inClip((a.x + b.x) / 2, (a.z + b.z) / 2) || Math.abs(a.y - b.y) > 2) continue;
      const l = Math.hypot(b.x - a.x, b.z - a.z) || 1, nx = (-(b.z - a.z) / l) * 0.012, nz = ((b.x - a.x) / l) * 0.012;
      const hang = (q) => 6.75 - 0.85 * q.sag * (2 - q.sag);
      for (const [ha, hb] of [[5.6, 5.6], [hang(a), hang(b)]]) {
        w.quad([a.x - nx, a.y + ha, a.z - nz], [b.x - nx, b.y + hb, b.z - nz], [b.x + nx, b.y + hb, b.z + nz], [a.x + nx, a.y + ha, a.z + nz], [0, -1, 0], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, WIRE);
        w.quad([a.x, a.y + ha, a.z], [b.x, b.y + hb, b.z], [b.x, b.y + hb + 0.03, b.z], [a.x, a.y + ha + 0.03, a.z], [nx / 0.012, 0, nz / 0.012], FLAT_UV, FLAT_UV, FLAT_UV, FLAT_UV, WIRE);
      }
    }
  }
}
