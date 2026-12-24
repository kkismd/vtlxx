# #1119 迷路の表示が遅れても、Pulse 1 の周期更新を続ける

**正式NESエミュレータでは、7フレーム前の通知を捨てても音声更新は抜けなかった。** #1113と同じ20条件39更新（19種類のROM）で実行し、全39回でOAMとHUDをVBlank内に公開した。以前の通知だけのNMIは60 cycles、今回の実測は98 cycles。観測したVBlank残りの最小は **1,452 cycles**。今回確認したのは[#856](https://github.com/kkismd/vtlxx/issues/856)の既存の診断信号であり、ゲームイベント効果音やBGMの実装ではない。

## 条件と所有者

基準は[#1113](../render-hud-1113/)統合 `76cc5d91615fab75340be17915cabedd2f9a00a5`、製品mainは `2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43`。各親sourceのSHAを照合してから、[初期化とnotify](periodic.vtl)の定義と、enable直前の初期化呼出しだけを差し替えた。正式CLIは無変更。NROM-256、水平ミラー、同じ8 KiB CHR、同じ9,818 Bのゲーム本体、同じ有限tail・物理pad・遅延条件・期待状態を使用した。ゲームに所有されるA–Zやstorageは音声に貸さない。

RESETでDMC/IRQを無効にして全チャンネルを止め、既存のゲーム準備後、まだNMI無効の間に一度だけ初期化する。Pulse 1の音量0、sweep無効、timer low設定→専有tick初期化→Pulse 1 enable→length reloadの順。通常動作ではlengthを再設定しない。NMI以外は初期化後のtickを書かない。割込側は2つのAPUレジスタを更新してからtickを進め、最後に通知を立てる。通常側で通知を破棄しても周期は失われない。DMA $4014・pad $4016は音声ではない。

## 何を観測したか

[runner](run.py)は正式CLIの実linkからvector、driverのJSR・NMI operand・生成手続きの区間を復元し、[観測器](periodic-check.lua)の入口を各ROMごとに決める。実ROMの初期化・割込body全命令を照合。[元のゲーム](../observe.lua)と[HUD](../render-hud-1113/hud-check.lua)の観測器は、初回以降のCTRL、今回専有するAPU/tickのみ許すよう局所適応した。APUは別途、RESET・初期化・割込ごとに宛先・回数・順序・値を検査。各PPUフレームの通番から固定表で期待値を計算し、RAMの実tickは答えに使わない。enableと同フレームには更新なし、最初は次のVBlank。NMIから元のPCに戻った時点のA/X/Y/意味のあるP各bit/SPまで見る。

- 旧18条件30更新、得点表示5更新、遅延restart 4更新で、25 Cell、padのstrobe＋8 read、死亡優先、BG初期化1,056 write、shadow/DMA実OAM全256 B、表示16 Bと他1,008 B・palette、CTRL/scroll/MASK、遅延中の旧表示保持を確認した。非遅延33更新は全て次フレーム、強制遅延6更新は全て8フレーム後。restartの更新3は「DEAD」表示を7回保持してから、新しい「RUN」とOAMを同時に公開。
- costは同じROM・同じ2更新の有限tailで280フレーム実行。enableはframe 14、frame 15が最初の周期更新。frame 269/270/271で更新後のtick 255/0/1を観測。257回連続の周期・復帰を確認し、その時点まで新しいゲーム更新/DMAなし、HUD/画像/OAMは最終表示のまま。親ゲーム/HUDの両完了markerと今回の完了markerを全ケースで確認。
- 同じcost ROMの既存runnerのaudio出力を、開始frame 1とenable 14から固定した8個の3-frame窓で数値検査した。64フレーム（32×2）の各8フレーム区間で切替直後を避け、音を探して窓を移動しない。[PCM数値](evidence/pcm.json)：48 kHz、16 bit stereo、223,565 samples/ch。前・後半の2回は466.08/466.05 Hz、436.94/436.94 Hz（CPU clock/(16×period)、±2%）。発音時AC RMS 851.21–851.60、無音時0.283–0.300、最大無音/最小発音0.036%未満（上限10%）。波形ファイルはコミットしない。

|異常|識別する観測|
|---|---|
|周期が単一周波数のまま|17回目のtimer値と2周期の独立PCM窓|
|常時無音|1回目の音量値、発音窓のRMSと周波数|
|毎回lengthを再ロード|初期化完了後は $4003 を認めず、各NMIの書込み列を照合|
|tick停止・wrapずれ|全回のtick値をPPU通番 mod 256と照合。256回目と翌出力を含む|
|main遅延中だけ更新欠落|隣り合うPPU frameで1回のみ、通知の前にAPU/tickの3書込み、RTI後に復帰。遅延中にも同じ検査を適用|

[4つの負対照](negative.py)は別の正式CLI入力から作成したscratch ROM（正常ROMとの差1/2/1/1 byte）。timer固定は17回目第1書込み、音量0は1回目第2書込み、音量宛先をlengthに変えると同回第2書込み、強制遅延中のtick停止は1回目第3書込みで、それぞれ想定診断により停止。正常計測のROMはpatchしていない。

## 費用と資源

[39件の排他的10区間台帳](evidence/timing.json)は、初回はenable→C3、以降は前のC3→C3。すべてwallに一致した。6ケースの例（単位cycles）：

|条件|frame差|wall|game|pad|OAM準備|HUD準備|driver|待機|NMI|DMA停止|BG転送・復元|遅延|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|cost 初回|1|30554|15359|0|3552|3191|143|7536|98|513|162|0|
|cost 定常|1|29770|11156|0|3552|3191|306|10792|98|513|162|0|
|pad 初回|1|30546|15359|193|3552|3191|238|7239|98|514|162|0|
|pad 定常|1|29776|11156|193|3552|3191|404|10506|98|514|162|0|
|late 初回|8|239008|15359|0|3552|3191|143|694|784|514|162|214609|
|late 定常|8|238246|11156|0|3552|3191|306|3972|784|514|162|214609|

全39件でgame、pad、OAM/HUD準備、BG転送、driver、人工遅延は旧と同値。NMIは1回あたり+38、遅延時は8回で+304。待機はcost定常10,836→10,792、pad定常10,539→10,506、初回ピーク7,536→7,536、late初回969→694。初回はenableが起点で済んだNMIの直後から数えるわけではない。フレーム差は従前通り。bit再読の離散的な位相とDMAのCPU奇偶（513/514）の影響があるため、待機値だけが毎回ちょうど38ずれるわけではない。

[PPU位置と実時刻](evidence/representative.log)。残りは旧と同じC3の実scanline/dotからpre-render 261.1までをCPU換算して切捨て。39公開の範囲は1,452〜1,468、最小はrestart-late初回（frame 22、248.77）。旧最小1,491からの単純見積り1,453と、今回観測した最小は別物。cost初回C3は248.75、定常248.44。条件付き上限は、VBlank前に待機中、DMC/他割込みなしで、受理8＋NMI98＋再読26＋固定公開24（定常18）＋DMA最大514＋BG162＝832/826、約2,273中の残り1,441/1,447。全位相の保証ではない。

[実link・命令列](evidence/resources.json)。モデルのnotify +31 B/+38 cycles（wrapper込み98）は、生成6→37 B、割込実測60→98と一致。NMIは追加push/callをしない。値stack増分0、HW stack増分0（同じwrapper）。全公開の実測SP最低$EB、値stack最大4/16は旧と同じ。単一公開ごとのSPはNMI到来位相により前後する。追加RAMは専有tick $0640 の1 Bだけ。OAM $0200..02FF、target BSS $0300..050E、通知等 $0610..0613、HUD $0620..062F と非重複。costのarenaは6,259→6,328/24,576 B（+69、空き18,248）。内訳はnotify +31、apuinit本体31、新しいchunkのRTS 1・driver JSR 3・実行時のinit呼出し3。host/target cross実体9,914 BとSHAは旧と同じ。ゲーム本体・CHRは不変、[各source・ROM digest](evidence/roms.json)。今回のdebug CLI SHA-256は `bfac5a8d7aa102dc5a7715f412d2f802c167c7a0ec31db7f1ab52630c3c1ead4`（ビルドパス依存）。

## 再現

Linux x86_64、Rust 1.100.1、cc65 git5552824、Mesen Agent v0.1.0。repository rootでca65/ld65をPATHに置き、MESEN_AGENTに実行ファイルを指定。出力先は未作成のscratch directoryにする。

```sh
d=experiments/maze-product-872/audio-periodic
python3 "$d/run.py" ../periodic-proof
diff -r "$d/evidence" ../periodic-proof/evidence
python3 "$d/negative.py" ../periodic-proof ../periodic-negative
```

実行先には各ROM、合成source、正式CLIのmap/labels、観測Luaとログ、代表画面、PCM検査用の一時WAV、ビルドごとのCLI digestを残す。代表のみなら `--case cost`。fmt、locked workspace build、全target Clippy（警告エラー）、通常Rustテスト418成功表示（子再実行1含む）も確認。実機・Windows native・全IRQ/NMI位相・全得点や全負荷での60 Hzは未検証。イベント効果音D2は実装していない。
