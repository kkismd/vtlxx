# indexed byte 実験の測定

これは #755/#758 の実験であり、正式な言語仕様の採用判断ではない。NMOS 6502 命令モデルで、PPU・dummy bus access・実機・割込みは測定していない。固定アドレスのテスト RAM は実 NES の配置ではない。#754 の測定データと区間に対応させ、生成後の命令列を書き換えずに実行する。

## 再現

Linux、ca65/ld65、Python 3、Rust と `mos6502 = 0.10.1` が必要。次は既存でない出力ディレクトリを指定する。frontend の作業ツリーをそのまま計測するため、確定後は対象 commit を checkout してから実行する。

```sh
python3 docs/research/byte-index-poc/measure.py /tmp/vtlxx-758-measure
python3 docs/research/byte-index-poc/product_sizes.py /tmp/vtlxx-758-sizes
```

計測器は raw image とラベルのみ追加した image が一致することを確認する。$A000..$A0FF に `(3*x+5*y)%4`、$A500/$A600/$A700/$A800 に各 ID の tile 11+10*ID+[0,1,2,3] を置く。行 y=3 は32 B、列 x=3 は30 B、出力は $B000 から。期待値は入力式から別途計算し全出力と A〜Z の全 Cell 最終値を照合する。生成コード全体と各 phase の cycles、stack pointer を表示する。コンパイル前には入力配置を書き換えない。対象領域はこの raw link の segment と重複しない。

## 結果

frontend 作業ツリー（base `7a1e93fcf5c402e65e12362fc5ac00536dbf6008`）、ca65/ld65 V2.18、mos6502 0.10.1。値は main 手続き入口から RTS 完了までで JSR は含まず、#754 と同じ。normal は1個集約し通常16bit側で I/J を更新、byte は既存8bit加算で更新、unroll は4個ずつ集約し列末尾3個を別手続きで処理する。全生成 B は空 chunk と呼出しを含む arena 使用量。

| 対象 | 方式 | main cycles | 集約 body B | 全生成 B | source B | compile cycles |
|---|---|---:|---:|---:|---:|---:|
| 行32 B | normal | 24,880 | 32 | 174 | 132 | 42,584 |
| 行32 B | byte | 14,112 | 65 | 167 | 141 | 45,414 |
| 行32 B | unroll | 5,196 | 257 | 359 | 395 | 113,087 |
| 列30 B | normal | 23,374 | 32 | 174 | 132 | 42,584 |
| 列30 B | byte | 13,279 | 65 | 167 | 141 | 45,414 |
| 列30 B | unroll | 4,375 | 257 + 193 | 559 | 670 | 187,416 |

行の通常16bit直接記述の最良値 56,576 cycles/228 B と、手続き分割した比較基準 67,136 cycles は #754 の別 fixture であり、この normal 行を通常16bit比較と呼ばない。#754 の手書き置換による byte 行14,112、unroll行5,196・列4,375と actual の値は一致した。手書き置換と actual は別の証拠である。全 runtime phase は main に加えて runtime の入口等を含み、行では上表に53 cycles、列 unroll では65 cyclesを加える。

raw link の資源（byte、arena 含む BSS）は以下。frontend は宛先種別・宛先 Cell 番号・一時 Cell 番号に各 1 B を追加し、既存の宛先 base 2 B を再利用する。arena 自体は不変。最小 stack pointer は compile phase で $E3（入口 $FD、26 B 差）、runtime は $F1（入口 $FB、10 B 差）。これらは fixture の観測値であり、最悪深さの証明は別の `frontend-stack.md` と linked audit を参照。

| | main | emitter 後 | frontend 統合後 |
|---|---:|---:|---:|
| CODE | 7,557 | 7,628 | 7,760 |
| RODATA | 50 | 50 | 50 |
| ZP | 108 | 108 | 108 |
| BSS | 29,299 | 29,299 | 29,302 |

## 適用範囲と未測定

256 B を超える map には複数の固定 base 窓と通常16bit側の選択が必要。例えば 16×32 の512 B を上下256 Bに分け、行16以降は別固定 base を使う。`window0/1` fixture は異なる内容の2窓を通常 IF で選び、各窓の index 17 から同じ出力位置へ1 byteを転送し、隣接7 byteと全 Cell を確認する。各 body 11 B、全生成111 B、source 117 B、compile 37,657 cycles、main は初期化を含み810/811 cycles。body 単独はRTS込み21 cycles。行・列の窓切替、窓の算出、複製量、分割や dirty 管理の費用をこの1回から一般化できない。画面境界を横断する帯は両窓に分割し、方向反転時は準備済み座標を再確認する。

可変属性位置では shadow の index J について quadrant 0/1/2/3 ごとに mask $FC/$F3/$CF/$3F と配置済み palette を用い、`~=:($B000,JL)&mask|palette`、`:=($B000,JL),~` で他の6 bitを保持する。`attribute0..3` fixture は通常 IF で4通りを選択し、初期 $AC の index 3 に palette 2 を設定する。対象の他6 bit、隣接7 byte、全 Cell を検証。固定色・位置 index の例で main は初期化を含みそれぞれ1,047/1,048/1,048/1,049 cycles、各 body 15 B（4本計60 B）、全生成203 B、source 261 B、compile 80,521 cycles。1 body はRTS込み25 cycles。palette の動的読出し・配置や実帯の更新件数、dirty 検出の費用は含まない。#754 の566/536 cyclesは固定位置の手書き置換でありこの値と直接比較できない。

行 unroll の5,196に JSR 6を加え、#754 の通常属性49,462と固定転送等440を4 frame に均等分散し、共通796を各 frame に引く仮定では残りは `29780-796-(5202+49462+440)/4 = 15208` cycles/frame。選択・入力・音・ゲーム・NMI遅延・dirty 管理は含まず、余裕の保証ではない。反転や画面端では準備期限を確保できない場合がある。未測定費用をゼロとみなして一般化しない。

## レビュー後の帯・属性測定

`measure.py` の追加 fixture は実生成コードをそのまま実行する。対象は PR head `04cd32af5556accdb80fb47ab6bdb95ef3ec901f` 上の frontend と今回修正した計測 fixture、ca65/ld65 V2.18、mos6502 0.10.1。再現コマンドは上記と同じ。リンク map で $A000..$A1FF、$A500..$A803、$B000..$B0FF の全域と全 segment の非重複を確認し、service $FFEF..$FFF2 と分離する。計測器のラベル追加画像が製品画像と一致することも確認する。

* 512 B の 16×32 map の x=3、y=15..29 の15メタタイルから縦帯30 Bを作る。各地形 ID は `(3*x+5*y+floor(y/16))%4`、位置別 tile table を参照し、通常16bit側で I<256 により窓を毎回選択する。I は243から483まで更新、8bit body は IL を使い、J は出力30まで更新する。境界前1個・境界後14個を通り、15回という端数を含む。窓切替後の ID は誤って第1窓を読んだ値と異なることを確認し、全30 Bと後続2 B、全 Cell を照合。RTS込み主手続き 24,028 cycles、compile 76,499 cycles、source 250 B、生成全体263 B。固定窓 body は54 B×2、重複の追加分54 B（各定義後の追加 RTS を除く）。map 512 B、tile table 論理16 B、出力32 Bを使用し、table の物理配置は4ページ分で空きがある。通常側選択・呼出し・I更新の費用は測定値に含むが、その各部分の独立差分は未測定。
* 属性は通常側で4 quadrant を選択し、shadow index 1/3/5/7、palette ID 1/2/3/0を扱う。各 body が位置別 palette table から動的に取得し、隣接 quadrant の6 bitを保持する。4 quadrant のすべてで対象 bit が実際に変わることを確認し、他の6 bitと隣接を含む32 B 全体および全 Cell を照合。RTS込み 4,794 cycles、compile 172,671 cycles、source 544 B、生成全体637 B、body 26 B×4。shadow 32 B、palette table 論理16 Bを使用。これは4件の代表例であり、8件・全行の測定値ではない。4 body の複製と通常側選択を含む。palette table は4ページに置いており、その配置の実 ROM 費用は領域の詰め方に依存する。

次は実測値を使う静的な期限例であり、実フレーム計測ではない。帯と属性各1回にそれぞれ JSR 6 を加えると 28,834 cycles。4 frame に均等分割できると仮定すると各 7,208.5 cycles、共通796 と列転送を最終 frame に追加しても最大約8,428 cyclesで、29,780から約21,352 cycles残る。2px/frame の4 frame期限、1px/frame の8 frame期限では、例えば前者は各 frame 約4メタタイルと属性1件、後者は帯を2メタタイル程度ずつ分割する。ただし測定した一体手続きは分割再開を実装しておらず、再呼出し・端数・buffer公開の追加費用は未測定であり均等分割は下限の算術例である。通常時は事前準備した帯を期限前に公開する。窓境界では上記の1+14個の選択が必要で、反転や軸変更では座標・方向を照合し不一致なら古い帯を破棄して再準備する。残期限が足りなければ移動を待つ必要がある。分割管理・dirty 判定・queue・入力・音・ゲーム・NMI遅延・実機と動的座標の導出は未測定であり、残りを実際の余裕と保証しない。
