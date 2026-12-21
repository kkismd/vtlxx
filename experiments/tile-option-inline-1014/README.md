# #1041: option の地形判定を1箇所だけ展開

ピーク本体は **16,530 → 16,338 cycles（−192）**、通常は **10,868のまま**。ピークに16回通る `option → tile` の往復（JSR 6＋RTS 6）だけを除いた。地形判定自体は同じ回数、同じ費用で実行している。ゲーム生成コードは30 B増えた。

## 何を変えたか

基準は #1044 統合 `eb0086b8748fd564de36437a9466d6d7b48fab39`。[runner](run_inline.py) のAは [#1040](../tile-byte-result-1014/run_result.py) の `game('B')`、両側のコンパイラは同じ `build('B',d)`。Aの18条件すべての[source/ROM SHA](evidence/roms.csv)・Aの全PC台帳は前回Bと同じ。展開後のBは `run_inline.game('B')` と `run_inline.build('B',d)` で再利用できる。

Bは `option` の先頭の `tile=()` だけを、同じ累積ソースのtile定義から取り出した以下の文列に置き換える。run時に両定義と旧呼出しの一意性を検査する。

```text
TL=.XCOL(WL) TL=VL&240|TL TL=.MAZE(TL) TH=0
```

`%=TL` 以下、ゼロ拡張したW/V入力、合法範囲（x 0..255、y 0..223）、T全幅flag、候補順・優先、値stack効果は#1040と同じ。tile定義とmove 8箇所・fire/advance各1箇所は存続。インライン機構や新構文を作ったわけではない。全展開、正式採用、描画・音声込み60 Hzは今回の結論ではない。

## 確認

- 既存ゲーム入口を使い、[sim65各14ケース22更新＋死亡優先](evidence/sim.csv)、[正式NES各18条件](evidence/nes.txt)の25 Cell独立期待を比較。NES観測器のゲーム規則・期待状態は変えず、Bで実際のtile手続き入口の訪問数だけを更新した。両側全ROMでRESET・固定NMI退避→専用通知→復元・RTI、pad/遅延/通知handoffの既存契約を確認。固定NMI命令列にも照合。
- [私有sim65試験](inline_checks.py)はA/B各64件。[#1040の58件](../tile-byte-result-1014/result_checks.py)を両側とも同じ全幅flagの契約で再実行。地図から決めた壁/通路、上下左右と座標境界、strict midpoint、逆向き、同点先勝ち、全方向moveの第一/第二拒否、fire/advanceの命中・impact、実際に残っているstack処理を検証。さらにoption直呼び6件は異なる値のprefix16 Cellsを積み、Tの上位を非0から開始。独立期待と、実行後の全26 Cells・stackの深さ/値/順序・storage 512 Bをバイト比較。閉じた実験専用の観測で、正式NESにはプローブを加えていない。
- [生成命令と全呼出し](evidence/generated.csv)は実ROMの各ownerを命令境界で走査し、実payloadとbounds先の絶対アドレスを含むtile本体の期待33 B、末尾RTS 1 Bを確認。Bのoption先頭の33 Bも同じ期待命令、後続 `%=TL` は維持。ほか10箇所は各3 BのJSR。独立tileを残している。

## サイクルと容量

[呼出し順の観測](evidence/invocations.csv)は同じ正式計測ROMを再実行し、宿主の時刻ではなくNMIを差し引いたCPU時刻で、JSR前→tile入口→RTS→caller復帰を記録。Bの展開区間ではoption入口から後続条件直前までを実体の費用とした。[全PC台帳](evidence/A-attribution.csv)・[B台帳](evidence/B-attribution.csv)の各命令をJSR・独立/展開本体・RTS・窓外のいずれか一つに分類し、個々の呼出し順で[小計](evidence/windows.csv)を照合した。tile ownerからoption ownerへ移った命令を消滅として扱わない。

| 代表更新 | option論理訪問 | ほかのtile訪問 | JSR＋RTS（A→B） | 地形本体（両側） | 窓外（両側） |
|---|---:|---:|---:|---:|---:|
| 通常（update 2） | 0 | 6 | 72 → 72 | 256 | 10,540 |
| ピーク（update 1） | 16 | 6 | 264 → 72 | 941 | 15,325 |

今回の[総差](evidence/totals.csv)は純呼出し費用と一致。地形判定の1回の費用42または43 cycles（実データのindexed readを含む）は同じ入力順で一致し、[窓外の配置差](evidence/layout.csv)もなかった。これは別の展開や別配置でpage crossingが不変という保証ではない。

[#1042への観測値](evidence/site-counts.csv)：Bでも独立tile本体33 B（RTS込み34 B）、残る10 JSRは各3 B。それらの動的訪問数は通常・ピークとも6（moveの第3/第4 site各1、advance 4、fireと他のmoveは0）。optionは通常0/ピーク16回の論理地形参照だが、独立tileへの呼出しは0。

[生成量](evidence/resources.csv)はゲーム3,588→3,618 B、option 48→78 B、arena 4,765→4,795／24,576 B、shell 191 B・driver 88 B不変。[常駐実リンク像](evidence/images.csv)（raw/sim65/NES cross）・[セグメント](evidence/segments.csv)一致、追加RAM 0。[compile単独](evidence/compile.csv)のload入力10,897→10,933 B（+36）、7,400,281→7,427,022 cycles（+26,741）。

[本体と割込み](evidence/timing.csv)：ピークwallは16,590→16,398（両版ともNMI 60 cycles）、通常10,868→10,868（NMIなし）。値stack最大は通常/ピークとも4のまま。optionからtileへのJSRで積んでいた戻り2 Bはその経路から消えるが、cost最小HW SPは通常EB→EB、ピークE7→E5（2 B深い）、padピークE7→E7。割込み位相を含む観測値で、全体の静的上界ではない。実機、Windows、全割込み位相、描画・音声を含む期限は未検証。

## 再現

履歴つきLinux x86-64 checkout。[#1039と同じ固定ツール](../static-byte-seed-1006/README.md)（cc65 V2.19、Mesen Agent v0.1.0、Rust/Cargo 1.100.1、Python 3.12.16）で `CC65_HOME`、`PATH`、`MESEN_AGENT`、`MESEN_ARCHIVE` を設定する。

```sh
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/tile-option-inline-1014/run_inline.py "$out"
diff -ru experiments/tile-option-inline-1014/evidence "$out/evidence"
```

空の共通出力ディレクトリに対し `A`・`B` の各phaseを1回ずつ独立に実行し、最後に `report` を指定してもよい。
