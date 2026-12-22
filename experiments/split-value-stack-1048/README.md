# #1049：6502 値スタックを上下16 Bに分ける

**通常10,868 → 9,780 cycles（−1,088、10.0%）、ピーク16,338 → 14,914（−1,424、8.7%）。** #1045と同じゲームを正式CLIから生成し、NES上で更新2（通常）・更新1（4 NPC同時選択）を測った。JSRから復帰までの本体から、実際に入ったNMIだけを除く。[全18条件のsource/ROMハッシュ](evidence/roms.csv)。Aは18本とも#1045 Bと一致、Bは全ゲームソースがAと一致。製品への採用や描画・音声込み60 Hzを示すものではない。

## 比較・実装

専用baseは `57bbe717a9c9665568229c5057ebed8de7a4d6ba`（tree `82c7e49ed08631553061c67540993ec0bcbf73f7`）。[runner](run_split.py)は両側で[#1045のgame('B')・build('B', d)](../tile-option-inline-1014/run_inline.py)を呼ぶ。実験Aには手を加えず、Bの一時ツリーだけに[追加パッチ](compiler.patch)を適用・再構築する。実際の親/head/treeはPRに記録する。

累積13パッチは fixed/ordinary byte、storage read/write、直接byte条件（5）、push/store（2）、word/byte load、定数代入、#1022直接代入、単純減算、通常の静的byte読出し、byte seed（6）。#955・#983の別実験は含めない。

| 実体／観測者 | 物理レイアウトへの依存と対応 |
|---|---|
| runtime/state.s | depth、init、push、pop_condition、need_one/two、二項結果、Cell load/store、storage・raw peek/poke・通常静的read。真のpushは容量確認→high→low→depth公開。storeは非空確認後に読み出し、レジスタを書き、最後にdepthを減らす。rt_need_oneのX、pop_conditionのZを保持。 |
| runtime/primitives.s | 出力はtopの該当プレーンを読む。入力、EOF・非同期入力、entropyは従来の容量・provider順序のままrt_push経由。 |
| runtime/arithmetic.s／compiler | need_two/commit_binary経由のみ。共有cell_add/sub/mulは不変（D=0、Y・入力保持、結果は専用2 B、A等は非保存）。コンパイル中の別名も変更しない。 |
| compiler/emitter.s | #1028の通常indexは本物の16bit Cell。stack addressを埋める命令から2倍換算だけを除き、長256は25→22 B、短表32→29 B、genericは19 Bのまま。#1039の直接byte seed、直接byte条件、消去済みguardは触らない。 |
| 非同期・外部 | ゲームは物理stack番地を使わない。固定NMIはA/X/Y退避→専用通知→復元・RTIでstackを共有しない。raw自己観測で予約領域の物理値が違うことは想定されるが、公開Cell ABIではない。 |
| 私有の観測 | #1045のゲーム64ケースのsnapshotと#1028/#1039のfatal snapshotだけをBで論理Cell順に復元。旧condition.luaのtop読出しもB専用に直す。既存RT_TEST_PROBEのdump、rt_stack+30/+31の満杯検査、2刻みのbitwise/storage/backend試験等は旧配置用であり、旧ファイル／証跡は一切書き換えない。新しい物理番地検査は別に行う。 |

[3リンクの命令バイト](evidence/linked-code.csv)と[ZP別名](evidence/symbols.csv)：raw/sim65のphase=$08・lo=$09・hi=$19、NESは$00/$01/$11。各プレーン16 Bで、深さ0には索引せず、1..16なら(base−1)+depthは有効。pushはSTX zp,Y（4cy）、STA abs,Y（5cy）。容量16、32 B、phase共有100 B、regs・算術・周辺の既存ZP番地は不変。

## 効果と費用

[排他的費用](evidence/costs.csv)。pushは50→34、全幅storeは53→45、conditionは54→46、storage low/highは63→55 cycles/回（JSRからRTSまで）。eq/add/ltは各呼出しで16減。元来の条件・値によりeq/ltは同一版でも1回の費用が変わる。共有need_two/commitを重ねて加えていない。

- 通常：push 43回で688、store 28回で224、condition 12回で96、eq 4回で64、storage 2回で16、計1,088。
- ピーク：push 55回で880、store 31回で248、condition 15回で120、eq/add/lt 計10回で160、storage 2回で16、計1,424。
- [Aの全PC](../tile-option-inline-1014/evidence/B-attribution.csv)と[Bの全PC](evidence/B-attribution.csv)を各1回配賦。ゲーム側の転送JSRの直前1–2命令のロードをcaller-adjacent-loadとし、残りはcaller-other。A/B間で同じ動的PC・opcode・訪問数。非helperの合計は通常5,788、ピーク9,431で一致し、[費用が変わった非helper PC](evidence/layout.csv)は0件。今回のみ総差は#1048の静的予測どおりであり、全配置への保証ではない。
- [実体](evidence/images.csv)はraw/sim65/NES cross各77 B減。[区分別](evidence/segments.csv)ではNES HOST_CODE −3、TARGET_CODE −74 B、BSS/ZPサイズ不変。アドレスが動いた領域のサイズと開始番地を区別した。[ゲームコード](evidence/resources.csv)は3,618 B、使用arena 4,795/24,576 Bのまま。[compile-only](evidence/compile.csv)は同一10,933 B入力で7,427,022→7,427,202 cycles（+180）。コンパイルは高速化していない。
- [固定位相](evidence/timing.csv)：costピークwall 16,398→14,974（どちらもNMI 1回60 cycles）、通常はNMIなし。値stackは全代表更新で最大4 Cells。costの物理最小SPは通常EB→EB、ピークE5→EB、padピークE7→EB。lateではdelay中NMI 8→7回、完了後の新規通知を待って公開。SPは位相を含む実測で静的最悪値ではない。

## 試験が検出するもの

- [正式sim65](evidence/sim.csv)：各14ケース22更新＋死亡優先。[正式NES](evidence/nes.txt)：各18条件、独立した25 Cell期待値、全ROMのRESET/NMI/RTI・pad・遅延handoff。全体計測ROMにはプローブを埋めない。
- [私有試験の内訳・digest](evidence/checks.csv)。[runtime_checks.py](runtime_checks.py)は各版の実リンクしたsim65命令列を別CPUモデルに載せて、0/1/2/15/16のprefix、算術carry/borrow/符号、条件Z、実push/store順、全256番地のstorage上下、raw読書の回数、通常／非同期入力・EOF・PRNG・出力の呼出し回数と最初のfatalを実行。ディスク/乱数を含む本物のproviderと混同しない。全スロットを実push後、low 16個とhigh 16個を個別に作った期待byte列と隣接poisonで検査し、16回storeで逆順に取り出す。B私有像でhigh宛先、depth公開を個別に壊した負対照は失敗する。[実行時スナップショット抜粋](evidence/runtime.csv)の死んだスロット値はABIではない。
- [compiler_checks.py](compiler_checks.py)：通常静的readの216入力／版、frontend診断11、実際に生成した[短・長・genericの命令、容量・公開](evidence/index-owner.csv)45件。1 B不足、templateだけ入るが終端RTS不足、完了・公開、owner無し・範囲外・高位非0・空の実行を区別。stack-freeのbyte seedは別に288入力、50診断、24 owner検査。fullのseed成功／次の実pushはoverflow。比較期待は旧コードの出力から作らない。

## 再現

履歴つきLinux x86-64のcheckout。cc65 V2.19 (git 5552824)、Mesen Agent v0.1.0（archive SHA-256 bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2）、Rust/Cargo 1.100.1、Python 3.12.16、ffmpeg。ツール自体は[#1045と同様](../tile-option-inline-1014/README.md)。私有fixtureだけはpy65 1.2.0が追加で必要。

```sh
# 必要なら venv 内で python3 -m pip install py65==1.2.0
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/split-value-stack-1048/run_split.py "$out"
diff -ru experiments/split-value-stack-1048/evidence "$out/evidence"
```

正式製品の入口は `cargo build --workspace --locked`、`cargo test --workspace --locked`、Clippy、fmt。cc65のopt-in（`cargo test -p vtlxx --locked --test NAME -- --ignored --test-threads=1`）はsim65_runtime 23件、sim65_6502 15件、sim65_frontend 69件、native6502_cli 45件。nes_emulatorはnes_emulator_formal_romをexact選択して1件合格（ほか5未選択）。さらにBの一時ツリーでもnative6502_cliのraw memory、entropy、runtime input、静的read正常／失敗、bitwise、literal outputの7件を各exact選択して合格した。空の選択を成功とはしていない。

製品の既存物理レイアウト用fixture一式を候補版で使えるようにはしていない。実機、Windows、任意位相のNMI／入れ子IRQ、描画・音声・VBlank転送との同時実行は未検証。#1046/#1047、正式採用・mainへの反映は別判断。
