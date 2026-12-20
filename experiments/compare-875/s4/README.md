# #988: 明示byte条件へ移したS4（ソースのみ）

[Tracker #986](https://github.com/kkismd/vtlxx/issues/986) の最初の対照。#985の提案を条件の読幅にだけ適用した。固定ゲームとその有効な入力に対し、**既存C2でS3とS4を実行し、それぞれ同じ独立期待値を満たす**。新コンパイラ・専用branch・速度改善の実証ではない。

## 保存入力と適用範囲

* 基点は `00b9f802794fa2d2a1528685d649c9bdd57aab26`。[S3](../../byte-storage-875/s3/evidence/S3.vtl) 9,266 B → [S4](evidence/S4.vtl) 9,319 B。増加53 Bはselectorの文字で、命令サイズではない。S3は前段の生成関数とも一致。
* [固定差分](../evidence/proposed.diff) = S3→S4 の全差分。[eligibility.csv](../evidence/eligibility.csv) の `source_class=proposed` と [inventory.csv](../evidence/inventory.csv) の同じ `id`（S3の1始まり行・列、列は `%` の位置）を対応付けた。42箇所（比較35・単独真偽7）で、同一行内の入れ子を別々に検証。対象owner・式の一致と変換後の完全な差分を検査するので、同数でも違う場所への変更や、全幅の初期化や出力への余計な変更は通らない。setup・呼出し・評価順・全幅書込みは不変、追加の準備文、一時byte、退避は0。
* 各siteの根拠は同じeligibility.csvの `basis`。たとえばactorsのKは全幅で1を代入し、actorとその呼出し先はKを書かず、下位のみを加算して2..5でテストする。hitのA/Bはtile通過後の点、P/Qはzero-extendした位置。A>=PとB>=Qは移せるが、同一行のP+8/Q+8との上限判定は16bitのまま。optionのRは全幅0/1に低位だけを加算し、Oは全幅0で初期化され低位だけを更新する。こうした上位byteとcallの根拠はこの固定呼出し関係のもので、任意の引数や単体呼出しへ一般化しない。負座標/256境界、距離512、chooseの値を返すmidpoint比較もそのまま。
* [#984のROM観測](../evidence/dynamic.csv)はS3で通常25箇所76回、ピーク30箇所106回。どちらかで到達した提案は31/42。両方で未到達の11箇所（73.5、197.28、213.5、216.5、224.7、313.33、314.10、315.6、315.15、315.33、318.10）も同じ表の静的根拠を維持した。たとえば未到達のfireのGはtile直後の0/1またはhit直後の2..4/7、sight両軸は格納済みbyteのzero-extend。#988の試験が全42箇所の動的値域を網羅したという意味ではない。

## 正式sim65での再現

リポジトリroot、Python 3.12.16、cc65 upstream V2.19 (Git 5552824)。ca65/ld65/sim65をPATHに置き、ld65からsim6502.libを参照できること。git archiveで既存固定commitを展開するため履歴を含むcheckoutを使う。出力先は未作成のものにする。

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/compare-875/s4/verify_s4.py /tmp/vtlxx-988-new
diff -ru experiments/compare-875/s4/evidence /tmp/vtlxx-988-new/evidence
```

[report.txt](evidence/report.txt) にC2固定元、順序付き4パッチ・正式sim65 CLI画像・S3/S4のSHAを記録。正式frontend/runtimeを一度だけ組み立て、両入力で同じ画像を使用。[未変更の#946 oracle](../../maze-game-872/game/verify.py) に渡すゲーム本体だけを入れ替え、同じS3のケース別setupで、各14ケース22更新の25 Cellとstack（深さ2、番兵4660、深さ1）を照合した。合成死亡優先は両版ともphase=2/event=16。[cases.tsv](evidence/cases.tsv) はケース別の入力・共通末尾・独立期待値照合後のstdoutの識別情報。実行時の全入力とstdoutは出力先のS3/とS4/に残る。C2/S3とC2/S4の相互一致のみを根拠にしていない。

旧条件の一時pushは残る。C2の比較DL==0は入口深さ14で成功／15,16で失敗、単独SLは14,15で成功／16で失敗。各成功時は全prefixを逆順に回収し、失敗時は本文・継続のmarkerが出ない。S4移行を専用生成やstack満杯対応と誤認しないための対照である。

## 次工程への入口

`game_s4.game()` は保存したS4本体を返す。正式sim65ではS3と同じ `game_s3.setup(*initial)` とoracleの末尾を連結する。NES入力が必要な後工程では既存 `game_s3.nes_source(key, physical, late)` の先頭がS3本体と完全一致することを確かめ、その先頭だけを保存S4と交換する。ゲーム外のshell・setup・刺激・観測は変えない。ここでNESビルド・統合速度・60 Hz・実機・Windows・正式採用は評価していない。
