# 保存した計算結果

作り直すと時間のかかる物だけを、数値のまま固めてある（**写真は入っていない**）。戻し方は、上の `PROGRESS.md` の「再開のしかた」。

| ファイル | 中身 |
| --- | --- |
| `pose.tar.xz` | 360° 写真の位置と向きの補正結果（`out/pose`。2026-12-29 に全部合わせ直した物）と、いまはもう無い箱の判定（`out/ghosts.json`・`newer.json`） |
| `steps.tar.xz` | （2026-12-30 に入れ直した。半径 2.5 km の全部の升）塀・柵・柱・信号機・標識さがし・縁石・車止め・花壇・橋と護岸・架線などの、升目ごとの結果 |
| `buildings_west.tar.xz`・`buildings_east.tar.xz` | 建物の形（半径 5 km、1287 升。Lambert-93 の東西 574000 で分けた） |
| `tools.tar.xz` | 点検・撮り比べ・公開用の道具 |

出典: IGN（LiDAR HD・BD TOPO・Parcellaire Express・BD ORTHO）と Toulouse Métropole のデータ（Licence Ouverte 2.0）、Panoramax の写真の位置情報（Toulouse Métropole = Licence Ouverte 2.0、OSM フランスの撮影者 = CC BY-SA 4.0）、© OpenStreetMap contributors（ODbL 1.0。OSM から作った部分は ODbL のまま）。
