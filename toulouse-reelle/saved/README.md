# 保存した計算結果

作り直すと時間のかかる物だけを、数値のまま固めてある（**写真は入っていない**）。戻し方は、上の `PROGRESS.md` の「再開のしかた」。

| ファイル | 中身 |
| --- | --- |
| `pose.tar.xz` | 360° 写真の位置と向きの補正結果（`out/pose`。2026-12-29 に全部合わせ直した物）と、いまはもう無い箱の判定（`out/ghosts.json`・`newer.json`） |
| `steps.tar.xz` | （写真の位置を直す前の物）塀・柵・柱・信号機・標識さがし・縁石・車止め・花壇・橋と護岸・架線などの、升目ごとの結果 |
| `buildings_west.tar.xz`・`buildings_east.tar.xz` | 建物の形（半径 5 km、1287 升。Lambert-93 の東西 574000 で分けた） |
| `tools.tar.xz` | 点検と撮り比べの道具、撮る場所の一覧 |
| `essai_toits.tar.xz` | **まだ `pipeline/` に入れていない**試し中の部品（屋根の直し `toits.py`・塔と円屋根 `tours.py` と絵・低い壁 `bas.py`・できた壁の絵の引きつぎ `reprise.py` と、それに合わせた `charts.py`・`facades.py`・`facades_run.py`・`lit.py`・`pack.py`）。作業フォルダで広げると `dev/pipeline/` と `raw/` に入る。塔の絵は中心から 1.5 km 以内の写真から作った物 |

出典: IGN（LiDAR HD・BD TOPO・Parcellaire Express・BD ORTHO）と Toulouse Métropole のデータ（Licence Ouverte 2.0）、Panoramax の写真の位置情報（Toulouse Métropole = Licence Ouverte 2.0、OSM フランスの撮影者 = CC BY-SA 4.0）、© OpenStreetMap contributors（ODbL 1.0。OSM から作った部分は ODbL のまま）。
