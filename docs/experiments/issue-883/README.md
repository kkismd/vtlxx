# 通常 byte selector の正式実装測定（#883）

対象は main `16a59031e7e920d33f3b0d905a4f1ef91ad6601c`、Linux x86_64、ca65/ld65/sim65 V2.18 (Ubuntu 2.19-1)、rustc 1.99.1、cargo 1.99.1。正式 frontend/emitter/runtime を同一 sim6502 image に link し、[#877 訂正資料](https://github.com/kkismd/vtlxx/tree/05cd177e9722e52cfed9d9585a4488775eae569d/docs/experiments/issue-877)の7組を現行実装で再測定した。これは直接命令断片やA専用実験helperの値ではない。

```sh
cargo build -p vtlxx --bin vtlxx6502
python3 docs/experiments/issue-883/measure.py /tmp/vtlxx-883
```

[results.csv](results.csv) に旧式と新式、生成 chunk の全bytes、skip/run総cyclesを保存した。[evidence.json](evidence.json) には各 stdout（生成bytesとsim65のcycle表示はhex）、stderr、status、別途実行した正しさ検査の出力を保存した。[measure.map](measure.map) は実linkの配置である。`rt_load_reg_byte=$1e55`、`rt_store_reg_byte=$1e5c` と生成 JSR のoperandが一致する。末尾 RTS は生成量から除く。

コンパイル後 `rt_init`、stack sentinel `$1357`、対象Cellの初期化を行い、depth 1で同じ生成文を実行またはskipする。両経路は同一image・source・初期状態で、生成bytesとstatusも一致する。空chunkの同一image校正は skip 333256 / run 333284、差28 cycles。各実測値は `run - skip - 28` で、生成文のhelper呼出しを含み、compile、初期化、観測、driver/chunkの呼出しと復帰を除く。別の正式CLI実行では同じ初期状態・生成文を用い、全26 Cellとsentinelを独立期待値に照合した。旧式と新式は同一linkで測定し、Aは順に `$1234/$ABCD/$1234/$1234/$1234/$1234/$12FF`、異なるCellのcopyではB=`$ABCD`、その他B=0、C–Z=100–123。負raw値 `$ABCD` の上位readは符号補正を識別する。CLI検査のseedは0で、測定imageはentropyを使用しない。

| 操作 | 旧式 bytes / cycles | 新式 bytes / cycles | 追加peak depth 旧 / 新 |
|---|---:|---:|---:|
| `B=AL` | 20 / 345 | 10 / 142 | 2 / 1 |
| `B=AH` | 40 / 1938 | 10 / 142 | 2 / 1 |
| `AL=1` | 30 / 531 | 12 / 117 | 2 / 1 |
| `AH=1` | 30 / 531 | 12 / 117 | 2 / 1 |
| `AL=BL` | 38 / 741 | 10 / 124 | 3 / 1 |
| `AH=AL` | 30 / 1212 | 10 / 124 | 2 / 1 |
| `AL=AL+1` | 48 / 941 | 20 / 324 | 3 / 2 |

peak depthは文の静的な評価順による初期depthからの増分。旧式と新構文はoverflow可能性が異なるため、透過最適化ではない。例えばincrement 100回なら差は約61,700 cyclesで、全frame約29,780 cyclesの約2.1回分、VBlank約2,273 cyclesの約27回分に相当する単位費用の換算である。実ゲームで100回実行すること、VBlank内実行、60 Hz達成や固定8bit制御の採否を意味しない。#872の予算と#875の追加最適化を検討する際の材料である。compile単独cyclesはこのrunnerに開始・停止の独立した計測点がなく未測定であり、skip/run総cyclesをcompile単独と扱わない。実機は未検証。

## 正式 NES cross の配置

`link.py` は6502 READMEの正式raw/cross link手順と同じsource順・define・cfgを使う。次のコマンドを対象checkoutで実行し、同じツールと定義で版を比較する。

```sh
mkdir -p /tmp/vtlxx-link
python3 docs/experiments/issue-883/link.py /tmp/vtlxx-link
```

[現行map](cross-current.map) と [READMEの歴史基準 `ca33326392b5eccbdcb8e737a9c7fdec7cfe4466` のmap](cross-baseline.map) のcross実体は8369→8619 B。HOST_CODE 6609→6834 B（+225）、TARGET_CODE 1632→1657 B（+25）、HOST/TARGET RODATA、ZP 108 B、HOST BSS 4227 B、TARGET BSS 527 B、arena 24576 Bはサイズ不変。arena `$9ffa..$fff9`、target BSS `$0300..$050e`、stack `$0100..$01ff`、OAM `$0200..$02ff` は重複しない。歴史基準からの+250 Bには他の変更を含み、#881/#882の同一条件sim65 object差（runtime CODE +25 B、emitter +37 B、frontend +157 B、計+219 B、他segment増分なし）とは比較基準が異なる。+219 BをNES runtime常駐増分として扱わない。新selectorの共通helper本体は常駐CODEに含まれ、各生成呼出しは5 B。helper入口〜RTSは静的read 60 / write 48 cycles、`LDX`/`JSR` 8 cycles別であり、上表の文全体の測定値とは別である。

通常helperは既存value stackを使い、readは1 Cell追加、writeは1 Cell消費する。追加領域はなく、helperのJSR/PHAとfrontend接続後のguard根拠は [stack監査](../../ecvtl-6502-stack-guard.md) を参照。通常helperと同じCellをNMIで共有することは対象外。
