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
| 壁の本物の写真 | Panoramax の 360° 写真。Toulouse Métropole が撮影（Mosaic X 13504×6752、2026 年 3〜6 月 / GoPro Max 2023〜25 年）、旧市街は barnes38（GoPro Max、2024 年 9 月） | Licence Ouverte 2.0 / CC BY-SA 4.0 |
| 地面 | 上の 360° 写真を地面に投影 + PCRS 5 cm 航空写真（data.geopf.fr の `PCRS.LAMB93`、夏の朝） | Licence Ouverte 2.0 |
| 街路樹の種類・街灯・駐車・テラスなど | data.toulouse-metropole.fr（arbres-urbains 124,214 本、points-lumineux 61,287 基 ほか） | Licence Ouverte 2.0 |
| 小物・店・小道 | OpenStreetMap | ODbL |

- 5 km 圏の写真は 155,644 枚（IGN の置き場所。撮影は Toulouse Métropole）+ 30,583 枚（OSM フランス）。Mosaic X は補正なしで点群・航空写真と数十 cm 以内で重なる（確認済み）。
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

- 使われない時間が 5〜6 分続くとコンテナが止まり、**裏の計算は全部消える**（ファイルは残る）。再開したら `$WORK/tools/run25.sh` を裏で実行すると、続きから動き出す（`tools/up.sh` は古いので使わない）。
- 計算は会話が動いている間しか進まない。長い計算の間は `sleep` で待つ。
- 本番の順番: `ghosts.py` → `exist.py`（箱や建物がいまもあるか）→ `run_cells.py main`（全体の `civrail.py` → 輪ごとに、塀 `fences.py`・`fenveto.py`・柵 `rails.py`・もう無い塀 `fengone.py`・柱 `poles.py`・信号機 `signals.py`・壁の灯 `lanterns.py`・標識 `signs.py`・縁石 `kerbs.py`・車止め `posts.py`・小物さがし `things.py`・花壇と若い木 `beds.py` → 升目ごとに `ground` → `props` → `facades_run` → `pack`）。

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

## 状態（2026-12-24 17:00 UTC）

- [x] 1 時間ごとの自動再開 / ネットワークの許可 / 元データの取得（5 km 分）/ 建物の形（5 km 分）
- [x] 写真の向き（2.5 km 分）: 逆向きの日・時刻のずれを `poses_flip.py`・`poses_lag.py` で直し、つながり `poses_link.py` で決め直した。使える写真は約 1.9 万枚
- [x] ゲーム本体が通しで動く（題字・走行・人と車・地図・手帳・写真・設定・見比べ）。露出は `eye.js` が自動で合わせる
- [x] 地面: 縁石・車止め・舗装の種類（`mater.py` と、写真から見分ける `pavenet.py`）・自転車の帯 `lanes.py`・作り直された通りの見分け・日かげの色。仕上げは `quiet.py`
- [x] 壁: 足元まで本物の写真（`facades.py`・`facades_run.py`）。写り込んだ人と車は別の写真で差し替える（`people.py`）。欠けは窓の並び（`regular.py`）か、同じ高さの本物の壁を借りる（`pack.py`・`faclib.py`）
- [x] 本物との差を写真から見つける段: 信号機 `signals.py`、街の小物 `things.py`、花壇と若い木 `beds.py`、箱にされた生け垣 `leafbox.py`、もう無い建物 `newer.py`（LOST）・箱 `ghosts.py`（GONE）・塀 `fengone.py`、下が通れる屋根 `canopy.json`、建物の下の道 `porches.py`（FIX）
- [ ] **2.5 km の本番の計算**（`tools/run25.sh`、記録は `raw/main25.log`、出力は `out/game/s25`）← 計算中。輪は 700 → 1180 → 1640 → 2560 m。全部終わったら `raw/main25.done` を手で作る
- [ ] できた升目から、本物の写真と撮り比べ（`$WORK/tools/qa.sh`、`classcmp.py`、`look1.sh`）て直す
- [ ] 公開: 共有用（2.5 km）は claude.ai のアーティファクト `765ec557-f404-4e67-9406-212ddd2839d8`（https://claude.ai/artifact/Fcn7AFujMT9MEtH2pUGukb 、いまは自分だけに見える試作）。`site.py build out/game/s25 s 2500` → `site.py plan s` → `publish_files`（1 回 256 個・64 MB まで）
- [ ] 5 km 版（自分用、別のアーティファクト）: 外がわ 2.5〜5 km は `NOPOSE=1` で写真を使わない段だけを回し、壁は本物の壁の写真集 `faclib.py` を貸す。時間があれば写真を足す
- [ ] 仕上がったら、1 時間ごとのスケジュールを止める
