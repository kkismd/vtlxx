# #955: 通常16bit二項演算を値stack上で行うとどれだけ減るか

**この固定配置では、加減算1回で80 cycles、AND/OR/XOR 1回で68 cycles減った。** 生成文は変更せず、正式rawとNES targetの常駐CODEがそれぞれ100 B増える。追加RAMなし。#875の後続統合で比較する候補として残し、単体結果だけで製品採用・60 Hz達成とはしない。

## 比較したもの

- 基準main `2514e9f2389db20c8207c06dca3af49133dfa35c`、実験の親は#940完了時点 `32cf35adbca32630ea82fa139eb9e8e8d8265bc0`。実験コードcommit **`96ca9f39ddf2c9900bd773aadf97209ca9dc2354`**（結果資料追加前）。#875 §8 P0・§4 P2-A、#862、#941/#946に対応。
- Aは正式 `runtime/arithmetic.s`、Bは[限定差分](direct.patch)だけを適用した一時コピー。BのコピーのSHA-256は `1e2bd64776d37cab5ae93a10cd69e493856bc44da0bbf5e45a0b3db2c17ae2af`。formal frontend/emitter、state、他のruntime、adapter、sim65ライブラリと入力は同一。scopeはこの実験ディレクトリだけ。
- 通常経路では5入口が同じmacroをそれぞれ展開する。まずdepthを2と比較し、不足なら既存 `rt_underflow`。正常時のCMPはC=1なので、別のSECなしでSBC #2を実行して2倍し、Yを下位slotのoffsetにする。下位/上位Cellのlo同士、hi同士を計算し、下位slotだけに保存。add/subの**演算**前には別にCLC/SECを明示し、loからhiへcarry/borrowを渡す。最後にdepthを1減らしRTS。scratchへのoperand複写、追加のpush/callなし。前提はD=0。bit演算本体と、D=0が必要な索引計算を区別する。
- 16bit ringとstack effect (#135/#137)、物理stack (#520)、error後にprivate状態のrollbackを課さない方針 (#649)、既存byte view (#879/#924) を変更しない。正常時はprefixを保持し、未使用slot、scratch、CPUレジスタ/演算flagsは結果としない。NMIが通常側のruntime scratch・stackに干渉しない既存条件は維持。
- 共有leaf `cell_add/sub/mul` は従来どおり初期化不要・入力とYを保存する別ABIであり、private leaf自体を変更していない。実験linkで3つの機械語列は各A/B完全一致（[A](evidence/sim-A.txt)、[B](evidence/sim-B.txt)）。変更は5入口の実装、同じファイルの局所macroとimportだけ。たとえば `rt_mul` の呼出番地は再配置されるが依然として同じ3つのhelperへ移る。

## 結果を確かめた方法

[独立期待値と実出力](evidence/oracle.csv)。期待値はAから抽出していない。A/B各々で以下を確認した。

- 5入口、深さ2→1の9組。00FF+1=0100、7FFF+1=8000、FFFF+1=0000、0100−1=00FF、0−1=FFFF、8000−1=7FFF。A55A と 3CF0 のAND/OR/XORは2450/BDFA/99AA（16進）。carry/borrow欠落、左右逆転、上位byte未処理を区別できる。
- 深さ3でprefix 1357を保持。深さ16では異なる14個のprefixをすべて照合し、最終15 Cellsの最後がFFFF。全5入口×深さ0/1の10回でstatus 1、正常復帰マーカーなし。正常時はマーカー・全生存Cells・depthを照合。停止後のrollbackは観測していない。
- 既存の `runtime_shared_arithmetic.s`（rt_initなしの混在呼出、出力K）、`runtime_arithmetic.s`（9数値）、`runtime_stack_16.s`（15..0）を改変せずA/Bそれぞれにlink。stdout完全一致、status 0。共有ABIはこれに加え上記の機械語一致で確認。
- 4つの正式生成文とtileの結果はA=256、N=255、A=90、P=42、R=1。各々最終depth=0。PとRはA5A5で初期化、L=2、storage[3]=AB2Aのため「何もしない」「16bit全体を返す」ではP=42にならない。tileの静的表・手続き・呼出は#941 Cの同一sourceで、(20,20)は通路。

## 計測範囲と生データ

#941の `fe_compile_only` と最終chunk取り出し、#928/#941のrun/skipを再利用。専用driverがD=0を設定。生成codeを書き換えず、全比較で同一初期化後、同じ呼出のrunとskipを別プロセスで計測する。結果照合は別のverify実行なので、計測値にassert・印字・初期化は含まれない。各imageで空の生成chunk（RTSだけ）の差を測り直した。

`cycles = (run − skip) − (empty_run − empty_skip)`。今回両imageとも空の差は16 cycles（dispatchの分岐差、JSR invoke、JMP indirect、空RTSを相殺）。単位fixtureは `JSR rt_op; RTS` が呼出対象なので、校正後は**外側のJSRからhelperのRTS完了まで**。生成文は引数準備からstore呼出からの復帰まで。caller末尾RTS自体は除外、tile内部のJSR/RTSは含める。[全run/skipと校正](evidence/cycles.csv)。

|経路|A cycles|B cycles|削減|生成caller bytes (RTS込み)|
|---|---:|---:|---:|---:|
|rt_add / rt_sub（各々）|139|59|80|手書き計測JSR 3 B＋RTS 1 B|
|rt_and / rt_or / rt_xor（各々）|125|57|68|同上|
|A=A+1|359|279|80|21|
|N=N-1|359|279|80|21|
|A=B&255|345|277|68|21|
|P=@L(1+L)|422|342|80|24|
|#941 C: tile=20,20 / R=~|2771|2623|148|23（tile本体別194）|

5生成callerのhex、tile本体hex、各JSRのoffset/解決したcalleeは[generated.csv](evidence/generated.csv)。4文とtileで、同じ生成arenaの全byteを対照した。命令先頭からdecodeしてJSRの2 operand bytesだけをsymbolに置換、opcode・引数・順序・callee・その他すべてのbytesが一致した（静的表データやJMP先も同じ）。これは同一calleeの実装が速くなった効果で、直接emitではない。

sim65の比較用配置ではBSS先頭を両方4000に固定したため、arena=4C24、tile=4E0B、tile caller=4ECD（16進）が両者で同一。ZPはdepth=02、stack=03。Bの正常guard BCSは各入口+4から+9、どれも枝先と次PCが同一page。合法Y最大28でabs,Y読出しのベース03..06にpage crossingなし。rt_orのコード自身はpage境界をまたぐが順次実行であり追加cycleではない。個別配置・linked bytesはsim-A/B.txt。#875予想61/59よりさらに2ずつ少ないのはCMP成功時C=1を索引用SBCに使ったため。別の配置条件を一律保証しない。

## 資源とstack

[正式link map抜粋](evidence/formal-maps.txt)。#928の無改変link.pyで別途raw/NESを自然配置でリンク。**この表に測定driverは含まない**。ここでの「NES」はlink値であって候補ゲームROM実行ではない。

|link / segment (B)|A|B|増減|
|---|---:|---:|---:|
|raw CODE|8529|8629|+100|
|raw RODATA / BSS / ZP|50 / 29323 / 108|同左|0|
|NES TARGET_CODE|1707|1807|+100|
|NES TARGET_RODATA / TARGET_BSS / ZP|10 / 527 / 108|同左|0|
|NES HOST_CODE / HOST_RODATA / HOST_BSS|6945 / 40 / 4227|同左|0|
|NES ARENA（code生成用予約）|24576|24576|0|

2×(35−9)+3×(34−18)=100 B。計測専用simイメージのCODE/RODATA/BSS/ZPは9238/62/29328/136→9338/62/29328/136 B（simライブラリ・driver込み、runtime絶対値ではない）。

stackは生成コードとリンクした命令からの**正常経路の静的計数**（割込みなし。peakを動的採取したとはしない）:

|経路|初期→peak→最終の値stack (Cell)、A=B|計測区間内で追加する最大hardware stack (B)、A→B|
|---|---|---|
|各単位helper|2→2→1（満杯確認は16→16→15）|4→2。外側JSR 2 Bを除いた**入口から**は2→0 B|
|4文|0→2→0|各4→4。rt_pushの外側JSR 2＋一時PHA 2、またはrt_store_reg→rt_need_oneで4|
|tile caller|0→2→0|8→8。tileへのJSR、rt_lt/ge、compare_cells、rt_need_twoの4段|

測定器のinvoke元フレーム、起動/compile階層は上記に含めない。Aのneed_two、cell_add/subは逐次で同時には積まれない。Bは5入口の正常経路がleaf。異常停止後のstack最終値は性能/成否条件でない。

## #875への引渡し

単位差 Δadd=80、Δand=68を#875の**静的経路数**に当てた部分推定。109/118はstorage添字の動的値による加算の静的経路数で、helper traceの実測回数ではない。#946のtile呼出6/22内のaddとANDは独立。tile caller実測差148と内部80+68を二重計上しない。

|#946固定負荷|既知経路の部分削減 (cycles)|#946実測からこれだけを引く|NTSC約29780に対する残余不足|
|---|---:|---:|---:|
|通常|109×80 + 6×(80+68) = **9608** (6.56%)|146469−9608 = 136861|107081|
|4 NPC同時選択ピーク|118×80 + 22×(80+68) = **12696** (5.18%)|244954−12696 = 232258|202478|

未集計のsub/or/xorや他の加算は外挿しない。右2列は候補ROMの実測・全ゲーム予測ではない。測定した局所経路は改善する一方、この部分だけでは1frameに収まらない。追加100 Bの費用は常駐する。既存ABIのまま段階的に比較できるのが利点だが、採用判断は他候補と全体統合実測の後にする。ゲーム側書換え、rt_push改善、直接文生成・比較融合、8bit制御、正式仕様/製品変更は行っていない。全配置/割込み位相、候補ROMの全ゲーム、描画/VBlank、実機・Windowsは未検証。

## 再現

Linux x86-64、Python 3.12.16、cc65 upstream V2.19（ca65/ld65/sim65の自己表示 V2.18 - Git 5552824）、GNU patch 2.8。Pythonの外部packageは使わない。cc65のbinをPATHに入れ、必要ならCC65_HOMEをcfg/libを含む設置先にする。repo rootから未作成の出力dirを1個指定する:

```sh
python3 experiments/normal-speed-875/evaluate.py /tmp/vtlxx-955-check
cd experiments/normal-speed-875/evidence
for f in cycles.csv generated.csv oracle.csv formal-maps.txt; do cmp "$f" "/tmp/vtlxx-955-check/$f" || exit 1; done
cmp sim-A.txt /tmp/vtlxx-955-check/A/layout.txt && cmp sim-B.txt /tmp/vtlxx-955-check/B/layout.txt
```

内部でca65/ld65、正式frontendとsim65 -cを実行し、完全なlisting、label、map、実行像は出力dirに残す。独立した2つの新規出力dirで上記6資料はbyte一致。検証用sim65像のSHA-256: A `04f1efca6073c573f5bdf9484437cef181addfc644552f65725626d99b254077`、B `8e7d864ebddecee345e56dd9c0f100a5a55a92b15d473af37ffbe1c0a10a3fb0`。

#874工程メモ: #941の生成・run/skip、#928の正式link、既存ABI fixtureと既設toolchainを再利用した。当初のca65 macroのトークン比較はlistingで誤展開を発見し完全一致比較に修正。初回probeは入力byteの直後にZがその値を示すと仮定し、空runが異常停止した。明示CMP後に全量を新規dirで再試験した。これらは製品起因の問題ではない。実工数や他環境との比較は測定していない。
