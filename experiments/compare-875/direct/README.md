# #989: 明示byte条件の直接生成（C3、実験限定）

対象 [#989](https://github.com/kkismd/vtlxx/issues/989)、契約 [#987](https://github.com/kkismd/vtlxx/issues/987)。固定C2にこの [第5パッチ](compiler.patch) を追加したC3を比較する。既存4パッチは [report.txt](evidence/report.txt) 記載順。本体・固定4パッチ・#988のS4・runtimeは変更しない。実ゲームの速度は#990で測る。

## 解析・生成

通常の `%=` で先頭がCellのときだけ一度消費し、直後のH/Lで専用経路に確定。裸Cellなら従来の全幅loadを一度だけ発行し、既存stack topを使うoperandのoperatorループへ接続する。非Cell、括弧、`%=~`、値比較、`*=`、固定手続きの経路は維持。専用経路は既存のbyte selector（半分の解決部を共用）・名前付き定数／即値の解決を使用し、比較演算子の文字消費は通常のoperatorと共通。先頭にselectorを書いた一般式、右辺裸Cell、範囲外、余剰operandを旧経路へ戻さない。例：`%=AL+BL>256` は拒否、`%=(AL+BL)>256` は16bit式。空白やコメント等でのstatement終端・block openerは既存処理。

lhsは既存 `byte_target`（解決後はbyte offset）、比較tagは `byte_operation`。通常条件内だけ生存し、rhsの `byte_storage_operand` はこの2か所を変更しない。rhsは既存 `cc_byte_operand` に解決。既存の `byte_mode` は数値名解決途中のtransport failureを区別するため一時的に有効にし、正常時は終端検査後に戻す。単独形はrhsを参照しない。構文エラー時はsessionを中止し、一般式に戻らない。

専用emitterはowner有効性を確認、7/9 Bを1回で予約。単独 `LDA zp; BNE +3; JMP abs`、比較は `LDA; CMP; Bxx +3; JMP abs`。unsignedの `>` と `<=` は純粋な2入力の順序を逆にしてBCC/BCSを使用（255+1不要）。JMP opcodeの発行直後にcursorを採るので低位operand（+5/+7）を従来の追跡・構造化patchへ渡す。予約済み列は値stack・Cellを一切変更しない。満杯でも動くのはselector経路のみで、一時pushによる旧overflowを除く意図的非互換。コンパイル中の物理stack guardを無効にしたわけではない。

解析経路には再帰・上限なしのpushを追加しない。先頭を分ける位置・専用parser・共通比較tagに既存の物理stack guardを置く。追加された読取りは既存のtake/peek、rhsは再びguard付き入口へ進む。比較tag取得中の番号はZPに保持（旧operatorのhelperアドレス用PHA対を廃止）。emitterは非再帰で予約と各raw writeを逐次呼び、backend fatalは既存session中止へ。既存の完成・公開・物理guardの仕組みを変えておらず、全環境・割込み位相での物理stack再証明ではない。

## 正式生成と試験

* [生成列220件](evidence/generated.csv): sim65で正式frontend→emitterを通し、名前付きownerのRAMから実opcode・全operand・JMP targetを読んで独立期待とbyte照合。別の非空両枝で実行結果を整数期待に照合。単独4＋即値／selector 192＋名前付き定数24。0/127/128/255、等値、常偽の `>255`、常真の `<=255`、selector同士の逆順、選ばない側のbyteは非ゼロ。#984の手書き断片をcompilerの代用にしていない。
* [境界・回帰](evidence/cases.csv): C2とC3の正式sim65。深さ14/15/16で真／偽の各分岐、全prefixを逆順に読み戻し、両Cellも照合。裸Cellの単独・演算付き・signed比較、括弧escape、値比較、while、固定8bit、長いelseとloop内の再評価を実行。不正・輸送EOFはstatusを区別し、失敗時の本文／続行出力なし。正式raw CLIでも `AH>ZL` で分岐を確認。正式NES cross CLIでは両版の単位ROMを生成し、C3のdriver→ownerと `AH<=255` の実生成列をROM内で照合（この工程ではNES実走はしていない）。
* [arena・ownerプローブ](guards.py) は専用条件入口でcursorを指定位置にし末尾10 Bをpoisonする以外、reserve／write／patch／owner completion・binding・guardをそのまま使う。残6/8 Bは未発行、7/9 Bは列全体と偽targetが正しく発行されてもownerのRTS予約失敗で未公開。追加の10 B例はownerがRTSまで完成し、後続driverの予約失敗でも *先に完成した* ownerだけは公開済み。同じ境界で不正suffixは無書込み。pending=49注入時の登録失敗では列は書込み済みでもfは未公開。結果は [report.txt](evidence/report.txt) のstatus・cursor・pending数・実binding検索・末尾byte列。人工的な容量枯渇でありゲーム実行中の状態ではない。

## 費用

同じ短い入力を両版で正式compile/run。#963の読取り専用sim65 observerを再利用し、生成列の先頭から直後（空のthen／elseなのでどちらもowner RTS直前）までを計時。外側のJSR/RTS・入力・観測は除外、旧helper内部は含む。[測定表](evidence/cycles.csv) のcompile欄は同じ入力全体の `fe_compile_run` 内の `JSR fe_compile_only` 命令直前〜復帰先直前。単一文のコンパイル単価やNESホストの経過時間ではない。標準sim65とobserverのstdoutを照合。

|条件|生成bytes C2→C3|偽cycles C2→C3|真cycles C2→C3（同一page）|代表入力のcompile cycles C2→C3|
|---|---:|---:|---:|---:|
|AH|13→7|127→8|125→6|32,488→32,158|
|AH==128|23→9|356→10|352→8|36,224→35,567|
|AH>ZL|21→9|361→11|363→9|34,807→34,099|

C2は一時1／2 Cell、C3の同区間は0。C3の即値比較は別途、本物の生成列を未呼出しのpadding ownerで配置してpageを跨ぐtaken branchを実測（$34FE→$3501、真9、偽10 cycles）。単独・selector比較のtaken page crossingが同一pageより1 cycle増えるのは6502の静的予測で、この配置試験の実測ではない。

[正式リンク](evidence/segments.csv)：native CODE 8,795→9,108 B（+313）、RODATA 50→62 B（+12）、ZP108・BSS29,323 Bは不変。NES host CODE 7,255→7,568 B、RODATA 40→52 B、BSS4,227 B不変。NES target CODE1,659・RODATA10・BSS527 B、ZP108、arena予約24,576 Bは不変。既存scratchを使い予約RAM追加なし。RODATA増分は比較表・branch opcode表の追加と、通常operator表から比較2件の重複を除いた差。#955を含まず、ゲーム生成量・速度・60 Hz・実機・Windows・全割込み位相・正式採否は未確認。

## 再現と次工程

repo root、git履歴（固定commitを含む）、Python 3.12、Rust/Cargo 1.100.1、cc65 upstream V2.19 (5552824)。CC65_HOMEはビルド済みcc65ソースcheckout、binをPATHへ。新しい出力先を指定する。

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/compare-875/direct/verify_direct.py /tmp/vtlxx-989-new
diff -ru experiments/compare-875/direct/evidence /tmp/vtlxx-989-new/evidence
```

#990は [#988のS4供給入口](../s4/README.md)をそのまま使用。C2→C3はこのディレクトリの `compiler.patch` のみをC2へ `git apply` する。実験のIDは [report.txt](evidence/report.txt) のパッチ・正式sim65／raw・NES cross画像・ROMのSHAで照合できる。#874用メモ：#963の時間窓・#974の正式link・#988のstack prefix検査を再利用した。初期検証入力の小文字hex・受理されない1文字の定数名、容量probeがscratch初期化時にAのselectorを消す問題を検証側で修正した。工数・手戻り時間は未計測。
