# #1021 全幅Cell−整数定数の直接生成

[#1012のF形調査](https://github.com/kkismd/vtlxx/issues/1012#issuecomment-7900859973)を、
[採用ADR #1022](https://github.com/kkismd/vtlxx/issues/1022)の資源契約で検証する。
Aは #1025 統合 `1f1027460cc642bcc5de034ad92c9dc6b5eec948`
（tree `b906e5b1e52f72a6146345a1753447ff6d3c01e8`）の
C3＋#1007 push/store＋#1009 全幅/byte load＋#1019＋#1024を再構築したもの。
BはAの隔離ツリーに[追加パッチ](compiler.patch)だけを適用する。
A/Bは同じ[固定ゲームソース](../byte-first-875/distance/distance.vtl)・oracle・toolchainを使用。
実験ベースは `experiment/simple-subtract-1022`。旧22 B/共有ガード案、G形、#1018、正式採用は対象外。

## 認識と資源契約

- 通常の単独全幅文 `dst=src-n` のみ（A–Z全Cell、既存符号付き十進/raw16 hex/早期解決した整数）。
  左辺atomの全幅判定が済み `-` がキャッシュ済みなら、元の7 B loadを置く地点でownerを確認し、
  排他的arena終端−14とcursorを比較する。加算でアドレスが回り込む値も通さず、cursorもreaderも変更しない。
  14 B未満なら右辺先読み前に旧load。14 B以上は候補フラグ兼左indexを既存compile scratchに留め、
  旧readerが一度だけ読んだ整数とキャッシュ済みの文末（frame EOF/SP/TAB/LF/CR/`;`）だけを使う。
- 複合・comma・byte・実入出力・storage・MMIO・group・ほかの演算は従来のemitに合流する。
  読取りのfatalは先回りさせない。名前が解決しても状態3のキャッシュが残るときは旧load→定数push→算術JSRの順で、
  14〜16 Bでは容量33、17 B以上でtransport65。reader自身が途中で切断を確定した十進/hexとは区別する。
  14 B未満なら旧最初の7 Bの容量判定が通常どおり先行する。未公開のscratchを巻き戻さない。
- emitterはA/X（raw16値）、Y（宛先index）、既存のprivate入力1 B（元index）だけを受け取る。
  `rt_regs+51` の既存リンクassertionの範囲内で実ZPアドレスを解決し、active ownerと全14 Bを再検査してから書く。
  `LDA zp(srcLo); SEC; SBC #nLo; TAX; LDA zp(srcHi); SBC #nHi; STX zp(dstLo); STA zp(dstHi)`。
  D=0で低位から高位へ借り、両元byteを格納より先に読み、低→高の順で格納する。自分自身への代入もmod 65536で同じ。
  共有ガード、NOP、旧長の予約、runtime helperや追加RAMはない。
- Bの直接形は一時値stackを使わずdepth15/16でも成功する。Aのdepth15の失敗は左slotを一つ積んだ後、
  depth16は最初のpush前。対象外の本物のpush/overflow・pop/underflowは維持。
  文の予約14 Bとownerの末尾RTS 1 Bは別であり、14 Bだけでは未公開。RTS→freeze→publishは変更しない。

## 計測

| 固定cost ROM、ゲーム本体の実CPU cycles | A | B | F形の短縮 | 配置残差 |
|---|---:|---:|---:|---:|
| 通常（update 2） | 23,090 | 21,954 | 1,136 | 0 |
| ピーク（update 1） | 49,635 | 49,635 | 0 | 0 |

唯一のゲームsiteは `step:131 F=H-1`、両cost ROMの `$a608`。
実測それぞれ22 B/304 cyclesと14 B/20 cycles、通常4回、ピーク0回。
[site](evidence/sites.csv)は独立の[排他的PC計時A](evidence/base-attribution.csv)／
[B](evidence/subtract-attribution.csv)でも一致し、同siteは条件窓外。
他命令はowner相対PCを移動後に再対応させ、[残差](evidence/other-differences.csv)はなし。
costピークwallは両49,755、NMI 2回120 cyclesを差し引いた。
[全18条件のリンク命令とPC](evidence/rom-sites.csv)・[各更新のF形実行数、PC窓・NMI控除](evidence/scenario-timing.csv)も保存。
窓はgame JSR直前から復帰先直前。driver/setup、通知待ち、入力のstrobeは本体に加えない。
ピーク本体だけでNTSC目安29,780 cyclesを19,855超える。この結果は60 Hzの達成や正式採用を意味しない。

| 資源 | A | B |
|---|---:|---:|
| 生成ゲーム本体／arena（容量24,576 B） | 3,815 / 4,992 B | 3,807 / 4,984 B |
| native CODE, raw実体（ENTRY+CODE+RODATA） | 9,436 / 9,515 B | 9,695 / 9,774 B |
| NES HOST_CODE / TARGET_CODE | 7,899 / 1,656 B | 8,158 / 1,656 B |
| 同じ10,658 Bのsim65 compile窓 | 7,222,058 cycles | 7,223,571 cycles |

shell 191 B、driver 88 B、iNES 40,976 B、ZP 108 B、raw BSS 29,323 B、HOST_BSS 4,227 B、
TARGET_BSS 527 B、全RODATA長は不変。[実リンク](evidence/segments.csv)のNES target実体もbyte一致。
値stackピークは8 Cells。costの実SP最小は通常 `$eb`／ピーク `$e7`、実padピーク `$e1`、両版同じ。
F形だけの一時値stackは2→0 Cells、局所HW stackはAの `JSR rt_sub → JSR rt_need_two/cell_sub` 最大4 B
（他のpush/STA系helperと同時に生存しない）からBの0 Bへ。

コンパイル側は `operand` の先頭/演算継続および `value` のguardを移動しない。RHSに入る時点の
演算子PHA 2 Bも既存のまま。LHSの照会・RHSのfallback flushは `value` guardからそれぞれ
JSRが最大2段（4 B）で、所有者・arena検査を通る。純粋整数の生成もreader帰還後のtail JMP、内部JSRは各1段。
新しいルーチンが次の再帰guardへ荷物を残すことはなく、既存のguard間上界24 B内。
[compile窓](evidence/compile.csv)の実SPは入口 `$fb`／最小 `$ce` 両版同じ。
割込みについては既存NMI wrapperのA/X/Y/P復帰とCell所有分離を維持し、任意の並行書込みの原子性は保証しない。

## 合否と再現

- [正式sim65](evidence/sim.txt) A/B各14ケース22更新＋死亡優先、[正式NES](evidence/nes.txt) 各18条件で
  独立25 Cell oracle、RESET/NMI/RTI、実pad strobe＋8 reads、新通知→公開を照合。
  [入力/ROM SHA](evidence/roms.csv)はA/Bの全ソース同一、Aの全18 ROMが #1025 のdirect行に一致。
- [値・状態の独立期待](evidence/value-probes.csv)はA/Z、自他alias、借り/桁あふれ、符号・hex・名前、
  depth0/14/15/16、全26 Cellと生存prefix、実push/実popを確認。非対象や続きの式の
  [実生成テンプレート](evidence/fallback-templates.csv)と[Rust CLIの共通期待値](evidence/rust.csv)も照合。
  Rustに6502固有の文内一時pushや固定容量16を要求していない。
- [同残容量での先行診断](evidence/diagnostics.csv)は66/67/65と容量33を区別し、長さ短縮で後続診断へ
  到達する意図的な差も検査。[孤立owner](evidence/tails.csv)は容量に応じた実emit、RTS、公開とownerなし拒否を確認。
  [無改変の標準frontend試験](evidence/frontend-stock.csv)は製品実装を対象とする試験を隔離C3実験ツリーへ補助的に適用。
  両版53成功、16失敗（同じ試験名）。既存C3契約との差を含み、この実験で標準suiteが全通過したわけではない。

[前提ツール](../stack-transfer-1006/README.md)と固定commitの履歴を含むLinux x64 checkoutで：

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/simple-subtract-1022/run_subtract.py "$out"
diff -ru experiments/simple-subtract-1022/evidence "$out/evidence"
```

[版](evidence/toolchain.txt)・[ソース・patch・実リンク・ツールSHA](evidence/hashes.txt)を保存。
実機、Windows、全割込み位相、描画・音声込み60 Hz、main/製品の正式採用は未確認。
