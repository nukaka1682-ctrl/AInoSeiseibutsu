# 進捗メモ（再開するときは、まずここを読む）

「Toulouse réelle」= トゥールーズの街を自転車で走る 3D ブラウザゲームの**新しい版**。`toulouse-a-velo`（今の版）とは別物で、一から作る。

## 依頼の要点（守ること）

- 街の見た目・通り・標高を**本物のトゥールーズと同じ**にする。完全無料の範囲で。
- 2 つの版: **自分用 = ポン・ヌフから半径 5 km** / **知り合いに URL で共有 = 半径 2.5 km**。
- 現実と違う所を自分で見つけ出して、自律的に仕上げる。
- `toulouse-a-velo/` フォルダと `claude/sharp-fermat-li6d52` ブランチは**変更しない**。`main` へ**マージしない**。
- 作業ブランチは `claude/jolly-babbage-3vhrcc`（ほかのブランチへ push しない）。
- リポジトリに入れる写真（写真から作った画像も同じ扱い）は**キャピトル広場から半径 3 km 以内**だけ。
- 1 時間ごとの自動再開スケジュール `trig_01KRsMx86G4HoR8gJMvfE7BW`（毎時 13 分）。**ゲームが仕上がったら止める**。
- やり取りは日本語。

## 作り方の考え方（2026-12-23 に決めた）

「それらしい街を手続きで作る」のではなく、**無料公開の実測データと実写から街をそのまま起こす**。

| 要素 | データ | ライセンス |
| --- | --- | --- |
| 地形・屋根の形・木の樹冠・橋 | IGN LiDAR HD 点群（2022 年 5〜6 月、中心部は 1 m² に約 48 点） | Licence Ouverte 2.0 |
| 建物の外形・道路・水面 | IGN BD TOPO V3 / Parcellaire Express | Licence Ouverte 2.0 |
| 壁の本物の写真 | Panoramax の 360° 写真。Toulouse Métropole（Mosaic X 13504×6752、2026 年 3〜6 月 / GoPro Max 2023〜25 年）、旧市街は barnes38（GoPro Max、2024 年 9 月） | Licence Ouverte 2.0 / CC BY-SA 4.0 |
| 地面 | 上の 360° 写真を地面に投影 + PCRS 5 cm 航空写真（data.geopf.fr の `PCRS.LAMB93`、夏の朝） | Licence Ouverte 2.0 |
| 街路樹の種類・街灯・駐車・テラスなど | data.toulouse-metropole.fr（arbres-urbains 124,214 本、points-lumineux 61,287 基 ほか） | Licence Ouverte 2.0 |
| 小物・店・小道 | OpenStreetMap | ODbL |

- 5 km 圏の写真は 155,644 枚（IGN）+ 30,583 枚（OSM フランス）。Mosaic X は補正なしで点群・航空写真と数十 cm 以内で重なる（確認済み）。
- 座標: Lambert-93。原点 E0=574000, N0=6279000, H0=130 m。x=東, z=南, y=上。

## 手順（pipeline/）

作業データは git に入れない（`$TLS_WORK`、既定はセッションの scratchpad。`common.py` の WORK / RAW / OUT）。消えていたら上から順に取り直す。

1. `common.py` … 座標・写真の投影・取得の共通関数
2. `fetch_vectors.py ign|city|osm`、`fetch_pano_meta.py`、`fetch_pano_meta_osm.py`、`fetch_lidar_list.py` → `fetch_lidar.sh`（17 GB）、`fetch_ortho.py pcrs|hr|irc cx cy R`
3. `lidar_raster.py [並列] [半径]` … 点群 → 0.25〜1 m の格子（建物・橋・植生・地面・水）
4. `buildings.py x0 y0 x1 y1 並列` … 建物（LoD2.2 の屋根つき）。**専用の環境が要る**（下）
5. `make_seg_model.py` … 写真の領域分けモデルの軽量化
6. `poses_run.py cx cy R 並列 8 6 10` → `poses_smooth.py 並列 [cx cy R]` … 360° 写真の位置と向きの補正（建物のスカイラインに合わせ、撮影の列に沿って滑らかにする）。`tilt.py` = 写真の中の縦の線から傾きを測る
7. `sun.py pcrs|hr 並列 X,Y…` … 航空写真の撮影時刻（太陽の向き）と影。`lidar_int.py 並列 R` … 点群の反射の強さ → 路面の色の手がかり
8. `cars.py data 並列 枚数` → `cars.py roof 並列` → `cars.py train 1300` … 航空写真に写り込んだ車・人・屋根を見分ける小さな学習器（手本は自動。結果は `out/car/net.onnx`）
9. **升目（250 m）ごとの本番** `run_cells.py pre 並列 E N R`（木 `trees.py`・護岸と橋 `civil.py`・影）→ `run_cells.py main 並列 E N R [出力]`
   （地面 `ground.py` → 小物 `props.py` → 壁 `charts.py`+`facades_run.py` → 書き出し `pack.py`）。出力がある段は飛ばすので、途中から再開できる。やり直すときは、その升目の出力を消す
   - `pontneuf.py` = ポン・ヌフ専用の形、`pontneuf_side.py make N S` = その側面の絵（写真 31 枚を重ねる）、`ruin.py` = Hôtel-Dieu の横の昔の橋の遺構
   - 書き出しの形式は `fmt.py`（250 m の升 `cI_J.json/.webp`、125 m のタイル `ti_j.webp`、遠景 `fI_J.json`、`fmt.py index <場所> <R>` で index.json）
   - `site.py build <データ> <出力> <R>` = 公開用フォルダ、`site.py plan <出力>` = 1 回 256 個・60 MB までの送る順の一覧
10. `far.py 並列 <タイルの場所>`（500 m 四方の遠景）、`horizon.py <出力>`（20 km 四方の地平線）、`gamedata.py R <出力>`（道・名所・地図の絵）、`compare.py set R <出力>`（本物と見比べる写真）、`tools: mkindex`（index.json）
11. `web/` … ゲーム本体。`web/index.html?data=<タイルの場所>`。`&v=x,y,高さ,方位,上下` で決まった場所からの眺め（点検用）

### 再開のしかた（このセッションのコンテナが残っているとき）

- 使われない時間が 5〜6 分続くとコンテナが止まり、**裏の計算は全部消える**（ファイルは残る）。再開したら `$WORK/tools/up.sh` を実行すると、続きから動き出す。
- 計算は会話が動いている間しか進まない。長い計算の間は `sleep` で待つ。

### 専用の環境の作り方（新しいコンテナで必要なとき）

- pip: `pyproj pillow numpy laspy lazrs scipy shapely opencv-python-headless numba embreex mapbox_earcut onnx onnxruntime zstandard`
- 屋根の復元 = [3DBAG/roofer](https://github.com/3DBAG/roofer)（GPLv3、道具として使うだけ。`add_repo` で読み取り）。CGAL 6 が要るので micromamba（conda-forge）で `python=3.13 cgal-cpp>=6 eigen=3.4 pybind11 fmt cxx-compiler cmake ninja` の環境を作り、`cmake -G Ninja -DCMAKE_BUILD_TYPE=Release -DRF_BUILD_APPS=OFF -DRF_BUILD_BINDINGS=ON -DCMAKE_PREFIX_PATH=$CONDA_PREFIX` でビルド。できた `roofer.*.so` を `$WORK/tools/roofer_build/rooferpy/` に置く。`buildings.py` はこの環境の python（`$WORK/tools/cenv/bin/python`）で動かす。
- 領域分け = DeepLabv3 MobileNetV2 Cityscapes（`storage.googleapis.com/download.tensorflow.org/models/deeplabv3_mnv2_cityscapes_train_2018_02_05.tar.gz`）を TensorFlow + tf2onnx で `--inputs ImageTensor:0[1,768,2048,3] --outputs SemanticPredictions:0 --opset 13` で変換 → `make_seg_model.py`。

### わかったこと

- Mosaic X（車）の方位は最初から Lambert-93 の格子北が基準（+1.128° の補正は GoPro だけ）。
- 建物の外形は地籍（cadastre）が点群と最もよく合う（ずれの中央値 0、p50 0.25 m）。
- 復元した屋根と点群の差: 中央値 −1.6 cm、MAD 4.4 cm。
- **車のカメラ（Mosaic X）の高さは地面から 2.29 m**（2.8 m ではない。`tools/hcal.py`・`hsky.py` で確認）、GoPro は約 1.88 m。GNSS の誤差は最大 1.8 m ほどあり、スカイラインで補正する。この高さで写真の姿勢をすべて計算し直した（2026-12-23）。
- 写真の見分け（領域分け）は、くもりの日の赤い歩道を「壁」とまちがえる。建物の形から地面と分かる所は歩道として使う（`ground.one_low`）。
- ゲームの時刻は**現地の時計**（夏時間、UTC+2）。太陽の南中は 13 時 54 分ごろ（`sky.js` の `sunAt`）。
- 航空写真は 2 種類の年代がある: PCRS 5 cm は古い道の形、HR 20 cm は新しい道の形。`ground.py` は両方を比べて、変わった所は新しい方と 360° 写真を信じる。
- Mosaic X の時刻は正確な UTC。日なたと日かげの明るさの比（対数）は B .45 / G .55 / R .64。
- ポン・ヌフ: 軸の向き (.97459, .22400)、軒は 2 段（床から −.03 / −.30 / −.55 m）、東の端は川岸の通りへ向かって外へ広がる。側面の写真は 2026-05-07 の GoPro（`pontneuf_side.json` に姿勢と輪かく）。

## 状態（2026-12-24 10:10 UTC）

- [x] 1 時間ごとの自動再開 / ネットワークの許可 / 元データの取得（5 km 分）
- [x] 建物の形（2.5 km。5 km は `buildings.py` をあとで）、写真の向き（2.5 km 分。`facades.poses()` は `out/pose/cache.pkl` を使う）
- [x] ゲーム本体が通しで動く（題字・走行・人と車・地図・手帳・写真・設定）。露出は `eye.js` が自動で合わせる
- [x] 地面: 縁石 `kerbs.py`・車止め `posts.py`・舗装の種類 `mater.py`（`pave_labels.json` = 写真を見て決めた手本）・日かげの色・テラスの下。仕上げは `quiet.py`（ほかの写真で裏づけのない模様は消す。白線は同じか新しい写真だけが取り消せる）
- [x] 壁: `tone.py even()` + `lit.py`（撮影時の日当たりとカメラの種類ごとの明るさ・色の差を引く。焼きついた影の境目も消す）、写真の足りない壁は同じ高さの本物の写真を借りる（`pack.py own/bor`）、写真の中の大きな欠けは窓の並びの繰り返しで埋める（`regular.py`）、足場 `scaff.py`、別の時期の建物 `newer.py`
- [x] 橋・通路・記念物: `pontneuf.py`・`arches.py`・`porches.py`・`notches.py`・`decks.py`・`civil.py`、`monum.py`+`monkit.py`（泉・像。`mons.json`）、カピトール広場 `capitole.py`（舗装・段・坂・屋台なし）と市庁舎の正面 `capfront.py`（写真 dd01 を立体に貼る）、アルザス・ロレーヌ通り `alsace.py`
- [x] 小物: 車 `vehicles.py`（航空写真と点群、`obb_model.py`）、自転車 `bikes.py`、日よけ `awnings.py`、標識 `signs.py`、街灯 `poles.py`（低い灯は太さで形を決める）・壁の灯 `lanterns.py`（`yoloe_model.py` のモデルで写真から見つけ、視線の交わりで位置を決める）、街の小物さがし `things.py`（`sweep` = 360° 写真から箱・いす・ごみ箱・車止め・植木鉢などをさがす → `zoom` = テラスのありそうな所を大きく切り出してもう一度 → `apply` = 種類を `thingnet.py` で見分けて `props.py` の一覧に入れる。券売機は市の公式の一覧の場所。`thingnet.npz` = 自分で名前を付けた 778 枚で学習した小さい層、手本は `$WORK/out/thing/lab/`）
- [ ] 2.5 km の本番の計算 `run_cells.py main 4 573886 6279052 <半径> out/game/s25`（`raw/main25.log`）← **計算中**。半径 1180（91 升）の地面と小物さがし（`things.py`・`lanterns.py`）は済み、壁・小物・書き出しへ進む。止まったら `WORK/tools/up.sh` を `MAINN=4 MAINR=1180`（終わったら 1640 → 2560）で。全部終わったら `raw/main25.done` を作る。そのあと `far.py 2` → `gamedata.py`・`horizon.py`・`compare.py set`・`fmt.py index`
- [ ] 本物の写真との撮り比べ（`$WORK/tools/qa.sh`、`classcmp.py` = 同じ場所・同じ時刻の色の統計）と直し
- [ ] 公開: 共有用（2.5 km）の置き場所 = claude.ai のアーティファクト `765ec557-f404-4e67-9406-212ddd2839d8`（https://claude.ai/artifact/Fcn7AFujMT9MEtH2pUGukb 、いまは自分だけに見える。中心 9 升の試作が入っている）。`site.py build out/game/s25 s 2500` → `site.py plan s` → `publish_files` を 256 個・64 MB ずつ。合計の大きさの上限は、少しずつ入れて確かめる
- [ ] 5 km 版（自分用、別のアーティファクト）。外がわ 2.5〜5 km は、まず写真なし（建物・木・地面は航空写真、壁は中心部の写真を貸す）で作り、時間があれば写真を足す。航空写真は `tools/ortho5.py` が取得ずみ。写真のない壁には `faclib.py`（本物の壁の写真集。`pack.py lendout` が升目ごとに候補を `out/lib/X_Y.pkl` に書き、`faclib.py build` が 2048 px の絵 `lib_k.webp` に並べる。使う壁は JSON の `L`）。橋は `civil.py outer`（2.9〜5.3 km を `bridges.pkl` に足す）。写真を使わない段は `NOPOSE=1` をつけて `run_cells.py` を動かす。試しの升 577000_6278000 では全部の段が動いた（1 升 200 CPU 秒ほど、2.1 MB）
