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

作業データは git に入れない（`$TLS_WORK`、既定はセッションの scratchpad）。消えていたら上から順に取り直す。

1. `common.py` … 座標・写真の投影・取得の共通関数
2. `fetch_vectors.py ign|city|osm` … ベクタデータ
3. （これから）LiDAR のラスタ化 → 建物 → 写真の姿勢補正 → 壁の写真 → 地面 → 木・小物 → タイル書き出し

## 状態

- [x] 1 時間ごとの自動再開
- [x] ネットワークの許可（panoramax.ign.fr / api.panoramax.xyz / panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net / data.toulouse-metropole.fr / panoramax.openstreetmap.fr）
- [x] LiDAR 109 タイル（17 GB）・写真の一覧・BD TOPO・都市の公開データの取得
- [ ] ほかは未着手
