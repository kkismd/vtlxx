# #1113 固定HUDをOAMと同じVBlankで公開する

**得点・残敵数・勝敗の16文字を、完成したスプライトと同時に公開できた。** 正式NES ROMで元の18条件30更新、追加2条件9更新を確認。代表通常更新はHUD準備3,191 cycles、VBlank内の追加転送・復元162 cycles。39回の公開で最小のVBlank残りは1,491 cyclesだった。一方、9,999点の表示専用入力では桁変換を含む準備だけで16,275 cyclesかかる。任意のゲーム負荷・得点で毎フレーム描けるという結果ではない。

## 表示と所有

基準は [#1112](../render-oam-1112/) 統合 `6796e67c4dc53bf899204a194ad91ce49ec71e83`、製品mainは `2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43`。#1107のgame.vtl（9,818 B）、tails.json、oracle.jsonを前段の固定digestと照合する。ゲーム本体はbyte単位で不変。採用済みの通常16bit/限定byte式・固定8bit手続き・通知bit待機だけを使い、言語・ゲーム規則・製品・旧資料は変更しない。

- 画面下、nametable 0・行28列0..15（$2380..238F）のみを更新する。形式は `S:00037 E:3 RUN ` の16文字。score=Cell20は非負signed値0..32767に限定、負値やoverflowに新しい意味は与えない。残敵数はCell10..12のhighが非ゼロの個数。Cell23は0=RUN␠、1=WIN␠、2=DEAD。空白はtile0。
- [glyphs.txt](glyphs.txt) は上から5×7画素（8×8内の左右に余白、8行目空白）。tile16..25は0..9、26..35は順に S、:、E、R、U、N、W、I、D、A。既存palette 0の色3で描く。CHR 8 KiBの先頭256 B（BG 48 B・sprite 208 B）とtile36以降は変更なし。追加320 Bは従来の空きtile分でROM増量なし。実ROM末尾と生成CHRを照合。
- [通常側の準備](hud.vtl)はgame→done→oamprep後に行う。Rに全幅得点を読み、10000/1000/100/10の各桁で最大9回減算し、残りが一の位。字形・敵数・phase変換が済んでから固定8bitのhudstoreで$0620..062Fに全16 Bを書き切る。これらのCell scratchはgame/OAM帰還後からhudprep帰還までの作業値。戻りの値stack深さ0、game storageはread-only、shadowは不変。$0610通知・$0611/$0612 marker・$0613初回flag、OAM RAM $0200..02FF、実target BSS $0300..050Eと非重複。NMIには転送も変換もない。
- 初回/定常の選択はclearより前。両固定bodyで通知clear→新通知bit待機→$2003=0→$4014=2→全DMA完了→$2002を1回読んでlatch reset→$2006=$23,$80→$2007へ16回→$2000=$80→$2005=0,0→初回のみ$2001=$1E→C3。CTRLは同値でNMIを一旦落とさない。一般制御・手続き呼出し・indexed MMIOなし。初回まではBG-onlyで空白。有限tailは専用idle、実padは無限loopのまま。

## 確認した状態と誤実装の区別

[runner](run.py) は正式CLIで各ROMを生成し、正式linkのlabels・vector・patched operand・driver JSRと埋込み2表へのJMPを実ROMから辿る。両bodyの転送・復元124 Bの実命令列も照合。[観測器](hud-check.lua)は元の25 Cell・stack・pad（strobeと8 read）・周期NMI/RTI/復帰先・初期BG 1,056 writeを維持し、各回でshadow全256 B、DMA bus全256 B、実PPU OAM（属性$E3 mask）、HUD staging16 Bと実PPU16 B、残り1,008 B（属性含む）とpaletteを確認する。期待HUDは元のsnapshotからLuaのdecimal formatで文字列を作ってtile表を引く。生成側の桁変換や実メモリの転記ではない。コールバックはPPUADDR/PPUDATA16/CTRL/scroll/MASKの範囲・値・順序と、C3まで同じVBlankであることを実際のバスで確認する。

- 旧18条件30更新では0/37/137点、敵0/1/3、3 phase、変化なし・死亡・restartを含む。旧lateは更新2のplayer x21→22を識別するがHUD内容は同じ。独立の追加 `restart-late` は旧restartの入力と期待をそのまま使い、各回の準備完了後に既存214,609 cyclesの遅延を入れる。更新3では古い「S:00037 E:1 DEAD」が7回のNMIを通じて画面に残る。RAMには新しい「S:00000 E:3 RUN 」とOAMが完成済み。新通知で1回だけ両者を公開し、catch-upしない。
- 別の `display` は進行が凍結するDEAD状態に2個のlive敵と既知の得点を与える。5回の入力で00009→00010、09999→10000、32767を同じ準備・公開経路から観測。上記18条件のoracleは変更しない。20条件は19個の異なるROM（cost/loadは同じsourceで検査目的が違う）。
- [負対照](negative.py)：正式CLIで合法ソースから作り直すと、1 ROMにつき即値1 byteだけ変化。digit offsetを1増やすと `HUD staging offset/value`、先頭VRAMを1ずらすと `HUD address/order`、最後のscrollを1にすると `HUD scroll restore` で停止。別に遅延restartのPPUメモリに新HUDを早く反映した状態を観測器側から注入（ROM無変更）すると、旧HUD保持の検査が$2385で失敗する。16 Bの正しい最終値だけでは早過ぎる書込みを見逃すためである。

## CPU台帳と期限

[全39更新の排他的内訳](evidence/timing.json)。初回wallはenable→C3、それ以降はC3→C3。game/OAM準備/HUD準備は外JSR〜帰還を含む。padは入口〜RTS（外JSRはdriver）。NMIは進入7〜RTI終了。driverは非待機で、$4014への書込み命令を含むがDMA停止やBG転送を含まない。bit待機は実命令列区間。人工遅延も割込みを除外。各行で10区間の合計=wallをassertする。

|条件|frame差|wall|game|pad|OAM準備|HUD準備|driver|bit待機|NMI|DMA停止|BG復元込|人工遅延|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|cost 初回ピーク|1|30517|15359|0|3552|3191|143|7536|60|514|162|0|
|cost 定常|1|29776|11156|0|3552|3191|306|10836|60|513|162|0|
|実pad 初回|1|30519|15359|193|3552|3191|238|7250|60|514|162|0|
|実pad 定常|1|29770|11156|193|3552|3191|404|10539|60|513|162|0|
|late 初回|8|238979|15359|0|3552|3191|143|969|480|514|162|214609|
|late 定常|8|238238|11156|0|3552|3191|306|4269|480|513|162|214609|

#1112でのbit待機はcost定常14,191、pad定常13,894、cost初回10,715。#1113の対応値は10,836/10,539/7,536。初回は開始点がC3でないのでwallと1フレーム長を直接比較しない。旧条件の強制遅延以外の28回は全て次フレーム。表示専用5回も次フレーム（ただしgameは142 cyclesの凍結経路）。9999点は3桁×9回の減算で準備16,275、10000点は2,076、32767点は11,354。高得点とゲームの最重負荷を重ねた測定ではない。

[実PPU位置の代表trace](evidence/representative.log)。cost初回のDMA開始→最終byte→HUD最終data→最終scroll→初回MASK→C3は、同一frame 15の **241.272→246.109→247.200→247.254→247.272→247.290**（scanline.dot）。定常はframe 16、241.280→246.114→247.205→247.259→MASKなし→247.277。最終C3からpre-render 261.1までdot差÷3を切捨てた残りは初回1,495・定常1,499、全39回の最小はdeath 1,491。CPUの割込進入起点と、PPUのVBlank開始起点を混同しない。

実ROM内の$2002読取4 + PPUADDR設定12 + データ128 + CTRL復元6 + scroll復元12 = **162 cycles**。DMA/NMI/bit待機は別。#1112と同じ「新VBlank前から待機、DMC/他割込みなし」での条件付き保守的上限は、受理まで8＋割込/復帰60＋再読26＋固定公開24（定常18）＋DMA最大514＋162 = 794/788 cycles。約2,273 cyclesに対し保守的残り1,479/1,485。これは任意位相の証明ではなく、フレーム全体の空きにも加算しない。

## 資源・再現・引継ぎ

- [実linkと生成サイズ](evidence/resources.json)：代表costのarenaは6,259/24,576 B（#1112比+744、残18,317）。hudprep 404 B、hudstore 81 B、firstdma 159 B、present 154 B。cross実体9,914 B・SHA-256 `67cd31811af4120505b49b7cb0d36019be6f8c2a5bffaabf42614932e7e6fdc9` は不変、追加RAMは通常側専有の16 Bのみ。初期化の実SP最小$F3・値stack最大2、公開区間は全39回で$EB・4/16。cost初期BG 282,689 cyclesは定常費用に入れない。
- #958：各bodyの固定展開は16個の転送文、dataだけで96 B/128 cycles。両bodyで192 Bを占める。参考の手書き反復 `LDX #0; loop: LDA $0620,X; STA $2007; INX; CPX #16; BNE loop` は13 B/241 cycles（分岐ページ跨ぎなし、入力添字も非跨ぎ）。1箇所で83 B減る代わりに113 cycles増える静的比較で、製品の新語彙・実装・採用ではない。今回の表示は既存の展開で足り、限定分岐も必要としない。
- #863：通知を通常側で待つ構成の実測。準備・待機・VBlank内の転送を分けた値をB案等の比較に使えるが、NMI内転送を実装・測定したのではない。#1114に渡す値は上の通常HUD準備、得点による変動、同VBlank残り、RAM/arena占有。音声を加えた結果やその安全余裕を先取りしない。
- Linux x86_64、Rust 1.100.1、cc65 git5552824、Mesen Agent v0.1.0。fmt、locked build、Clippy全target警告エラー、通常Rustテスト418成功表示（子再実行1含む）。実機・Windows native・全IRQ/NMI位相・音声は未検証。

リポジトリrootでca65/ld65をPATHに置き、MESEN_AGENTを指定して実行する。各実行先は新規ディレクトリ。正式CLIはworkspaceからbuildされる。

```sh
d=experiments/maze-product-872/render-hud-1113
python3 "$d/run.py" ../maze-hud-proof
diff -r "$d/evidence" ../maze-hud-proof/evidence
python3 "$d/negative.py" ../maze-hud-proof ../maze-hud-negative
```

[全source/ROM SHA](evidence/roms.json)、[costの合成tail差分](evidence/cost-tail.diff)。各実行先には実ROM、CHR、source、実map/labels/link実体、観測script/log、costの実画面とビルドパス依存のlocal-cli.jsonも保存する。今回のdebug CLIは `fa71a348bd0775fa2e82a75a83dbdf06744379c98a067dfe5e0d02525a9af9b4`、cost ROMは `f9c5658508c14cbd1472697700f2e553b6958a9a9495b7871806086ae75b1fa7`。
