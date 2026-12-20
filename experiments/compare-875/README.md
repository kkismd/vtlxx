# #984　通常条件の比較・分岐費用（調査、製品変更なし）

**現在のS3は、ソースを変えずに明示byte条件へ移せる箇所が0。** ただし、値域と呼出し先を確認した42箇所（比較35、単独真偽7）は、既存Cellの低位を明示するだけで候補になる。同じ5体2弾でこれらを通常76回・ピーク106回評価した。推定効果と実測したのは別のものなので、以下で分ける。#983の決定を先取りせず、新コンパイラや新しいゲームROMは作っていない。

## 測ったもの

#970最終 `2850cddc9a15944a40d34659f9684c8d4398090b`。#975の固定C2（#959固定＋通常、#973 read、#974 write の4 patch。#955なし）、S3（SHA-256 `9b1a99cae47de013a0c5abd09d993353541b4ab492ccfe901ce1b3a93f09249e`）、同じ正式CLI、CHR、mapper、mirroring、NMI通知、決定的な右入力128。cost ROM SHA-256 `89be6790b090ac3622001741e9e00b554d145a13684243096c9202be89ba9981` を再生成し、観測の前後で一致。版の[4 patch・compiler](../byte-storage-875/integration/evidence/compiler.txt)と[ROM・実入力](../byte-storage-875/integration/evidence/hashes.txt)を参照。ROMに計測命令は挿入していない。補助ROMは正式生成のバイト列照合にしか使わない。

|排他的CPU cycles|通常（更新2）|4 NPC同時中心（更新1）|
|---|---:|---:|
|比較／真偽のoperand評価（値比較分も含む）|35,399|58,245|
|6種の比較helper（値比較分も含む）|19,558|40,088|
|条件消費 `rt_pop_condition`|9,504|16,092|
|消費後の条件分岐＋必要時のJMP|722|1,258|
|上記以外のゲーム処理|64,489|102,031|
|合計、NMI除外|129,672|217,714|

- 既存oracleが各更新の完了時・公開時の25 Cellとstack、呼出しと同期を検査。初期と2回の更新で弾Xは40/100→42/102→44/104、4 NPC残歩数0→15→14、choose=4→0、tile=22→6、hit=4→4。更新1は実wall 218,194−NMI 480、更新2は129,912−240。`net()`は実NMI入口−7〜RTI＋6を除き、別の固定係数で置き換えない。
- 条件内の比較は通常117／ピーク224回。条件popは176／298回で、うち比較なしのtruthが59／74回。値生成の4比較はchooseがoptionへ渡す引数で **0／16回、比較0／2,670、operand 0／5,920 cycles**（上表の内数）。条件popや融合による節約には含めない。条件内で比較＋popだけを数えると通常19,558+6,318=25,876、ピーク37,418+12,096=49,514 cycles。これは将来の同一source 16bit融合が調べる**旧費用**であり、全額を節約できる見積ではない。単独truth・値として使う比較のABI・signed比較・評価順は独立。
- [各helperの呼出しと費用](evidence/helpers.csv)（`rt_le`はS3に該当なし）。各比較には外側のJSR〜復帰を一度だけ含み、内部 `compare_cells / rt_need_two / rt_commit_binary` を二重に合算しない。`compare_branches`の旧一部branch集計を呼出し数に使っていない。

### 追試とデータ境界

[inventory.csv](evidence/inventory.csv) のidは固定S3の1始まり行.列。入れ子の4条件も別site。`expr`の通常単独pushを小さな別ownerに正式生成し、同一owner内で全 `JSR rt_pop_condition; BNE +3; JMP target` の順序・直前の式バイト全体・6 helperの全callerを照合。`~`のoperand発行は0 byte。値比較は独立した4つの完全なoperand式で照合。start/compare/pop/yes/no/endは実ROM PC（CSVではcmp、ゼロは該当なし）。endは条件列の連続範囲の終端であり、false実行時の到達先にはnoを使う。全92列の占有コード範囲は非重複。

[観測元ログ](evidence/observations.txt)の `OBS turn site first end operand cmp pop branch result` は外部exec callbackの実測（first/endはNMIを除いた累計時刻）。operandは先頭から最終比較JSR／pop直前、cmpとpopは各JSR〜復帰、branchはpop復帰から実際のtrue/false先の最初の命令直前。value siteは比較復帰で終了。入れ子は前siteを閉じてから子siteを開始し、区間の重複を検査。従ってoperand内の算術・storage readはoperandの内数、chooseの全手続きや#975の上位分類を足さない。`ENTRY turn site helper caller entry_net value` は実helper入口の物理JSR戻りアドレスから確認したcaller・符号付き2入力の独立真偽期待（popでは実際の先頭Cell）。[site別集計](evidence/dynamic.csv)・[合計](evidence/totals.csv) の0回は観測PCを設定してこの2更新では未到達の意味で、他の入力の上限ではない。

**独立の代表検算：** [hitの記録](evidence/counter.txt)は全siteの位置表に依存せず、hitのowner内で実L load・定数5・`rt_push/rt_lt/rt_pop_condition`の識別列から別途位置を特定。実Lの両byte、helper実入口のJSR return、経路先の計時を別runで照合。両更新とも4呼出し×L=3,4,5の12回（成立8・不成立4）。成立は146+166+54+3、不成立は146+168+54+5 cycles。actors/contacts/hit/nearestの4カウンタ合計は通常19（真13）、ピーク22（真15）。sight末尾の別カウンタは証明可能だがこの負荷では早期終了で0回。

## どのsourceを移せるか

固定S3の通常条件88＝単純全Cell比較44＋式付き比較16＋比較なし28。先頭に明示selectorがある比較・単独非zeroとも0。条件の外の値比較4は別表扱い。[全siteの根拠](evidence/eligibility.csv)と[提案差分（未適用）](evidence/proposed.diff)は一対一。合法な本ゲームの初期化・呼出し契約に限る。全Cellの書込みや初期化、callerから渡す値は変えず、条件の読み幅だけを明示する。追加準備0文・新規一時byte 0・生存期間延長なし。主な区別：

- actor/contactsのK、hit/nearest/sightのLは全Cellを1/2で初期化し下位を1ずつ更新、比較値3..5等。callを跨ぐKは全calleeのMayWrite外。sightの座標はゼロ拡張readの後に全幅で代入し、途中にcallなし。optionのRは比較出力0/1を全幅で受け、加算後でも3以下。Oは全幅0で初期化。他byteを偶然ゼロと仮定しない。
- tileの負値・256境界は4条件すべて維持（V>=224も大きな全幅値を誤受理できない）。nearestのsigned差と最大512の距離も保持。hit/overlapの `P+8` 等は255を越えうる。一方hit入口の点自体は直前のtile成功でX=0..255/Y=0..223、敵の左上はゼロ拡張なので、加算なしの `A>=P` 等とは別。chooseのsigned midpointは分岐融合対象でなく値計算。
- REMは全Cell loadで受け取るので `H==0` 2箇所は今回のソース契約だけではbyte化しない。storage/mask・算術・`%=~` を強制的に一時byteへ落とす案も不採用。後者のための新規退避やclobber許可はなく、費用ゼロと扱って見積に混ぜない。

**42箇所だけのモデル。** 現行の当該列は通常24,918／ピーク37,520 cycles。候補列の同じ真偽なら通常669／ピーク973 cycles（同一page）。taken分岐がすべてpage境界でも追加は最大37／50。したがって列内の差は通常24,212〜24,249、ピーク36,497〜36,547 cyclesの**静的見積**。4カウンタだけなら現行7,035／8,146、候補164／190＋taken時0..13／0..15。コンパイラ変更・ゲームへの適用・ROM再配置・新NMI位相は測っておらず、これを実ゲーム短縮率と呼ばない。確定dispatchの直接条件はstack満杯の失敗を除く契約変更を含む。上位byteゼロだけで全観測状態が無条件に等価とは言わない。

## frontend構造と費用

[設計候補・境界試験](design.md)。推奨順は、(1) #983で明示幅の互換性・満杯契約について実験限定ADRを判断、(2) 合意後だけsource-only対照と直接生成を別工程にする、(3) 同じ正式ROM生成経路・独立oracleで実際の全体差を測る。Bの16bit融合は、signed/式付き・全Cellを残した箇所を含む**別**の同一source対照。#958や#955と混ぜない。今回、正式採否・高速化compiler・新しい実験系列は作らない。

## 再現

repo root。Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19（5552824）、Mesen Agent v0.1.0 Linux x64。#975と同じ環境変数を設定する。初回はCargo依存取得が必要な場合がある。

```sh
export CC65_HOME=/path/to/cc65 MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PATH="$CC65_HOME/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
python3 experiments/compare-875/conditions.py /tmp/vtlxx-984-new
diff -ru experiments/compare-875/evidence /tmp/vtlxx-984-new/evidence
```

出力には正式CLI・実ROM・link labels・未加工Lua/JSONL・補助fixtureも残る。観測済みゲーム以外の入力や割込み位相、実機・Windows・描画音声、compilerの増減bytes・compile cycles・工数は未計測。#874向け：#975の入力/観測と独立oracleを再利用。supplierの自己参照と古いmodule名との衝突を作業中に修正。Mesenのログ保持上限に合わせ観測を更新ごとにまとめ、元のHANDOFF・EXACT・BEFOREが欠けていないことを照合した。
