# AInoSeiseibutsu

AI と一緒に作ったものの置き場。

| プロジェクト | 内容 |
| --- | --- |
| [toulouse-a-velo](toulouse-a-velo/) | 実在のトゥールーズの街を OpenStreetMap と IGN のデータから 3D で再現した、ブラウザで遊べるサイクリングゲーム（three.js）。朝・午後・夕暮れ・夜の時間帯、歩く人・ハト・ほかの自転車乗り・トラム、スミレ集め、4 コースのタイムアタック |
| [Toulouse en métro](toulouse-a-velo/README.md#toulouse-en-métro--トゥールーズメトロ散歩) | 同じ街で、トゥールーズのメトロ（VAL。A 線・B 線の全 37 駅、本物の線形と高架橋・高架の駅）に乗り、車内・ホーム・改札・通路を歩いて地上へ出て、駅のまわり 100 m を散歩するゲーム（一人称 ⇄ 三人称。`toulouse-a-velo/metro.html`） |
| [toulouse-reelle](toulouse-reelle/) | 上のサイクリングゲームとは別に、一から作り直した新しい版「Toulouse réelle」。IGN の点群（LiDAR HD）と 5 cm 航空写真、市の公開データ、Panoramax の 360° 写真から、建物の壁・屋根・地面・標高・木・街灯・標識を本物の位置に置いた 3D の街を自転車で走る（three.js）。知り合いと共有する半径 2.5 km 版と、自分用の半径 5 km 版。街のデータは大きいのでリポジトリには入れず、作り方とコードを置いてある（[進捗メモ](toulouse-reelle/PROGRESS.md)） |
