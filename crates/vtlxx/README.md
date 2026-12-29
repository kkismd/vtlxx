# VTLXX（旧称 Extended Classic VTL / ECVTL）

VTLXX は、classic VTL の簡潔な表面構文を発展させ、値スタック、通常のユーザー定義手続き、IfElse / While、Rust参照実装と実際の6502ネイティブコンパイラを備える実験的な言語処理系です。

この crate は、従来 ECVTL と呼んでいた**現在の正式な VTLXX 実装**です（[採用 ADR #540](https://github.com/kkismd/vtlxx/issues/540)）。M01 の独立した bootstrap 計画は廃番です。SourceProcedure と手続テンプレートも、それぞれ ADR #433 / #528 により廃止されています。

Rust package `vtlxx`、path `crates/vtlxx/`、CLI `vtlxx` / `vtlxx6502` は正式名称へ移行済みです。

この README は、**現在の `main` で VTLXX source を読み書きする人間およびエージェント向けの実用入口**です。完全な言語仕様書ではありません。

## Source of Truth

- 重要な設計判断の正本は GitHub の採用済み ADR issue です。
- 現在の実装事実と挙動の正本は `src/` と `tests/` です。
- 現在の開発段階と未実装項目は Tracker issue を正本とします。
- user-facing example は [`examples/eight_queens.vtl`](examples/eight_queens.vtl) です。
- formatting rule は [#200](https://github.com/kkismd/vtlxx/issues/200) で整理しています。

特に、VTLXX は開発中です。採用済み ADR に存在していても、まだ `main` に実装されていない surface があります。この README の「現在使える構文」は `main` のコードとテストに合わせています。

関連する主要な ADR / Tracker:

- [#132](https://github.com/kkismd/vtlxx/issues/132): comment / whitespace / logical line
- [#135](https://github.com/kkismd/vtlxx/issues/135): shared value stack と stack effect
- [#145](https://github.com/kkismd/vtlxx/issues/145): identity × source role binding
- [#150](https://github.com/kkismd/vtlxx/issues/150): expression 上の source role
- [#187](https://github.com/kkismd/vtlxx/issues/187): 手続き / 関数 / 拡張プロパティ / 拡張演算子という user-facing terminology
- [#190](https://github.com/kkismd/vtlxx/issues/190): zero-operand invocation
- [#191](https://github.com/kkismd/vtlxx/issues/191): anonymous block / structured control の設計
- [#265](https://github.com/kkismd/vtlxx/issues/265): anonymous block の `[ ... ]` 一本化
- [#280](https://github.com/kkismd/vtlxx/issues/280): value stack 接続記号を `~` に変更
- [#679](https://github.com/kkismd/vtlxx/issues/679): 16進リテラルと文字入出力の位置による判定
- [#688](https://github.com/kkismd/vtlxx/issues/688): 16 bit の AND・OR・XOR
- [#678](https://github.com/kkismd/vtlxx/issues/678): byte 直接アクセス
- [#729](https://github.com/kkismd/vtlxx/issues/729): 固定 8 bit 手続き
- [#796](https://github.com/kkismd/vtlxx/issues/796): 固定 8 bit 手続きの専用 bit 待機
- [#743](https://github.com/kkismd/vtlxx/issues/743): Rust の全 source コンパイル後実行と Machine の所有権
- [#634](https://github.com/kkismd/vtlxx/issues/634): 名前付き整数の宣言式。[#469](https://github.com/kkismd/vtlxx/issues/469) の右辺をリテラル1個に限る判断を置換し、その他の契約と [#255](https://github.com/kkismd/vtlxx/issues/255) の定義順を継承
- [#217](https://github.com/kkismd/vtlxx/issues/217): target profile ごとの indexed storage の容量とアドレス規則
- [#433](https://github.com/kkismd/vtlxx/issues/433), [#528](https://github.com/kkismd/vtlxx/issues/528): SourceProcedure・手続テンプレートの廃止
- [#541](https://github.com/kkismd/vtlxx/issues/541): VTLXX への名称移行 Tracker

## 実行方法

repository root から source file を実行します。

```sh
cargo run -p vtlxx --bin vtlxx -- path/to/program.vtl
```

Eight Queens example:

```sh
cargo run -p vtlxx --bin vtlxx -- \
  crates/vtlxx/examples/eight_queens.vtl
```

開発時の基本確認:

```sh
cargo test --manifest-path crates/vtlxx/Cargo.toml
cargo test --workspace
```

Rust API の `Machine::execute_source` は Machine を消費し、正常終了時に同じ Machine を返します。成功した呼び出しの間は定義と実行状態を保持できます。

```rust
use vtlxx::{Machine, SourceError};

fn run() -> Result<(), SourceError> {
    let machine = Machine::new().execute_source("A=1")?;
    let _machine = machine.execute_source("B=A+1")?;
    Ok(())
}
```

コンパイルまたは runtime のエラーでは `SourceError` を返し、Machine は破棄されます。全 source のコンパイルに成功してから実行するため、コンパイルエラー時に今回の runtime 入出力や状態操作は発生しません。runtime error 時はそこで実行を中止し、それまでに発生した外部副作用は残ります。

Rust reference の `Machine` は `set_input` で待機入力用の `std::io::Read` を受け取り、`set_runtime_input` で待機・非ブロッキング両方に対応する `RuntimeInput` を受け取ります。`$` は NUL を読み捨てて `1..255` または EOF の `-1` を返します。バッククォートは一度だけ入力を試し、文字は `1..255`、物理 NUL と未入力は `0`、EOF は `-1` を返します。両者は同じ入力位置とEOF状態を共有し、入力エラーは runtime error になります。未設定時は両方とも EOF です。通常の `set_input(Read)` は待機入力専用で、バッククォートを実行すると入力を読まず runtime error になります。Unix の Rust CLI は stdin の単一 fd を使い、backtick の即時読取と `$` の OS 待機を行います。既定のTTYでは従来どおり行単位入力・echoを使い、`--raw-tty` を明示すると TTY から1文字ずつ読み、終了時に端末設定を戻します。canonical TTYでは backtick は行が確定するまで `0` を返すことがあります。非Unix CLIでは従来の待機入力を維持し、`--raw-tty` は未対応、backtick は runtime input error になります。stdoutは逐次出力します（#313）。

`!` はMachineごとのxorshift16 PRNGから値を読む PrimaryRead です。最初の評価時だけ環境providerからraw16初期値を取得し、各評価で状態を1 step更新して上位15bit（0..32767）を返します。同じMachineで続けて実行したsource間でも状態は継続します。seed 0は内部で`0xACE1`に正規化されます。取得できない場合は致命的な `EntropyError` になります。Rust `Machine` の `set_entropy_source` で初期値providerを差し替えられます。CLIはOSの乱数源を使い、再現実行には `--seed N`（signed 16bit十進数）を指定できます。指定値は初期seedとして一度だけ使われ、通常の stdin には追加されません。

```vtl
A=!
```

```sh
cargo run -p vtlxx --bin vtlxx -- path/to/program.vtl --seed 0
```

## NMOS 6502 コンパイラの手動実行

`vtlxx6502` は VTLXX source を NMOS 6502 compiler で native code にし、`mos6502` コアを使う VTLXX 専用 host で実行します。Linux の全機能に加え、Windows x64 native / MSVC は開発利用向けに非対話実行と NES ROM 生成をサポートします。Windows の interactive / raw とその他の OS の実行要求は早期に拒否します。Rust reference VMへのフォールバックもありません。製品の実行には cc65 の `ca65`、`ld65` が必要です。独立した sim65 テストにはさらに `sim65` と `sim6502.lib` が必要です。cc65 を導入した後、repository root から実行してください。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/sim65_cli.vtl
```

source file は raw bytes で読み、最大 65535 bytes までです。target は stdin の先頭に source 長の u16 little-endian 2 byte を受け取り、その後に source bytes と runtime input bytes を読みます。任意の runtime input file は `--runtime-input` で指定できます。

6502 frontend では `$` を待機文字入力として利用できます（#317、採用 ADR #328）。`--runtime-input` で指定した raw bytes は source frame の後ろに渡され、VTLXX の `$` から読み取られます。物理 NUL (`0x00`) は読み捨てられ、`1..255` は値として返り、入力 EOF は `-1` になります。したがって `0xff` は EOF ではなく `255` です。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- \
  path/to/program.vtl --runtime-input path/to/input.bin
```

Linux の端末で対話するには `--interactive` を指定します。prompt は改行がなくても表示され、既定の canonical mode と echo では文字の後に Enter を押して入力します。プログラムが用意する終了操作で終了でき、Ctrl-C でも中断できます。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- path/to/program.vtl --interactive
```

1文字の入力を試すには、Rust/Cargo と上記の cc65 ツールを PATH に用意し、repository root から次を実行します。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/interactive_input.vtl --interactive
```

改行のない `ENTER ONE CHARACTER: ` が表示されたら、通常の端末設定で `A` を押して Enter で確定します。入力文字と改行は端末の echo による表示です。

```text
ENTER ONE CHARACTER: A
ASCII: 65
```

サンプルは1文字を読み、その ASCII 値を十進数で表示して正常終了します。追加の入力は不要です。EOF の場合は `ASCII: -1` を表示します。

逐字入力には Linux の TTY で `--interactive --raw-tty` を指定します。raw mode は echo を無効にし、終了時に端末設定を復元します。`--raw-tty` は非対話や非TTYでは使用できません。

対話モードの stdin は pipe や file にも接続できます。再現可能な入力を使う一括実行には `--runtime-input path/to/input.bin` を使えます。このオプションと `--interactive` は併用できません。非対話で入力を指定しない場合は EOF です。mos6502 は対話・非対話のどちらでも guest 出力を逐次送出します。

通常のコンパイル・実行の上限は一括モードでは既定で 4,000,000 guest cycles、対話モードでは無制限です。どちらのモードでも `--cycle-limit` に正の10進数を指定できます。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- \
  path/to/program.vtl --cycle-limit 256000000
```

6502実行でも `--seed N`（signed 16bit十進数）で初期PRNG seedを固定できます。省略時はhost OSからraw16 seedを取得し、取得できない場合は`!`を実行した時点でruntime status 5になります。`!`を使わないsourceはそのまま実行できます。seedはsource/runtime入力へ追加されず、固定seedではRust CLIと同じ乱数系列になります。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- \
  path/to/program.vtl --seed -1
```

たとえば `program.vtl` に `A=$ ?=A`、`input.bin` に byte `0x41` を置くと、stdout に `65` が出ます。source-level の入力経路は次の ignored integration test でも製品 CLI の実行を通して確認できます。

```sh
cargo test -p vtlxx --test native6502_cli -- --ignored
```

成功時の stdout は guest が出した bytes そのものです。CLI の診断は stderr に出し、usage・file・toolchain・assemble/link・compile/runtime・cycle-limit failure は nonzero status で終了します。実行は `ca65` で `VTLXX_RAW` を指定して mos6502 用 adapter と target source を組み立て、専用設定を使う `ld65` で固定 raw image を link し、専用 host で実行します。製品の link に `sim6502.lib` は不要です。成功・失敗のどちらも一時生成物は削除します。

手動統合確認:

```sh
cargo test -p vtlxx --test native6502_cli -- --ignored
```

## NES ROM の生成

Linux または Windows x64 native / MSVC の `vtlxx6502` と `ca65` / `ld65` を使い、単一 source file から NTSC NES の NROM-256 ROM を生成できます。通常の compile-run と異なり、ホストの `mos6502` は実際の 6502 コンパイラを動かして ROM を生成し、生成コードはホストで実行しません。生成コードは NES 上で実行します。通常製品と同様に `sim6502.lib` は不要です。source は最大 65535 bytes、stdin からの source 入力は未対応です。出力の公開には同一 filesystem で hard link を作成できる権限が必要です。

対象は iNES mapper 0、PRG 32 KiB、CHR 8 KiB です。8192 bytes の raw CHR 素材が必須で、画像変換や空 CHR の自動生成はありません。次は repository root から、[正式検証 fixture](tests/fixtures/nes/README.md) の同じ source / CHR を使い、NMI 登録あり・なしを別々の新規ファイルへ出力します。

ユーザー向けの NES サンプルは [`examples/nes/`](examples/nes/) にあります。静止表示、NMIで32フレームごとに枠色を切り替える時間変化、標準1Pコントローラの十字キーでspriteを動かす例、APUのパルス1で2音程と無音を繰り返す音声例を、それぞれ独立してビルドできます。操作、座標の折返し、入力・NMI・DMAの実装、音声の取得・確認、CHR の再利用、GUIでのROM起動、エミュレータ検証は同じ directory の [README](examples/nes/README.md) を参照してください。

```sh
out_dir=$(mktemp -d)
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/tests/fixtures/nes/formal.vtl --target nes-nrom \
  --chr crates/vtlxx/tests/fixtures/nes/formal.chr --nmi handler -o "$out_dir/registered.nes"
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/tests/fixtures/nes/formal.vtl --target nes-nrom \
  --chr crates/vtlxx/tests/fixtures/nes/formal.chr -o "$out_dir/unregistered.nes"
```

成功時は出力先が表示され、各 ROM は 40976 bytes です。既存出力を上書きせず、source や CHR と同一実体の出力も拒否します。完成した ROM は同一 directory の一時ファイルから hard link で確定するため、hard link 非対応などの場合は診断して失敗します。電源断に対する永続性は保証しません。

| オプション | 意味 |
| --- | --- |
| `--target nes-nrom` | NES ビルドを選択 |
| `--prg 32` | PRG サイズ KiB。既定・唯一の対応値は 32 |
| `--chr PATH` | 必須の 8192 bytes raw CHR |
| `--mirroring horizontal\|vertical` | nametable mirroring。既定は horizontal。変更するとゲームの配置前提も変わる |
| `--nmi NAME` | 固定8bit Write名を登録。ASCII 小文字1〜8文字。既定は未登録 |
| `-o PATH` | 出力先。省略時は source の拡張子を `.nes` に置換 |
| `--cycle-limit N` | NES コンパイルのみの上限。正の u32 十進数。無指定なら上限なし |

NES ビルドでは、無指定なら 4,000,000 guest cycles を超えてもコンパイルを続けます。コンパイラが正常に停止しなければ待ち続ける可能性があるため、必要に応じて `--cycle-limit` を指定するか、手動で中断してください。guest cycles はエミュレーションした 6502 のサイクル数で、実時間の制限ではありません。

`--runtime-input`、`--interactive`、`--raw-tty`、`--seed` は NES ビルドでは使えません。NMI の登録だけでは NMI は有効になりません。

設定は source 冒頭のコメントにも記述できます。例えば fixture の source と CHR を同じ directory に置いた場合、次を先頭に追加できます。

```vtl
;@target nes-nrom
;@prg 32
;@chr formal.chr
;@mirroring horizontal
;@nmi handler
```

先頭から最初の通常行までの空行とコメント行を走査し、独立行の `;@key value` を設定として扱います。行頭と値の前後には ASCII space / HTAB を使え、LF / CRLF に対応します。key は `target`、`prg`、`chr`、`mirroring`、`nmi` のみです。最初の通常行以降の `;@` は設定になりません。source bytes は変更せずコンパイラへ渡します。CHR の値には内部空白を含められますが、引用符、escape、inline comment、環境変数に特別な解釈はありません。

優先順位は CLI、冒頭設定、既定値の順です。各入力元内の重複や不正値は、後から上書きされても拒否されます。NES 用設定だけでは target は選択されません。登録解除用の特別値はありません。冒頭設定の相対 CHR path は source の directory、CLI の相対 path と `-o` は現在の directory を基準とし、`-o` は CLI 専用です。

RESET は割込み・描画を止め、VBlank を待ち、内部 RAM と OAM shadow を初期化して `rt_init` と生成 driver を呼びます。正常復帰・異常停止とも描画と NMI を停止します。文字出力は停止し、待機入力と非ブロッキング入力は利用できず、後者は Fatal になります。entropy も利用できません。PPU、CHR の使い方、nametable、palette、scroll の初期化と描画・NMI の有効化は source の責務です。

MMIO には固定 8 bit 操作を推奨します。通常の `:=` が使う `rt_poke` の `STA (zp),Y` は dummy read を伴い、PPUDATA 等の読取りに副作用があるレジスタへ影響し得ます。main と NMI は値 stack、runtime scratch、処理系予約 RAM、同一の 16 bit Cell を非同期に干渉させず、PPU latch / address / scroll も競合させないでください。固定 8 bit の bit 待機に timeout はなく、handler を次の NMI までに終了させる責任は利用者にあります。通常 IRQ、DMC、入れ子 NMI を使用しない前提です。

正式配置・資源の詳細は [6502 README](6502/README.md)、エミュレータ検証と再現条件は [fixture README](tests/fixtures/nes/README.md) を参照してください。実機と実用的な可変 BG worker は未検証です。追加 mapper、PAL、CHR-RAM は対象外です。

## 基本モデル

### Cell

実行時の値は signed 16-bit integer (`i16`) です。16進リテラルは `0..65535` の raw 16-bit pattern を同じ Cell に格納します。例えば `$7FFF` は `32767`、`$8000` は `-32768`、`$ACE1` は `-21279`、`$CAFE` は `-13570`、`$FFFF` は `-1` です（採用 ADR [#679](https://github.com/kkismd/vtlxx/issues/679)）。

`+`, `-`, `*` は 16 bit で wrap します。

```text
32767+1  -> -32768
```

`/` と `%` は signed integer division / remainder です。0 除算は runtime error です。`-32768/-1` は `-32768`、`-32768%-1` は `0` になります。

`&`、`|`、`^` は両 Cell の raw 16 bit をそれぞれ AND、OR、XOR し、結果を同じ signed Cell として扱います。8 bit への切り詰めや真偽値への正規化はありません。

比較結果は `0` または `1` です。条件判定では `0` が偽、0 以外が真です。

### Register

`A` から `Z` は 26 個の register です。起動時はすべて `0` です。

```vtl
  A=10
  B=A+1
```

### Storage

storage は target profile ごとにアドレス幅が決まる ring 状の記憶領域です（採用 ADR [#217](https://github.com/kkismd/vtlxx/issues/217)）。Rust reference は **16 bit / 65536 Cell**、現行 6502/sim65 は **8 bit / 256 Cell** です。どちらも値そのものは signed 16-bit Cell です。

新しい Rust `Machine` と 6502 の新しい compile-run では、`@` storage の全 Cell が `0` で始まります（[#142](https://github.com/kkismd/vtlxx/issues/142)、[#508](https://github.com/kkismd/vtlxx/issues/508)）。Rust では正常終了後に同じ Machine で次の source を実行すると、storage の値は保持されます（[#743](https://github.com/kkismd/vtlxx/issues/743)）。これは Rust Machine / 6502 runtime が管理する `@` storage の契約であり、物理 RAM 全域や `:` による byte 直接アクセスの初期値は保証しません。

```vtl
  @=10,42
  A=@(10)
```

`@=address,value` が書き込み、`@(address)` が読み取りです。

address は Cell の raw 16-bit pattern の**下位アドレス幅ぶん**を使います。負の Cell も同じ規則で扱い、容量を超えたアドレスは ring 上で循環します。

```vtl
  @=-1,42
  A=@(-1)
```

この例の `-1` は Rust reference では address `65535`、現行 6502/sim65 では `255` を指します。同様に `256` は Rust では `256`、6502 では `0` を指します。複数のターゲットで同じ結果を必要とするプログラムでは、利用する storage のアドレスを共通範囲に収めてください。

6502 では、通常文が `D=@(SL)` や `@=SH,V` の形で完結するとき、値 stack を使わずに16 bit の Cell を転送します（[採用 ADR #1280](https://github.com/kkismd/vtlxx/issues/1280)）。添字には任意の Cell の上位・下位 byte、転送先・転送元には裸の全幅 Cell を指定します。`A=@(AL)` のように同じ Cell を使っても、読取りには代入前の添字を使います。`D=@(SL)+1` のような複合式や `@=S,V` のような全幅添字も従来どおり有効ですが、この直接転送の対象ではありません。

### Storage の上位・下位 byte

通常式の `@L(operand-list)` / `@H(operand-list)` は、既存の storage Cell の
下位・上位 byte を 0..255 で読みます（index 一個を byte 一個で置換）。
通常の 16bit 式では index は全幅のまま、通常 `@` と同じ ring（Rust は 65536 Cell、6502 は 256 Cell）を使います。空でない operand-list の最後を index とし、それ以前の値は stack に残します。

通常の Cell byte 代入では、先頭に限って `@L(s)` / `@H(s)` を使えます。通常の部分書込みは `@L=s,t` / `@H=s,t` です。s と t はそれぞれ隣接した Cell selector（例：`IL`、`VH`）、または 0..255 の整数リテラル・解決済み整数名です。index をゼロ拡張し、指定側だけを転送します。反対側や隣の Cell、値 stack を変更しません。一般式・`~`・`()`・余分な comma は使えません。固定 8bit body の語彙には追加しません。

```vtl
  @=1,$12FF
  W=(@L(1)+1)/2 ; 通常の16bit演算で256/2を得る
  @L=1,WL
  @H=1,$AB
  AL=@L(1)+1    ; 8bit演算。AL=129
```

全幅アクセスは `@`、物理メモリの byte は `:` です。[採用 ADR #1066](https://github.com/kkismd/vtlxx/issues/1066)、[通常式の部分 read (#924)](https://github.com/kkismd/vtlxx/issues/924) を参照してください。

### Byte 直接アクセス

`:(address)` は1 byteを読み、`:=address,value` は1 byteを書きます（採用 ADR [#678](https://github.com/kkismd/vtlxx/issues/678)）。address Cell の raw 16 bit を `0..65535` のアドレスとして使います。読み取りは byte を `0..255` の Cell にゼロ拡張し、書き込みは value の下位8 bitだけを使います。例えば `-1` はアドレス `$FFFF` を表し、値 `256` は `0`、値 `-1` は `255` として書かれます。

次は、使用するターゲットで `$F000..$F001` が安全な書き込み可能 RAM であることを使用者が確認した場合の例です。アドレスは予約されたユーザー領域ではありません。

```vtl
  :=-4096,256
  :=$F001,$FF
  ?=:(-4096)  ; 0
  ?=:($F001)  ; 255
```

Rust reference では `Machine` が独立した65536 byteの仮想メモリを所有し、初期値はすべて0です。同じ `Machine` の `execute_source` 呼び出し間でも保持し、`@`、register、host memory とは独立しています。6502 では CPU の実アドレス空間に直接アクセスし、RAM、ROM、MMIOなどの応答はターゲットに依存します。処理系の領域と重なることもあり、Rust と同じ初期状態や `@` との物理的独立は保証されません。どちらもアドレスを保護せず、処理系の動作に必要な領域を破壊した後の正常実行は保証されません。6502 のバス動作と配置の確認方法は [6502 README](6502/README.md) を参照してください。

### Value stack

VTLXX の procedure / primitive は共通の value stack を使います。

引数個数や戻り値個数の arity metadata は持ちません。stack effect は programmer contract です。

```text
; ( address value -- )
```

call / return 時に data stack は自動 cleanup されません。callee が残した値は caller からそのまま見えます。

## Source の基本規則

### Statement

基本形は 1 文字の target と `=` です。

```text
target=rhs
```

例:

```vtl
  A=1
  B=A+2
  ?=B
```

### Logical line と複数 statement

physical newline が logical line の終端です。

同じ logical line では、空白または tab が statement separator になります。

```vtl
  A=1 B=2 C=A+B
```

一方、statement 内部に構文上の whitespace は置けません。

```vtl
  A=B+1
```

は有効ですが、次は無効です。

```text
A = B + 1
```

logical line の先頭・末尾 whitespace は無視されます。行頭 indentation は表示上のものだけで、scope や control flow の意味を持ちません。

### Comment

`;` から logical line の終端までが comment です。

```vtl
  A=1 ; initialize A
```

double-quoted string 内の whitespace と `;` は内容として保持されます。

```vtl
  ?="hello; world"
```

現在の string output sugar は ASCII のみで、escape syntax はありません。

## Expression

VTLXX の expression は、小さい parser と source role binding で構成されています。

主な value:

| surface | 意味 |
| --- | --- |
| `123`, `-7`, `$ACE1` | 十進または16進 integer literal |
| `$` | 待機文字入力 |
| `A` .. `Z` | register read |
| `AH`, `AL` .. `ZH`, `ZL` | register の上位・下位 byte の read |
| `!` | PRNG PrimaryRead（xorshift16 から次の値を読む） |
| `'c'` | ASCII文字リテラル（文字 `c` の byte 値） |
| `@(expr)` | storage read |
| `:(expr)` | byte 直接読み取り（AppliedRead） |
| `(expr)` | grouping |

16進リテラルは `$` に続く ASCII 大文字の `0..9` / `A..F` を1〜4桁で書きます。先頭の0も1桁として数え、5桁以上、小文字、符号付き16進数は使えません。十進リテラルの範囲は従来どおり `-32768..32767` です。通常式で値を読む位置の `$` は、直後が16進数字ならリテラル、そうでなければ待機文字入力です。`$-1` は入力値から1を引く式です。名前付き整数、静的バイト列、直接ラベルのリテラル位置では裸の `$` は使えません。

```vtl
  A=$       ; 1 byte 入力（NULを読み捨て、EOFは-1）
  ?=A       ; 入力値を十進表示
  $=$41     ; 文字 A を出力
```

文字列とコメント内の `$` はリテラルや入力として解釈しません。

### Cell の byte 読み書き

A〜Z に隣接する大文字 `H` / `L` は同じ Cell の上位 / 下位 byte を指します。通常の16 bit 式の中で読むと、0..255 の Cell として計算します。一方、`AH=` や `AL=` の右辺は最初から **8 bit 式** です（[ADR #1064](https://github.com/kkismd/vtlxx/issues/1064)）。指定した byte だけを書き換え、他方の byte と値 stack はそのままです。

```vtl
  A=$12FF
  B=AL+1        ; 通常の16 bit 式: B=256
  AL=AL+1       ; 8 bit 式: A=$1200。桁上がりを上位へ伝えない
  AH=AL         ; 旧 AL を読み終えてから AH に書く
```

8 bit 式の先頭には 0..255 の整数（定義済み整数名を含む）、Cell の byte、固定アドレス読取り `:(.BASE)`、または下位 byte を添字にした読取り `:(.BASE,IL)` を書けます。通常文の先頭には storage の `@L(s)` / `@H(s)`、または定義済み静的バイト列の `.NAME(s)` も使えます。これらの読取りを演算子の右側や固定8bit手続きに書くことはできません。続く演算は `+ - & | ^ << >>` で、左から順に8 bitで計算します。シフトの右側には後述の定数だけを指定できます。他の演算子の右側には整数・Cell の byte・固定アドレス読取りが使えますが、添字付き読取りは使えません。raw 読取りを記述順に行い、その後で一度だけ代入します。indexed アクセスの MMIO 上の制約は固定8bit手続きと同じです。

通常文の byte 代入は文ごとに新しい値から始めます。`AL=~`、`AL=()`、`AL=1,2`、`AL=B`、`AL=(AL+1)/2` などはエラーで、16 bit 式には切り替わりません。16 bit の計算が必要なら、例えば未使用の W を使い `W=(AL+1)/2 AL=WL` と書けます。通常の `A=~` は従来どおり値 stack を使います。固定8bit手続きでは、初期化済みの作業値 `~` を同じ手続き内で引き続き利用できます。

主な binary operator:

| operator | 意味 |
| --- | --- |
| `+` | add |
| `-` | subtract |
| `*` | multiply |
| `/` | divide |
| `%` | remainder |
| `&` | bitwise AND |
| `\|` | bitwise OR |
| `^` | bitwise XOR |
| `<<`, `>>` | 左論理シフト、右論理シフト（定数回） |
| `==`, `!=` | equality |
| `<`, `<=`, `>`, `>=` | comparison |

`!` は value 位置では PRNG PrimaryRead、operator 位置の `!=` は not-equal で、両者は位置で区別されます（例: `A=!!=0` は PRNG 読取と比較、`A=1!=!` は比較の右辺での PRNG 読取）。

### 定数回の論理シフト

`<<` は左へ、`>>` は右へビットを移動し、空いた位置を 0 にします（正式採用 [ADR #1147](https://github.com/kkismd/vtlxx/issues/1147)）。通常式では raw 16 bit、通常の byte 代入と固定8bit手続きでは raw 8 bit の幅から出たビットを捨てます。符号拡張や回転はしません。例えば `$FFFF>>4` は `$0FFF`（4095）ですが、符号付き除算の `-1/16` は 0 です。`/` と `%` の意味は変わりません。

回数には十進リテラル、大文字の16進リテラル（例：`$F`）、または先に定義した整数名を **1個** 書きます。8 bit は **1..7**、16 bit は **1..15** です。`0`・`-0`・負数・幅以上の値、Cell、入力、stack、静的バイト列、括弧で囲んだ式は回数にできません。回数はコンパイル時に確定し、実行時に読んだり stack に積んだりしません。通常16 bit では左辺を一度評価して値 stack の先頭だけを結果に置き換えます。既存の値を使う `~=~>>1` は空なら underflow、実際に値を積む式は対象の容量を超えると overflow です。byte 式のシフトは値 stack を使わず、通常の代入では文ごとに新しい作業値から始め、固定手続きでは初期化済みの `~` を続けて使えます。

```vtl
.SH := 4
  AL=BL>>1+2     ; (BL >> 1) の後で 2 を足す。AH は変えない
  N=(K>>.SH)-7   ; K の raw 16 bit を右へ 4 桁ずらしてから 7 を引く
```

通常の比較演算子は従来どおりです。Cell byte selector から始まる通常 IF の限定条件（例：`%=AL>>1 [ ]`）、整数宣言の右辺、静的バイト列の要素、通常8 bit 式の storage byte 読取りや部分書込みで純粋な operand を1個だけ取る位置には、シフト式を追加していません。通常16 bit 式を取る `%=(AL>>1) [ ]` や `*=AL>>1 [ AL=0 ]` は使えます。

### ASCII文字リテラル `'c'`

`'c'` は、引用符で囲んだ印字可能 ASCII 1文字を、その byte 値の整数リテラルとして書く surface です。payload は `0x20`〜`0x7E` の1 byteで、`'` 自身は payload にできません（値 39 が必要な場合は整数 `39` と書きます）。escape syntax はありません。`'\'` は backslash 1文字（92）です。

```vtl
  $='.'
  C='Q' R=C=='Q'
```

`'c'` は式の中で使える通常の整数値です。`?="..."` の string output sugar とは異なり、string は出力専用の sugar で runtime value にはなりません。

### Operator precedence

現在の VTLXX では、binary operator ごとの precedence はありません。operator は同じ優先順位で**左結合**です。

```vtl
  A=2+3*4
```

は `(2+3)*4` と評価され、`20` になります。

通常の算術優先順位が必要なら grouping を明示します。

```vtl
  A=2+(3*4)
```

これは `14` です。

bitwise 演算も同じ優先順位で、例えば `B|C&D` は `(B|C)&D` です。実行時の operand は左から右へ評価し、短絡しません。シフトの回数は実行時の operand ではありません。

専用の bitwise NOT はありません。`B^-1` または `B^$FFFF` で全16 bitを反転できます。例えば mask `M` を使う操作は次のように書けます。

```vtl
  B=B|M       ; set
  B=B&(M^-1)  ; clear（全16 bitの mask を反転）
  B=B^M       ; toggle
  T=(B&M)!=0  ; test
  C=B&(M^255) ; 8 bit に限定した clear（B と M が 0..255 の場合）
```

単項 minus 演算子はありません。`-7` のような負の integer literal は使えますが、`-A` は使えません。

### 名前付き整数

トップレベルの source sequence で `.NAME := expression` と書くと、コンパイル時に計算した整数に名前を付けられます。参照するときも `.NAME` と書きます。定義は runtime code を生成しません。

```vtl
.WIDTH := 8
.HEIGHT := 8
.SIZE := .WIDTH*.HEIGHT
.BASE := $CAFE
.NEXT := .BASE+$1
.END := .BASE+.SIZE-1
.LOOP := 1
  A=.BASE
^=.LOOP
  #=.LOOP
```

名前本体は ASCII 大文字で始まる 2〜16 byte の `[A-Z][A-Z0-9_]+` で、接頭の `.` は長さに含めず、名前表にも保存しません。1文字の `A`〜`Z` は従来どおり register です。右辺には符号付き十進リテラル、16進リテラルまたは定義済み整数名を1個以上書き、`+`、`-`、`*` でつなげられます。十進リテラルは `-32768..32767` の範囲で、負号を付けられるのは十進リテラルだけです。演算子に優先順位はなく左から評価し、各演算は signed 16-bit Cell で wrap します。例えば `2+3*4` は `20`、`32767+1` は `-32768` です。

右辺の途中に空白・タブ・改行は入れられません。括弧、除算、剰余、比較、bitwise 演算、文字リテラル、register、入出力、乱数、stack、静的バイト列名や添字は使えません。例えば `.AA:=1 +2`、`.BB:=(1+2)`、`.CC:=-.AA` は不正です。これは通常式の grouping や除余を制限するものではありません。静的バイト列の要素や直接ラベルに式を使うこともできません。静的バイト列の要素に定数名も使えません。

宣言の前後は通常の statement と同じ区切りを使います。例えば `A=1 .MAX:=10 B=.MAX` や `.MAX:=10 .MIN:=-1` のように同じ行に書けます。`.` と名前、`:` と `=` はそれぞれ連続させ、`:=` の前後には ASCII space / HTAB を入れられます。式の直後には空白、改行、`;` コメントまたは source の終端が必要です。旧宣言 `==NAME,value` と、`.` を付けない複数文字の定数参照は受理しません。式の等価比較 `==` は引き続き使えます。

定義後の RHS 式、数値ラベルの `^=` と `#=` から参照できます。手続きや anonymous block の中で定義することはできません。未定義名・自己参照・前方参照と同名の再定義は compile error です。異なる名前に同じ値を指定できます。名前付き整数を `^=` / `#=` のラベルに用いる場合も、解決後の範囲は `0..32767` です。

名前表は compile-run の source processing 中だけ存在し、runtime に名前や表を残しません。Rust の `execute_source` では呼び出し1回ごとに表を作ります。手続きの本体は定義時に解決済みの値を保持しますが、別の `execute_source` 呼び出しで名前を再利用するには再定義が必要です。6502 は整数と後述の静的バイト列を合わせて compile-run あたり最大128件受け付け、Rust reference はこの件数上限を設けません。

### 名前付き静的バイト列

トップレベルで `.NAME := [...]` と定義し、定義後に `.NAME(index)` で読みます。整数と同じ名前規則・名前空間を使い、重複、前方参照、種類の異なる参照は compile error です。`.NAME()` による長さ取得はありません。

通常の Cell byte 代入の先頭（例：`AL=.TABLE(IL)+1`）では、添字は Cell byte または 0..255 の整数・定義済み整数名に限ります。値 stack を使わず、長さ外・空列は固定添字でも実行時の範囲エラーとなり、代入先は更新しません。通常16bit式の `A=.TABLE(expr)` の添字式・stack効果は変わりません。

```vtl
.WIDTH := 5
.LEVEL := ["#####" "# @ #" "#$ .#"]
.PATTERN := [$00, $18 " " $00FF]
$=.LEVEL(0) $=.LEVEL(.WIDTH+2) ?=()
```

これは `#@` と改行を出力します。要素は十進数または16進数の `0..255`（`$00FF` は可、`$0100` と `$FFFF` は不可）、または印字可能 ASCII の二重引用文字列で、空列も使えます。空白・改行または comma で区切り、文字列外の `;` は行末までコメントです。文字列に escape や改行は使えません。要素はそのまま連結され、改行や終端 byte は追加されません。`[` は `:=` と同じ物理行に置き、内容は複数行にできます。長さは最大 32768 byte で、実際の target 容量にも制限されます。

添字は 0 始まりで、読み取った byte は符号なし `0..255` の Cell になります。負の添字、長さ以上の添字、空列の読み取りは runtime error です。失敗した読み取りは添字を含む stack を変更しません（添字式の先行する副作用は残ります）。可変 Cell の循環 storage `@` と異なり、静的バイト列は書き換えや循環を行いません。

Rust では完成済み手続きが元のデータを保持し、別の `execute_source` で同名を再定義しても参照先は変わりません。6502 はコードとデータを共有する 24 KiB の生成イメージに private に格納し、容量不足を compile failure とします。6502 は source 全体の compile が失敗すると実行を開始しません。仕様は採用 ADR [#618](https://github.com/kkismd/vtlxx/issues/618) を参照してください。

### Comma operand

comma は operand を左から右へ評価し、値を stack に残します。tuple value は作りません。

```vtl
  @=I,V
```

は概念上 `I`, `V` の順に stack へ積み、`@` の Write binding を呼びます。

## Built-in Write surface

### Register write

```vtl
  A=42
```

RHS を評価し、結果を register `A` へ格納します。

6502 では、通常の代入が加減算1回（`D=L+R` / `D=L-R`）で完結すると、値 stack を使わずに計算します（[採用 ADR #1281](https://github.com/kkismd/vtlxx/issues/1281)）。宛先と左項は全幅 Cell、右項は全幅 Cell または符号付き十進整数（−32768..32767）です。例えば `A=A+B`、`A=B+1`、`A=A--1` は代入前の値で計算し、16 bit を超えた分は捨てます。値 stack が満杯でもこの代入は実行できます。右項が16進整数・定義済み整数名・文字・Cell byte の場合や、括弧・後続の演算・comma を含む式には従来の式評価を使います。

### Storage write

```vtl
  @=10,42
```

stack effect は概念上:

```text
( address value -- )
```

### Byte write

`:=address,value` は byte 直接書き込みです。読み取り `:(address)` の stack effect は `( address -- byte )`、書き込みの effect は `( address value -- )` です。operand は左から右へ評価され、余剰 operand や下位 stack は自動 cleanup されません。`:` は PrimaryRead や binary operator ではなく、空の `:()` は式に使えません。

必要な値が stack にない場合は runtime underflow となり、その操作は stack を変更せず対象アドレスにアクセスしません。既に評価した operand の入力などの副作用は rollback されません。

### Decimal output

```vtl
  ?=-12
```

signed decimal text を出力します。

### Character output

```vtl
  $=$41
```

Cell の low 8 bits を 1 byte として出力します。この例は `A` を出力します。

### String output sugar

```vtl
  ?="hello world"
```

quoted ASCII bytes を順に character output します。string は一般の runtime value ではありません。
actual 6502 compiler でも同じ構文を使用でき、改行は自動追加されません。

### Newline

```vtl
  ?=()
```

LF (`10`) を 1 byte 出力します。

`?=` は現在は無効です。

## Stack 接続

通常の statement は概念上、

```text
RHS を評価して stack に置く
    ↓
target の Write binding が消費する
```

という形です。`~` はこの途中状態を source から直接使うための surface です。

### `~=expr`: 結果を stack に残す

```vtl
  ~=A+1
```

RHS を評価しますが、Write target へ渡しません。そのため結果は stack に残ります。

comma と組み合わせれば複数値を残せます。

```vtl
  ~=10,20
```

### `target=~`: 既存 stack を target へ渡す

```vtl
  A=~
```

新しい RHS value を生成せず、現在の stack top を `A` の Write semantics へ渡します。

source-defined procedure に対しても同じです。

```vtl
  p=~
```

procedure が何値を消費するかは、その procedure の stack-effect contract に従います。

byte 書き込みにも `:=~` を使えます。`:=()` は operand を追加せず呼び出し、既存 stack の上位2 Cellを address と value として消費します。どちらも必要な値が不足すれば underflow です。

### RHS root の `~`

RHS の先頭に `~` を置くと、既存 stack top を最初の value として expression を続けられます。

```vtl
  A=~+2
```

既存 stack top が `10` なら、`A` は `12` になります。

この `~` は expression の任意位置で使える一般 value ではありません。RHS root の先頭に限定された structural surface です。

## Numeric label と jump

### Label definition

```vtl
^=10
  A=A+1
```

直接数値ラベルには十進または16進リテラルを使い、範囲は `0..32767` です（`$7FFF` は可、`$8000` と `$FFFF` は不可）。定義済みの名前付き整数も指定できます。同じ executable owner 内で一意でなければなりません。

### Unconditional jump

```vtl
  #=$A
```

同じ owner の numeric label へ jump します。forward / backward の両方を使えます。

label は top-level と source-defined procedure で別 namespace です。

### RETURN `#=()`

```vtl
  &=p [
    ?=1
    #=()
    ?=9
  ]
  p=()
  ?=2
```

`#=()` は現在の手続きから呼出元へ直ちに戻ります。IF / While の入れ子の中でも、最も内側の block や loop ではなく手続き全体を終了します。RETURN 自身の stack effect は `( -- )` で、値スタックを変更しません。実行済みの register、storage、output の副作用も保持します。

トップレベルでも使用でき、その場合は現在の top-level chunk だけを終了します。後続の手続き定義などで分割された独立 chunk は、driver が通常どおり呼び出します。これはプログラム全体を終了する命令ではありません。

`#=n` は従来どおり owner-local label への GOTO です。RETURN は label や fixup を使わず、backend の既存 RTS を出力します。通常の手続き / chunk 末尾に自動追加される RTS も維持されます。

## IF / While

### IF `%=`

`%=` は condition に続けて必須の then block と、省略可能な else block を取ります。condition が 0 以外なら then、0 なら else を実行します。else がなければ 0 のときは何も実行しません。

```vtl
  %=A<10 [
    B=B+1
    ?=B
  ]
```

6502 では、通常 IF の条件全体が `%=A<B`、`%=X>=-1`、`%=A>B`、`%=X<=.LIMIT` のような単一の大小比較なら、値 stack を使わずに符号付き16 bitで比較します。左辺は全幅 Cell、右辺は全幅 Cell、十進整数、16進整数、または定義済みの整数名です。たとえば `%=A<$8000` の右辺は −32768 として比較します。同じ左右辺の形で `==` または `!=` を使う場合も直接分岐します。こちらは大小ではなく16 bitの一致・不一致で判定するので、`%=A==$FFFF` では A が −1 のとき真です。満杯の値 stack でも条件を評価でき、既存の値を消費しません。先頭が括弧の条件、複合条件（例：`%=A<B+1`）、While、比較結果を値として使う式はこの直接分岐の対象外です。

条件の先頭が隣接した Cell byte selector（`AL`、`AH` から `ZL`、`ZH`）なら、selector 単独の非ゼロ判定、または `== != < <= > >=` と右辺1個だけを許します。右辺は selector、0〜255 の整数リテラルまたは事前に定義した同範囲の整数名です。比較は符号なしで、値 stack を使用せず、Cell も更新しません。たとえば `%=AL>ZH [ ... ]` は満杯の stack でも条件を評価できます。裸の Cell を右辺にした `%=AL==B`、raw read、一般式や範囲外の値は compile error です。16 bit の通常式を使う場合は `%=(AL)==B` や `%=(AL+1)` のように括弧から始めます。`%=A==BL` や `%=~` も従来の通常条件です。

then / else はどちらも `[ ... ]` anonymous block に限ります。単独の ordinary statement は arm にできません。

```vtl
  %=A<10 [
    B=1
  ] [
    B=2
  ]
```

then block の次の source form が `[` なら、その block を else として1つだけ読みます。それ以外の form は IF の後続として残します。改行、空行、comment は else の区切りになりません。else opener の後で block が不正なら IF 全体が compile error です。

```vtl
  %=A [
    B=1
  ]
  ; この comment を挟んでも次の block は else
  [
    B=2
  ]
```

block は入れ子にでき、`[` は `]` で閉じます。`[` / `]` は空白または logical-line separator で独立した token にします。同じ行にも書けますが、複数行形式を推奨します。quoted string や comment 内の delimiter は認識されません。stack 接続には `~` を使います。body argument を要求していない位置に bare delimiter を置くことはできません。`|= ... =|` は anonymous block として使えません。

anonymous block は独立した procedure や runtime value ではありません。surrounding executable owner の code へ inline に構築され、numeric label namespace も surrounding owner と共有します。

statement target の `%=` は IF source command です。expression 中の `%` は従来どおり remainder operator であり、意味は変わりません。

### While `*=condition`

`*=` は（先頭が byte selector の場合も）通常の RHS 式を条件とし、直後に **1つの `[ ... ]` anonymous block** を body として取ります。条件と block の間には空白または改行が必要です。単独 statement の省略形はありません。

```vtl
  A=0
  *=A<10 [
    A=A+1
  ]
```

条件式は一度コンパイルされ、その生成コードを各反復の先頭で実行します。既存の `JumpIfZero` が条件結果の 1 Cell を消費し、0なら終了、非0なら body を実行して条件を再評価します。括弧、名前付き整数、乗算も通常の RHS と同じ規則で使えます。

While は stack を自動 cleanup しません。式が必要とする stack input と副作用は通常の式規約に従い、開始前からある値や body が残した値は共通の value stack 上に残ります。body は surrounding owner の code と numeric label namespace を共有します。

空条件と zero-operand marker は不正です。旧 predicate block + body の2ブロック形式も compile error になります。statement の `*=` は native While source command、expression 内の `*` は multiplication operator です。

Rust reference と actual 6502 frontend の両方でこの構文を使います。sim65 共通適合検証では、各 While 使用 example の出力と Rust reference の結果を照合します。

## Source-defined 手続き

user-defined Write binding は、利用者向けには「手続き」と呼びます。通常の手続きは `&=name [ ... ]` で定義し、`name=RHS` または `name=()` で呼びます。例えば、次のように複数文字名を使用できます。

```vtl
  &=showval [
    ?=~
  ]

  showval=42
```

通常の手続き名は Rust reference と 6502 の両方で **ASCII 小文字 1〜8 文字**（`[a-z]{1,8}`）です。1文字名も有効で、`a` と `ab`、`read` と `reader` は別名として扱います。空名、大文字、数字、underscore、9文字以上の名前は使用できません。名前の伸長は通常の user-defined Write に限られ、A-Z register、組み込み語、`.NAME` 名前付き整数の構文は変わりません。

**手続きの定義件数は名前長とは別の制限**です。Rust reference は通常手続きに人為的な64件上限を設けず、6502初期targetは通常手続きの定義を最大64件まで受け付けます。ただしarena等の別の資源上限により、64件の定義が常に成功する保証はありません。65件目の定義ではコンパイルに失敗し、6502では生成された runtime を実行しません。テンプレート用の名前空間は採用ADR [#528](https://github.com/kkismd/vtlxx/issues/528) により廃止されています。

廃止された手続テンプレート構文（例: `&=a{} [ {}=A ]`、`a{A}=()`、`a{A}=1`）は、Rust・6502のどちらでも**コンパイル時の構文エラー**になります。通常Writeの定義と呼出は引き続き利用できます。拒否の回帰は [`tests/source_execution.rs`](tests/source_execution.rs)、[`tests/sim65_frontend.rs`](tests/sim65_frontend.rs)、[`tests/native6502_cli.rs`](tests/native6502_cli.rs) で確認します。

例:

```vtl
  ; ( address value -- )
  &=p [
    V=~
    I=~
    @=I,V
  ]

  p=10,42
```

procedure は caller と同じ value stack を使います。`p=10,42` は `10`, `42` を左から右へ stack に積んでから `p` を呼びます。

### 固定 8 bit 手続き

`&=name,8 [ ... ]` は、固定アドレスの byte 操作と Cell の byte 取得に使う手続きです（定義表記の現行根拠は採用 ADR [#849](https://github.com/kkismd/vtlxx/issues/849)、意味論は [#729](https://github.com/kkismd/vtlxx/issues/729)、indexed read/store は [#763](https://github.com/kkismd/vtlxx/issues/763)、bit 待機は [#796](https://github.com/kkismd/vtlxx/issues/796)）。名前は ASCII 小文字 1〜8 文字で、`,8` は連続した固定修飾子で、名前には含まれません。旧構文 `&=name8 [ ... ]` は受け付けず、構文エラーになります。通常手続きと同じ名前空間・定義数制限を使うため、`&=p [ ... ]` と `&=p,8 [ ... ]` は共存できません。呼出しは `p=()` を推奨します。`p=expr` や `p=~` も通常の呼出規則に従いますが、8 bit 手続き自体の stack effect は `( -- )` なので caller の未消費値は残ります。

body は空でもよく、`[` と `]` は独立した form にします。通常の statement 区切りとコメントを使用できます。body 内では次の構文を使います。store には固定 base と indexed base の2形式があります。

```vtl
  ~=byte-expression
  :=fixed-address,byte-expression
  :=(fixed-address,registerL),byte-expression
  AL=byte-expression
  AH=byte-expression
  *=fixed-address,mask,condition
```

Cell の代入先には `AH` / `AL`〜`ZH` / `ZL` を使います（[ADR #1060](https://github.com/kkismd/vtlxx/issues/1060)）。裸の `A`〜`Z` への代入はできません。固定アドレスは整数リテラルまたは事前定義済みの名前付き整数の raw 16 bit です（`-1` は `$FFFF`）。indexed address の `registerL` は A〜Z Cell の下位 byte を unsigned offset として使います。実効アドレスは raw 16 bit base と offset の和を 16 bit で wrap した値です。byte 式は即値、固定読取 `:(fixed-address)`、indexed read `:(fixed-address,registerL)`、Cell の上位・下位 byte `AH` / `AL` 等、または `~` から始まり、`+`、`-`、`&`、`|`、`^`、定数回の `<<` / `>>` を左結合で続けられます。加減算は 256 で wrap します。即値には raw 16 bit が `0..255` の符号付き十進、16進、名前付き整数を使えます（`-0` は可、`-1`、`$FFFF`、`256` は不可）。selector は register に隣接する大文字 `H` / `L` です。RHS の評価後、指定した byte だけを更新し、他方の byte と作業値を保持します。

indexed read は、`~=` や Cell の byte 代入（`AL=`、`AH=` など）の右辺の初期値として使えます。シフト以外の二項演算子の右 operand には固定読取を使えますが、indexed read は使えません。indexed store の RHS は通常の byte 式で、評価が完了してから store 時点の index Cell を読みます。index は自動更新されず、作業値 `~` は読み書きの後も保持されます。例えば次は A と B の下位 byte を別々の base に使います。

```vtl
  .BASE:=$F000
  .DEST:=$F100
  :=.BASE+1,23
  A=$0001 B=$0002
  &=copy,8 [
    CL=:(.BASE,AL)
    :=(.DEST,BL),CL
  ]
  copy=()
  ?=C ?=\",\" ?=:($F102)
```

`A=1` のため `.BASE+1` を読み、`B=2` のため `.DEST+2` に書きます。出力は `23,23` です。実行可能な同一 source の Rust / 6502 照合は [`tests/native6502_cli.rs`](tests/native6502_cli.rs) にあります。

`~` はこの body 内だけの単一の 8 bit 作業値です。入口では未初期化で、初期化前の `~` の使用はコンパイルエラーです。即値・固定 / indexed 読取・Cell byte の評価または bit 待機の成立で初期化されます。式の評価後も、固定 / indexed 書込みや Cell への代入後も保持され、初期化後の `~=~` は何もしません。手続き終了時には破棄されます。これは通常の 16 bit 式の stack 接続 `~` とは異なります。

シフトの右側は 1..7 の定数回数、他の二項演算子の右 operand は即値・固定読取・Cell byte に限ります。indexed read は seed としてのみ使えます。アドレスを計算する式（固定整数以外）、式中の空白、一般の括弧による grouping、文字リテラル、裸の register、小文字 selector、二項演算子の右側の `~`、定数宣言、label、RETURN、手続き呼出し・汎用制御構文・入れ子の block は使えません。通常式の byte selector は同じ Cell を参照しますが、固定8bit手続きの作業値や演算規則は通常式には適用されません。

`*=address,mask,condition` は固定アドレスを繰り返し読み、指定 bit の状態を待ちます。各 operand は整数リテラルまたは事前定義済みの名前付き整数で、raw 16 bit 値として address は `0..65535`、mask は `1..255`、condition は `0` または `1` です。一般式、動的・indexed address、静的 byte 列は指定できません。condition が `0` なら mask 対象の全 bit が 0、`1` なら対象のいずれかの bit が 1 で成立します。成立した read の **mask 前の byte 全体**を `~` に設定し、再読せず次へ進みます。入口で `~` が未初期化でも使え、既存の作業値は置き換わります。条件が成立しなければ無期限に待機し、timeout や yield はありません。通常手続きの `*=condition [ ... ]` とは異なる構文です。

次は RAM の初期値を明示し、即時成立した read の生値 `130` を表示します。`/tmp/wait.vtl` に保存して実行します。`$F000` は製品 CLI の link 配置では処理系・service・stack と重ならない書込み可能 RAM であることを確認しています。他の 6502 配置では使用者が非干渉を確認してください。

```vtl
  .PORT:=$F000
  .MASK:=$03
  :=.PORT,$82
  &=wait,8 [
    *=.PORT,.MASK,1
    AL=~
  ]
  wait=()
  ?=A
```

```sh
cargo run -p vtlxx --bin vtlxx -- /tmp/wait.vtl
cargo run -p vtlxx --bin vtlxx6502 -- /tmp/wait.vtl --cycle-limit 4000000
```

Rust の byte memory は静的な仮想 RAM なので、待機中に外部から値を変えられず、不成立なら終了しません。6502 は実アドレスを読むため、他の処理系領域と干渉しない配置が必要です。実機の MMIO、IRQ、NMI、DMA の動作は保証しません。

6502 では indexed read は NMOS `LDA absolute,Y`、indexed store は `STA absolute,Y` に対応します。read は page crossing 時に誤ページへの dummy read が追加され、store は常に dummy read を行います。したがって保証対象は他と干渉しない RAM / ROM の read と RAM の store です。indexed MMIO の副作用や実機 bus 動作は保証しません。固定 read/store の既存 MMIO 契約とも異なります。8 bit 手続きは汎用 loop や動的 base を提供せず、`@` / `H` index、16 bit index、indexed ALU 右 operand も対象外です。

次は非干渉な RAM に明示的に初期値を書き、固定読取と書込みを行う例です。`/tmp/inc.vtl` に保存して repository root から実行します。

```vtl
  .BASE:=$F000
  :=.BASE,10
  &=inc,8 [ AL=:(.BASE)+1 :=.BASE,~ ]
  inc=()
  ?=A ?="," ?=:(.BASE)
```

```sh
cargo run -p vtlxx --bin vtlxx -- /tmp/inc.vtl
cargo run -p vtlxx --bin vtlxx6502 -- /tmp/inc.vtl --seed 1234 --cycle-limit 200000000
```

どちらも `11,11` を出力します。ここでの `$F000` は製品 link-map と固定 seed を使うテストのために確認した領域であり、一般の target で RAM と保証されるものではありません。raw address は保護されず、アクセス先の安全性と他の利用者との非干渉は target に依存します（[#678](https://github.com/kkismd/vtlxx/issues/678)）。実機 MMIO や割込み下の動作は保証していません。

### Zero-operand invocation

operand を追加せず procedure を呼ぶには `()` を使います。

```vtl
  &=q [
    ?="called"
  ]

  q=()
```

`()` は UNIT value ではありません。「通常 operand を 0 個生成する」という source marker です。

callee が stack input を要求する場合、zero-operand call でも existing caller stack はそのまま見えます。空 stack で必要値が足りなければ通常の stack-underflow error になります。

### Definition order

source から procedure を公開するときは、本文のコンパイルと完成が成功してから binding に登録します。call site は source-processing 時に完全名を解決し、解決済みの呼出先を使用します。runtime で名前を再検索する仕組みはありません。同一完全名の再定義、未定義呼出、呼出先が後に定義される forward call はコンパイルエラーです。

依存する procedure は、callee を先に定義してください。コンパイル中に完成した手続きは後続のコンパイルから参照できますが、未完成の手続きは公開・実行されません。Rust と 6502 は source 全体のコンパイル成功後に runtime を開始するため、コンパイル失敗時には先行する実行単位も実行しません。Rust ではコンパイルまたは runtime のエラーで Machine を破棄し、正常終了時は返された Machine を再利用できます（[#743](https://github.com/kkismd/vtlxx/issues/743)）。6502 の失敗時契約は [#219](https://github.com/kkismd/vtlxx/issues/219)、[#221](https://github.com/kkismd/vtlxx/issues/221)、[#649](https://github.com/kkismd/vtlxx/issues/649) を参照してください。

### 長い通常手続名の現行サンプル

手続き数が多い例では、役割が分かる名前を使っています。[`micro_trek.vtl`](examples/micro_trek.vtl) は `random`、`longscan`、`gameend` など23手続、[`1024.vtl`](examples/1024.vtl) は `newtile`、`movegrid`、`gameloop` など9手続を定義しています。[`eight_queens.vtl`](examples/eight_queens.vtl) と [`eight_queens_storage.vtl`](examples/eight_queens_storage.vtl) は `collide`、`printsol`、`search` など、[`maze_dfs.vtl`](examples/maze_dfs.vtl) は `visit`、`pushpath`、`showlen` などを使います。

小規模な [`rpn_evaluator.vtl`](examples/rpn_evaluator.vtl) のように、短い1文字の通常手続名を残すことも有効です。通常Writeの長名・失敗時の意味論は [`tests/long_write_names.rs`](tests/long_write_names.rs)、6502の件数上限と複数chunkの実行順序は [`tests/sim65_long_write_names.rs`](tests/sim65_long_write_names.rs) で検証しています。

## Source role の用語

VTLXX の binding model は identity と source role の組です。

利用者向けには次の用語を使います。

| internal role | user-facing terminology |
| --- | --- |
| Write | 手続き |
| AppliedRead | 関数 |
| PrimaryRead | 拡張プロパティ |
| BinaryOperator | 拡張演算子 |

ただし current `main` で source から定義できる user-defined role は Write、つまり**手続きだけ**です。

関数・拡張プロパティ・拡張演算子は意味モデルと用語が決まっていますが、未実装の definition surface を推測して source に書かないでください。

## Formatting / indentation

indentation は構文ではありませんが、user-facing VTLXX source では [#200](https://github.com/kkismd/vtlxx/issues/200) の規則を使います。

### 基本

- indentation は ASCII space のみ
- tab は使わない
- 1 level は 2 spaces
- blank line に不要な whitespace を残さない
- indentation depth は owner / block nesting から一意に決め、任意にずらさない

current `main` の named procedure と numeric label では:

```text
column 0  top-level numeric label
column 2  top-level statement
          procedure start / end
          procedure-local numeric label
column 4  procedure body statement
```

例:

```vtl
  &=q [
    A=~
  ^=1
    ?=A
    A=A-1
    %=A [ #=1 ]
  ]

  A=3
  q=A
```

top-level label:

```vtl
  A=3
^=1
  ?=A
  A=A-1
  %=A [ #=1 ]
```

### Comment indentation

独立 comment は、説明対象の code と同じ indentation depth に置きます。

```vtl
^=1
  ; decrement A until zero
  A=A-1
  %=A [ #=1 ]
```

procedure body の説明なら body と同じ位置です。

```vtl
  &=q [
    ; consume the top value
    A=~
  ]
```

trailing comment は code との間に 1 文字以上の ASCII space を置きます。

```vtl
  A=A-1    ; decrement
  %=A [ #=1 ]  ; continue while nonzero
```

必要なら comment の `;` を局所的に揃えてかまいませんが、固定 comment column は設けません。

### Anonymous block の indentation

anonymous block では owner depth に block nesting depth を加えます。block に入るごとに 1 level、つまり 2 spaces 増やします。

```vtl
  %=A [
    B=1
    %=B [
      C=2
    ]
  ]
```

block 内の numeric label は意味論上 surrounding owner の label namespace を共有しますが、表示上は block nesting depth の基準位置へ置きます。

```vtl
  %=A [
  ^=1
    B=B+1
    %=B<10 [ #=1 ]
  ]
```

opener / closer の改行配置には今後評価する余地がありますが、同一 source 内では style を統一し、indentation depth 自体は #200 の rule から一意に決めます。

## Example: 1024

[`examples/1024.vtl`](examples/1024.vtl) は 4×4 の盤面で同じ数を合わせて 1024 を目指すゲームです。`H` は左、`J` は下、`K` は上、`L` は右に移動し、`R` は新しいゲーム、`Q` は終了です。小文字も使えます。各キーは1文字ずつ処理され、Enter は不要です。

Linux の端末では repository root から次のように起動します。

```sh
cargo run -p vtlxx --bin vtlxx -- crates/vtlxx/examples/1024.vtl --raw-tty
cargo run -p vtlxx --bin vtlxx6502 -- crates/vtlxx/examples/1024.vtl --interactive --raw-tty
```

6502 CLI は mos6502 を使い、リンクには cc65 が必要です。Rust CLI の非ブロッキング入力は Unix 対応であり、非 Unix ではこの example の入力方式を利用できません。raw でない通常の端末では Enter が必要になる場合があります。pipe や入力ファイルなど非 TTY の固定入力には raw 指定は不要です。

固定入力による即終了と移動・再開・終了の列について、[`tests/sim65_examples.rs`](tests/sim65_examples.rs) で Rust と actual 6502 の正常終了・stdout 一致を検証します。例えば次は改行のない固定入力で、cycle 上限を `256000000` とした一括実行です。

```sh
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/1024.vtl \
  --runtime-input crates/vtlxx/tests/fixtures/1024_moves.txt \
  --cycle-limit 256000000
```

## Example: Micro Trek

`micro_trek.vtl` は通常起動時にseed入力を求めず、ゲーム操作を直接受け取ります。再現実行では汎用CLIの `--seed N` を指定してください。

```sh
printf 'X\n' | cargo run -p vtlxx --bin vtlxx -- \
  crates/vtlxx/examples/micro_trek.vtl --seed 0
```

6502 CLI でも同じ `--seed N` を指定でき、seed行をruntime入力へ含めません。stdinの先頭byteが最初のゲームコマンドになります。入力がEOFの場合もゲーム初期化と `COMMAND :` 表示の後に正常終了します。

## Example: Eight Queens

[`examples/eight_queens.vtl`](examples/eight_queens.vtl) は current VTLXX の user-facing example です。

次をまとめて使っています。

- A-Z register
- storage
- source-defined procedures for board writes, collision checks, output, and search
- shared value stack
- IF `%=` and While `*=condition` with anonymous blocks
- decimal / newline output
- formatting / indentation rule

手続きは callee-first で定義し、stack effect と共有 register / storage の読み書きを source comment に記載しています。探索・衝突判定・解の表示では anonymous block と structured control を使い、numeric label / jump は使っていません。

実行:

```sh
cargo run -p vtlxx --bin vtlxx -- \
  crates/vtlxx/examples/eight_queens.vtl
```

92 個の解を列挙し、最後に解数 `92` を出力します。

[`examples/eight_queens_storage.vtl`](examples/eight_queens_storage.vtl) は、列ごとの候補と解数を storage に置き、現在の候補だけを短時間 register に読み出す別例です。同じ92解を逐一表示します。

## Example: Mandelbrot

[`examples/mandelbrot.vtl`](examples/mandelbrot.vtl) は 16-bit 整数と固定小数点乗算で、79 列 × 25 行のマンデルブロ集合を ASCII 描画します。入力は不要です。

```sh
cargo run -p vtlxx --bin vtlxx -- crates/vtlxx/examples/mandelbrot.vtl
cargo run -p vtlxx --bin vtlxx6502 -- crates/vtlxx/examples/mandelbrot.vtl --cycle-limit 1200000000
```

6502 CLI では既定の cycle 上限を超えるため上記の上限を指定します。出力行末の空白は描画の一部です。

## Example: 固定迷路の DFS

[`examples/maze_dfs.vtl`](examples/maze_dfs.vtl) は、固定 4×4 迷路を再帰を使わずに探索します。迷路、訪問済み状態、現在の経路、各深さで次に試す方向を別々の indexed storage 領域に置きます。右から進んだ cell 2 の行き止まりで一度戻り、goal への経路の cell 数 `7` を表示します。

この例では `.VISITED_BASE`、`.PATH_BASE`、`.DIRECTION_BASE` を定義し、storage 領域の基点を手続き内から参照します。

```sh
cargo run -p vtlxx --bin vtlxx -- \
  crates/vtlxx/examples/maze_dfs.vtl
```

## Example: 固定 token 列の RPN evaluator

[`examples/rpn_evaluator.vtl`](examples/rpn_evaluator.vtl) は source 自身が indexed storage に `3 4 ADD 2 MUL 7 SUB` を初期化し、共有 value stack を operand stack として評価して `7` を表示します。operator 手続きはそれぞれ `( lhs rhs -- result )` で、token は program counter で順に読みます。

```sh
cargo run -p vtlxx --bin vtlxx -- \
  crates/vtlxx/examples/rpn_evaluator.vtl
```

## VTLXX source を書くときの確認事項

新しい VTLXX source を追加・変更するときは、少なくとも次を確認してください。

1. current Tracker で、その surface が `main` に実装済みか確認する。
2. statement 内へ whitespace を入れない。
3. binary operator の通常の precedence を仮定せず、必要なら `(...)` を使う。
4. procedure の stack effect を comment で明示する。
5. procedure 呼び出しは callee-first の定義順を守る。
6. numeric label は executable owner ごとの local namespace として扱う。
7. indentation は 2 ASCII spaces 単位で #200 の owner rule に従う。
8. 未実装の関数・拡張プロパティ・拡張演算子を推測で書かない。
9. current code / tests / accepted ADR と README が食い違う場合は、README を正本として扱わず差分を確認する。
