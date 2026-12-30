# UGK! ハンドブック

この章では、UGK!（ウゴケ）で **7 と 5 を足し、答えが NES の RAM に残るプログラム**を書きます。ファイルが生成できたことと、生成したコードが正しく動いたことを、別々に確かめます。画面やパッドはまだ使いません。

初めてなら上から順に進めてください。作業中に引くなら、[推奨コードスタイル](language.md#style)、[完全なソース](#最初のプログラム)、[生成コマンド](#コンパイルする)、[結果の読み方](#6502で答えを読む)、[エラーの直し方](#エラーを読んで直す)、[次に読むもの](#次に読むもの)へ直接進めます。

## 書く前に

UGK! は NES の NMOS 6502 用の独立した言語処理系です。PC 上の Rust ホストがソースを渡し、**6502 アセンブリで書かれたコンパイラ**を走らせます。Rust 版コンパイラが別にあるわけではなく、VTLXX との互換性もありません。

- `byte` は 8 ビット、`word` は 16 ビットです。変数には静的に記憶領域が割り当てられます。宣言と値の初期化は別です。
- `A`、`X`、`Y` は変数名ではなく物理レジスタです。コンパイラはレジスタを自動退避せず、式を値スタックに積みません。
- 通常の演算文は一文につき基本演算が一つです。計算を組み立てるときは、中間値をどこへ書くか決めて文を分けます。

## 準備する

以下は **Linux の同じシェル**で、リポジトリのルートから実行します。Git、C コンパイラ、make、Rust stable と Cargo（edition 2024 対応）、Python 3（`venv`・pip 付き）が前提です。検証環境の Rust は 1.101.0 です。Windows ネイティブでの完成ファイルの公開には未対応です。Windows を使う場合の Linux 環境（例：WSL2）とネイティブ実行は区別してください。

公式手順と同じ cc65 のコミットから、アセンブラとリンカだけを作ります。ツール、例題、生成物は一時ディレクトリ内に置きます。すでに同じコミットの `ca65` と `ld65` が PATH にある場合は、次のブロックの `git init` から `export PATH` までを省略できます。

```sh
set -eu
d=$(mktemp -d)
git init -q "$d/cc65"
git -C "$d/cc65" fetch --depth=1 https://github.com/cc65/cc65.git 555282497c3ecf8b313d87d5973093af19c35bd5
git -C "$d/cc65" checkout --detach FETCH_HEAD
make -C "$d/cc65" -j2 ca65 ld65
export PATH="$d/cc65/bin:$PATH"
ca65 --version
ld65 --version
rustc --version
python3 -m venv "$d/venv"
"$d/venv/bin/python" -m pip install py65==1.2.0
cd crates/ugk
cargo build --workspace --locked
```

cc65 の版は表示名（`V2.18` など）ではなく上のコミットで特定します。ここから先の作業場所は **`crates/ugk`** です。リポジトリのルートとは別の Cargo workspace と lockfile を使用します。

## 最初のプログラム

次は断片ではなく、コンパイルできる**完全なプログラム**です。

```sh
cat > "$d/main.ugk" <<'UGK'
byte total;
proc main(clobber A) {
  total = 7;
  total = total + 5;
  return;
}
entry main;
UGK
```

1. `byte total;` は通常 RAM に 1 byte を確保する宣言です。このソースでは最初で唯一の通常 RAM 変数なので、現行の配置ではアドレス `$0300` になります。
2. `total = 7;` で初期値を明示し、次の一文で 5 を加えます。これらのメモリへの転送・加算は内部で A を使うため、手続きに `clobber A`（A を変更してよい）を宣言します。期待する答えは十進の **12**、16 進の **`$0C`** です。
3. `entry main;` は、すでに定義した入出力レジスタなしの通常手続き `main` を開始先に指定します。`return;` は 6502 の RTS で呼出元へ戻る文です。entry から戻ると NES 側のランタイムが終了処理に入り、停止ループに留まります。PC のプロセスを終了する文でも、数値を画面に表示する文でもありません。

## コンパイルする

```sh
cargo run --locked --bin ugk6502 -- compile "$d/main.ugk" --format prg -o "$d/game.prg"
cargo run --locked --bin ugk6502 -- compile "$d/main.ugk" --format nes -o "$d/game.nes"
wc -c "$d/game.prg" "$d/game.nes"
```

| 形式 | 長さ | 用途 |
| --- | ---: | --- |
| `prg` | 32,768 B | 生のプログラム領域。次節で CPU に読み込む。単独では NES イメージではない。 |
| `nes` | 40,976 B | NES 2.0 ヘッダ 16 B ＋同じ PRG 32 KiB ＋ CHR-ROM 8 KiB。上の指定では CHR は全ゼロ、ミラーリングは vertical。 |

形式は拡張子から推測されません。`--format` を明記します。`--max-cycles N` を使う場合、正の十進整数 N は **6502 コンパイラ自身**の実行上限です。省略時は固定上限なし。生成したゲームの実行時間とは別です。

## 6502で答えを読む

コンパイラとは別の NMOS 6502 エミュレータ（py65）で、完成した PRG の entry を実行します。未初期化 RAM をゼロだと思い込まないよう、通常 RAM を最初に `$A5` で満たします。以下の観測関数は後で別のプログラムにも使います。

```sh
cat > "$d/observe.py" <<'PY'
from pathlib import Path
from py65.devices.mpu6502 import MPU

def run_entry(path):
    prg = Path(path).read_bytes()
    assert len(prg) == 32768
    cpu = MPU(pc=0x8100)
    cpu.memory[0x8000:] = prg
    cpu.memory[0x0300:0x0800] = [0xA5] * 0x500
    cpu.memory[0:2] = [0, 0]  # runtime の busy、frame_ready
    cpu.sp = 0xFF
    cpu.p = (cpu.p | cpu.INTERRUPT) & ~cpu.DECIMAL
    assert cpu.memory[cpu.pc] == 0x20  # JSR entry
    for _ in range(1000):
        cpu.step()
        if cpu.pc == 0x8103:
            assert cpu.sp == 0xFF
            return cpu
    raise AssertionError("entry が 1000 命令以内に戻らなかった")
PY
cat > "$d/check.py" <<'PY'
from pathlib import Path
from observe import run_entry

d = Path(__file__).parent
raw = (d / "game.prg").read_bytes()
nes = (d / "game.nes").read_bytes()
assert len(nes) == 40976 and nes[:4] == b"NES\x1a"
assert nes[16:16+32768] == raw and nes[16+32768:] == bytes(8192)
cpu = run_entry(d / "game.prg")
print(f"total={cpu.memory[0x0300]} SP=${cpu.sp:02X}")
assert cpu.memory[0x0300] == 12
PY
"$d/venv/bin/python" "$d/check.py"
```

期待する表示は `total=12 SP=$FF`。現行配置の `$8100` で startup の JSR を実行し、entry の RTS が戻った先 `$8103` で止めています。SP、割込み禁止（I=1）、十進モード解除（D=0）、ランタイムの 2 byte は RESET 後に相当する前提です。この観測は **通常処理の命令と RAM の確認**で、RESET ベクタからの起動、NMI、PPU・APU、実機の検証ではありません。

## エラーを読んで直す

先ほどの完全例の 4 行目だけ、右辺の `total` を未宣言の `missing` に変えます。同じソースの失敗時に、①新規出力が作られず、②以前の完成出力も壊れないことを確認します。

```sh
sed 's/total + 5/missing + 5/' "$d/main.ugk" > "$d/bad.ugk"
cp "$d/game.prg" "$d/before.prg"
if cargo run --locked --bin ugk6502 -- compile "$d/bad.ugk" --format prg -o "$d/bad.prg"; then
    echo 'エラーになるはずです' >&2; exit 1
fi
test ! -e "$d/bad.prg"
if cargo run --locked --bin ugk6502 -- compile "$d/bad.ugk" --format prg -o "$d/game.prg"; then
    echo 'エラーになるはずです' >&2; exit 1
fi
cmp "$d/before.prg" "$d/game.prg"
```

この例の診断は `ugk6502: compiler error 03 (name): …/bad.ugk:4:11 (flat byte 58)` です。一時ディレクトリ名は実行ごとに変わります。`4:11` は元ファイルの **4 行目、11 バイト目**（ともに 1 始まり）、つまり `missing` の先頭です。`flat byte 58` は結合ソース内の 0 始まりの位置で、列番号とは異なります。

修正は、存在しない名前を宣言済みの `total` に戻すことです。修正したファイルを実際にコンパイルし、再び 12 を確かめます。

```sh
sed 's/missing + 5/total + 5/' "$d/bad.ugk" > "$d/fixed.ugk"
cargo run --locked --bin ugk6502 -- compile "$d/fixed.ugk" --format prg -o "$d/game.prg"
"$d/venv/bin/python" "$d/check.py"
```

この出力保持は Linux で検証済みの単一完成ファイルを公開する契約です。コンパイラ内の状態の巻き戻しや、電源断への耐性を意味しません。

## 次に読むもの

- **分岐と繰り返しを書く：** [完全例 `ug02.ugk`](../examples/ug02.ugk) は `while` で 5 を 3 回足し、`if` でさらに 1 を足します。`n` は 3、`acc` は 16、X は 3 になるはずです。[製品 README の演算・構造制御](../README.md#一文一演算と構造制御ug02) に操作表と観測結果があります。同じ観測関数で確かめられます：

```sh
cargo run --locked --bin ugk6502 -- compile examples/ug02.ugk --format prg -o "$d/ug02.prg"
"$d/venv/bin/python" - "$d" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from observe import run_entry
cpu = run_entry(Path(sys.argv[1]) / "ug02.prg")
result = (cpu.memory[0x0300], cpu.memory[0x0301], cpu.x)
print("n=%d acc=%d X=%d" % result)
assert result == (3, 16, 3)
PY
```

- **手続きやデータ配置を組み合わせる：** [UG03 の完全例](../examples/ug03.ugk) と [製品 README の横断実行例](../README.md#ug03の横断実行例)。
- **書ける文・組合せを調べる：** [言語リファレンス](language.md)に、型・記憶・合法なオペランド・手続きと `using`・診断をまとめました。
- **NESの機能を使う：** [NESで入力を読み、次の画面を公開する](nes.md)へ。右入力でスプライトを移す実ROMをビルドして、画面が切り替わる条件を確かめます。

### 何が実装・検証済みか

この章の初版は main [`5d64eff`](https://github.com/kkismd/vtlxx/commit/5d64eff41e16cb4014b82effd48742cdfa434fcc) を対象としました。[UG02](https://github.com/kkismd/vtlxx/issues/1266)・[UG03](https://github.com/kkismd/vtlxx/issues/1306) に続いて、[UG04](https://github.com/kkismd/vtlxx/issues/1332) の独立CPU位相試験 [#1337](https://github.com/kkismd/vtlxx/issues/1337)、エミュレータ上の実ROM試験 [#1338](https://github.com/kkismd/vtlxx/issues/1338) が統合されました。各章の例は main [`31393de`](https://github.com/kkismd/vtlxx/commit/31393deacbf31e45ee7006c03f4d632ce1d43f27) の処理系でも再現しています。横断検証の記録は [PR #1351](https://github.com/kkismd/vtlxx/pull/1351) と[製品README](../README.md#ug04横断検証と実機での確認)にあります。[#1339](https://github.com/kkismd/vtlxx/issues/1339) を含むUG04のソフトウェア作業6件は完了しました。ただしFamicom/NES本体の物理RESET試験は未確認で、利用者の承認により後工程 [#1353](https://github.com/kkismd/vtlxx/issues/1353) に持ち越しています。

### 仕様の根拠と各章の読み方

[UGK! の開発規約](../AGENTS.md)は作業の進め方、採用 ADR は意味論の正本、[実装](../asm/)と[テスト](../tests/)は現行動作の根拠、[Tracker](https://github.com/kkismd/vtlxx/issues/1069) は進捗を示します。このハンドブックは書き方・確かめ方を説明するもので、新しい仕様を定めません。

| 調べたいこと | 根拠となる採用 ADR |
| --- | --- |
| 独立処理系・値幅・一文一演算 | [構成 #1074](https://github.com/kkismd/vtlxx/issues/1074)、[型と記憶 #1102](https://github.com/kkismd/vtlxx/issues/1102)、[式 #1109](https://github.com/kkismd/vtlxx/issues/1109)、[操作表 #1246](https://github.com/kkismd/vtlxx/issues/1246) |
| entry・レジスタの変更許可 | [宣言 #1192](https://github.com/kkismd/vtlxx/issues/1192)、[呼出規約 #1165](https://github.com/kkismd/vtlxx/issues/1165)、[構文 #1237](https://github.com/kkismd/vtlxx/issues/1237) |
| ソースの結合・診断・ROM | [字句と import #1243](https://github.com/kkismd/vtlxx/issues/1243)、[完成出力 #1265](https://github.com/kkismd/vtlxx/issues/1265)、[配置 #1256](https://github.com/kkismd/vtlxx/issues/1256)、[起動・終了 #1234](https://github.com/kkismd/vtlxx/issues/1234)、[NMI #1230](https://github.com/kkismd/vtlxx/issues/1230) |

各章では **完全例と断片**を区別します。完全例は掲載ソースから正式 CLI で生成し、仕様から求めた期待値を独立に照合します。誤り例には診断の原因と修正方法を添え、確認したコミット、根拠と観測範囲（CPU・NES エミュレータ・実機のいずれか）を明記します。
