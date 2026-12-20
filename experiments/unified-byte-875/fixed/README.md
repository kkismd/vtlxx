# #962 固定8bit手続き：上下byteの部分代入（実験限定）

親 #959、契約 #960、基準 #961 / PR #965 の `68511b7e8fb331976fc3cfb5ffbe4ece426ed95a`。C0 はこのコミットの正式処理系、C1 は同じ tree の frontend/basic.s と compiler/emitter.s に compiler.patch を適用したもの。製品・通常構文・#955・#961 の S0/S1 の変更ではない。

## 結果

|対象と測定境界|C0|C1|
|---|---:|---:|
|固定 Cell STORE だけ（正式 native の実生成バイト / 命令表から算出した cycles）|6 B / 8 cy|2 B / 3 cy|
|#940 sample 全体（NES ROM 実バイト、RTS 込み）|190 B|134 B|
|sample の実行（Mesen、入口から RTS 完了まで、caller JSR を除く）|263 cy|193 cy|
|正式 native リンク CODE|8,533 B|8,524 B|
|NES cross HOST_CODE / TARGET_CODE|6,945 / 1,707 B|6,936 / 1,707 B|

旧 `STA zp; LDX #0; STX zp` → `STA zp`。単位には seed の `LDA #$56` (2 B/2 cy)、JSR/RTS (各 3 B/6 cy、1 B/6 cy) を含めない。生成時ではなく**実行時 X** を上書きする命令が消え、A もそのまま。wait の別テンプレートの TAX/TXA は変更していない。旧 sample の15 STOREを部分化し、最初に `PH=0` (4 B/5 cy) を1回加えたので差は -56 B/-70 cy。これは入力採取だけで、ゲーム更新費用ではない。

両リンクの frontend は +52 B、emitter は -61 B、差引 -9 B。RODATA・ZP・BSS は各差 0。native の三者は 50 / 108 / 29,323 B、NES の target RODATA/BSS は 10/527 B で不変。入力/生成アドレスと各モジュール・区間の実 map は evidence/ を参照。

## 責務と互換性

- 固定文だけで `AH/AL … ZH/ZL` を必須にする。frontend は byte_cell で隣接 selector を読んで、宛先 Cell と selector を既存 compile-only byte_target/byte_target_index に保持。後者は indexed raw 宛先の index と排他的。RHS が別の Cell/selector や raw アドレスを読んでも宛先は変わらない。
- 次工程用の private 入口：byte_rhs は呼出側が入力1バイトを確認した後に A=seed ~ の許否で呼ぶ。式末を検証して戻る。初期化済みかどうかの追跡は固定 body 呼出側に限定。byte_store_half(A=Cell番号,X=selector) は emitter の cc_byte_op(STORE,Cell) へ渡す。opcode・物理アドレス計算・全2B一括予約は emitter。compile時 scratch の新設も runtime/ABI の追加もない。
- 新しい JSR 先の byte_cell/byte_rhs の入口には既存の S>=25 guard。byte_arg→byte_cell、byte_stmt→byte_rhs はその入口ですぐ再検査する。byte_rhs→byte_arg も同じ。byte_store_half はJMPで emitterへ渡し新たなframeはない。guard後の読取・式ループ・emitter は従来と同じ経路で、新たな PHA はない。S=24/25 の比較注入は実Sを変えず、従来の底部sentinelを使う。割込み全位相や実機を証明するものではない。
- C0 shell は元の game/nes.vtl のまま。C1 コピーの sample は scratch A–G を低byteだけで採取し、GL→AL の順に pack。後続通常呼出しが全Cellで渡すのは P だけ。#940 の実ゲームで A/B/C は player の結果 pop・actor/step の入力・sight/hit/overlap の座標取得などで全Cell代入してから使用、D は decide/move/choose 等で設定、E は game 冒頭の新規 edge、F/G は step/shots/contacts 等の代入・戻り値から使用する。早期returnは scratch を結果として渡さない。したがって入力採取時の A–G.high は game の入力ではない。P.high は strobe より前に 0 にして、最後の pack の A/~ を保つ。
- 実際の #940 物理入力版ゲームを compile し、セットアップだけで P=$6D55 を与えた。Mesen の sample入口で poison、$4016 の write 1,0 と read 8回、sample RTS 直前の全Pと CPU A、通常 turn 入口の depth=1 と全16bit引数を観測。C0/C1 各3回で無入力/$0000・A/$0001・Right/$0080。旧high残留、pack逆順、raw再読、pack後の A=0 を区別できる。同期・全ゲーム再測定は #964。

## 再現と証拠

Linux、Cargo 1.100.1、Python 3.12.16、cc65 V2.19 tag (ca65 V2.18 / Git 5552824)、Mesen Agent v0.1.0。ca65/ld65/sim65 と cc65 ライブラリを設定し、MESEN_AGENT を実行ファイルのパスにする。固定baseの Git object が必要。出力先は未作成の directory。

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/unified-byte-875/fixed/verify.py /tmp/vtlxx-962-new
diff experiments/unified-byte-875/fixed/evidence/results.txt /tmp/vtlxx-962-new/results.txt
diff experiments/unified-byte-875/fixed/evidence/segments.txt /tmp/vtlxx-962-new/segments.txt
```

両者とも git archive した独立 tree で cargo build --locked --bin vtlxx6502。native は正式 CLI で compile/run、NES は同じ tree の CLI と元の #946 cross build。ld65 の元の入力を変えず map/labels を取得。native は link label から arena の実生成列を VTLXX 側から読み戻す。出力配下の raw.map / raw.lbl、nes/cross.map / cross.lbl、ROM、ゲームソースと Lua で再確認可能。保存した segments.txt は実 map の module と segment 部分（未使用の export 索引は省略）。

native.py の期待値は compiler から生成しない。$1234→$1256→$AB56→$AB00、Z/隣接Y/別Cell、prefix、左結合 3|4&1、通常の広いRHSと stack-pop、wait の raw $AC を検査。syntax error は status 130 と先行出力なしを確認。C0 で受理する旧 A= は C1 で拒否。

sim-fixtures.patch は上記正式リンク後の一時 test tree 専用。元の失敗owner/物理安全契約を変えず、選択したfixtureの裸左辺を移行する。backend 61/63/64/65 は旧全Cell入口の代わりに部分STOREを対象とし、1B残の失敗は最後の空きも arena 外sentinelも変えず、2B残なら ZH の正しい2Bちょうど、無効Cell/selectorと完成済ownerは拒否。guard fixture は両新規入口を含む。named owner の完成/公開入口を同じ長さの計測用JSRに置き換えたprobeでは、正常時だけ CP と runtime 42、旧裸左辺を途中に含むownerはどれも出ない。#649 の破棄後rollbackは検査しない。既存の arena先着fatal対後続syntax、重複rawアクセス順、indexed LDY、waitのraw論理アクセスも sim65 fixture で確認。個々の結果は results.txt。正式テスト一式の移植、Windows・実機・全入力・通常文の新意味論/性能・ゲーム全体60 Hz・正式採用は対象外。

