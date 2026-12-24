# D2: 迷路ゲームの確定イベントとPulse 2（#1120）

ゲーム更新後に効果音を選んでも、今回の**20条件・39回の画面公開**はD1と同じフレームに収まった。保存されたゲーム結果から期待した発火は9回、実測も9回。残る30更新ではPulse 2への書込みはなかった。発音は表示完了を待たない。意図的に表示を遅らせると、新しい画面を出す前に短い効果音が鳴り終わることも確認した。これは実験ブランチの証跡であり、製品やゲーム規則への採用を示さない。

## 使用したものと責務

親 #862 D2・計画 #1047・調査 #1114。基準はD1 #1119 / PR #1121統合 `46a1ee09dd113dfdd314f825af1cb4110aca3508`、tree `839c5eb4fea074a6eb0324a3d494289e5552c232`。mainの製品は `2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43` のまま。過去の段階は上書きせず、そのsource合成、CHR、正式CLIとobserverを使った。全条件の先頭9,818 Bは同じgame body（SHA-256 `85f4bcc9f744527841a119c32ae81b6cc2a0628ff113d629c155833717ff54ae`）。保存したD1 source digestとも追加前に照合する。

1. NMI無効の初期化でD1の設定に `$4004=$5A, $4005=$08, $4006=$40` を加え、`$4015=3 → $4003=0`。RESETの長さ消去後、Pulse 2に最初のイベントが来るまで `$4007` への書込みなし。Pulse 2は25% duty・一定音量10、長さ停止なし。IRQ/DMCを使用しない。
2. `game → done → effect → oamprep → hudprep → 既存の遅延（ある場合） → show`。[effect](effects.vtl) は通常手続き。確定済みstorage 24の**下位byteを一度だけ**ELに読み、WLのmaskを順に試す。優先は死亡10→全敵撃破20→味方死亡08→敵撃破04→自機発射01→味方発射02（hex）。最初の一致でAL/BLを設定し、共通固定8bit手続き `trigger` が `$4006 ← AL, $4007 ← BL` の順に書く。直後にreturnする。0は何もしない。連続する同じコードでも新しいゲーム更新につき再発火し、発音中なら置換する。queue、CPU側の残時間、共有メールボックスなし。
3. これらのCell byteはgame終了後の死んだ作業値を使う。game storageは書き換えず、値stackにも触れない。NMIは前段と同一の37 Bで、Pulse 1・専有tick `$0640`・通知 `$0610` だけを書く。定常時にPulse 2を変更するのはmainのtriggerだけ。Pulse 1初期化の再実行もない。

## 何を独立に照合したか

[全39更新の発火台帳](evidence/events.json)の基準は保存game oracleの25番目の値（storage 24）とLua側の優先表で、生成命令やバス観測から期待値を作らない。全更新でdoneと実メモリread一回、発火がある場合は実linkのtrigger内で正しい2 write・選択終了がOAM準備より先であること、OAM/HUD/通知クリア/新しいNMI/公開までを検査した。実padはstrobeと8読取り、合成death事前検証は発火点でない。display5更新はすべて無音、last-hitの0x24は勝利一音に縮約。ゲーム中の9発はedges 2、ally-fire・ally-hit・boot・death・last-hit・restart・restart-late 各1。無限padは対象window後もゲーム更新を続け、有限driverはidle後に再発火しない。

[別ROMの限定fixture](evidence/supplement.json)はcostの正規2公開後に既知eventだけを同じ選択/発火経路に通した。0x04→0x04の連続発火は123 CPU cycles間隔、次の0x11はさらに75 cycles後に発射でなく死亡を選んだ。APU半フレーム（約14,915 cycles）より短く、前の音の自然終了を待たずに再ロードしたことをバスで識別できる。0と0x24も区別した。これら5入力はゲームのイベント統計・期限台帳には加算しない。

D1の独立PPU frame番号による周期検査、RTIのPC/A/X/Y/P/SP復帰、保存25 Cell・空stack、全BG・palette・CHR・OAM shadow/DMA/実PPU・HUD16B・scroll、遅延中の旧画面と有限idleの検査を保持。costは280 frame実行・257回以上の割込み復帰とtick wrapを確認。イベント有条件も各周期のPulse 1更新3書込み＋通知の順序/値を照合する。NMIは全条件98 cycles。詳しくは[時刻・PPU位置と負荷別ログ](evidence/representative.log)。

## PCMと画面の時間差

正式Linux runnerの48 kHz / 16 bit / stereo PCMでチェックし、数値のみを[証跡](evidence/pcm.json)に保存した。音を聞いた印象やレジスタ値だけで判定していない。同じrunnerのCPU cycle時刻で `round($4007書込み時刻 × 48000 / 1789773)` を基準sampleに変換し、先頭frame=1と実行frame数・PCM長も照合。波形から起点を逆算しない。各イベントの直前、発火後の安定区間、最長想定終了後の区間を別々に検査する。

| 条件 | Pulse 2の期待 / 実測Hz | AC RMS 発音中 → 終了後 | 最後の有音1 ms区間の開始 |
|---|---:|---:|---:|
|edges 初回・自機発射|1720.94 / 1720.67|877.7 → 16.0|32 ms|
|death・自機死亡|579.59 / 579.51|908.4 → 3.8|57 ms|
|restart-late 最終・味方発射|1153.20 / 1152.95|893.4 → 6.3|27 ms|

- 統合ROMとPulse 2単独対照の差は毎回、初期化のchannel enable即値 `$4015=3 → 2` の**ROM 1 byte**のみ。入力、経路、周期、全ゲーム結果、11区間、発火時刻・公開時刻まで一致する。edges・deathは発火後3〜12 msで統合と対照の全sampleが一致し、統合PCMでも1719.13/578.68 Hz。後続はPulse 1も鳴るので混合PCMのRMSをそのままPulse 2の残音とはみなさない。restart-lateでは冒頭から実際に混合しており、単独対照で分離した。
- 代表の終了は4/8半フレーム、最初の減算までの位相で約25〜33/58〜67 ms。上表は1 ms binとフィルタを通した閾値の結果で、カウンタ停止の正確な瞬間ではない。終了後AC RMSは発音中の10%未満、前後の過渡を避けた区間で周波数を検査。Pulse 1の独立長時間PCMもD1相当（2周期、無音との分離、約466/437 Hz）。
- restart-lateの最後はCPU 1,114,089 / sample 29,879で発火し、公開はsample 35,899（約125 ms後）。42.3〜48.3 msの窓では既にPulse 2単独のRMSは6.3。実際の表示より前に自然終了し、待ちの間も周期NMIは継続した。人工遅延のないケースにこの遅れが常にあるわけではない。

## 費用・次段への引渡し

[排他的台帳](evidence/timing.json)の全行で、壁時計 = game + 入力 + 効果音選択/発火 + OAM準備 + HUD準備 + driver + bit待機 + 人工delay + NMI + DMA stall + HUD転送。新規区間は外側JSRの開始から帰還まで（選択全体・共通triggerを含む）。D1のdriver実測からこの実測区間だけを分離した。他の10区間の境界はD1と同じ。NMIはstack受理7 cyclesからRTI完了までとし、割り込まれた区間から除外した。

| 条件 | effect | D1待機 → D2待機 | D2 wall | VBlank残 |
|---|---:|---:|---:|---:|
|cost 初回（ピーク）|115|7536 → 7415|30548|1461|
|cost 定常|115|10792 → 10682|29776|1465|
|pad 定常|115|10506 → 10396|29780|1459|
|late 初回（8 frame）|115|694 → 584|239012|1460|
|restart-late 最終（8 frame、発火あり）|149|3411 → 3257|238246|1464|

無eventは115 cycles、実ゲームのdeathは69、勝利85、味方死亡101、自機発射133、味方発射149。期待69〜150を実測で置き換えた。全39件でD1とgame/sample/prep/hudPrep/driver/transfer/delay/NMIとframe gapは同値。bit待機の再読とDMA513/514の位相により待機差と追加費用は厳密には一致しない。VBlank残はC3の実scanline/dotからpre-render 261.1までの保守換算。D1 1452〜1468 → D2 **1453〜1468**、最小はlast-hit。遅延ケースの8 frameを1 frame達成に数えない。

[製品linkと生成arena](evidence/resources.json)。costは6328 → 6521 / 24576 B（+193、空き18055）。選択156 B、trigger 11 B、初期化+15 B、2個の定義chunkのRTSとdriver側JSR +8 B、turn内JSR +3 B。常駐cross実体9914 B・全segments・CHRは不変。D1のほかにraw RAMは不要。値stack最大4/16、HW SP最低$EB、NMI保存規約も不変。各source/ROMのSHA-256は[一覧](evidence/roms.json)。このビルドのdebug CLI SHA-256は `cdbe02f91b1360c1cfaaca0de1abe2843c78f6d8ebea4544319948730e0150e1`（ビルドパス依存）。

## 再現

Linux x86_64、Rust 1.100.1、cc65 Git 5552824、Mesen Agent v0.1.0。repo rootでca65/ld65をPATH、`MESEN_AGENT` に実行ファイルを指定し、未作成のscratch出力先を渡す。

```sh
d=experiments/maze-product-872/audio-effects
python3 "$d/run.py" ../effects-proof
diff -r "$d/evidence" ../effects-proof/evidence
python3 "$d/negative.py" ../effects-proof ../effects-negative
```

20ゲーム条件＋限定fixture 1＋チャンネル単独対照3を実行する。各正式CLI出力、map/labels、Lua、トレース、音声検査用一時WAVはscratch側のみ。負対照は同じobserverがpriority逆転・無event誤発火・$4007欠落・length halt誤設定・NMIからPulse 2へ誤書込の5個すべてを所定の診断で拒否する。fmt / locked workspace build / 全target Clippy（警告エラー）/ 通常Rustテスト418成功表示（子再実行1を含む）。実機、Windows native、任意IRQ/NMI/APU位相や任意スコア・全負荷での60 Hzは未検証。描画・ゲーム・音の同時性ではなく、今回の入力に対する期限・音の優先順位・自然終了がF統合段階への引渡しとなる。
