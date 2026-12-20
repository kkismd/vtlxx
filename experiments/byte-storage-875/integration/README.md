# #975 最小byte storage転送を迷路ゲーム全体で測る

**#959からの追加削減は通常7,865 cycles（5.72%）、4 NPC同時中心で9,102 cycles（4.01%）**。5体2弾の同じ更新を正式NES ROMで測った。通常でも129,672 cyclesあり、NTSCの1フレームには入らない。記述の移行とcompiler変更を合わせた結果であり、構文の正式採用や製品変更ではない。

|方式|区間中（通常）|4 NPC中心（ピーク）|位置づけ|
|---|---:|---:|---|
|C1/S1|137,537|226,816|#959再測定。#964の両実測値・代表ROM SHAと一致|
|C2/S2|129,700|217,790|strictな転送＋定数もレジスタに準備（負荷対照）|
|C2/S3|129,672|217,714|#977の定数operandを使う候補。C2/S2との差は28／76|
|C0/S1 → C0/S3|145,538 → 146,927|242,744 → 244,025|旧compiler・旧shell内のsourceだけの対照。むしろ1,389／1,281増|

- C2/S3の予算超過は通常99,892／ピーク187,934 cycles（約4.35／7.31フレーム分）。VBlank約2,273 cyclesは将来の描画転送期限で別物。#940の146,469／244,954からの**累積**は16,797／27,240減であって、#975単独の効果ではない。#955は混ぜていない。
- 固定基準 `55d4d2fd33899dec17727fcec0f18bfa318d8b70` を隔離し、C1は#959 fixed→ordinary、C2はさらに#973 read→#974 writeだけを適用した。各treeの正式CLIをbuild。S1/S2/S3を既存supplierで再生成し保存SHAと照合。主比較は同じ固定8bit入力shell。S3は#978の `game/setup/nes_source` を使う。[パッチ・compiler SHA](evidence/compiler.txt)、[実入力とROM SHA](evidence/hashes.txt)。
- C1/S3は新read、C2/S1は旧式の部分writeのため測定不能。実ゲーム定義＋出力文、短い識別入力ともにfrontend status 2（CLI 130）、stdoutなし。C0/S3は旧意味論で同一sourceの状態が合うが、C2直接命令の動作を示すものではない。[拒否例とC0のsource対照](evidence/controls.txt)。

## 独立の期待値で確認した経路

#946の正式sim65（14ケース22更新の全25 Cell、stack深さ2・番兵4660・深さ1、合成死亡優先2/16）を全5比較で通した。C1/S1・C2/S3はそれぞれ18回の正式NES（14ケース＋boot実pad＋load cost/pad/late）。C2/S2とC0の2対照はcostのみ。Mesen AgentでRESET→driver、実NMI/RTIとPC/SP/A/X/Y/statusの復帰、終了・公開時の全Cellとstack、実padのstrobe 1→0と8 readsを既存oracleで確認。[sim65出力](evidence/sim.txt)・[NES実行ログ](evidence/trace.txt)。

決定的右128の更新1はピーク、更新2は通常。弾X=40/100→42/102→44/104、5体2弾active、4 NPC残歩数0→15→14、choose=4→0、tile=22→6、hit=4。比較lateは両版とも物理padでなく決定的入力、`physical=False,late=True`。#978のlate組立SHA（物理pad）を転用していない。C2/S3で更新完了後9／10 NMIをまたいでも途中公開・追いつき更新はなく、clear後の新規通知1回で引渡し。これは同期手順の確認で、画面保持・固定遅延フレーム数の保証ではない。

## 本体の排他的な内訳

決定的cost ROM。各ROMの実link、vector、driverの生成JSRから手続きとcall PCを得た。`JSR game` 直前から復帰先命令の直前まで、各NMIの入口−7からRTI＋6までを測って差し引く。入力採取・引数push・初期化・通知待ち・観測は本体に含めない。候補の通常は129,912−240（4 NMI）、ピークは218,194−480（8 NMI）。実padのsampleは両版193 cycles（caller JSR除外）。

|区分|C1/S1 通常 / ピーク|C2/S3 通常 / ピーク|
|---|---:|---:|
|player|14,740 / 14,740|14,030 / 14,030|
|actors|38,404 / 127,683|33,079 / 121,121|
|sight|4,757 / 4,757|4,753 / 4,753|
|shots|56,408 / 56,408|54,598 / 54,598|
|contacts|21,343 / 21,343|21,327 / 21,327|
|game残差|1,885 / 1,885|1,885 / 1,885|

chooseはactorsの内数（ピーク72,141→72,071、通常0）。[各版・実pad・遅延も含む内訳と待ち時間](evidence/timing.csv)。[各ROMのアドレス](evidence/addresses.json)。

## どの転送・準備が費用に効いたか

[1文ごとの実PC・機械語・動的回数・NMIを除いた実cycles](evidence/sites.csv)。「site」は#972のS1行・列。通常read2文＋旧write45文の47箇所。fireの一文に含まれるstorage readとwriteは一箇所として追い、移行版では重ならない準備・read・write文に分けた。別ROMで正式compilerから得た文列を実ゲームの該当ownerに限定して対応付け、同一列の箇所数・順序、全文列＝各文の連結、非重複を検査した。開始PCから直後の命令まで観測。3比較で該当箇所の実行回数が一致。0は対応PCを設定し2更新で通らなかったことを意味し、他入力での頻度は未計測。

- 通常は47箇所のうち7箇所を延べ19回、ピークは9箇所を25回。対象列の総費用（準備込み）は通常8,125→357、ピーク9,313→399。C2/S3で残る添字準備は通常／ピークとも16回・160 cycles（内数）。C2/S2は通常19回175・ピーク25回205。restartの28転送や別のケース初期化の削減をこの実行回数・本体費用に加えていない。
- 例：actorで旧 `@L=.POSX+K,A` は4回1,852 cycles。新 `WL=KL+1` が4回40、`@L=WL,AL` が4回44、合計84。通常・ピークともこのsiteで1,768減。[#973](../read/) の単位readは固定7／動的10–11、[#974](../write/) の単位writeは4形式6/7/10/11 cycles。これは校正済みsim65での**単位実測**。旧ゲームには16bit式の評価も含まれるので、代表単位×回数をゲームの実測値とみなさない。
- [実ROM比較](evidence/comparison.csv)：対象列内の削減は通常7,768／ピーク8,914、対象列外は97／188。後者を転送に足さない。[同一比較helper内の観測分岐](evidence/branches.csv)では、taken時のpage追加が通常5→0／ピーク24→0（C1→C2）。この3 helperだけで全配置差を説明できない。C2のstorage planesは実アドレス$0300/$0400のためbyte添字ではpageを跨がない。別のraw配置での動的readの+1を転記していない。

## 容量、記述負担、採否材料

|項目|C1/S1|C2/S2|C2/S3|
|---|---:|---:|---:|
|ゲーム21手続き生成bytes（RTS含む）|6,239|5,770|5,424|
|arena使用 / 予約bytes|8,032 / 24,576|7,227 / 24,576|6,601 / 24,576|
|通常sim65のload入力全体のcompile cycles|7,294,534|7,599,088|7,054,372|
|代表costの値stackピーク|8|8|8|
|物理SP最小（通常 / ピーク）|E7 / E5|E3 / DF|E3 / E0|

[資源の内訳](evidence/resources.txt)：3版とも表480 B、shell 191 B（sample 134）、driver 88 Bを別計上。const準備をなくすことだけでもS2→S3のゲーム生成量は346 B、arena使用量は626 B減。compileは正式sim65の各版のload入力（定義＋setup＋更新と照合用出力）全体について、読取り専用observerで `fe_compile_run: JSR fe_compile_only` 直前→復帰先までを実測。標準実行とstdout一致。S3はC1/S1より240,162 cycles少ないが、入力自体の長さも異なる。文単価・NES host壁時計ではない。#946の非入れ子NMI・IRQ/DMCなしの保守的36 Bは静的背景で、観測SPは全割込み位相の証明ではない。

[正式link map](evidence/maps.txt)：native CODEは8,510→8,795 B（+285）、RODATA 50・ZP 108・BSS 29,323据置。NES HOST_CODE 6,940→7,255 B（+315）、TARGET_CODE 1,689→1,659 B（旧専用helperを除き−30）。host/target RODATA 40/10、BSS 4,227/527、共通ZP 108 Bは増加なし。新規常駐コード、生成量、物理RAM、ソースを同じ尺度として合算しない。

S1/S2/S3本体は9,368/9,686/9,266 ASCII bytes。S2→S3で39箇所の定数準備69文を除いたが、定数化できない添字・値（例：fireのstorage間コピー）には2一時byteがまだ必要。初期化の準備低減とゲーム全体のピークを区別する。旧部分writeの一般式・stack契約はそのまま使えず、全Cellの高位や他方のbyte・生存中の値を保つ移行が必要。**#969/#875への判断材料:** ゲームの記述量と生成量・実行費用は下がる一方、compiler CODE増、旧構文の非互換、残る移行負担とフレーム予算超過がある。#958の固定制御構文や#955の算術最適化との相乗効果は評価していない。#862について描画・音声なしの更新工程だけで、完成ゲーム・60 Hz実現・正式採用・mainへの統合を意味しない。

## 再現

Python 3.12.16、Rust/Cargo 1.100.1、cc65 V2.19（Git 5552824／表示V2.18）、固定Mesen Agent v0.1.0。未作成の出力先で（repo root）:

```sh
export CC65_HOME=/path/to/built/cc65
export MESEN_AGENT=/path/to/release/mesen-agent
export MESEN_ARCHIVE=/path/to/original/release.tar.gz
export PATH="$CC65_HOME/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
p=experiments/byte-storage-875/integration
python3 "$p/measure_game.py" /tmp/vtlxx-975-new
diff -ru "$p/evidence" /tmp/vtlxx-975-new/evidence
```

reproducerは配布archiveの固定SHAに加え、呼ぶ実行ファイルとMesenCore.soを照合する。出力先に正式CLI、リンクmap/labels、各ROM・入力・Lua・JSONL、生成テンプレート、compile観測を残す。#874向け：#946と#964の独立oracle・観測器、#972/#978のsource供給と棚卸しを再利用。#978のlate入力が#964の条件と異なることを着手前に検出して両版で新たに組み立て、保存SHAを使い回さなかった。実工数は未計測。実機・Windows・全入力／割込み位相・描画音声は未検証。
