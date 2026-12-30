# 進捗メモ（再開するときは、まずここを読む）

細かい約束・番号の表・分かっている違いの一覧は [`NOTES.md`](NOTES.md)。

「Toulouse réelle」= トゥールーズの街を自転車で走る 3D ブラウザゲームの**新しい版**。`toulouse-a-velo`（前の版）とは別物で、一から作った。

## 依頼の要点（守ること）

- 街の見た目・通り・標高を**本物のトゥールーズと同じ**にする。完全無料の範囲で。
- 2 つの版: **自分用 = ポン・ヌフから半径 5 km** / **知り合いに URL で共有 = 半径 2.5 km**。
- `toulouse-a-velo/` フォルダと `claude/sharp-fermat-li6d52` ブランチは**変更しない**。
- リポジトリに入れる写真（写真から作った画像も同じ扱い）は**キャピトル広場から半径 3 km 以内**だけ。
- **2026-12-30 に依頼が変わった**: 作り込みをきりのいい所で止め、2 つの版とも「ここまでの成果で一区切り」にして公開し、`main` へマージする（はじめの「main へのマージはしない」はこの依頼で変わった）。1 時間ごとの自動再開はオフのまま（オンに戻さない）。
- やり取りは日本語。

## いまの状態（2026-12-30、一区切り）

| 版 | ページ（claude.ai、いまは作った本人だけが見える） | 入っている範囲 |
| --- | --- | --- |
| 共有用 2.5 km | https://claude.ai/artifact/Fcn7AFujMT9MEtH2pUGukb | ポン・ヌフから半径 2.5 km の全部（369 升）。壁は本物の写真（西北西の端の 20 升だけは写真なし） |
| 自分用 5 km | https://claude.ai/artifact/BNjLoicmbNwnGjnKgwH4yS | ポン・ヌフから半径 4.95 km（1287 升）。2.5 km の内がわは共有用と同じ街、外がわ 917 升は軽い作り方。名所もシテ・ド・レスパス、アル・ド・ラ・マシーヌ、ペシュ・ダヴィッドなど外がわの分まで入っている |

- 遊び方: ページを開いて「走りはじめる」。パソコンは矢印キー（または WASD）、スマホは画面の「こぐ」「ブレーキ」ボタンと、指でのハンドルで走る。くわしくは、ゲームの中の「設定・あそびかた」。
- 知り合いに見せるには、利用者が自分でページの共有ボタンから共有する（こちらからは変えられない）。
- `main` へマージした（2026-12-30）。前の版（`toulouse-a-velo/`・`claude/sharp-fermat-li6d52`）は触っていない。
- 自動再開 `trig_01KRsMx86G4HoR8gJMvfE7BW` はオフ。

### できている所

- 建物の形（点群から。5 km 分）、壁の写真・地面・木・街灯・標識・信号機・塀・路上駐車・架線など（2.5 km 分）、地下鉄の入口の柱、路面電車、人と車、地図・手帳・写真・見比べ・昼夜・タイムアタック
- 5 km 版の外がわ: 建物の形と屋根（点群から）・5 cm 航空写真の地面と屋根・本当の高低差・木・街灯・路上駐車。道はどこも走れる
- 塔と円屋根（サン・セルナン、ジャコバン、オーギュスタン、ラ・グラーヴなど）と屋根の直しは、中心の 31 升に入れた

### 足りない所・まだ確かめていない所

- **2.5 km 版**: 西北西の端の 20 升は、壁が写真集からの借り物（その建物の本当の壁ではない）。新しい屋根・街灯・木の幹は一部の升だけ。地下鉄の階段は Esquirol だけ（ほかは標柱だけ）。川や池のある升と中心の約 50 升は、地面が前の作り方のまま。壁に写り込んだ車や人が残る所、まちがった標識・パーキングメーターが少しある。生け垣・像・噴水が足りない所がある
- **5 km 版の外がわ**: 壁は写真集からの借り物（その建物の本当の壁ではない）、縁石・標識・信号機・ベンチ・塀なし、地面の絵は粗い。走っている車・人は少ない。建物のない端の 51 升は作っていない（遠くの粗い景色だけが見える）
- **まだ確かめていない**: 本物のスマホでの重さと操作、claude.ai の本物の画面での読み込み（手もとの似せた置き場では動いた。大きなまとめの一部分だけを取る方法〔Range〕がきかない場合は、30 MB ずつ丸ごと読むので遅くなる）、共有した相手の画面で全部の絵が出るか
- くわしい違いの一覧は `NOTES.md` の 8・9 章

### 続きを作るときの順番（頼まれたら）

1. 新しい部品（`toits.py` 屋根・`tours.py` 塔・`bas.py` 低い壁・`metro.py` 地下鉄の入口など）は `pipeline/` に入っているが、**2.5 km のうち新しい部品で書き出したのは一部の升だけ**（31 升）。ほかの升は、`reprise.py`（前の壁の絵を新しい形へ移す）→ `pack.py` で書き出し直すとそろう
2. 川や池のある 61 升と、はじめに作った約 50 升は、地面も作り直す
3. 5 km 版の外がわは、360° 写真で壁を貼る段（`facades_run.py`）をまだ回していない。写真の位置の補正（`poses_run.py`）も 2.5 km 分だけ
4. 直したら `tools/couches.py`（升を重ねる）→ `far.py`（遠景）→ `site.py build5` → `plan` → アップロード → `ids` → ページの更新（`NOTES.md` の 12 章）

### 保存した物・していない物

| 場所 | 中身 |
| --- | --- |
| `pipeline/`・`web/` | コード全部 |
| `saved/pose.tar.xz`（16 MB） | 写真の位置と向きの補正結果（半径 2.5 km）。作り直すと何時間もかかる |
| `saved/steps.tar.xz`（32 MB） | 塀・柱・信号機・標識さがし・縁石・車止め・花壇・橋などの、升目ごとの計算結果（数値だけ。半径 2.5 km の全部の升。2026-12-30 に入れ直した） |
| `saved/buildings_west.tar.xz`・`buildings_east.tar.xz`（24 + 33 MB） | 建物の形（半径 5 km、1287 升）。作り直すには専用の環境と長い計算が要る |
| `saved/tools.tar.xz`（0.3 MB） | 点検・撮り比べ・公開用の道具と、撮る場所の一覧 |
| 公開ページ（claude.ai） | でき上がった街のデータ（2 つの版）。リポジトリには入れていない |
| 一時コンテナだけ（**消える**） | 元データ、点群の格子、木、地面と壁の絵など。どれも無料のデータから作り直せるが、2.5 km の本番は全部で 40 時間ほどかかった |

`saved/` には写真を入れていない。

### 再開のしかた（新しいコンテナで続きを作るとき）

1. `export WORK=<新しい scratchpad>; export TLS_WORK=$WORK; for f in toulouse-reelle/saved/*.tar.xz; do tar xJf $f -C $WORK; done`
2. 道具に書かれた古い道を直す: `sed -i "s#/tmp/claude-0/s/116566822573/scratchpad#$WORK#g" $WORK/tools/*`
3. 下の「専用の環境の作り方」のあと、「手順」の 2・3・5・7・9 を上から順に行う（建物 4・写真の向き 6・車の見分け 8 は保存した結果を使うので、やり直さなくてよい。屋根の復元の環境も要らない）。`out/panos.pkl` などの写真の一覧は `fetch_pano_meta*.py` で取り直す
4. 街の本番は `MAINN=3 tools/run25.sh`（中心から半径 2560 m。途中から続けられる）、外がわは `RASTREE=1 GNH=2048 NOPOSE=1 python3 pipeline/vite.py 4 out/game/o5 @<升の一覧>`（1 升 15 秒ほど）

### 大事な発見: 写真の位置のずれ（2026-12-29）

- GoPro（Max・osm）の写真は、そのままの位置では真ん中の値で 0.2 m、4 枚に 1 枚は 0.5 m 以上ずれていた。半径 700 m より外の 342 升のうち 204 升には、正確な撮影車（Mosaic X）の写真が 1 枚もないので、外がわほど壁の絵・白線がにじむ・二重になる、の元になっていた。
- `poses_net.py` で、建物の輪かく（空の線）と、写真どうしのつながり（同じ点が写っている所、約 3 万組）を**全部まとめて**解き直した。測量の点群だけで分かる柱を使った試験（`tools/poleacc.py`）で、誤差の中央値 0.19 → 0.10〜0.13 m（撮影車と同じくらい）。
- 使える写真は 1,000 枚ほど増え、信用できない 600 枚を外した。結果は `out/pose/final.json`（前の物は `final_prenet.json`）。写真ごとの確かさ（`s`・`d2`）を `facades.poses()` の重みに使う。
- **注意: `poses_net.py` をもう一度動かすときは、先に `final_prenet.json` を `final.json` に戻す**（空の線の候補が、前の位置からのずれで書いてあるため）。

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

### 計算を動かすときの注意

- 使われない時間が 5〜6 分続くとコンテナが止まり、**裏の計算は全部消える**（ファイルは残る）。計算は会話が動いている間しか進まないので、長い計算の間は `sleep` で待つ。
- 本番の順番: `ghosts.py` → `exist.py`（箱や建物がいまもあるか）→ `run_cells.py main`（全体の `civrail.py` → 輪ごとに、塀 `fences.py`・`fenveto.py`・柵 `rails.py`・もう無い塀 `fengone.py`・柱 `poles.py`・信号機 `signals.py`・壁の灯 `lanterns.py`・標識さがし `signdet.py`・標識 `signs.py`・縁石 `kerbs.py`・車止め `posts.py`・小物さがし `things.py`・花壇と若い木 `beds.py` → 升目ごとに `ground` → `props` → `facades_run` → `pack`）。
- 使えるメモリは全部で 14.3 GB。自分の試しは `tools/memwait.py <GB>` で空きを待ってから、1 つずつ動かす。
- コードを直したら、古い結果を手で消す: 縁石 → `out/kerb/*_v.json`・`out/gnd/*_k.png`・`*_m.png`、小物 → `out/prop/X_Y.json` と書き出したファイル、標識 → `out/sign/X_Y.pkl`。
- 撮り比べ: `tools/mkview.sh`（見るフォルダを作る）→ `tools/serve.py`（127.0.0.1:8765）→ `node tools/cam.js 'data=/v&fov=46.7&far=500&life=0' 960x540 $(cat shots/k1.args)` → `tools/classcmp.py cmp k1`。

### 専用の環境の作り方（新しいコンテナで必要なとき）

- pip: `pyproj pillow numpy laspy lazrs scipy shapely opencv-python-headless numba embreex mapbox_earcut onnx onnxruntime zstandard PyMaxflow`
- 速い認識（なくても動く）: `pip install --target $WORK/models/ovlib openvino`。`fastnet.py` が、CPU に AMX があれば使う
- 物を見つけるモデルは `yoloe_model.py`・`obb_model.py`・`thingnet.py` が作り方を持つ（どれも計算の時だけ使い、配らない）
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
