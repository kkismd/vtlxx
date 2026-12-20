# 明示幅の条件：構造案（未実装・未採用）

固定C2を `baseline.py` が展開する `C2/tree/crates/vtlxx/6502/` を参照。リンク先のmain版だけでなく、既存4パッチ適用後の `frontend/basic.s`・`compiler/{emitter,arena,owner}.s` と `runtime/{state,arithmetic}.s` を照合した。

## 先頭の幅で確定する

1. 通常statementの `@conditional` は現状、深さ16制限と空条件を確認し、`~`なら `take; lda #1; jsr operand`、他は `lda #0; jsr operand`。後者は `value`を発行してからoperatorの逐次ループへ進む。先頭がA..Zの場合だけ、**発行前に**Cell番号を保持して `take; peek` を1度実行する案。現 `value` 内の `@whole_reg / @high_reg` 判定と同じ隣接性を使う。transport errorを構文ミスに変えない。L/Hがなければそのtokenを消費せず、既読Cell番号で `cc_load_reg` を1度だけ呼んで `operand` の既存「値あり」operatorループに合流。再度先頭を読み直したり二重pushしない。括弧開始 `%=(AL+BL)>256`、裸Cell開始、既存 `%=~` は旧経路のまま。
2. 隣接L/Hを読んだらselector専用経路から戻らない。lhsは0..25とlow/highの組。条件終端なら非zero。比較だけ認め、 `== != < <= > >=` の複合文字消費を `operator` の `@double/@optional_equal` と共有可能な読取り部として分ける。従来のoperatorはhelperアドレスを返すが、ここでは解決済み6種tagを返しJSRは生成しない。rhsは#977の `byte_storage_operand` と同じselectorまたは `byte_immediate`（`byte_number` で既存数値名解決、上位0必須）。`byte_cell` は最初の文字から読むため、既読lhsにそのまま再適用せずselector部分の処理を分離。rhsの必須入力・末尾の `peek/statement_end` まで成功する前に部分発行しない。
3. 例：`%=AL [ ... ]`、`%=ZH<=.MAX [ ... ]`（.MAX=255）は候補。専用経路での `AL+BL`、`AL>A`、`AL>256`、`AL<BL<CL`、余剰comma/不完全なoperatorは拒否、fallbackなし。従来受理したselector先頭の一般式もこの案では拒否し得る。括弧開始なら従来式として評価する。値を生成する `~=AL>BL`、固定8bit、既存のラベル・loopの言語仕様は対象外。S3以外の既存利用コード全体の移行負担は不明。
4. frontendはlhsの解決済みindex/plane、比較tagまたは単独tag、rhsの即値/selectorとその値だけをemitterへ渡す。例：新入口はA=tag、X=lhsのbyte offset、`cc_byte_operand`=rhs index,plane または byte,$ff。単独はrhs無参照。ソーステキストやlookaheadをemitterへ渡さない。lhsとtagはrhs解析中に生存し、`byte_operation` 等のscratchが再利用可能かとfatal経路を実装前に確認。stackを無制限に使う解決案ではない。`byte_mode` は既存の輸送エラー分類にも関係し、通常式へ復帰時のモードを壊してはならない。
5. emitterは入口値を保存、`owner_require_active`、テンプレート**全体**7/9 Bの `cc_reserve` 一回、`cc_write_byte_raw`。対象byteのZP addressは `rt_regs+2*index+plane`。絶対JMPの**低位operand**を返す（先頭から単独+5、比較+7。旧 `cc_jz_placeholder` の+6を流用しない）。`cc_track_patch` に登録してA/Xで返し、`@condition_ready` の発行後と同じstructured frameに格納。if/elseは既存 `required_block/cc_jump_placeholder/cc_patch_here` の二段patchを再利用。偽はabsolute JMPなので遠い偽ブロックでも届く。真の相対branchは直後のJMP 3 byteだけを飛ばす。ループ内なら毎回selectorを読み直し、文を越えてA/X/Y/flagsを保存する必要なし。通常 `*=` の条件まで専用dispatchの対象に拡張しない。
6. `cc_reserve` は容量不足ならcursor変更前にfatal。patch登録失敗は予約失敗と異なり書込済みの可能性があるが成功扱い・公開しない。`cc_track_patch` 上限49、`cc_patch` のfrozen範囲・pending照合は維持。`cc_complete_owner` の未解決fixup/pending/末尾RTS確認後にだけ `cc_publish`。構文／輸送／arena異常は既存 `compile_abort / session_abort / session_backend_error` の区別を保ち、失敗ownerのJMPを実行させない。後続実装時は一括予約境界6/7・8/9 B、patch対象とowner外、else/長距離/再評価、上位byteとsource終端／異常を実際にテストする。今回、未実装のcompilerについて成功を主張しない。

## 候補の命令列（静的費用）

真はBxxで `body`、偽は `JMP false_target`。operandは既存byte register（ZP）かu8即値（右辺のみ）。条件成立のAレジスタ保存は要らない。両operandは純粋なCell byte・定数に限り、逆順のloadも副作用がない。

|条件|JMP直前の命令列|
|---|---|
|lhs 非zero|`LDA lhs; BNE body`|
|lhs == rhs / !=|`LDA lhs; CMP rhs; BEQ / BNE body`|
|lhs < rhs / >=|`LDA lhs; CMP rhs; BCC / BCS body`|
|lhs > rhs / <=|`LDA rhs; CMP lhs; BCC / BCS body`（順序反転）|

全行末に `JMP false_target` を1個置く。例えば`lhs>255`は `LDA #255; CMP lhs; BCC body` で常に偽、`lhs<=255`はBCSで常に真。256を即値にしたり、255+1を0に折り返したりしない。selector同士で等値ならcarry=1なので逆順の `>` は偽、`<=` は真。

|種類|生成B|真cycles（同一page/taken跨ぎ）|偽cycles|
|---|---:|---:|---:|
|単独|7|6 / 7|8|
|selector・即値（逆順も含む）|9|8 / 9|10|
|selector・selector|9|9 / 10|11|

例：LDA zp=3、CMP #=2、taken=3（page crossing時4）、not taken+absolute JMP=2+3。逆順の即値はLDA #=2、CMP zp=3。同一pageの数値は設計の静的見積。[独立fixture](condition_checks.py)は2個のZP byteを使い、0/127/128/255の全組合せ、単独・即値・selector同士の両経路を独立の整数期待と照合、[sim65で196件](evidence/fragment-check.txt)。CPU命令片の真偽を確認する試験で、VTLXX compilerに新しい生成器を実装・リンクしたのではない。[template表](evidence/templates.csv)は生成バイト／cyclesの理論値で、実ゲーム直接生成の実測ではない。

## stackと互換性

現 `rt_push` は深さ16で書込前に `rt_overflow`、`rt_pop_condition` は空検査してから消費。単純operandの従来経路を[正式C2のCLI](evidence/stack.txt)で確認した。入口14/15/16で `%=AL`（一時1 Cell）は成功／成功／overflow、`%=AL==1`（一時2 Cells）は成功／overflow／overflow。後者は15で第2push、16で第1pushが失敗することはコードに基づく。成功時は全番兵を逆順で回収、失敗時はbody/後続の出力markerなし、既存status 2。失敗直前のprivate scratchやstack内容がAPIで読めるとは主張しない。先頭が既存stackの `%=~` はこの検査とは別。

明示幅を「Cellをstackへ積まない」契約とする案では、非zero・2operandとも満杯でも成立し、旧overflowとの観測可能な違いがある。一般式の透過最適化、値比較、旧仕様の全幅条件までguardを一律に消すものではない。実験限定ADRでまず確定すべき点は、この挙動とselector先頭の一般式拒否の両方。compilerの物理stack guardやowner公開は旧contractを維持。

## 他案との境界

限定遅延自動検出は一般式との後方互換を得やすい反面、先に逐次emitする現 `operand/value/operator` から候補prefixの発行を遅らせ、非該当時に旧順序で再開する責務が増える。完全な文末・stack満杯を判定する前の部分置換は不可。第一候補の確定dispatchなら専用経路の発行前拒否・7/9 B一括予約で済む。別候補の16bit融合はsigned上位比較・operand評価・overflow／例外順を保つ。比較＋popの実測を設計入力にするが、一般式をbyteへ切り詰めたりchooseの値を除去したりしない。compiler CODE/RODATA/ZP/BSS・compile cycles、page配置・branchやNMI位相を含む全体改善は、実験限定ADR後の別実装と同条件対照が必要。
