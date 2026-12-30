# UGK! 言語リファレンス

**どこに値を置くか → どの幅で計算するか → どのレジスタを変更するか**の順で文を組み立てます。初めてなら[クイックスタート](README.md)で、正式 CLI と CPU で値を読む手順を用意してください。

| 書きたいこと | 引く場所 |
| --- | --- |
| 名前を付け、複数ファイルに分ける | [字句・宣言・import](#names) |
| 配列を走査し、手続きに分ける | [完全例1](#walk)、[記憶と添字](#memory)、[呼出し](#call) |
| 代入・演算・比較の組合せを選ぶ | [操作表](#ops)、[分岐・ループ](#control) |
| 桁上がりを残す、上下バイトを読む | [幅の変換と完全例2](#width) |
| A/X/Y を保持する、ポートを読む | [保護と変更許可](#regs)、[MMIO](#ports) |
| 拒否された文を直す | [誤りと修正](#errors) |

<a id="names"></a>
## 字句・宣言・import

- 名前は ASCII の `[A-Za-z_][A-Za-z_0-9]*`、1～63 **byte**、大小を区別します。予約名は完全一致で `A X Y byte word zp oam const rom mmio read write readwrite proc nmi entry in out clobber using call return if else while do widen lo hi wait_frame`。例えば `a` は A ではありません。
- 整数は十進か `$FF` のような16進で 0..65535。文脈の幅を超えた即値はエラーで、暗黙切捨てはありません。`-` は二項減算だけです。空白は半角スペース・タブ・LF・CRLF。`#` から行末までコメント（日本語可）。BOM・NUL・単独 CR は不可。演算子は最長一致で `<<`、`<=`、`<+>` などの途中に空白やコメントは置けません。
- 宣言・代入・call・return 等は `;` まで。改行では文が終わりません。`if` 等の閉じ括弧 `}` の後に余分な `;` を置かず、空文も書きません（後判定の `do … while 条件;` は例外）。
- トップレベルは宣言、手続き定義、entry 指定だけです。定数・配列・手続き等は同じ名前空間を使い、**使うより前に定義を完了**します。再帰・相互再帰・前方宣言はありません。`entry main;` は先に完成した入出力なしの通常手続きを1つ選びます。root に一度書き、依存ファイルには書きません。ホストが依存ファイルを文法解析するわけではなく、コンパイラは結合後の一意性を検査します。
- グローバルの `const COUNT=3;` は型なしの整数即値に名前を付けます。右辺は整数または先行する完成 const（定数式や自分自身は不可）。RAM やデータ用 PRG を消費しません。配列長・添字・シフト回数でも、その場の範囲制約が残ります。
- ホストに複数ファイルを渡すには各ファイル**冒頭**（空行・行頭コメントは可）に、1行で `#@import "lib/move.ugk"` と書きます。パスはそのファイルを基準にした UTF-8 相対パス、区切りは `/`。末尾コメントやエスケープは不可。依存を記載順・依存先優先で展開し、同じ canonical path は一度だけです。循環・欠落・本文開始後の行頭指示ならコンパイラを起動しません。結合後は最大65,535 Bの単一ソースです。

<a id="walk"></a>
## 完全例1：word 配列を走査して和を求める

次を `walk.ugk` として保存します。2要素の和は **250 + 450 = 700**、上位 byte は **2**。手続き `next` は X を1進め、結果を X に残す契約です。

```text
word dist[2];
word sum;
byte result;
proc next(in X; out X) { X++; }
proc main(clobber A,X) {
    X=0;
    dist[0]=250;
    dist[1]=450;
    sum=0;
    while X<2 {
        sum=sum+dist[X];
        using X { call next; }
    }
    result=hi(sum);
    return;
}
entry main;
```

確認方法（`crates/ugk` から。例のソースとクイックスタートの `observe.py` を `$d` に置きます）：

```sh
cargo run --locked --bin ugk6502 -- compile "$d/walk.ugk" --format prg -o "$d/walk.prg"
(cd "$d" && "$d/venv/bin/python" -c 'from observe import run_entry; c=run_entry("walk.prg"); assert (c.memory[0x300:0x307],c.x)==([0xfa,0xc2,0,1,0xbc,2,2],2)')
```

`dist` の RAM は `FA C2 | 00 01`（下位2個 | 上位2個）です。隣接する2 byte を1要素と見なしてはいけません。その後ろの **scalar** `sum` は `BC 02` と隣接します。X が2になれば条件が偽なので、範囲外の `dist[2]` は読みません。

<a id="memory"></a>
## 記憶と添字

| 宣言の断片 | どこに何があるか |
| --- | --- |
| `byte n;`、`word pos[3];` | 通常 RAM `$0300..$07FF`。byte は8 bit、word は16 bit。 |
| `zp byte ready;`、`zp word tmp;` | 明示したゼロページ `$02..$FF`。`$00..$01` はランタイムに予約。空の領域に word 配列だけを置いても最大127要素。 |
| `oam sprites;` | global に高々1個。`$0200..$02FF` の書込み可能な byte[256]（OAM シャドウ）。実際の PPU OAM への DMA は別操作。OAM 未宣言でもこのページと物理スタック `$0100..$01FF` は他用途に使えません。 |
| `rom tiles={0,$21,3};`、`rom title="MAZE";` | global の読取り専用 byte 配列。長さ1..256。数値列は0..255の整数・先行 const、末尾カンマ不可。ASCII は1物理行の印字可能文字（引用符を除く）。エスケープなし、バックスラッシュは1 byte、暗黙 NUL・長さ byte・タイル変換なし。 |
| `mmio write data=$2007;` | [固定ポートの名前](#ports)。宣言は RAM の割付けでも書込み命令でもありません。 |

RAM/ZP は領域別に宣言順で連続割付けし、整列・暗黙の他領域への移動・動的確保・自動初期化はありません。PRG の利用者領域 `$8200..$FFF9` には、手続きと `rom` のデータを宣言順に置きます。CPU の PRG ROM と、PPU の CHR パターン／VRAM を混同しないでください。

- 配列は `1..256` 要素。長さ1でも `a[0]` が必要で、`a` 単独は値ではありません。添字は0始まり。整数または先行 const の固定添字はコンパイル時検査。動的添字は **物理 X または Y のみ**で、実行時に `i < 長さ` を守る責任は書き手にあります。自動範囲検査・丸め・折返しはありません。
- word scalar は `base` に下位、`base+1` に上位。長さ N の word 配列は要素 i の下位が `base+i`、上位が `base+N+i`。転送・加減算の途中を割込みから見えなくする保証はありません。
- 手続きの**先頭**だけに `byte/word`・その配列（`zp` 可）の local を宣言できます。入れ子のブロックは宣言スコープではありません。local は同名 global より優先し、同一スコープでの重複は不可。別の手続きの同名 local は別の固定番地です。復帰で名前が外から見えなくても**値は呼出し間で残ります**。初回値や呼出しごとの初期化を仮定しないでください。

<a id="ops"></a>
## 操作表：その文型で何が書けるか

以下は[採用済みの統合操作表 #1246](https://github.com/kkismd/vtlxx/issues/1246)のプログラム用索引です。**表に含まれない組合せは使わず、複数の文に分けます。** 保護と変更許可も[別に検査](#regs)されます。

| 記号 | 意味 |
| --- | --- |
| K / G | 文脈の幅に収まる整数 literal または先行 const ／物理 A・X・Y |
| Bf / Bi / B | 書ける byte（RAM/ZP scalar または固定添字要素）／ X・Y 添字要素／両者。要素には OAM も含む |
| Rf / Ri / R | 読み専用 ROM の固定添字要素／ X・Y 添字要素／両者 |
| W / Ws | RAM/ZP の word scalar または固定・動的添字の word 要素／そのうち添字のない scalar のみ |

**byte 転送** `宛先=入力;`。C は暗黙に変更してよいレジスタ（「なし」は明示宛先まで不変という意味ではありません）。

| 入力 → 宛先 | C | 判断の目安 |
| --- | --- | --- |
| K/Bf/Rf → G、G → Bf | なし | 固定位置とレジスタ |
| 同じ G → G、A ↔ X/Y | なし | 同じレジスタでも書込み許可は必要 |
| X ↔ Y | A | A を経由するので `using A` 内は不可 |
| Bi/Ri → A、または添字**以外**の X/Y | なし | `Y=table[X];` は X を保持 |
| Bi/Ri → 添字**自身**の X/Y | A | `X=table[X];` は古い X で読んで X に返す |
| A → Bi ／ X/Y → Bi | なし ／ A | 同じ配列でも入力 reg で異なる |
| K/B/R → B | A | メモリへの転送。ROM は入力だけ |
| 読み MMIO → G ／ G → 書き MMIO | なし | MMIO は一方だけ |
| 読み MMIO → B ／ K/B/R → 書き MMIO | A | 詳しくは[ポート](#ports) |

**同幅の演算・条件**。5演算は加減算 `+`・`-` とビット演算 `&`・`|`・`^`。演算結果は byte で mod 256、word で mod 65536。シフトは論理シフト（空く側を0で埋める）です。

| 操作 | 入力 → 宛先 | レジスタの結果・暗黙変更 |
| --- | --- | --- |
| byte 5演算 | 左 K/B/R/G、右 K/B/R → A/B。左 A なら宛先も A | 宛先 A は明示結果 A のみ。宛先 B は暗黙 A |
| byte `<< >>` | 左と宛先は byte 5演算と同じ、右は K（1..7） | 同上 |
| 独立 `++`・`--` | X/Y/Bf → 同じ対象 | X/Y は明示結果。Bf は reg 変更なし。A、Bi、ROM、word、MMIO は不可 |
| word 転送／5演算 | 入力 K/W（5演算は左右とも）→ W | 暗黙 A。word 配列要素同士でも可 |
| word `<< >>` | 左 Ws、右 K（1..15）→ Ws | 暗黙 A。整数だけを左に置く、または配列要素をそのまま shift するのは不可 |
| byte 比較 | 左 G、右 K/Bf/Rf。左 A のみ右 Bi/Ri も可 | 暗黙変更なし |
| byte 比較 | 左右 K/B/R。ただし両方 K は不可 | 暗黙 A |
| word 比較 | 左右 K/W。ただし両方 K は不可 | 暗黙 A |

比較はいずれも符号なしの `== != < <= > >=`。**条件だけ**に使い、数値の真偽結果は作りません。少なくとも一方の宣言から幅が決まり、異幅・右物理 reg・両辺定数は不可です。`X<tbl[Y]` が必要なら前もって右要素を byte scalar に移します。一般括弧式・演算の連鎖・入れ子・暗黙の幅変換・自動一時変数はありません。

<a id="control"></a>
### 分岐・ループ（構文の型、完全例ではありません）

| 書式 | 動き |
| --- | --- |
| `if 条件 { 文 } else { 文 }` | 真なら先のブロック。else は省略可。複合条件は入れ子の if に分ける |
| `while 条件 { 文 }` | 先に判定するので0回もある |
| `do { 文 } while 条件;` | 先に本体を1回実行し、真の間繰り返す |
| `return;` | 値を返す式ではなく、内側の if やループからも**手続き全体**を抜ける。通常末尾も RTS。return 後の文もコンパイル時に検査 |

<a id="width"></a>
## 幅の変換と完全例2：8 bit の桁上がりを残す

| 文型 | 入力と宛先 | reg の扱い |
| --- | --- | --- |
| `dst=widen(b);` | K（0..255）/B/R/X/Y をゼロ拡張して Ws へ | 暗黙 A |
| `dst=lo(w);`・`dst=hi(w);` | Ws または K（0..65535）の下位・上位を G/B へ | G は宛先だけ変更。B は暗黙 A |
| `dst=l<+>r;` | 左 K/B/R/X/Y/Ws、右 K/B/R/Ws、宛先 Ws。少なくとも片側が byte。K は常に byte（両方 K も可） | 暗黙 A。上位へ桁上げ、結果 mod 65536 |

word 同士なら通常の `+`。word 配列要素の上下を見るには、まず word scalar へ転送します。逆に `hi(w)=b;` のような部分書込みはありません。[幅変換 #1228](https://github.com/kkismd/vtlxx/issues/1228)は旧 #1221 を置換しています。

次は **完全な** `carry.ugk`。二つの byte を先に byte として加算すると `250+12` が6に丸まります。`<+>` なら262を残せます。次に限定呼出し代入で下位・上位を引数に渡します。

```text
word pixels;
byte low;
byte high;
byte result;
proc advance(in X,Y; out Y) { Y++; }
proc main(clobber A,X,Y) {
    pixels=250<+>12;
    low=lo(pixels);
    high=hi(pixels);
    using X,Y { result=advance(low,high); }
}
entry main;
```

`advance` は Y だけを進め、X はそのままです。期待値：`pixels=$0106`、`low=6`、`high=1`、`result=2`、X=6、Y=2。`walk.ugk` と同じ方法でコンパイルし、`run_entry("carry.prg")` の `memory[0x300:0x305]` が `[6,1,6,1,2]` であることを確認できます。

<a id="regs"></a>
## 保護と変更許可：A/X/Y をいつ使えるか

文について **Rreg** は明示して読むレジスタ（添字を含む）、**Wreg** は明示結果 reg、**C** は裏で変更し得る reg。Wreg と C 以外の A/X/Y は保持されます。フラグ P は文をまたぐ値ではありません。手続きの入口値・結果契約は[次節](#call)。

1. 文の **Wreg と C は両方**、現在の手続きが `out` または `clobber` で許した集合に収めます。値が変わらない恒等転送も例外にしません。
2. `using X,Y { … }` は X/Y を暗黙に壊す文を拒否します。現在の保護集合 S と C は交差不可。明示書込み・結果は許可されます。`using` は保存・復元・初期化命令を発行せず、割込みを止めません。入れ子は外側と内側の和集合で、抜けると元の S に戻ります。
3. **物理 A を明記**するなら `using A` の内側で。新たに A を保護した最初の文は、古い A に依存しない通常の A 代入です。例：`A=7;`、`A=X+3;`、`A=hi(pixels);`。コメントは文ではありません。空ブロック、最初が `A=A+1;`、call、return、if、別の using では始められません。すでに A が保護された内側で再指定しても、再初期化は不要です。X/Y だけの保護には先頭代入条件はありません。
4. A の値を残したまま `X=Y;` や `sum=sum+dist[X];` は書けません（どちらも暗黙 A）。作業の順を変えるか、必要な値を明示的に RAM に格納し、保護区間を抜けてから次の仕事をします。

<a id="call"></a>
## 呼出し：レジスタを先に渡すか、引数転送を頼むか

`proc f(in X,Y; out Y; clobber A,X) { … }` の分類は **in → out → clobber** の順で各1回以下。不要な分類は省き、空なら `()`。各分類のカンマ列は非空、末尾区切り・同じ分類内の重複は不可。I（入力）/O（結果）は X/Y だけ、C は A/X/Y。O と C は排他ですが、I は O や C と重なってかまいません。O/C 外の reg は保持。すべての復帰経路で意図した結果が置かれることは書き手が確認します。

| | 明示 `call f;` | 限定 `dst=f(arg1,arg2);` |
| --- | --- | --- |
| 入力 | 呼出し前に自分で物理 I を設定。call 自身に転送なし | I の宣言順に0～2個の byte 即値・先行 const・非添字の RAM/ZP byte scalar・X/Y を準備 |
| 出力 | 結果は物理 O のまま（0個以上）。使わなくても O 全部を using に含める | 物理 O はちょうど1個。復帰後、非添字の書ける RAM/ZP byte scalar に1回格納 |
| 保護 | O ⊆ S。S と callee C は交差不可。入力だけの reg は保護不要 | I ∪ O ⊆ S。callee C が I を含むなら不可。準備・call・格納すべてが通常の許可規則に従う |

どちらも同じ実行側で先に完成した手続きへ JSR します。caller の using は callee に継承しません。限定形式は、前の準備が後の引数の旧レジスタ値を書き換え得るなら拒否します。例えば I=(X,Y) の `f(Y,X)` と `f(X,X)` は不可（先頭が恒等でも同じ扱い）。入れ替えが目的なら、先に必要な値を別々の RAM scalar に写してから渡します。配列要素・式・word を引数や結果先にしたり、式の途中で呼ぶ構文はありません。

**スタックの見積り。** 通常 entry 本体内の最大同時 JSR 段数を F とすると、NMI entry なしでは startup 分を含め `2+2F ≤ 256`（F≤127）。直列の call の回数は足しません。NMI entry があると NMI 側の最大同時段数 N も加え `14+2(F+N) ≤ 256`（F+N≤121）。これはターゲットの物理スタックの予算で、コンパイラ作業メモリ・構文ネストと別です。

**NMI の入口。** `nmi proc name(…){…}` は NMI 側からのみ呼べます。`nmi entry name(…){…}` は高々1個、I/O は空・clobber は可、他の手続きから呼べません。本文は RTS で戻り、ランタイムがレジスタを復元し RTI。`call wait_frame;` は通常側だけで使う、入出力なし・clobber A の呼出しです。古い通知では復帰せず、新しい NMI 本体終了の通知を待ちます。NMI 無効のままでは進行を保証しません。共有 RAM・描画の所有順序は別の問題です。後続の NES 章では、RESET/NMI の検証範囲・実機との差を扱います。

<a id="ports"></a>
## MMIO：副作用のある読取りと書込みを分ける

`mmio read pad=$4016;` と `mmio write strobe=$4016;` のように、global で利用者が名前と方向を宣言します。両方向可の番地なら専用 read と専用 write の別名を置けますが、同方向の重複は不可。`readwrite` は両方向を占めます。

| 対応方向 | 正規 CPU アドレス（両端を含む） |
| --- | --- |
| write のみ | $2000、$2001、$2003、$2005、$2006、$4000..$4008、$400A..$400C、$400E..$4014 |
| read のみ | $2002 |
| read / write / readwrite | $2004、$2007、$4015..$4017 |

ミラー・未使用番地・mapper は対象外。MMIO は[単純 byte 転送](#ops)の**片側**のみ、非添字の絶対アドレスです。マスクしたいならポートを1回 byte に読み、その byte に AND を適用します。実行した文の順にポートへの CPU 命令上のアクセスを各1回行い、結果を上書きする read も消しません。ハードウェアの DMA・割込み・全 dummy bus cycle・PPU のタイミングを保証する説明ではありません。

**座標計算とポートを組み合わせた実用例：** [UG03 の完全なソース](../examples/ug03.ugk) は (228,196) から3人へのマンハッタン距離を word で比較します。例えば (660,84) までは `432+112=544` で、byte では収まりません。距離は順に192、240、544、最小距離の対象を示すスロット値は2。[独立 CPU 観測](../tests/probe_ug03.py)では $4016 に 1→0 を書き、同番地を2回読む（試験値 $A1、$B2）、$2007 に 2→$C0→0 を書きます。これは座標・手続き・ポートの順序を検証する例で、ゲーム全体や実機の入力・映像ではありません。

<a id="errors"></a>
## 誤りから直し方を引く

次の表は**断片**です。宣言、同じ手続きの残りの文、必要な `out/clobber` は省いています。単に診断を消すのでなく、保持したい値と期待する幅に合わせて直してください。

| 誤り | 理由 | 修正の例 |
| --- | --- | --- |
| `call later;` を `proc later` の前に書く | 未完成名は見えない | later の定義全体を使う側より先に置く |
| byte `b` と word `w` に `w=w+b;` | 暗黙拡張なし | `w=w<+>b;` |
| `b=b+X;` | 演算の右物理 reg は不可 | 加算なら `b=X+b;`。減算なら右値を先に別の byte へ保存 |
| word 配列 `ws` の `b=hi(ws[0]);` | 固定要素でも scalar ではない | word scalar `tmp` に `tmp=ws[0]; b=hi(tmp);` |
| `using A { A=A+1; }` | 初期の A は入力にできない | 例：初期値が7なら `using A { A=7; A=A+1; }` |
| `using A { A=1; X=Y; }` | X←Y の途中で A が壊れる | `X=Y;` を保護区間の前へ移す |
| `call next;`（完全例1の next） | out X を保護していない | `using X { call next; }` |
| `result=advance(Y,X);`（完全例2の using 内） | 先に X を書くため後で使う旧 X が失われる | X/Y を別の byte scalar に記録し、それらを逆順で渡す |
| `dist[2]=0;`（長さ2） | 固定添字は範囲外 | 要素番号を0または1に直す。動的添字は自分で検査 |
| `mmio write status=$2002;` | 読取り専用ポート | 状態を読む用途なら `mmio read status=$2002;` とし、byte へ読む |

例えば完全例1の `dist[1]=450;` の添字だけを `2` にすると、正式 CLI は `compiler error 04 (semantic): …/walk.ugk:8:10 (flat byte 129)` と返します。添字を1に戻せば700を確認できます。

診断の `元ファイル:行:列` の行とバイト列番号はともに1始まり、`flat byte` は結合後の0始まりオフセットです。[クイックスタートの失敗→修正例](README.md#エラーを読んで直す)では原因トークンと、完成 PRG が壊れないことを確認できます。

| 分類 | 切り分け・次の手 |
| --- | --- |
| 02 syntax / 03 name / 04 semantic / 0B identifier length | 区切り・予約語や綴り／宣言の順序とスコープ／幅・種別・保護・ABI／63 byte 上限を確認 |
| 05 compiler work | 名前・宣言・制御ネストがコンパイラの共用作業領域を消費。ゲームの RAM や実行スタックを増やしても解決しません |
| 06 target ZP / 07 target RAM | RAM 配置を確認。ZP を通常 RAM に逃がすなら宣言を明示的に変える |
| 08 target PRG / 09 target stack | 生成コードと ROM データの総量／選んだ entry からの最大同時 call（NMI 登録も含む）を別々に確認 |
| 0A internal | ソースの資源超過として処理せず、再現入力・CLI 版と診断を添えて報告 |
| host エラー | import・結合長・ファイル・明示したコンパイル cycle 上限・公開先を確認。上限はゲームの実行時間ではありません |

Linux の正式 CLI は成功した単一ファイルだけを公開します。失敗時に新しい完成品を作らず、既存の完成出力を上書きしません。内部コンパイラの状態を巻き戻す、失敗地点から再開する、電源断でも保存する、という保証ではありません。

### 根拠と検証範囲

確認対象は main [`a31ce0d`](https://github.com/kkismd/vtlxx/commit/a31ce0d4ab0174ef756c4688b2aec7cdcc8e3fc1)。上の完全例は正式 CLI と NMOS 6502 の通常実行で確認済みです。UG04 の割込み位相全体や Famicom 実機での動作を意味しません。[UG04 Tracker](https://github.com/kkismd/vtlxx/issues/1332)で最新の状態を確認できます。

- 字句・宣言・import：[名前と scope #1192](https://github.com/kkismd/vtlxx/issues/1192)、[宣言 #1241](https://github.com/kkismd/vtlxx/issues/1241)、[字句 #1243](https://github.com/kkismd/vtlxx/issues/1243)、[結合 #1084](https://github.com/kkismd/vtlxx/issues/1084)。
- 操作・記憶：[操作表 #1246](https://github.com/kkismd/vtlxx/issues/1246)（同幅・異幅・制御・変更レジスタの各 ADR への索引付き）、[実装](../asm/)、[要素](../tests/probe_elements.py)・[word](../tests/probe_words.py)・[幅変換](../tests/probe_widths.py)の観測例。
- call と NES：[ABI #1165](https://github.com/kkismd/vtlxx/issues/1165)、[構文 #1237](https://github.com/kkismd/vtlxx/issues/1237)、[MMIO #1212](https://github.com/kkismd/vtlxx/issues/1212)、[呼出し](../tests/probe_calls.py)・[MMIO](../tests/probe_mmio.py)・[NMI](../tests/probe_nmi.py)の検証。
- 資源と出力：[コンパイラ資源 #1263](https://github.com/kkismd/vtlxx/issues/1263)、[診断と公開 #1265](https://github.com/kkismd/vtlxx/issues/1265)。

MMIOを使った完全なプログラムのビルド・確認手順は [NES実践章](nes.md) にあります。
