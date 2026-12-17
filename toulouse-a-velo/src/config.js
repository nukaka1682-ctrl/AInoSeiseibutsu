// エリア設定と名所データ。
// 名所の座標は「だいたいの位置」。起動時に OSM データ内の同名の地物を探して、
// 見つかればその実際の位置に置き換える（src/game/landmarks.js）。
import { pointInRing } from './geo.js';

export const AREA_PRESETS = {
  toulouse: {
    label: 'トゥールーズ全体（標準）',
    description: 'ポン・ヌフを中心に半径 5 km。旧市街からパーパン、サン・シプリアン、ミニム、ランギュイユまで。近くの街並みから順に読み込みます',
    lat: 43.5994,
    lon: 1.4395,
    radius: 5000,
    stream: true, // タイルに分けて、自転車の周りだけ詳しく作る（world/stream.js）
  },
  centre: {
    label: '旧市街',
    description: 'キャピトル広場を中心に半径 1.2 km をまとめて読み込む',
    lat: 43.6020,
    lon: 1.4430,
    radius: 1200,
  },
  light: {
    label: '軽量',
    description: 'キャピトル周辺の半径 0.7 km。古いPCやスマホ向け',
    lat: 43.6035,
    lon: 1.4425,
    radius: 700,
  },
};

export const DEFAULT_AREA = 'toulouse';

// 地図データ形式のバージョン（変えると同梱データ・キャッシュが無効になる）
export const DATA_VERSION = 3;

// 旧市街（歴史地区）の範囲 [緯度, 経度]。右岸は環状の大通り（ダルコル・ストラスブール・カルノー・
// フランソワ・ヴェルディエ・グラン・ロン・ジュール・ゲード）の内側、左岸はガロンヌ川と
// シャルル・ド・フィット通りの間のサン・シプリアンの古い街。北西はデュポルタル通りまで
export const OLD_TOWN = [
  [43.6116, 1.4388], [43.6106, 1.4435], [43.6091, 1.4458], [43.6056, 1.4488], [43.6030, 1.4506],
  [43.6003, 1.4523], [43.5967, 1.4527], [43.5955, 1.4513], [43.5941, 1.4482], [43.5928, 1.4446],
  [43.5921, 1.4422], [43.5926, 1.4348], [43.5942, 1.4333], [43.5964, 1.4319], [43.5980, 1.4308],
  [43.5993, 1.4296], [43.6010, 1.4285], [43.6020, 1.4279], [43.6043, 1.4281], [43.6052, 1.4320],
  [43.6058, 1.4347], [43.6103, 1.4348], [43.6111, 1.4369],
];

// ローカル座標 (x, z) が旧市街の中かを調べる関数を作る（proj: geo.js の LocalProjection）
export function oldTownTest(proj) {
  const ring = OLD_TOWN.map(([lat, lon]) => proj.project(lat, lon));
  const xs = ring.map((p) => p[0]), zs = ring.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minZ = Math.min(...zs), maxZ = Math.max(...zs);
  const test = (x, z) => x >= minX && x <= maxX && z >= minZ && z <= maxZ && pointInRing(x, z, ring);
  test.ring = ring; // 外形（旧市街の地面の下地を敷く）
  return test;
}

// 旧市街の中でも、地面の覆いを小舗石ではなく灰色の石の板にする広場 [緯度, 経度, 半径 m]
// Place du Pont-Neuf（利用者のストリートビュー 2026-10-17 210627・2026-10-02 211242）: 橋のたもとの歩道は灰色の花崗岩の板。
// ポン・ヌフの東の端の北の角（橋の欄干の端からドラード河岸の遊歩道へ回る所。航空写真で橋と同じ淡い花崗岩）も
export const GREY_SQUARES = [[43.599714, 1.440840, 38], [43.59975, 1.44032, 16]];

export function greySquareTest(proj) {
  const discs = GREY_SQUARES.map(([lat, lon, r]) => [...proj.project(lat, lon), r]);
  return (x, z) => discs.some(([cx, cz, r]) => (x - cx) ** 2 + (z - cz) ** 2 < r * r);
}

// 岸壁の下の段を石の板の河岸にする円（ドラード・ポン・ヌフ・トゥニ・Cours Dillon・Port Saint-Pierre の旧市街の河岸。
// 利用者の写真 NCM_0136・0137）。外の岸壁（バザクルの北・川上）の下は、地面の覆いのまま（木の茂る土手・草地）。
// 航空写真: Pont des Catalans の南西の左岸（Ramier du Bazacle）は、高い擁壁の下が木の茂る斜面なのに石の広場になっていた
export const PAVED_QUAYS = [43.5994, 1.4385, 700];
// その円の中でも、右岸の細い下の段（壁沿いの 3〜4 m のコンクリートの遊歩道と、水際までの芝・砂・川石）の所 [南, 西, 北, 東]。
// 写真帖（2026 年 5 月）: Pont Neuf の南の Promenade François Gauzy（L10-110〜L10-135。Tounis の壁の下）と、Pont Neuf から
// Port de la Daurade の石の広場の手前までの Promenade Henri Martin（K10-057・K10-080・L10-148）。石の板は、Port de la Daurade
// （K10-046、利用者の写真 NCM_0136・0137）・Port Saint-Pierre の石段の広場（K09-030）・ポン・ヌフの橋のたもと（L10-130）
export const PLAIN_QUAYS = [
  [43.5930, 1.4392, 43.5991, 1.4412], // Promenade François Gauzy
  [43.5998, 1.4389, 43.6009, 1.4405], // Promenade Henri Martin（Pont Neuf〜Port de la Daurade）
];
// (x, z) の岸壁の下の段の地面: 'slab'（大きな灰色の花崗岩の板）・'plain'（覆いのまま。公道は小舗石でなく灰色の舗装）・false（円の外）
export function pavedQuayTest(proj) {
  const [cx, cz] = proj.project(PAVED_QUAYS[0], PAVED_QUAYS[1]), r = PAVED_QUAYS[2];
  const boxes = PLAIN_QUAYS.map(([s, w, n, e]) => {
    const [x0, z0] = proj.project(s, w), [x1, z1] = proj.project(n, e);
    return [Math.min(x0, x1), Math.min(z0, z1), Math.max(x0, x1), Math.max(z0, z1)];
  });
  return (x, z) => {
    if ((x - cx) ** 2 + (z - cz) ** 2 >= r * r) return false;
    return boxes.some(([a, b, c, d]) => x >= a && x <= c && z >= b && z <= d) ? 'plain' : 'slab';
  };
}

// ガロンヌ川の流れの真ん中の線 [緯度, 経度]（南から北へ。地図データの水面の両岸の真ん中から）。旧市街のうち
// この線より東（右岸）が歴史的な中心。左岸のサン・シプリアン（Place Olivier・Château d'eau の角）は街の小物を
// 旧市街の外と同じにする（ユーザーの写真のメモ 1・5・7: 灰色の横向きの灯具の街灯、路上駐車の車、ごみ収集容器）
// 川は Pont Saint-Pierre の北で西へ曲がり、Pont des Catalans の下ではほぼ東西に流れる（地図データの La Garonne の線から。以前は
// 43.6045 から北が 0.5〜1 km 東にずれていて、右岸の Amidonniers〔Rue Saint-Bruno〕が左岸になっていた）
export const GARONNE_AXIS = [
  [43.580, 1.4300], [43.588, 1.4326], [43.590, 1.4343], [43.592, 1.4379], [43.594, 1.4391], [43.596, 1.4390],
  [43.598, 1.4390], [43.600, 1.4387], [43.602, 1.4356], [43.6025, 1.4338], [43.603, 1.4294], [43.6035, 1.4266],
  [43.604, 1.4243], [43.605, 1.4195], [43.607, 1.4152], [43.610, 1.4103], [43.6125, 1.4071], [43.620, 1.4020],
];

// ローカル座標 (x, z) が GARONNE_AXIS より東（右岸）かを調べる関数を作る
function eastOfGaronne(proj) {
  const axis = GARONNE_AXIS.map(([lat, lon]) => proj.project(lat, lon)); // z は北へ行くほど小さい
  return (x, z) => {
    for (let i = 0; i + 1 < axis.length; i++) {
      const [ax, az] = axis[i], [bx, bz] = axis[i + 1];
      if (z <= az && z >= bz) return x > ax + ((bx - ax) * (z - az)) / (bz - az || 1);
    }
    return true;
  };
}

// 右岸の Amidonniers（ガロンヌ川とブリエンヌ運河のあいだ。Bazacle から Ponts-Jumeaux まで）[緯度, 経度]。運河の線は地図データの水面から
export const AMIDONNIERS = [
  [43.6040, 1.4243], [43.6050, 1.4195], [43.6070, 1.4152], [43.6090, 1.4119], [43.6100, 1.4103], [43.6110, 1.4090],
  [43.6112, 1.4185], [43.6100, 1.4205], [43.6090, 1.4232], [43.6070, 1.4288], [43.6055, 1.4330], [43.6045, 1.4344], [43.6040, 1.4300],
];
// ローカル座標 (x, z) が西の漆喰の街並み（ガロンヌ川より西の左岸と、右岸の Amidonniers）かを調べる関数を作る
// （buildings.js の家並みの様式の割合。写真帖 J07・K07・L07 の 24 枚では、むき出しのレンガは 1 割ほど）
export function westQuarterTest(proj) {
  const east = eastOfGaronne(proj);
  const ring = AMIDONNIERS.map(([lat, lon]) => proj.project(lat, lon));
  return (x, z) => !east(x, z) || pointInRing(x, z, ring);
}

// ローカル座標 (x, z) が旧市街の右岸（歴史的な中心）かを調べる関数を作る（街の小物の分け方に使う）
export function historicCoreTest(proj) {
  const old = oldTownTest(proj), east = eastOfGaronne(proj);
  return (x, z) => old(x, z) && east(x, z);
}

// 左岸のサン・シプリアンの街並み [南, 西, 北, 東]（このうちガロンヌ川より西）: 川から Rue Villeneuve・Place du Ravelin・
// Rue Adolphe Coll のあたりまで（旧市街の範囲 OLD_TOWN は左岸では川沿いだけ）。写真帖の 24 枚では、19 世紀の家並みは漆喰が
// 8 割（buildings.js の STYLE_MIX.leftBank）。その西（Patte d'Oie・Arènes。写真帖 K07・L07・M07）は戦後の棟とレンガの家の
// 混ざる郊外の街並み
export const SAINT_CYPRIEN = [43.5900, 1.4255, 43.6045, 1.4400];
export function saintCyprienTest(proj) {
  const [s, w, n, e] = SAINT_CYPRIEN, east = eastOfGaronne(proj);
  const [x0, z0] = proj.project(n, w), [x1, z1] = proj.project(s, e);
  return (x, z) => x >= x0 && x <= x1 && z >= z0 && z <= z1 && !east(x, z);
}

// 名所。match は OSM の name タグに対する正規表現。
export const LANDMARKS = [
  {
    id: 'capitole',
    name: 'Capitole de Toulouse',
    ja: 'キャピトル（市庁舎）',
    lat: 43.60436, lon: 1.44357,
    match: /^(Capitole de Toulouse|H[ôo]tel de [Vv]ille de Toulouse|Mairie de Toulouse)$/i,
    text: '市庁舎と劇場を兼ねる街の顔。18世紀のファサードには、かつての市参事会員（カピトゥール）を象徴する8本のピンク大理石の円柱が並ぶ。',
  },
  {
    id: 'place-capitole',
    name: 'Place du Capitole',
    ja: 'キャピトル広場',
    lat: 43.60445, lon: 1.44440,
    match: /^Place du Capitole$/i,
    text: '旧市街の中心にある大広場。石畳にはレイモン・モレッティによる巨大なオクシタン十字が埋め込まれている。',
  },
  {
    id: 'saint-sernin',
    name: 'Basilique Saint-Sernin',
    ja: 'サン・セルナン大聖堂',
    lat: 43.60830, lon: 1.44190,
    match: /^Basilique (Saint-Sernin|Saint-Saturnin)/i,
    text: 'ヨーロッパ最大級のロマネスク様式の教会。サンティアゴ・デ・コンポステーラの巡礼路の一部として世界遺産に登録されている。',
  },
  {
    id: 'jacobins',
    name: 'Couvent des Jacobins',
    ja: 'ジャコバン修道院',
    lat: 43.60370, lon: 1.44030,
    match: /^(Couvent|Église|Ensemble conventuel) des Jacobins$/i,
    text: 'ドミニコ会の修道院。ヤシの葉のように広がる天井のリブ「パルミエ（棕櫚の木）」が有名。トマス・アクィナスの聖遺物が納められている。',
  },
  {
    id: 'saint-pierre',
    name: 'Place Saint-Pierre',
    ja: 'サン・ピエール広場',
    lat: 43.60420, lon: 1.43770,
    match: /^Place Saint-Pierre$/i,
    text: 'ガロンヌ川沿いの広場。夕方になると学生たちがテラスに集まる、トゥールーズの夜の名所。',
  },
  {
    id: 'daurade',
    name: 'Basilique Notre-Dame de la Daurade',
    ja: 'ドラード聖母教会',
    lat: 43.60110, lon: 1.43900,
    match: /Notre-Dame de la Daurade|^Place de la Daurade$/i,
    text: 'ガロンヌ川の岸辺に建つ教会。「黒い聖母」で知られる。前の河岸は夕日の名所。',
  },
  {
    id: 'pont-neuf',
    name: 'Pont Neuf',
    ja: 'ポン・ヌフ',
    lat: 43.59915, lon: 1.43760,
    match: /^Pont Neuf$/i,
    text: 'ガロンヌ川に架かるトゥールーズ最古の橋。16世紀に着工し、17世紀に完成した。大小のアーチと「目」と呼ばれる開口部が特徴。',
  },
  {
    id: 'hotel-dieu',
    name: 'Hôtel-Dieu Saint-Jacques',
    ja: 'オテル・デュー・サン・ジャック',
    lat: 43.59860, lon: 1.43530,
    match: /^Hôtel-Dieu( Saint-Jacques)?$/i,
    text: '左岸の旧病院。巡礼者を受け入れてきた歴史から、巡礼路の一部として世界遺産に登録されている。',
  },
  {
    id: 'chateau-eau',
    name: "Galerie du Château d'Eau",
    ja: 'シャトー・ドー写真ギャラリー',
    lat: 43.59870, lon: 1.43693,
    match: /^(Galerie du |[Ll]e )?Ch[âa]teau d['’][Ee]au$/i,
    text: 'ポン・ヌフの左岸側のたもとに建つ、19世紀の給水塔を利用した写真ギャラリー。',
  },
  {
    id: 'prairie-filtres',
    name: 'Prairie des Filtres',
    ja: 'フィルトル草原公園',
    lat: 43.59590, lon: 1.43640,
    match: /^Prairie des Filtres$/i,
    text: 'ガロンヌ左岸の広い河川公園。夏はピクニックや音楽フェスでにぎわう。',
  },
  {
    id: 'augustins',
    name: 'Musée des Augustins',
    ja: 'オーギュスタン美術館',
    lat: 43.60040, lon: 1.44650,
    match: /^Musée des Augustins/i,
    text: '旧アウグスチノ会修道院を使った美術館。南仏ゴシックの回廊が美しい。',
  },
  {
    id: 'saint-etienne',
    name: 'Cathédrale Saint-Étienne',
    ja: 'サン・テティエンヌ大聖堂',
    lat: 43.60000, lon: 1.45130,
    match: /^Cathédrale Saint-(É|E)tienne/i,
    text: '11世紀から17世紀にかけて建てられたため、様式の異なる部分がちぐはぐにつながった独特の大聖堂。',
  },
  {
    id: 'wilson',
    name: 'Place Wilson',
    ja: 'ウィルソン広場',
    lat: 43.60485, lon: 1.44738, // 庭の噴水（航空写真。前は 90 m 東の Allées Roosevelt の上だった）
    match: /^(Place (du Président Thomas (Woodrow )?)?Wilson|Jardin Pierre Goudouli)$/i,
    text: '楕円形の広場。中央の噴水にはオック語詩人ピエール・グドゥリの像が立つ。',
  },
  {
    id: 'grand-rond',
    name: 'Jardin du Grand-Rond',
    ja: 'グラン・ロン公園',
    lat: 43.59577, lon: 1.45257, // 真ん中の噴水（航空写真。前は 150 m 南西の、公園の外の家並みの上だった）
    match: /^(Jardin du )?Grand[- ]Rond$/i,
    text: '大通りが放射状に集まる円形の公園。ジャルダン・ロワイヤル、植物園へと緑がつながる。',
  },
  {
    id: 'monument-combattants',
    name: 'Monument aux Combattants',
    ja: '戦没者記念碑の凱旋門',
    lat: 43.600102, lon: 1.452021,
    match: /^Monument aux (Combattants de la Haute-Garonne|morts de la Haute-Garonne)$/i,
    text: 'フランソワ・ヴェルディエの並木道の入口に立つ、高さ 16 m の石の門（1928 年）。8 本の太い円柱が、浮き彫りの帯と「AVX COMBATTANTS DE LA HAVTE-GARONNE」の銘を掲げる。第一次世界大戦で亡くなったオート＝ガロンヌ県の兵士にささげられた。',
  },
  {
    id: 'jardin-plantes',
    name: 'Jardin des Plantes',
    ja: '植物園（ジャルダン・デ・プラント）',
    lat: 43.59290, lon: 1.45070,
    match: /^Jardin des Plantes$/i,
    text: 'トゥールーズ自然史博物館に隣接する19世紀の庭園。池や小橋があり市民の憩いの場。',
  },
  {
    id: 'halle-grains',
    name: 'Halle aux Grains',
    ja: 'アル・オー・グラン',
    lat: 43.59960, lon: 1.45620,
    match: /^(la )?Halle aux Grains$/i,
    text: 'かつての穀物市場を改装したコンサートホール。キャピトル国立管弦楽団の本拠地。',
  },
  {
    id: 'matabiau',
    name: 'Gare Matabiau',
    ja: 'マタビオ駅',
    lat: 43.61120, lon: 1.45410,
    match: /^(Gare( de)? )?(Toulouse[- ])?Matabiau$/i,
    text: 'ミディ運河沿いに建つトゥールーズの中央駅。駅前の運河沿いは並木道になっている。',
  },
  {
    id: 'canal-midi',
    name: 'Canal du Midi',
    ja: 'ミディ運河',
    lat: 43.60800, lon: 1.45330,
    match: /^Canal du Midi$/i,
    text: '17世紀にピエール＝ポール・リケが建設した、大西洋と地中海を結ぶ水路の一部。世界遺産。',
  },
  // ---- ここから下は「トゥールーズ全体（半径 5 km）」のエリアで出てくる名所 ----
  {
    id: 'la-grave',
    name: 'Hôpital de la Grave',
    ja: 'ラ・グラーヴ病院',
    lat: 43.60022, lon: 1.43198,
    match: /^H[ôo]pital de la Grave$/i,
    text: 'ガロンヌ川左岸の旧救護院。サン＝ジョゼフ礼拝堂の大きなドームが、川の向こうからもよく見える。',
  },
  {
    id: 'abattoirs',
    name: 'Les Abattoirs',
    ja: 'レ・ザバトワール（美術館）',
    lat: 43.60093, lon: 1.42836,
    match: /^((Les )?Abattoirs|Place des Abattoirs)$/i,
    text: '旧食肉処理場のレンガ建築を使った近現代美術館。裏はガロンヌ川沿いの庭園。',
  },
  {
    id: 'bazacle',
    name: 'Le Bazacle',
    ja: 'バザクル',
    lat: 43.60459, lon: 1.43236,
    match: /^(Espaces E[Dd][Ff] )?Bazacle$/i,
    text: 'ガロンヌ川の堰と、中世の水車から続く水力発電所。川の流れを間近に見られる。',
  },
  {
    id: 'jardin-japonais',
    name: 'Jardin Japonais',
    ja: '日本庭園',
    lat: 43.61261, lon: 1.43205,
    match: /^Jardin Japonais/i,
    text: 'コンパン＝カファレリ公園の中の日本庭園。池と赤い太鼓橋、茶室がある。',
  },
  {
    id: 'ponts-jumeaux',
    name: 'Les Ponts-Jumeaux',
    ja: 'ポン・ジュモー（運河の合流点）',
    lat: 43.61060, lon: 1.41857,
    match: /^Les Ponts[- ]Jumeaux$/i,
    text: 'ミディ運河・ブリエンヌ運河・ガロンヌ側運河の 3 つの運河が出会う所。',
  },
  {
    id: 'ernest-wallon',
    name: 'Stade Ernest-Wallon',
    ja: 'エルネスト・ワロン競技場',
    lat: 43.62188, lon: 1.41562,
    match: /^Stade Ernest[- ]Wallon$/i,
    text: 'ラグビーの強豪スタッド・トゥールーザンの本拠地。',
  },
  {
    id: 'purpan',
    name: 'Hôpital Purpan',
    ja: 'パーパン病院',
    lat: 43.61032, lon: 1.40122,
    match: /^H[ôo]pital Purpan$/i,
    text: 'トゥールーズ大学病院（CHU）の大きな病院。市の西、パーパン地区にある。',
  },
  {
    id: 'amphi-purpan',
    name: 'Amphithéâtre romain de Purpan',
    ja: 'パーパンのローマ円形闘技場',
    lat: 43.61483, lon: 1.39771,
    match: /^Amphith[ée][âa]tre Romain de Purpan$/i,
    text: '1 世紀ごろに造られたローマ時代の円形闘技場の遺跡。古代都市トロサ（トゥールーズ）の郊外にあった。',
  },
  {
    id: 'stadium',
    name: 'Stadium de Toulouse',
    ja: 'スタディアム',
    lat: 43.58413, lon: 1.43423,
    match: /^Stadium( de Toulouse)?$/i,
    text: 'ガロンヌ川の中州（ラミエ島）にあるスタジアム。サッカーのトゥールーズ FC の本拠地。',
  },
  {
    id: 'cabanis',
    name: 'Médiathèque José Cabanis',
    ja: 'メディアテーク・ジョゼ・カバニス',
    lat: 43.61024, lon: 1.45576,
    match: /^M[ée]diath[èe]que Jos[ée] Cabanis$/i,
    text: 'マタビオ駅の向かいに建つ市立図書館（2004 年）。中央に大きな四角い開口のある門の形で、屋上にガラスの庇が張り出す。',
  },
  {
    id: 'cite-espace',
    name: "Cité de l'Espace",
    ja: 'シテ・ド・レスパス（宇宙公園）',
    lat: 43.58670, lon: 1.49324,
    match: /^Cit[ée] de l.Espace$/i,
    text: '宇宙のテーマパーク。アリアン 5 ロケットの実物大の模型が立っている。',
  },
];

// 名所めぐりタイムアタックのコース（LANDMARKS の id の順番）
export const TOUR_ROUTE = [
  'place-capitole',
  'saint-sernin',
  'jacobins',
  'pont-neuf',
  'daurade',
  'augustins',
  'saint-etienne',
  'place-capitole',
];
