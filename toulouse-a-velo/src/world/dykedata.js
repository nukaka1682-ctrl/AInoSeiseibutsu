// ガロンヌ川の堤（digue）: 街を洪水から守る、川の側がコンクリートの板の 45° の斜面の土手。天端に手すり壁とアスファルトの遊歩道、
// 陸の側は草の斜面。5 m の格子の地形では、幅 8〜9 m の斜面がのこぎりの歯のような三角形になり、足元の道と天端の道が波打っていた。
// 断面（天端の川側の縁・斜面の足元・天端の幅・陸の側の斜面の足元）を IGN LiDAR HD の地形モデル（0.5 m）から 5 m ごとに測って
// 折れ線にまとめ、地形にその面を持たせて（terrain.js の setTin）、上に板・草・手すり壁を描く。見た目は航空写真（20 cm）と写真帖から:
// 左岸 Allée des Moulins de la Garonne（M09-040〜063・N09-051〜115・O08-007〜030）: 暖かいベージュのコンクリートの板が 1.6 m ほどの
//   段に並び、横の目地に茶色い草の株、下の 2 段は白っぽい灰色。足元に淡いベージュの舗装の道、その先は草と川辺の木
// 右岸 digue des Amidonniers（K08-008〜012・J07-003〜028・J06-001〜017・I06・I05）: クリーム色の丸い笠の手すり壁のすぐ後ろまで灰色の
//   アスファルト、プラタナスの並木と草の斜面。足元は砂利の帯と川辺の林
// ここは断面と、道・木・当たり判定（three.js を使わない。単体テストできる）。描画は dykes.js
import { Grid, closestOnSegment } from '../geo.js';

// 断面 [緯度, 経度（天端の川側の縁）, 天端の標高, 足元の標高, 斜面の水平の幅, 天端の幅, 陸の斜面の足元までの幅, その標高]。
// 列は川を（ローカル座標 x = 東・z = 南 で進む向き (tx, tz) の）(tz, -tx) の側に見て並べる。陸の斜面の足元が天端の幅と同じ所は、
// 天端がそのまま陸へ続くか（標高がほぼ同じ）、天端の縁が垂直の壁（標高が 0.5 m 以上低い）
const LEFT = [
  [43.592526, 1.435132, 143.3, 134.3, 8.4, 6, 6, 143.2], [43.592483, 1.435113, 143.3, 134.2, 8.2, 6, 6, 143.2],
  [43.592441, 1.435091, 142.3, 134.2, 8.1, 6.5, 8, 141.1], [43.592357, 1.435046, 141.7, 134.2, 8.1, 6.5, 8, 140.6],
  [43.592234, 1.434968, 141.6, 134.2, 7.9, 6.5, 9.5, 139.9], [43.592114, 1.434883, 141.6, 134.1, 7.5, 5, 9.5, 139.4],
  [43.591880, 1.434697, 141.6, 133.9, 7.9, 5.5, 8.5, 140.1], [43.591727, 1.434566, 141.7, 133.9, 8.1, 6.5, 8.5, 140.4],
  [43.591689, 1.434533, 141.7, 133.9, 8.1, 6, 6, 141.5], [43.591536, 1.434401, 141.6, 133.8, 8.2, 6, 6, 141.5],
  [43.591498, 1.434368, 141.6, 133.8, 8.2, 6, 13.5, 138.6], [43.591460, 1.434335, 141.6, 133.8, 8.2, 6, 12, 137.5],
  [43.590162, 1.433218, 141.8, 133.7, 8.6, 6, 10.5, 138.4], [43.590009, 1.433087, 141.9, 133.7, 8.6, 6, 14, 136.6],
  [43.589856, 1.432957, 141.8, 133.7, 8.4, 5.5, 11.5, 138], [43.589552, 1.432692, 141.9, 133.7, 8.7, 5.5, 10.5, 138.1],
  [43.589513, 1.432659, 141.9, 133.7, 8.7, 6, 6, 141.7], [43.589168, 1.432368, 141.9, 133.7, 8.3, 6, 6, 141.7],
  [43.589130, 1.432335, 141.9, 133.7, 8.3, 6, 13, 138.3], [43.589054, 1.432269, 142, 133.7, 8.6, 6, 10.5, 138.4],
  [43.588706, 1.431981, 142, 133.7, 8.5, 5.5, 10, 138.6], [43.588201, 1.431574, 142, 133.7, 8.5, 5.5, 9, 139.6],
  [43.588162, 1.431543, 142, 133.7, 8.5, 5.5, 9.5, 138.6], [43.588006, 1.431419, 142, 133.7, 8.5, 5.5, 9.5, 138.6],
  [43.587967, 1.431388, 142, 133.7, 8.5, 5.5, 9, 138.7], [43.587928, 1.431358, 142, 133.7, 8.5, 5.5, 11, 137.8],
  [43.587850, 1.431297, 142, 133.7, 8.6, 5, 12.5, 138.3], [43.587811, 1.431266, 142.1, 133.7, 8.6, 5, 9.5, 138.7],
  [43.587338, 1.430906, 142.1, 133.7, 9.1, 5, 9, 138.7], [43.587298, 1.430877, 142.1, 133.7, 9.1, 5, 9, 141.4],
  [43.587258, 1.430848, 142.1, 133.7, 9, 5.2, 6.6, 141.5], [43.586741, 1.430474, 142.2, 133.7, 8.7, 5.2, 6.6, 141.5],
  [43.586700, 1.430445, 142.2, 133.7, 8.8, 5.5, 9.5, 139.8], [43.586258, 1.430139, 142.1, 133.7, 8.6, 5.5, 10, 139.3],
  [43.585935, 1.429919, 142.3, 133.7, 8.6, 5, 11, 138.8], [43.585858, 1.429856, 142.3, 134.1, 5, 5, 7.6, 140.1],
  [43.585735, 1.429775, 142.3, 134.3, 3, 5, 7.6, 140], [43.585611, 1.429694, 142.3, 134.5, 2.4, 5, 8.4, 139.3],
  [43.585446, 1.429590, 142.3, 134.6, 2.3, 5, 8.4, 139.3], [43.585364, 1.429540, 142.1, 134.6, 2, 5, 9.4, 138.5],
  [43.585280, 1.429496, 141.5, 134.6, 1.3, 5.2, 9.4, 138.5], [43.585154, 1.429428, 140.9, 134.6, 1.2, 5.2, 8.4, 138.6],
  [43.584988, 1.429330, 139.9, 134.4, 1.3, 5.2, 8.8, 138.3],
];
const RIGHT = [
  [43.604373, 1.427829, 137.5, 129.2, 8.4, 5, 8.2, 135.6], [43.604374, 1.427767, 137.5, 129, 8.5, 5, 8.2, 135.6],
  [43.604376, 1.427705, 137.5, 128.8, 8.6, 6, 9.5, 135.5], [43.604383, 1.427519, 137.5, 128.1, 9.1, 5.5, 8.5, 135.3],
  [43.604407, 1.426899, 137.4, 128, 9.8, 4.6, 8, 135], [43.604433, 1.426467, 137.3, 128, 9.7, 5, 8.5, 134.4],
  [43.604439, 1.426405, 137.3, 128, 9.6, 5.2, 8.3, 134.4], [43.604444, 1.426343, 137.3, 128, 9.6, 10.5, 14.5, 135],
  [43.604450, 1.426282, 137.3, 128, 9.6, 6, 6, 137.3], [43.604497, 1.425915, 137.5, 127.9, 9.6, 6, 6, 137.5],
  [43.604548, 1.425613, 137.5, 127.9, 9.6, 6, 6, 137.5], [43.604623, 1.425256, 137.3, 127.9, 9.5, 6, 6, 137.3],
  [43.604694, 1.424961, 137.3, 127.9, 9.6, 6, 6, 137.3], [43.604708, 1.424902, 137.3, 127.9, 9.7, 5.4, 9, 134.4],
  [43.604722, 1.424843, 137.3, 127.9, 9.7, 5.4, 9, 134.4], [43.604736, 1.424784, 137.2, 127.9, 9.7, 4.3, 4.3, 133.2],
  [43.604806, 1.424490, 137.2, 127.8, 9.6, 4.3, 4.3, 133.2], [43.604820, 1.424431, 137.2, 127.8, 9.6, 4.3, 4.3, 131.5],
  [43.605185, 1.422898, 137, 127.7, 9.3, 4.3, 4.3, 131.5], [43.605199, 1.422839, 137, 127.7, 9.3, 5, 12.5, 131.8],
  [43.605213, 1.422780, 137, 127.7, 9.4, 4.6, 10.6, 132], [43.605227, 1.422721, 137, 127.7, 9.5, 5, 13.5, 131.7],
  [43.605552, 1.421366, 136.9, 127.7, 9.4, 5.5, 12, 131.6], [43.605580, 1.421249, 136.9, 127.6, 9.4, 6, 15, 131.5],
  [43.605750, 1.420542, 136.8, 127.6, 9.2, 5.5, 14, 131.1], [43.605839, 1.420190, 136.8, 127.6, 9.4, 5.5, 14.5, 130.9],
  [43.605919, 1.419900, 136.8, 127.6, 9.4, 5.5, 14, 130.8], [43.606039, 1.419499, 136.7, 127.5, 9.4, 5.5, 14.5, 130.4],
  [43.606189, 1.419048, 136.7, 127.5, 9.3, 5.5, 14.5, 130.4], [43.606331, 1.418660, 136.6, 127.5, 9.4, 5.5, 14.5, 130.4],
  [43.606504, 1.418225, 136.6, 127.5, 9.2, 5.5, 15, 130.5], [43.606643, 1.417906, 136.5, 127.5, 9.1, 5.5, 16, 130.5],
  [43.606789, 1.417593, 136.5, 127.4, 9.3, 5.5, 16, 130.3], [43.606941, 1.417285, 136.4, 127.4, 9.2, 5.5, 16, 130.4],
  [43.607073, 1.417034, 136.4, 127.4, 9.1, 5, 15.5, 130.4], [43.607484, 1.416296, 136.4, 127.3, 9.3, 5.5, 14, 130.6],
  [43.607952, 1.415461, 136.2, 127.3, 9.1, 5.5, 16, 129.4], [43.608171, 1.415068, 136.2, 127.2, 9.2, 5.5, 12, 132.4],
  [43.608336, 1.414773, 136.2, 127.2, 9.3, 5.5, 9.5, 133.5], [43.608967, 1.413642, 136.1, 127.1, 9.3, 5.5, 8.5, 133.6],
  [43.608995, 1.413593, 136.1, 127.1, 9.2, 5, 8, 133.8], [43.609022, 1.413544, 136.1, 127.1, 9.2, 4.6, 7.5, 134.2],
  [43.609159, 1.413298, 136.1, 127.1, 9.1, 5, 12.5, 132.6], [43.609242, 1.413151, 136, 127.1, 9.1, 4.6, 12.5, 132.3],
  [43.609281, 1.413082, 135.4, 127.1, 9, 5.3, 11.4, 132.3], [43.609336, 1.412983, 134.5, 127.1, 9, 5.3, 11.4, 132.3],
  [43.609391, 1.412884, 134.4, 127.1, 9, 5.3, 11.4, 132.3], [43.609445, 1.412785, 134.9, 127.1, 9, 5.3, 11.4, 132.3],
  [43.609534, 1.412626, 135, 127.1, 9, 5.3, 11.4, 132.3], [43.609589, 1.412527, 135.7, 127.1, 9, 5.3, 11.4, 132.3],
  [43.609627, 1.412458, 136, 127, 9, 5.5, 13, 130.9], [43.609739, 1.412263, 136, 127, 8.6, 5, 12, 131.8],
  [43.609794, 1.412165, 136, 126.8, 8.4, 5, 8.5, 133.1], [43.609850, 1.412069, 135.9, 126.8, 5.3, 5, 7, 133.8],
  [43.609879, 1.412020, 135.9, 126.8, 5, 5, 7, 133.8], [43.609906, 1.411971, 135.9, 126.8, 4.6, 4.6, 13.5, 129.7],
  [43.610046, 1.411729, 135.9, 126.8, 2.9, 5, 14.5, 129.6], [43.610132, 1.411585, 135.8, 126.8, 2.7, 4.6, 17, 129.6],
  [43.610248, 1.411394, 135.8, 126.8, 2.7, 4.6, 15.5, 129.3], [43.610427, 1.411117, 135.9, 126.8, 2, 5, 14.5, 129.4],
  [43.610489, 1.411025, 135.7, 126.8, 2.2, 4.6, 15, 129.3], [43.610774, 1.410628, 135.7, 126.7, 2.6, 4.6, 14.5, 129.5],
  [43.611037, 1.410290, 135.7, 126.7, 2.3, 4.6, 14, 129.7], [43.611311, 1.409968, 135.7, 126.7, 2.9, 4.6, 14.5, 129.5],
  [43.611800, 1.409419, 135.6, 126.6, 2.8, 4.6, 15.5, 129.2], [43.611974, 1.409222, 135.5, 126.6, 2.5, 4.6, 11.5, 130.7],
  [43.612181, 1.408985, 135.5, 126.6, 2.6, 4.6, 12.5, 131.3], [43.612254, 1.408911, 135.5, 126.6, 2.6, 4.6, 10.5, 131.6],
  [43.612322, 1.408830, 135.5, 126.6, 2.7, 4.6, 10, 131.6], [43.612429, 1.408712, 135.1, 126.5, 2.6, 4.6, 11, 131.4],
  [43.612464, 1.408671, 135.4, 126.5, 2.6, 4.6, 11, 131.7], [43.612571, 1.408556, 135.4, 126.5, 2.5, 4.6, 12.8, 131.6],
  [43.612741, 1.408352, 135.4, 126.5, 2.1, 4.6, 12, 131.3], [43.613160, 1.407883, 135.4, 126.5, 2.2, 5.5, 14.5, 129.5],
  [43.613441, 1.407572, 135.4, 126.4, 2.2, 5, 14, 129.8], [43.614626, 1.406236, 135.1, 126.3, 2.2, 4.6, 13.5, 129.2],
  [43.614766, 1.406080, 135.1, 126.3, 2.6, 4.6, 13, 130], [43.614837, 1.406004, 135.1, 126.3, 2.3, 4.6, 12, 132.6],
  [43.614871, 1.405965, 135.1, 126.3, 2.3, 5, 8.5, 134.1], [43.615122, 1.405700, 135.1, 126.2, 2.2, 6.5, 8, 134.5],
  [43.615418, 1.405418, 135, 126.2, 2.6, 7.5, 9, 134.4], [43.615606, 1.405247, 134.8, 126.2, 2.5, 8.5, 9.7, 134.2],
  [43.615644, 1.405214, 134.7, 126.2, 2.4, 6, 6, 134.7], [43.615682, 1.405181, 134.4, 126.2, 2.5, 6, 6, 134.4],
  [43.615759, 1.405117, 134.2, 126.2, 2.4, 6, 6, 134.2], [43.616031, 1.404897, 134.1, 126.2, 2.2, 6, 6, 134.1],
  [43.616188, 1.404776, 134.1, 126.2, 2.1, 6, 6, 134.1], [43.616389, 1.404635, 134.1, 126.2, 2.6, 6, 6, 134.1],
  [43.616429, 1.404608, 134.2, 126.2, 2.7, 7.5, 8.7, 133.7], [43.616470, 1.404581, 134.6, 126.2, 2.8, 5.5, 7, 133.7],
  [43.616713, 1.404420, 134.6, 126.2, 7.5, 5.5, 7.5, 133], [43.616795, 1.404367, 134.6, 126.3, 7.8, 5, 11, 130.2],
  [43.616836, 1.404341, 134.6, 126.3, 8, 5, 11.5, 130.2], [43.617126, 1.404175, 134.3, 126.3, 8, 5, 11.5, 130.4],
  [43.617295, 1.404087, 134.3, 126.3, 8, 5.5, 11, 130.4], [43.617507, 1.403984, 134.3, 126.3, 8, 5.5, 11.5, 130.5],
  [43.617764, 1.403871, 134.2, 126.2, 7.9, 5, 11, 130.3], [43.617851, 1.403836, 134.2, 126.2, 7.9, 5, 11, 130.3],
  [43.617894, 1.403819, 134.2, 126.2, 8.2, 5.5, 13.5, 130], [43.618241, 1.403685, 134.1, 126.2, 8, 5.5, 11.5, 130.5],
  [43.618285, 1.403670, 134.1, 126.2, 7.9, 5.3, 11, 130.6], [43.618371, 1.403637, 134.1, 126.2, 8, 5.3, 11, 130.6],
  [43.618415, 1.403620, 134.1, 126.2, 8, 5.5, 11, 130.7], [43.620584, 1.402799, 133.4, 126, 7.6, 5.5, 9, 130.8],
  [43.621192, 1.402571, 133.3, 126, 7.4, 5.5, 12, 128.9], [43.621542, 1.402457, 133.2, 125.9, 7.3, 5.5, 12.5, 128.9],
  [43.621807, 1.402383, 133.1, 125.9, 7.2, 5, 11, 128.8], [43.622164, 1.402315, 132.8, 125.8, 8.1, 5, 13, 129],
  [43.622208, 1.402303, 132.9, 125.8, 7.9, 5, 10.5, 129.9], [43.622476, 1.402250, 132.9, 125.8, 7.2, 5, 10.5, 129.9],
  [43.622521, 1.402244, 132.9, 125.8, 7.1, 5.5, 10.5, 130], [43.622745, 1.402217, 132.8, 125.9, 7.1, 5, 10.5, 129.1],
  [43.622969, 1.402197, 132.8, 125.9, 7.2, 5, 10.5, 129.1], [43.623374, 1.402179, 132.7, 126, 6.8, 5.5, 11, 129.2],
  [43.623734, 1.402186, 132.6, 125.9, 7, 5, 10.5, 129.2], [43.624273, 1.402226, 132.4, 126.2, 6.5, 5, 10, 129.6],
];

// path: 天端の遊歩道の幅 w と、手すり壁とのすき間 gap。foot: 足元の道の幅と舗装。parapet: 手すり壁の色。
// stairs: 斜面を下りる階段の上端と下端 [緯度, 経度]。fence: 天端の陸の側の金網の柵の両端。openings: 手すり壁の切れ目 [緯度, 経度, 長さ m]
export const DYKES = [
  {
    id: 'moulins', rows: LEFT, path: { w: 4, gap: 0.25 }, foot: { w: 3, surface: 'concrete' }, parapet: [0.8, 0.78, 0.72],
    // Passerelle Robert Poujade のたもとから足元の道へ下りる階段（航空写真: 斜面を斜めに下りる、幅 約 1.6 m のコンクリートの階段）
    stairs: [[[43.589259, 1.432475], [43.589394, 1.432698]]], openings: [[43.589233, 1.432452, 5]],
  },
  {
    id: 'amidonniers', rows: RIGHT, path: { w: 3.6, gap: 0.1 }, foot: { w: 4, surface: 'gravel' }, parapet: [0.98, 0.92, 0.8],
    // スポーツ場の横（J07-007〜022）: 足元まで約 5 m の壁の上に、錆びた鉄の柱の高い金網
    fence: [[43.604736, 1.424784], [43.605019, 1.423606]],
  },
];

export const PARAPET_T = 0.45; // 手すり壁の厚さ
export const pathEdge = (d) => PARAPET_T + d.path.gap + d.path.w; // 天端の遊歩道の陸の側の縁（天端の川側の縁から）
const pathMid = (d) => PARAPET_T + d.path.gap + d.path.w / 2;
export const FOOT_GAP = 0.3; // 斜面の足元と、足元の道の縁のすき間

// 断面をローカル座標に。secs: [{ s（端からの長さ）, x, z（天端の川側の縁）, tx, tz（進む向き）, nx, nz（川へ向く向き）, run, crest, land,
// flat（天端がそのまま陸へ続く）, wall（天端の陸の縁が垂直の壁）, low（壁の足元の高さ）, F, T, C, G（足元・縁・天端の陸の縁・
// 陸の斜面の足元。[x, z, y]）}]。向きは前後 12 m の平均（測った点の 10〜20 cm のぶれで、幅の広い側の線が折れないように）
export function projectDykes(proj, datum = 145, list = DYKES) {
  return list.map((spec) => {
    const P = spec.rows.map(([lat, lon]) => proj.project(lat, lon)), S = [0];
    for (let i = 1; i < P.length; i++) S.push(S[i - 1] + Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]));
    const at = (s) => {
      let i = 0;
      while (i + 2 < P.length && S[i + 1] < s) i++;
      const t = Math.min(1, Math.max(0, (s - S[i]) / (S[i + 1] - S[i])));
      return [P[i][0] + (P[i + 1][0] - P[i][0]) * t, P[i][1] + (P[i + 1][1] - P[i][1]) * t];
    };
    const secs = spec.rows.map(([, , top, foot, run, crest, land, g], i) => {
      const [ax, az] = at(S[i] - 12), [bx, bz] = at(S[i] + 12), L = Math.hypot(bx - ax, bz - az), tx = (bx - ax) / L, tz = (bz - az) / L;
      const [x, z] = P[i], nx = tz, nz = -tx, level = land - crest < 0.05, wall = level && top - g > 0.5, pt = (d, y) => [x - nx * d, z - nz * d, y - datum];
      return { s: S[i], x, z, tx, tz, nx, nz, run, crest, land, wall, flat: level && !wall, low: g - datum, F: pt(-run, foot), T: pt(0, top), C: pt(crest, top), G: level ? pt(crest, top) : pt(land, g) };
    });
    return { ...spec, secs, length: S[S.length - 1] };
  });
}

// 範囲 rect（m m 広げる）の中の区間だけにする
export function clipDykes(dykes, rect, m = 30) {
  const out = [], inside = (q) => q.x > rect.minX - m && q.x < rect.maxX + m && q.z > rect.minZ - m && q.z < rect.maxZ + m;
  for (const d of dykes) {
    let run = [];
    const flush = () => {
      if (run.length > 1) out.push({ ...d, secs: run, length: run[run.length - 1].s - run[0].s });
      run = [];
    };
    for (const q of d.secs) inside(q) ? run.push(q) : flush();
    flush();
  }
  return out;
}

// 点のそばの堤: { dyke, s, d（天端の川側の縁から。陸の側が正）, run, crest, land, y（天端の高さ）, x, z（縁の上の点）, tx, tz, nx, nz, wall, flat,
// out（堤の端より外へ出た長さ）}。reach m 以内になければ null
export function dykeLocator(dykes, reach = 40) {
  const grid = new Grid(40), segs = [];
  for (const dyke of dykes) {
    for (let i = 0; i + 1 < dyke.secs.length; i++) {
      const a = dyke.secs[i], b = dyke.secs[i + 1];
      grid.insertSegment(a.x, a.z, b.x, b.z, segs.length);
      segs.push({ dyke, a, b, first: i === 0, last: i + 2 === dyke.secs.length });
    }
  }
  return (x, z) => {
    let c = null, q = null;
    grid.queryPoint(x, z, reach, (i) => {
      const k = closestOnSegment(x, z, segs[i].a.x, segs[i].a.z, segs[i].b.x, segs[i].b.z);
      if (k.d2 < reach * reach && (!c || k.d2 < c.d2)) [c, q] = [k, segs[i]];
    });
    if (!c) return null;
    const { a, b } = q, mix = (k) => a[k] + (b[k] - a[k]) * c.t, l = Math.hypot(mix('nx'), mix('nz')), nx = mix('nx') / l, nz = mix('nz') / l, ex = x - c.x, ez = z - c.z;
    const end = (q.first && c.t <= 0) || (q.last && c.t >= 1);
    return { dyke: q.dyke, s: mix('s'), d: -(ex * nx + ez * nz), run: mix('run'), crest: mix('crest'), land: mix('land'), y: a.T[2] + (b.T[2] - a.T[2]) * c.t, x: c.x, z: c.z, tx: -nz, tz: nx, nx, nz, wall: a.wall || b.wall, flat: a.flat && b.flat, out: end ? Math.abs(ex * nz - ez * nx) : 0 };
  };
}

// 堤の上か（斜面の足元から陸の斜面の足元まで、m m 広げる）。地形モデルからなぞった岸壁の線はここでは使わない（斜面の板の段を
// 20 m ごとの短い壁と見誤っていた）
export function dykeTest(dykes, m = 3) {
  const find = dykeLocator(dykes, 24);
  return (x, z) => {
    const q = find(x, z);
    return !!q && q.out < 1 && q.d > -q.run - m && q.d < q.land + m;
  };
}

// LiDAR の塀（data.walls）を置かない所か: 堤の川の側（斜面・足元の道・川辺の茂み）と、天端から陸の斜面の足元まで。金網の柵・斜面の板・
// 茂みの縁が低い塀に見えて、斜面の途中や水際にレンガの塀が立っていた
export function dykeWallTest(dykes) {
  if (!dykes?.length) return () => false;
  const find = dykeLocator(dykes, 45);
  return (x, z) => {
    const m = find(x, z);
    return !!m && m.out < 4 && m.d < (m.wall ? m.crest + 3 : m.flat ? m.crest : m.land);
  };
}

// 斜面の板と手すり壁の上か（歩く人は通らない）
export const onSlab = (m) => !!m && m.out <= 0 && m.d > -m.run - 0.3 && m.d < PARAPET_T + 0.2;

// 岸壁の線（quays.js の quayChains）を、堤の上にかかる点で切る（小道を寄せる線に使わない）
export function offDykes(chains, dykes) {
  const on = dykeTest(dykes), out = [];
  for (const c of chains) {
    let cur = [];
    const flush = () => {
      if (cur.length > 1) out.push({ ...c, pts: cur });
      cur = [];
    };
    for (const p of c.pts) on(p.x, p.z) ? flush() : cur.push(p);
    flush();
  }
  return out;
}

// 地形に持たせる面（terrain.js の setTin）: { tris, soft, inner, walls（天端の陸の縁の垂直の壁。setCliffs の線分）}
export function dykeTin(dykes) {
  const tris = [], soft = [], inner = [], walls = [];
  const line = (p, q) => inner.push([p[0], p[1], q[0], q[1]]);
  const wall = (p, q, nx, nz, pb, qb, more = {}) => { // 5 m ごとの線分。上端は p・q の高さ、下端は pb・qb
    const L = Math.hypot(q[0] - p[0], q[1] - p[1]), n = Math.max(1, Math.ceil(L / 5)), mix = (a, b, f) => a + (b - a) * f;
    // 向きは線に垂直に（nx, nz の側へ）
    let ux = -(q[1] - p[1]) / L, uz = (q[0] - p[0]) / L;
    if (ux * nx + uz * nz < 0) [ux, uz] = [-ux, -uz];
    for (let k = 0; k < n; k++) {
      const [f, g] = [k / n, (k + 1) / n];
      walls.push({ ax: mix(p[0], q[0], f), az: mix(p[1], q[1], f), bx: mix(p[0], q[0], g), bz: mix(p[1], q[1], g), nx: ux, nz: uz, at: mix(p[2], q[2], f), bt: mix(p[2], q[2], g), ab: mix(pb, qb, f), bb: mix(pb, qb, g), concrete: 'plain', noParapet: true, dyke: true, ...more });
    }
  };
  const edge = (p, q, nx, nz) => {
    if (Math.hypot(q[0] - p[0], q[1] - p[1]) < 0.05) return;
    soft.push({ ax: p[0], az: p[1], bx: q[0], bz: q[1], nx, nz, at: p[2], bt: q[2], ab: p[2], bb: q[2] });
  };
  for (const { secs } of dykes) {
    secs.forEach((a, i) => {
      // 断面の線（隣の面との境）
      line(a.F, a.T);
      line(a.T, a.C);
      if (!a.flat && !a.wall) line(a.C, a.G);
      const b = secs[i + 1];
      if (!b) return;
      tris.push([a.T, b.T, b.F, 'slab'], [a.T, b.F, a.F, 'slab'], [a.T, b.T, b.C, 'crest'], [a.T, b.C, a.C, 'crest']);
      line(a.T, b.T);
      line(a.T, b.F);
      line(a.T, b.C);
      edge(a.F, b.F, (a.nx + b.nx) / 2, (a.nz + b.nz) / 2);
      if (a.wall || b.wall) {
        wall(a.C, b.C, -a.nx, -a.nz, a.wall ? a.low : b.low, b.wall ? b.low : a.low);
        // 壁の区間と草の斜面の区間の境: 斜面の切り口をふさぐ三角の壁
        if (!a.wall && !a.flat) wall(a.C, a.G, a.tx, a.tz, b.low, b.low, { eb: 0 });
        if (!b.wall && !b.flat) wall(b.C, b.G, -b.tx, -b.tz, a.low, a.low, { eb: 0 });
        return;
      }
      if (!a.flat || !b.flat) {
        tris.push([a.C, b.C, b.G, 'land'], [a.C, b.G, a.G, 'land']);
        line(a.C, b.C);
        line(a.C, b.G);
      }
      edge(a.G, b.G, -(a.nx + b.nx) / 2, -(a.nz + b.nz) / 2);
    });
    // 両端の切り口
    for (const [q, k] of [[secs[0], -1], [secs[secs.length - 1], 1]]) for (const [p, r] of [[q.F, q.T], [q.T, q.C], [q.C, q.G]]) edge(p, r, q.tx * k, q.tz * k);
  }
  return { tris, soft, inner, walls };
}

// 堤に沿う道を実物の位置と幅に: 天端の遊歩道は手すり壁のすぐ後ろ、足元の道は斜面の足元のすぐ外。地図の線は 1〜4 m ずれていて、
// 道が斜面や手すり壁にかかっていた。足元の道のうち右岸の物は地図では幅 3 m の車道（車の走る道になっていた）→ 砂利の歩く道。
// 斜面を下りる階段の線は除く（階段は下の writeStairs が描く）。roads をその場で書き換える。返り値: 寄せた区間の数
const WALK = new Set(['footway', 'pedestrian', 'path', 'cycleway', 'track']);
const DRIVE = new Set(['motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link', 'secondary', 'secondary_link', 'tertiary', 'tertiary_link', 'unclassified', 'residential', 'living_street', 'service', 'road']);
export function dykePaths(roads, dykes, { step = 5, minRun = 12, blend = 12 } = {}) {
  if (!dykes.length) return 0;
  const find = dykeLocator(dykes, 24), box = ringBox(dykes, 24), moved = new Map();
  const near = roads.filter((r) => r.pts?.length > 1 && !r.tunnel && r.pts.some(([x, z]) => x > box[0] && z > box[1] && x < box[2] && z < box[3]));
  const narrow = (r) => r.type === 'residential' && r.width <= 3.5 && !r.name;
  const zoneAt = (x, z, ux, uz) => {
    const m = find(x, z);
    if (!m || m.out > 1 || Math.abs(ux * m.tx + uz * m.tz) < 0.8) return null;
    m.zone = m.d >= -1.5 && m.d <= Math.max(m.crest, pathEdge(m.dyke)) + 1.5 ? 'crest' : m.d < -1.5 && m.d > -m.run - 8 ? 'foot' : null;
    return m.zone ? m : null;
  };
  const jobs = [];
  for (const r of near) {
    if (r.bridge || (r.layer || 0) !== 0 || !(WALK.has(r.type) || narrow(r))) continue;
    const S = [];
    let s = 0;
    for (let i = 0; i < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1] || r.pts[i - 1], L = Math.hypot(bx - ax, bz - az), n = i + 1 < r.pts.length ? Math.max(1, Math.ceil(L / step)) : 1;
      for (let j = 0; j < n; j++) S.push({ x: ax + ((bx - ax) * j) / n, z: az + ((bz - az) * j) / n, s: s + (L * j) / n, orig: j ? -1 : i, m: L > 1e-6 ? zoneAt(ax + ((bx - ax) * j) / n, az + ((bz - az) * j) / n, (bx - ax) / L, (bz - az) / L) : null });
      if (i + 1 < r.pts.length) s += L;
    }
    const runs = [];
    for (let i = 0; i < S.length; i++) {
      if (!S[i].m) continue;
      let j = i;
      while (j + 1 < S.length && S[j + 1].m && S[j + 1].m.zone === S[i].m.zone && S[j + 1].m.dyke === S[i].m.dyke) j++;
      if (S[j].s - S[i].s >= minRun) runs.push([i, j]);
      i = j;
    }
    if (runs.length) jobs.push({ r, S, runs, total: s });
  }
  // 足元の車道は歩く道に（車道の点の一覧を作る前に）
  for (const { r, S, runs, total } of jobs) {
    const len = runs.reduce((l, [i, j]) => l + S[j].s - S[i].s, 0), { zone, dyke } = S[runs[0][0]].m;
    if (len < total * 0.5) continue;
    const w = zone === 'crest' ? dyke.path.w : dyke.foot.w;
    Object.assign(r, { type: 'footway', width: w, surface: zone === 'crest' ? 'asphalt' : dyke.foot.surface, dyke: zone });
    for (const k of ['parkSide', 'plainPed', 'asphalt']) delete r[k];
  }
  const carNodes = new Set(near.filter((r) => DRIVE.has(r.type)).flatMap((r) => r.nodeIds || []));
  for (const { r, S, runs } of jobs) {
    for (const [i, j] of runs) {
      const free = (k) => (k === 0 || k === S.length - 1) && !carNodes.has(r.nodeIds?.[S[k].orig]); // 道の端はそのまま寄せる（続きの道も寄る）
      const [e0, e1] = [free(i) ? 1e9 : 0, free(j) ? 1e9 : 0];
      for (let k = i; k <= j; k++) {
        const p = S[k], { m } = p, w = Math.min(1, (e0 + p.s - S[i].s) / blend, (e1 + S[j].s - p.s) / blend), to = m.zone === 'crest' ? pathMid(m.dyke) : -m.run - FOOT_GAP - r.width / 2, d = m.d + (to - m.d) * w;
        p.x = m.x - m.nx * d;
        p.z = m.z - m.nz * d;
        p.keep = true;
        if (p.orig >= 0 && r.nodeIds?.[p.orig] != null) moved.set(r.nodeIds[p.orig], [p.x, p.z]);
      }
    }
    const K = S.map((p, i) => ({ p, i })).filter(({ p }) => p.orig >= 0 || p.keep);
    r.pts = K.map(({ p }) => [p.x, p.z]);
    if (r.nodeIds) r.nodeIds = K.map(({ p, i }) => (p.orig >= 0 ? r.nodeIds[p.orig] : `d${r.id}_${i}`));
  }
  // 斜面の階段（足元の道と天端を結ぶ線）
  for (const r of near) {
    if (r.type !== 'steps') continue;
    const on = r.pts.some(([ax, az], i) => {
      const [bx, bz] = r.pts[i + 1] || [ax, az], q = find((ax + bx) / 2, (az + bz) / 2);
      return q && q.out < 1 && q.d < -1 && q.d > -q.run + 0.5;
    });
    if (on) roads.splice(roads.indexOf(r), 1);
  }
  for (const r of near) if (r.nodeIds && !DRIVE.has(r.type)) r.nodeIds.forEach((id, i) => moved.has(id) && (r.pts[i] = [...moved.get(id)]));
  return jobs.reduce((n, q) => n + q.runs.length, 0);
}
function ringBox(dykes, m) {
  const b = [Infinity, Infinity, -Infinity, -Infinity];
  for (const { secs } of dykes) for (const q of secs) [b[0], b[1], b[2], b[3]] = [Math.min(b[0], q.x - m), Math.min(b[1], q.z - m), Math.max(b[2], q.x + m), Math.max(b[3], q.z + m)];
  return b;
}

// LiDAR の木（樹冠の真ん中）のうち、斜面・遊歩道の上に立つ物を、根元のある所へ: 並木は天端の陸の縁、川辺の木は足元の道の外
export function dykeTrees(trees, dykes) {
  if (!dykes?.length) return trees;
  const find = dykeLocator(dykes, 24);
  return trees.map((t) => {
    const m = find(t.x, t.z);
    if (!m || m.out > 0) return t;
    const e = pathEdge(m.dyke), crest = m.wall ? m.crest + 1.3 : Math.max(m.crest - 0.4, e + 0.5), foot = -m.run - FOOT_GAP - m.dyke.foot.w - 1;
    const d = m.d > -m.run * 0.35 && m.d < crest ? crest : m.d <= -m.run * 0.35 && m.d > foot ? foot : null;
    return d == null ? t : { ...t, x: m.x - m.nx * d, z: m.z - m.nz * d };
  });
}

// 手すり壁の切れ目 [[s0, s1]…]: 天端の縁を横切る小道（歩道橋のたもと・足元へ下りる道）と、spec の openings・階段の上端
export function dykeOpenings(dyke, roads, proj) {
  const out = [], find = dykeLocator([dyke], 12), A = dyke.secs;
  const add = (x, z, half) => {
    const m = find(x, z);
    if (m && m.out < half) out.push([m.s - half, m.s + half]);
  };
  for (const [lat, lon, len] of dyke.openings || []) add(...proj.project(lat, lon), len / 2);
  for (const [top] of dyke.stairs || []) add(...proj.project(...top), 1);
  const [x0, z0, x1, z1] = ringBox([dyke], 5);
  for (const r of roads) {
    if (r.tunnel || (DRIVE.has(r.type) && r.bridge) || !r.pts?.some(([x, z]) => x > x0 && z > z0 && x < x1 && z < z1)) continue;
    for (let i = 0; i + 1 < r.pts.length; i++) {
      const [ax, az] = r.pts[i], [bx, bz] = r.pts[i + 1];
      for (let k = 0; k + 1 < A.length; k++) {
        const p = A[k], q = A[k + 1], dx = q.x - p.x, dz = q.z - p.z, det = (bx - ax) * dz - (bz - az) * dx;
        if (Math.abs(det) < 1e-9) continue;
        const t = ((p.x - ax) * dz - (p.z - az) * dx) / det, u = ((p.x - ax) * (bz - az) - (p.z - az) * (bx - ax)) / det;
        if (t < 0 || t > 1 || u < 0 || u > 1) continue;
        const L = Math.hypot(dx, dz), sin = Math.abs(det) / (L * Math.hypot(bx - ax, bz - az)); // 斜めに横切る道は広く
        const s = p.s + (q.s - p.s) * u, half = (r.width / 2) / Math.max(0.35, sin) + 0.3;
        out.push([s - half, s + half]);
      }
    }
  }
  out.sort((a, b) => a[0] - b[0]);
  return out.reduce((l, [a, b]) => (l.length && a < l[l.length - 1][1] + 0.6 ? (l[l.length - 1][1] = Math.max(l[l.length - 1][1], b)) : l.push([a, b]), l), []);
}

// 堤の上の点（端からの長さ s、縁から陸の側へ d、天端から上へ h）
export function onCrest(secs, s, d, h = 0) {
  let i = 0;
  while (i + 2 < secs.length && secs[i + 1].s < s) i++;
  const a = secs[i], b = secs[i + 1], t = Math.min(1, Math.max(0, (s - a.s) / (b.s - a.s))), mix = (p, q) => p + (q - p) * t;
  const nx = mix(a.nx, b.nx), nz = mix(a.nz, b.nz);
  return [mix(a.x, b.x) - nx * d, mix(a.T[2], b.T[2]) + h, mix(a.z, b.z) - nz * d];
}
// 手すり壁・柵を書く区間（切れ目を除き、断面の折れ目と len m ごとに分ける）
export function crestSpans(secs, open, len, from = secs[0].s, to = secs[secs.length - 1].s) {
  const S = [from, to];
  for (const q of secs) if (q.s > from && q.s < to) S.push(q.s);
  for (const [a, b] of open) for (const s of [a, b]) if (s > from && s < to) S.push(s);
  S.sort((a, b) => a - b);
  const out = [];
  for (let i = 0; i + 1 < S.length; i++) {
    const m = (S[i] + S[i + 1]) / 2, n = Math.ceil((S[i + 1] - S[i]) / len);
    if (S[i + 1] - S[i] < 0.02 || open.some(([a, b]) => m > a && m < b)) continue;
    for (let k = 0; k < n; k++) out.push([S[i] + ((S[i + 1] - S[i]) * k) / n, S[i] + ((S[i + 1] - S[i]) * (k + 1)) / n]);
  }
  return out;
}
export const fenceRange = (dyke, proj) => {
  const find = dykeLocator([dyke], 12), [a, b] = dyke.fence.map((ll) => find(...proj.project(...ll)));
  return a && b ? [Math.min(a.s, b.s), Math.max(a.s, b.s)] : null;
};

// 当たり判定の線分（手すり壁と金網の柵）[{ ax, az, bx, bz }…]
export function dykeSegs(dykes, proj) {
  const out = [];
  for (const d of dykes) {
    for (const [a, b] of crestSpans(d.secs, d.open || [], 12)) {
      const p = onCrest(d.secs, a, PARAPET_T / 2), q = onCrest(d.secs, b, PARAPET_T / 2);
      out.push({ ax: p[0], az: p[2], bx: q[0], bz: q[2] });
    }
    const f = d.fence && fenceRange(d, proj);
    if (f) {
      for (const [a, b] of crestSpans(d.secs, [], 12, ...f)) {
        const p = onCrest(d.secs, a, pathEdge(d) + 0.1), q = onCrest(d.secs, b, pathEdge(d) + 0.1);
        out.push({ ax: p[0], az: p[2], bx: q[0], bz: q[2] });
      }
    }
  }
  return out;
}
