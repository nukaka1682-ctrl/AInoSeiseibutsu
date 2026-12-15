// 公園の園路と地面（航空写真 2024（IGN）で、キャピトル広場から 3 km 以内の、小道のある 14 の公園の小道の色を測った）:
// トゥールーズの公園の小道は、ほとんどが淡いベージュの固めた砂（sable stabilisé。Grand Rond は日なたで #e0e2d7、
// Jardin Royal #c2c8be、Prairie des Filtres #acb095、Jardin Japonais・Compans-Caffarelli・Fontaine Lestang #8f〜9c の明るさ）。
// 灰色の舗装なのは Square Charles-de-Gaulle（#63646a）・Jardin Félix Tisserand・Square de l'Héraclès だけ。
// 地図（IGN）の小道は幅のない線で、地面の覆いでは木のない所が「公道」の灰色の舗装になっていたので、
// - 公園（leisure=park・garden）の中の小道は砂の園路（幅は公園ごと。Grand Rond の放射状の並木道は約 9 m）
// - 公園の中の、植物でない地面は砂の色（cover.js のシェーダーの sand の印）
// - Grand Rond の真ん中の噴水のまわりは半径約 30 m の砂の広場、噴水の水盤は浅い淡い青緑の水（航空写真 #d5e1cb）
import { pointInRing } from '../geo.js';

export const PAVED_PARKS = /^(Square Charles[- ]de[- ]Gaulle|Jardin F[eé]lix Tisserand|Square de l'H[eé]racl[eè]s)$/i;
const PATH_WIDTH = [[/^Jardin du Grand[- ]Rond$/i, 9], [/^Jardin Royal$/i, 4]];
const DEFAULT_WIDTH = 3;
// 砂の広場 [緯度, 経度, 半径 m]
export const SAND_PLAZAS = [[43.59577, 1.45257, 30]];
// 淡い水の水盤（その点を含む水面）
const PALE_BASINS = [[43.59577, 1.45257]];

const PARK = (t) => t && (t.leisure === 'park' || t.leisure === 'garden');
// 砂の地面の公園（地図の面。parse.js の areas）
export function sandParks(areas) {
  return areas.filter((a) => a.type === 'grass' && PARK(a.tags) && !PAVED_PARKS.test(a.name || ''));
}

const inArea = (a, x, z) => x >= a.bounds.minX && x <= a.bounds.maxX && z >= a.bounds.minZ && z <= a.bounds.maxZ && pointInRing(x, z, a.outer) && !(a.holes || []).some((h) => pointInRing(x, z, h));

// 公園の中の小道（footway・path。点の 6 割以上が公園の中）を砂の園路にする。舗装と分かっている小道・橋・トンネルはそのまま
export function parkPaths(roads, areas) {
  const parks = sandParks(areas);
  if (!parks.length) return 0;
  let n = 0;
  for (const r of roads) {
    if ((r.type !== 'footway' && r.type !== 'path') || r.bridge || r.tunnel || r.garden) continue;
    if (/^(asphalt|concrete|paving_stones|sett|cobblestone|stone|paved)$/.test(r.surface || '')) continue;
    const park = parks.find((a) => r.pts.filter(([x, z]) => inArea(a, x, z)).length >= r.pts.length * 0.6);
    if (!park) continue;
    r.surface = 'fine_gravel';
    r.width = Math.max(r.width || 0, PATH_WIDTH.find(([re]) => re.test(park.name || ''))?.[1] || DEFAULT_WIDTH);
    r.park = park.name || true;
    n++;
  }
  return n;
}

// 淡い水の水盤: 浅い（0.35 m）噴水の水（ground.js の WATER_COLOR.fountain）
export function paleBasins(areas, proj) {
  const pts = PALE_BASINS.map(([la, lo]) => proj.project(la, lo));
  for (const a of areas) {
    if (a.type !== 'water' || a.kind !== 'pond') continue;
    if (!pts.some(([x, z]) => inArea(a, x, z))) continue;
    a.kind = 'fountain';
    a.depth = 0.35;
  }
}

// 砂の広場の多角形（ローカル座標）
const plazaCache = new WeakMap();
export function sandPlazaRings(proj, n = 40) {
  if (!plazaCache.has(proj)) {
    plazaCache.set(proj, SAND_PLAZAS.map(([la, lo, r]) => {
      const [cx, cz] = proj.project(la, lo);
      return Array.from({ length: n }, (_, k) => [cx + r * Math.cos((2 * Math.PI * k) / n), cz + r * Math.sin((2 * Math.PI * k) / n)]);
    }));
  }
  return plazaCache.get(proj);
}
