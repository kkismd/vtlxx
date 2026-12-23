# EC07 コンパイル時 CPU stack guard の監査（#424）

## 通常 byte seed の静的列参照（#1093）

`ordinary_byte_seed` の guard 後、名前scanの lookahead と既存の `byte_expect`（最大16 B）は逐次呼出し。外側表のpayload/length転記はleafで、添字の純粋operand読取り時は既存guardへ入る。表情報や添字をCPU stackに保存しない。emitterへtail JMPし、owner検査・実長予約・raw byte出力は逐次である。既存16bit参照の転記もleafのみ。guardの追加・削除はなく、K=24 B / S>=25の条件は不変。

## 通常 storage byte 直接転送（#1092）

通常 byte 代入は statement から `JSR ordinary_byte_seed`（2 B）ですぐ再検査し、従来seedへは `JMP byte_arg`。storage store は `JMP storage_byte_store`。両入口から純粋なoperandを解析する `pure_byte_operand` と整数の `byte_number` は各入口で再検査する。index と value の解析は逐次で同時にframeを保持しない。IFの右operandも同じreaderを使う。区切り読取りは `JSR byte_expect`（2 B）、文字のPHA（1 B）、`JSR byte_require_input → JSR peek`（4 B）に既監査の peek 内最大9 Bを加え16 B。peak時に前のoperand frameは残らない。emitは専用入口からtail JMP、active owner検査、予約、raw byte出力は逐次JSR（RTSを待って次へ）で再帰も一時PHAもない。末尾の通常byte ALU/store・16bit readのguardは維持する。K=24 B / S>=25（対象adapter・割込みなし）は変更不要。以下の過去のstorage部分write記述は#1066/#1092で置換された。


## 通常 IF の先頭 Cell byte 条件（#1091）

statement から先頭英字を消費して selector を判定する間に PHA はなく、peek の最大11 Bは裸 Cell の emit/operand 呼出しと重ならない。専用 byte_condition の guard 後は既存 byte_expect の PHA/reader、または byte_number の入口 guard を使用する。byte_expect → byte_require_input → peek の JSR と一時 PHA を含めて最大16 B（peek は呼出し込み11 B）。右辺解析・statement_end 帰還後に emitter へ tail JMP。owner 検査・reserve・raw write・mark・track は逐次でソース読み取りと重ならず、guard 間 K=24 B / S>=25 の変更なし。IRQ/NMI の退避は従来どおり対象外。


## 通常 Cell の byte 代入（#1090）

`statement` の既存 guard から宛先を判定し、`=` を消費するまでは従来の reader 経路。新しい分岐は PHA を使わず、`JSR byte_arg`（2 B）直後にその入口 guard に達する。seed の帰還後は `JSR byte_operators`（2 B）直後の guard に達する。両 JSR は同時に生存しない。byte reader の transport 判定をこの文内に限定し、帰還後に元へ戻す。以後は固定 byte 文と同じ経路で、前の `byte_arg` の frame は残らない。終端の `statement_end` 帰還後に `cc_byte_op` へ tail JMP し、従来の Cell STORE と同じ予約・emit を行う。追加の再帰、新しい runtime helper、guard 失敗時の push はない。storage の `@H/@L` は通常 operand の経路を維持する。既存 K=24 B / S>=25（監査対象 adapter、割込みなし）の変更は不要。以下の #882/#881 の stack 経由の部分 Write は当時の挙動である。

## 全幅 Cell の直接代入（#1056）

`value` guard 後の全幅 source selector の PHA 1 B は、従来同様 `peek`（呼出し込み11 B）から戻った後、候補判定より前に PLA する。decimal/hex/name の reader も帰還後に判定する。追加の最深経路は value からの tail JMP を除き、直接 emitter → `reserve_assignment` → `owner_require_active` の JSR 3 個（6 B）。reserve は tail JMP、raw write は各呼出しから戻り、いずれも PHA なし。候補判定と終端 byte 比較の JSR 2 個（4 B）はこの 6 B と重ならない。`statement_end` の区切り比較は leaf 1 個で、直前の reader の frame は残らない。guard 到達時の既存 frame や operand の入場 Z に変更はない。

sim6502 同梱 library、割込みなしで既存 value 13 B、guard 間 K=24 B、S>=25、入口外19 Bを維持する。S=24/25 比較 fixture に直接定数・コピー・結果読取りを追加した。NG と通常 backend fatal に新規 push なし。IRQ/NMI の frame と handler の退避量はこの余裕に含めず、実機の新たな安全性・割込原子性は主張しない。

## 通常 frontend の byte selector（#882）

statement guard 後の selector 読取りは `peek` の JSR 2 B とその内側の
最大 9 B で、番号は phase scratch に保持する。group 分岐の operand は
JSR 2 Bで次の guard に到達し、空 group の store は tail JMP する。
value guard 後は番号の PHA 1 B、`peek` の JSR 2 B、内部最大 9 B が
同時に生存し計12 B。PHA を回収してから emitter に tail JMP し、
emitter 内の最大4 Bとは重ならない。通常終了では push は釣り合い、
fatal は既存 session_abort で保存 S に復帰する。guard NG は push なし。
入口外の定数・source 経路に新しい呼出しはない。従来の K=24、S>=25、
入口外19 Bを維持する（同一 adapter/library、割込みなし）。

ca65 sim6502 object の比較で frontend CODE は 4749→4906 B（+157 B）、
RODATA 30 B、ZEROPAGE 3 B、BSS 3103 B は不変。既存 phase scratch の
未使用1 Bを部分 Write の statement 全体で使う。read/write の生成は各5 B。

## 通常 Cell の byte 読書 helper（#881）

以下は #881 時点の監査記録である。当時の入口は通常 frontend からまだ呼ばれなかったため、既存 guard 間経路と
入口外の上界は変わらない。新しい emitter 入口単体では、呼出元の JSR を
除き、検査 helper と `owner_require_active` の同時 JSR が最大 4 B。
その復帰後の reserve/write はそれぞれ JSR 2 B で、PHA はない。fatal は
既存 session 中止で保存済み S に復帰する。その後 #882 で frontend に接続し、
呼出元を含む再監査を上節に記録した。

生成コードの `LDX #offset; JSR helper` は 5 B。runtime helper は呼出元の
JSR を除き、read が `rt_push` 内の PHA 2 B、store が `rt_need_one` の
JSR 2 B を最大で使う。値 stack は read が 1 Cell を追加、store が 1 Cell
を消費する。通常手続きの再入性や NMI との共有は保証しない。
compile の `em_index` は呼出中のみ有効で、runtime の `rt_regs` と同じ
phase scratch を異なる phase で使用する。

ca65 V2.18 の通常 object 比較では emitter CODE 980→1017 B、runtime
CODE は +25 B、合計 +62 B。RODATA、ZEROPAGE、BSS は増減なし。
成功時の命令静的見積りは helper 入口から RTS まで read 60、store 48
cycles、呼出側の LDX/JSR は別に 8 cycles。probe、初期化、観測は含まない。
これらは精密 cycle の保証ではなく、割込みなしの既存条件による見積り。

## 外部固定8bit entry（#812）

外部入口の入力検証と名前照合は leaf で、JSR や push を追加しない。
`cc_publish` の結果取得は 1 PHA を使うが、それは既存の2 PHAと
`cc_consume_completed` の JSR が戻った後であり、公開経路の最大深度は
増えない。比較は `statement` guard の後、body と publish の帰還後に行う。
入口外の source・定数式・driver 経路に新しい JSR はなく、K=24、
S>=25 と入口外19 Bの上界を維持する。割込みなし、既存 adapter・library
の条件に限る。

ca65 V2.18 の変更 module の object 比較では frontend CODE 4579→4718 B、
BSS 3082→3103 B、binding CODE 182→192 B。他 segment は不変で、
通常構成の増分は CODE 149 B、RODATA 0 B、ZEROPAGE 0 B、BSS 21 B。
通常入口の各定義では公開結果の取得が23 cycles、frontend の追加分が
約15 cycles。要求ありでは未解決の固定8bit定義に限り長さと最大8 byteを
比較する（最大64定義）。一致後と要求なしでは名前比較しない。表の
再探索や runtime 費用は追加しない。

## コンパイル完了入口の抽出（#789）

通常入口は `JSR fe_compile_only` の復帰アドレス 2 B をコンパイル中だけ
保持する。共通入口はその S を保存し、fatal 時の `session_abort` はそこへ
復元して wrapper の carry 判定に戻る。wrapper は失敗時に RTS する。
guard 間の呼出しと push は変わらず、追加 frame は guard の観測 S に
含まれるため K=24、S>=25 を維持する。guard NG は従来どおり push なしで
HALT する。入口外の #650 の最大 19 B は共通入口からの増分として不変で、
sim6502 の wrapper 入口 S=$FB からは追加 2 B を含め S>=230。
mos6502 の wrapper 入口 S=$FD では S>=232。割込みなし、従来と同じ
adapter/library の条件に限る。共通入口の RTS は runtime 開始前に frame を
消費するので、生成 driver 実行中の stack 深度は従来と同じ。

同一 ca65 V2.18 の frontend object 比較では CODE 4572→4579 B（+7）、
RODATA 30 B、ZEROPAGE 3 B、BSS 3082 B は不変。他 module に変更はなく、
通常製品の segment 増減も CODE +7 B、その他 0 B。通常成功経路には
JSR/RTS 各1回と carry 判定1回が増える。反復や状態の複製は追加しない。

この文書の各計測値と sim6502 / cc65 startup に関する記述は、その節の監査当時の構成を保存する。現行の mos6502 製品配置については末尾の #672 の記述を参照する。

## 対象・前提

Tracker #271、採用 ADR #417、設計 #418、実装 #424 に対応する。
変更前は `f4af325b430cc27b5d938b578d846b6c08d49e39`（PR #423 merge）。
cc65 tools は V2.18（Ubuntu 2.19-1）、標準 `-t sim6502`、CLI と同じ14 sourceを
同じ数値順でリンクした。変更前のリンク検算を実施してから guard を追加し、変更後も再検算した。
以下は IRQ/NMI のない sim6502 の compile phase 限定。runtime の上界評価は #381 に残す。

## 計算法と被覆

リンク済み命令列を条件分岐の両側へ追跡し、JSR 2 B、PHA/PHP 1 B、
PLA/PLP -1 B、tail JMP 0 B として同時に生存する追加量を算定した。
通常 subroutine の RTS は局所 push が釣り合うことを確認して呼出元へ戻す。
次の4入口への呼出しでは、その入口までの JSR 2 B を含めて区切る。
その呼出しが正常に戻った後の caller の継続も、同じ caller の局所深度で検査する。
callee 内部はその入口の guard から別途保護される。既に保持している frame / PHA は
観測 S に含まれるため再加算しない。各区間の通常終了は釣り合うので、復帰後に
caller の継続へ移っても、新しい guard 起点より深くなる分は caller 側の上界以内である。

- statement → required_block → statement、および operand → value → operand が
  再帰による増加を監視する。Write、IF、While の body も required_block を通る。
- P0a 保存の template_body_statement は再帰せず、展開は statement を通る。
  template_reader_next 内の局所 `JSR @advance` もリンク命令で数える（追加2 B）。
- ループ内の JSR は正常に帰還し、PHA は対応する PLA で回収する。
  guard を除いた呼出しに stack が増え続ける循環はない。
- 通常の syntax/source/backend error は既存の RTS、operand の PLA、
  fe_compile_run の temporary-source abort を通る。error 経路も上界に含める。
- マクロ展開後の longbranch は条件分岐と JMP であり push を追加しない。
  guard 自身および guard NG → halt → exit も追加 push は0 B。

## 4入口の上界と代表経路

変更前後で次の局所上界は同じだった。#418 の18/16/22/19 Bは関数中の
PHAを過大に合算した候補だったが、今回は命令上の生存期間を分けて計数した。
候補 K=24 B を引き下げず、その範囲内であることを確認する。

| guard | 追加上界 B | 最大となる経路の一例 |
| --- | ---: | --- |
| statement | 15 | template_body_statement → template_save_equals → peek → fe_next → serial_in → _getchar → _fgetc → pushax の PHA |
| required_block | 13 | skip_separators → peek → fe_next → serial_in → _getchar → _fgetc → pushax の PHA |
| operand | 15 | operator の PHA×2 → peek → fe_next → serial_in → _getchar → _fgetc → pushax の PHA |
| value | 13 | parse_literal の PHA×2 → peek → fe_next → serial_in → _getchar → _fgetc → pushax の PHA |
| guard NG | 0 | status=4、A=$84、JMP halt、JMP $FFF9 |

_getchar → _fgetc は tail JMP。_fgetc 内の追加上界3 Bは、pushax / push0ax、
内部ポインタ計算、swap のいずれかの JSR 2 Bと局所 PHA 1 B。
これらの PHA は帰還前に回収され、別々の呼出し分を合算しない。
入力の host entry `$FFF6` へは JSR 2 Bを算入するが、sim65 host内部に
guest CPU stack の追加 push はない。EOF/入力失敗分岐と末尾の software-stack
調整も確認した。compile phase は _putchar に到達しない。

### その他の末端経路

表の値は各 helper の入口からの追加量（その helper を呼ぶ JSR は caller 側に加算）。

| helper | 追加上界 B |
| --- | ---: |
| peek | 9 |
| skip_separators / require_form_boundary / template_save_equals / parse_literal | 11 |
| operator / template_body_statement | 13 |
| template_reader_next（局所 @advance 込み） | 2 |
| cc_push_const / cc_call | 2 |
| cc_jz_placeholder / cc_jump_placeholder / cc_patch_here | 4 |
| cc_define_label / cc_label_jump | 6 |
| cc_publish / cc_resolve | 4 / 2 |
| cc_source_begin / cc_source_append / cc_source_finish / cc_source_abort | 2 / 2 / 0 / 0 |
| cc_complete_owner | 4 |

arena の reserve/patch、owner の fixup、binding、work stack、template registry の
失敗分岐も追跡対象。上の backend 最大6 Bに caller 側の深度を足しても4入口の表を超えない。

## guard 以外の区間

crt0 は `$0200` から CLD、LDX #$FF、TXS を実行する。
zerobss、空の initlib を終え、callmain は _main へ tail JMP する。
_main で S=$FD、`JSR fe_compile_run` 後は S=$FB（251）。
startup の pushax は software stack の引数を構築し、hardware stack の
一時 PHA は回収済み。startup 自体の追加最大は5 B。

| 区間 | fe_compile_run の S=251 からの追加上界 B | 根拠 |
| --- | ---: | --- |
| framing 初期化 | 9 | JSR fe_init 2 + fe_init の serial/library 7 |
| cc_init / template_reset / fe_start_chunk | 6以下 | それぞれ caller JSR 2 + helper上界2 / 0 / 4 |
| top-level separator | 13 | JSR skip_separators 2 + helper 11 |
| finish / driver build | 8 | JSR 2 + helper 6。owner → return emission → reserve を含む |
| 通常失敗 cleanup | 2 | cc_source_is_active / cc_source_abort は追加 push なし |
| rt_init / generated entry への移行 | 2 | rt_init は leaf。帰還後の手製 PHA×2と同時に積まない |

したがって非監視 compile 区間は startup S=$FF から17 B以下、S>=238。
生成 entry へ移った後の runtime 深度は本監査に混ぜない。

## 比較・レジスタ・停止の契約

`TSX; CPX #25; BCS success; JMP compile_stack_exhausted` をinlineに置く。
A/Y は変更せず、X/N/Z/C は各使用点で次に使う前に上書きされる。
statement は look_byte、required_block は skip_separators、value と operand の
operators 側は peek から読み直す。operand の入力 Z だけは最初の BNE が使うため、
その直後の value 側と @operators 側の両方に guard を置く。
operand に保留されている演算子の A/X は既存 PHA×2 に保存済みで、value の帰還後に復元する。

成功 S>=25 から K=24 B消費しても S>=1。
次入口の呼出し、局所退避、ライブラリ消費を K に含め、NG経路は追加 push なしで停止する。
NGでのみ source abort / unwind を省略する。生成runtimeの開始前なので stdout は空。
通常の失敗復帰、source framing、parser の深さ上限は変更しない。

## リンクの証拠とサイズ

`-g` / map / label はアドレス確認用で、生成命令を増やさない。

| symbol / segment | 変更前 | guard追加後 |
| --- | --- | --- |
| statement | $03B6 | $03BF |
| required_block | $0DE7 | $0DF8 |
| operand | $0E59 | $0E72 |
| value | $0EB4 | $0EDD |
| _getchar / _fgetc | $1E18 / $1D35 | $1E49 / $1D66 |
| halt | $1CF8 | $1D29 |
| exit | $FFF9 | $FFF9 |
| CODE | $0229..$1E95, 7277 B | $0229..$1EC6, 7326 B |
| RODATA | 49 B | 49 B |
| ZEROPAGE | 239 B | 239 B |
| BSS | $1F0E..$2E5F, 3922 B | $1F3F..$2E90, 3922 B |
| PRG（12 B header込み） | 7450 B | 7499 B |

ROM相当ロード量は **49 B増加**（8 B ×5箇所 + fatal 9 B）。RAM予約量の増加は0 B。
BSS の配置アドレスはコード増分だけ後方へ動く。exit は C runtime の `_exit` ではなく
sim65 の直接終了入口。`halt` のリンク命令は `4C F9 FF` であり、終了時flushや隠れたpushはない。

再現は `src/bin/ecvtl6502.rs` の14 source配列の順に、各sourceを
`ca65 -t sim6502 -g SOURCE -o N.o -l N.lst`、続いて
`ld65 -t sim6502 -o main.prg -m main.map -Ln main.lbl 0.o … 13.o sim6502.lib`
でリンクする。PRGの先頭12 Bを除き `da65 --start-addr 512 main.bin` で逆アセンブルできる。
前版の同じsourceと現版の比較で上記アドレスと呼出し経路を検算する。

## 動作検証

- production CLI で PR #415 の201 B fixture（16 block +16 group）を再現。
  Rust reference と raw stdout `0` / exit 0が一致。
- 一時的な assembly copy に push を行わない最小Sの観測を追加。
  同fixtureの全guardの最小 S は **83**。これはguard時点の観測であり、
  ライブラリ内部までの動的高水位を測った値ではない。
- 比較入力だけを24/25へ注入し、24はexit132/空stdout、25はexit0/stdout42。
  `TXS` を変更しない。通常operandとstack-root operandの両方を実行する。
- 深いstatement、required_block、operand、value、P0a展開に200の厳しい閾値を
  test-onlyで注入。各fixtureが注入前には正常なことも確認。
  全例exit132/空stdout。rt_initへの到達は専用exit99に置き換えて非開始を検出する。
  `$0100..$0118` の番兵がfatal時に保持され、観測 S>0 を確認。
  実際の256 B近辺までstackを消費させる試験ではなく、停止動作と非wrapの検証であり、
  物理下端付近の予防性はリンク上界と24/25の比較試験を合わせて裏付ける。
- テスト観測用のRAM・分岐は一時ファイルのみに存在し、production ABI/CLIへ公開しない。
- sim65_frontend、sim65_cli、sim65_negative、sim65_examples のignored suiteで
  IF/While/P0a、6例（Queens両版92解）、通常syntax/transport/backend失敗を確認する。

## 文字列出力追加時の監査（#472）

`statement` の guard 後、文字列の処理へ tail JMP する。source の読取は既存の `peek` を直接呼ぶため追加は最大 11 B。backend の最深経路は `cc_literal_output_byte` → `cc_literal_output_finish` → `cc_patch_here` → `cc_patch` → `cc_untrack_patch` → `cc_patch_bit_address` で、同時に生存する JSR は5個、追加10 B。placeholder の追跡も同じ上界内であり、局所 PHA はない。従来の statement 上界15 Bと K=24 B を超えない。runtime helper は `serial_out` を JSR し、runtime stack の既存条件を維持する。

同じ sim6502 CLI の14 source をリンクした比較では、ZEROPAGE は239→241 B、BSS は3922→3929 B、CODE は7361→7633 B、RODATA は49 Bのまま。2 KiB arena は変更していない。

## 再監査条件

4入口の追加・迂回、JSR/tail JMPの変更、PHA/PHPや保存レジスタの追加、
helper・マクロ・通常失敗cleanup・cc65 library・adapter・startup・リンク設定を
変更するときは K と入口外の上界を再監査する。IRQ/NMIや常駐再利用を導入する場合は
#417の前提外であり、新たな設計判断が必要。128 B予算の例外はcompile限定で、
EC07全体やruntimeの256 B安全ゲートの完了をこの変更だけから宣言しない。

## 加減乗算の共用（#636）

現行 sim6502 のリンクでは `rt_add` / `rt_sub` / `rt_mul` はそれぞれ
`rt_need_two`、`cell_add` / `cell_sub` / `cell_mul` を順に JSR し、
`rt_commit_binary` へ tail JMP する。各共用 entry は leaf で、入口からの
追加 hardware stack は 0 B、呼出しの JSR を含めると 2 B。以前から存在した
`rt_need_two` の JSR と同時には積まれないため、各 wrapper の最大深度は
増えない。#520 の 69 B は通常手続26件時の条件付き値であり、現行の
64件には適用しない。#456 の `ecvtl-6502-long-write-resources.md` は、
sim6502・IRQ/NMIなし・cc65 V2.18 のリンクで、64段の呼出しを含む
136 B と入力 helper 9 B を合計した 145 B を保守的上界とした。
現行 `binding.s` の上限も64件で、生成呼出しは解決済み target への JSR、
chunk は逐次実行される。現行の `rt_read_char → serial_in → _getchar`
と `_fgetc` の経路は同じ 9 B（JSR 3個と library 内最大3 B）であり、
今回の sim6502・同一 V2.18 library のリンクでも確認した。追加された
非同期入力・乱数・静的 byte 読取・文字列出力も、現行 sim65 adapter
では入力経路を超える同時 stack 消費を持たない。145 B はこの対象と
リンク条件に限る先行監査の値であり、別 adapter・library・割込み条件や
将来の呼出し構造に対する無条件の上界ではない。
compile 側からはまだ呼ばれないため guard 間・入口外経路も変わらず、
S>=25 と失敗時の status 4 / exit 132 / 空 stdout / 即時停止を維持する。
#637 で呼出しを追加する際にはその経路を再監査する。

共用 entry は D=0、`rt_lhs` / `rt_rhs` の Cell を入力し `rt_result` に
mod 65536 の結果を返す。入力と Y を保持し、A と N/Z/C/V を変更する。
乗算はさらに X と BSS の `work_q` / `work_d` を変更する。各呼出しで
必要な作業領域を初期化し、runtime 初期化には依存しない。
現行 link map では `zp_phase=$06`、compile の +0..79 は $06..$55、
算術用 +85..90 は $5B..$60。永続 entry/status と cc65 の ZP は別予約で、
`emitter.s` が埋め込む `rt_lhs=$5B` と各 alias の相対位置も不変。
sim6502 CLI の同一 source 順・同一 toolchain での map 比較は CODE
7480→7492 B、RODATA 49→49 B、BSS 35317→35317 B、ZEROPAGE
132→132 B（CODE +12 B、他は増減なし）。

## compile session の一括中止（#650）

本節は上記の履歴中にある旧 temporary-source cleanup や旧 P0a 経路を
現行経路として扱わない。`vtlxx6502` の現行 source 配列を順に ca65 V2.18
（Ubuntu 2.19-1）で assemble し、sim6502 設定・同梱 library で link して
命令と呼出しを確認した。sim65 adapter と mos6502 adapter の両方で
共通 session の中止経路を確認した。

`fe_compile_run` は `TSX; STX session_entry_sp` を最初に実行する。保存時は
caller の JSR の復帰アドレスが既に stack 上にあり、追加の JSR frame はない。
backend の確定 fatal は詳細を A に入れて `JMP session_backend_error` し、
同ルーチンは status を記録して `LDX session_entry_sp; TXS; SEC; RTS` へ
続く。記録から RTS まで追加 push は 0 B。中間 frame や PHA があっても
保存 S まで戻して caller へ復帰する。frontend の確定 fatal も同じ
`session_abort` に tail JMP する。定数値の暫定 error は通常 RTS で分類元に
戻り、分類後に中止する。`fe_init` / `fe_next` は serial_in の復帰後に
失敗を判定するので cc65 software stack を使用中に脱出しない。
stack guard NG は従来どおり push なしで halt へ tail JMP し、mos6502
adapter の Fatal も adapter から halt へ tail JMP する。

4入口間は JSR 2 B、PHA/PHP 1 B、tail JMP 0 B で数え、次の guard 入口への
JSR も含める。既存の入力側最大は `peek → fe_next → serial_in → _getchar
→ _fgetc` で peek 入口から 9 B。`parse_literal` の 2 PHA は peek の JSR
より前に両方回収される。guard 後の主な最大経路は、statement から label
解決と literal 読取を経る 15 B、required_block から separator 読取の 13 B、
operand から operator 読取の 15 B、value から literal 読取の 13 B である。
文字列・静的 payload の patch 側は nested JSR と局所 PHA の生存期間を含め
K=24 B 内であり、backend fatal への tail JMP は追加しない。mos6502 の入力
adapter は host `$FFF0` を JSR し、sim65 の cc65 入力経路より深くない。
これらにより既存 K=24、残り 1 B のための S>=25 を維持する。

入口外では fe_compile_run の S=$FB（251）を基準に、framing 初期化は 9 B、
通常の top-level separator は 13 B、finish / driver は 8 B 以下。top-level
定数定義の `fe_definition → constant_expression → constant_expression_value
→ parse_literal → peek` は、それぞれの JSR 10 B と peek 内 9 B の計 19 B。
静的定義の source 読取・backend patch 経路もこの値を超えない。したがって
入口外 compile 区間は S>=232 であり、保存 S 自体も wrap しない。startup は
従来どおり S=$FF から fe_compile_run まで 4 B を保持する。

現行の `cargo test -p vtlxx --test sim65_frontend compile_stack_guard --
--ignored --nocapture` では4件が成功し、比較入力 S=24 は exit 132 / 空
stdout、S=25 は成功した。201-byte fixture の guard 観測最小 S は83、16段の
静的読取は181。深い各入口の試験は runtime 非開始と下端番兵を確認した。
観測 S は guard 時点の値であり、library 内の動的高水位ではない。これらは
sim6502 とこの toolchain、割込みなしの条件に限り、実機の IRQ/NMI や別の
library の安全性を主張しない。

## 完成 owner の公開（#651）

sim6502 の実リンクで完成・公開経路を再確認した。`cc_complete_owner` は
終端生成と freeze を順に呼び、従来の bitmap 更新 helper を呼ばない。
`cc_publish` は名前検索後に `cc_completed_entry` を JSR し、返された2 byteを
PHA で保持して登録後に回収し、件数更新後 `cc_consume_completed` を JSR
する。取得・消費は leaf であり、保持中に別の JSR はない。公開内部の最大
追加量は JSR または2 PHA の2 Bで、従来の完成判定から bit address helper
への二重 JSR より深くならない。失敗は push を増やさず session 中止へ
飛ぶ。入口外の chunk / driver の完成も従来より深くならず、先行監査の
K=24、S>=25 と入口外 S>=232 を維持する。実機の割込み等には適用しない。


## 未解決 patch 表（#652）

正式 sim6502 CLI の link と命令を確認した。`cc_track_patch` と `cc_patch`
は表の登録・探索・消費を自身で行う leaf で、検索 index は register に保持し、
新たな PHA/PHP や JSR はない。従来の `cc_patch` → `cc_untrack_patch` →
`cc_patch_bit_address` の JSR はなくなり、文字列・静的 payload や label
解決の最深経路を増やさない。容量超過や未登録の失敗は追加 push なしで
`session_backend_error` へ tail JMP する。完成・公開、source、adapter、
cc65 library は変更せず、先行監査の K=24、S>=25、入口外 S>=232 と
runtime の条件付き上界145 Bを維持する。これは sim6502、同一 library、
割込みなしの静的な評価であり、実機 IRQ/NMI の保証ではない。

## mos6502 固定 raw への移行（#672）

製品 host はゼロ初期化 RAM に image を配置し、S=$FF で `_main` に直接入る。
`_main` の `JSR fe_compile_run` によりその入口では S=$FD となり、上記の
sim6502 startup 経由の S=$FB に比べ外側の return frame が 2 B 減る。
`session_abort` は保存した S を復元して `_main` の JSR 直後へ RTS し、
通常・異常とも tail JMP で halt する。guard NG と adapter fatal も halt へ
tail JMP し、追加 push はない。生成 entry は既存の手製 return frame を使う。

guard 間の K=24 B、残り 1 B を確保する S>=25、入口外の従来の上界、
runtime 64段の保守的上界 145 B は維持する。これらは割込みなしの条件に
限り、実機の IRQ/NMI を含む安全性を意味しない。独立 sim65 fixture は
従来の startup と guard 試験を維持する。

## 直接 byte 読書の追加（#681）

`:` の AppliedRead は既存 `value` guard の後に `enter_nesting` を JSR
する。同 helper は leaf で追加 push はなく、戻ってから operand を呼ぶ。
選択した primitive は既存 `static_slots` の当該 nesting に保存し、PHA を
追加しない。内側 operand / value はそれぞれ既存 guard を通る。guard 間では
`close_group → peek` が JSR 2個と peek 内最大9 Bで計13 B、operand 次入口
への JSR は2 B、`cc_call` への tail JMP は追加0 Bであり、従来の value
上界13 B と K=24 B以内。Write の追加分も `peek`、operand の既存経路と
`cc_call` の選択であり、同時に生存する push を増やさない。入口外の定数・
framing 経路に新たな呼出しはない。S>=25、入口外19 Bの上界を維持する。

runtime の `rt_peek` は `rt_need_one` の JSR（2 B）と読取後の PHA（1 B）が
同時に生存しない。`rt_poke` は `rt_need_two` の JSR（2 B）が最大であり、
両者とも生成コードからの JSR 2 Bを含めて最大4 B。既存入力経路より浅く、
同一 sim6502 library・割込みなし・通常手続64段の条件付き145 Bを維持する。
既存の `rt_lhs` / `rt_rhs` は compile phase と runtime phase が排他的で、
各 runtime helper 呼出し中のみ使用する。対象が scratch や stack に重なる
場合は ADR #678 の保証外である。`STA (zp),Y` は NMOS 6502 の物理バス上
ダミー read を伴うため、read 副作用のある MMIO は未検証である。

ca65 V2.18、製品と同じ13 source、`VTLXX_RAW`、同じ mos6502 config、
load `$0200`、service `$FFEF` での変更前後比較は CODE 6729→6876 B、
RODATA 40→40 B、ZEROPAGE 108→108 B、BSS 29291→29291 B。新しい
生成呼出しは既存 `cc_call` の3 B JSR を使う。
以下の cycles はレビュー前 head `1589921` での同 toolchain の独立 sim6502 の測定値。
`?=42` が 336341→336352 cycles、
`@=0,128` と `?=@(0)` が 344961→345001 cycles。新しい
`:= -4096,128`（実際の入力は `:=` の直後に空白なし）と `?=:(-4096)` は
350124 cycles、出力128だった。これらは startup、compile、runtime、出力、
終了を含む合計であり、各段階の単独測定ではない。runtime helper の正常経路
は命令の静的計算で `rt_peek` 86 cycles、`rt_poke` 87 cycles（各入口から
RTS まで、呼出元の JSR 6 cyclesを除く）。実機 IRQ/NMI と MMIO は未検証。

## 通常 storage byte selector の接続（#927）

`@L(i)` / `@H(i)` は既存の AppliedRead と同じ value guard 内で
`enter_nesting` を呼び、戻ってから当該 `static_slots` に種別を保存する。
selector の `take` と `peek` は逐次実行し、新しい PHA はない。
`peek → fe_next → source_in` と sim6502 library を含む `peek` 内の
上界 9 B に、その JSR 2 B を足して 11 B。従来の
`close_group → peek`（13 B）、guard 付き operand への JSR（2 B）、
`cc_call` への tail JMP は変わらない。内側 operand/value の guard 時点で
既存 frame は S に含まれる。named static の slot と selector はそれぞれ
自分の frame/経路だけから取得する。

Write の selector は statement の `byte_write` に保持し、RHS の read は
更新しない。selector 後の `take`/`peek` に同時生存 push は増えず、
operand guard と A/X 解決済み address への tail JMP を再利用する。
従来の statement 15 B、value 13 B、入口外 19 B を増やさない。
K=24 B、S>=25 と guard NG（compile status 4 / exit 132、runtime 非開始）を
維持する。生成コードでは `cc_call` が helper ごとに 3 B の JSR を確保する。
