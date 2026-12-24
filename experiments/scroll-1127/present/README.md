# 横スクロール E2: 2画面の循環転送を表示した結果（#1130）

**この代表負荷では1回のVBlankで60タイル＋8属性を転送できた。** 2物理画面を循環利用し、カメラが0→768→0と動く正式NTSC NROMで、固定転送のRTS完了からpre-render期限まで最少 **878 CPU cycles** 残った。周期通知とDMAを含む値であり、E1の準備時間はVBlankに押し込んでいない。描画中の分割は実証したが、ここでは通常経路に必要なかった。これは専用実験の結果で、固定HUD付きゲームの実測や製品採用ではない。

## ROMと手続き

[fixture.py](fixture.py) が #1129 統合 `26c351f3db955f0702e7bd69be158f6da8d74a89` の `tables.vtl`→`prepare.vtl` を無変更・同順で取得する。旧fixture・seed・markerは取り込まない。#1120 固定対照 `84df34e070ff637cdf9add34f1a609a62c153d4c` の #1119 `apuinit`/`notify` も改変せず再利用し、初期化・通知の生成バイトすべてを照合する。新音源・音素材・PCM採取はない。残る固定転送の反復は**source生成時**に展開、製品やゲーム言語の機能は変更していない。[driver.vtl](driver.vtl) は通常側の準備・選択・commitを持つ。

- RESET既存の2 VBlank待ち、描画/NMI OFF・OAMページ全FFから開始。列0..31それぞれE1の60Bを格納、8属性をshadowに反映、奇数列で完成した属性を8件ずつ実PPUへ。1920タイル＋128属性＋32palette各番地一度、縦mirrorとbackdrop aliasを実メモリで照合。主な初期化は177,548 cycles、RESET→driver 74,073、driver→init 450、init帰還→旧VBlank消費/NMI有効化 13,588、さらに最初のturnまで22。初回MASK=$1Eは実DMA完了後、定常では再設定しない。
- Y/L=確定camera/常駐開始列、K/N=提案x'/L'、CL=独立した交換世界列、W=step、OL=比較用動作、OH=初回済み、VL=待ち前に確定した次のsprite X、Z=fixture counter。E1が変更するのはA B D E F G H I J M P Q R S T U X の**下位byte**だけ。通常側のcamera・fixture・新OAMと重ならない。E1のKとCLには固定した倍数関係を置かない。初期化・commit用のshadow writerはAL/BLを使うがE1が終了した後のみ。
- $0660/$0680の左右30B、$06A0の15palette、$06B0と$06C0の属性値・下位アドレス各8B、$06D0..D6のhi/lo×2・attr hi・最終CTRL・scroll低（計98B）。$0700..077Fの128BはE1ではread only。通常は60B、属性8件、新scroll/OAMを同一VBlankで公開し、C3＋固定RTSの後、次の準備以前に通常側が属性shadow/Y/Lをcommit。0BでもDMA・scroll復元を行うが$2006/$2007は0回。転送中$2000=$84、最後に$80または$81と$2005=x,0。MMIO書込みはすべて固定絶対アドレス。
- x126→128だけは、旧sprite X94を最初のDMAに残し、準備済みの新X32はVLに保存。左30Bの後は旧scroll126・partial($A1)、shadow/Y/L未変更。新入力・E1再呼出しなしで次の新通知に右30B＋属性8件・新OAM・scroll128、C3→RTS→commit。物理$2000は1→57、$2001は27据置→19、$23C0は$CC据置→$CF。末尾$23F8の値は双方$0Fなので、値だけでなく全8件の実register bus順・番地を確認。
- 強制lateはx270→272で新ステージを完成した後、通知をclearする**前**に214,615 cyclesの負荷を挿入。7周期は旧PPU/OAM/scrollのままで、周期tickと既存診断レジスタ書込みは継続。古い通知を捨てて次の新通知で1回だけ転送する（この更新のwall 239,220、NMI 8×98、VBlank費用1,389）。実験末尾は描画とNMIを保った有限fixtureの待機で、無限に更新を進めない。

## 実測: CPU準備とVBlankを分ける

[往復の更新台帳](evidence/round-updates.csv)／[境界・遅延の更新台帳](evidence/detail-updates.csv) と、NMI開始ごとに区切った[往復周期](evidence/round-periods.csv)／[境界・遅延周期](evidence/detail-periods.csv)。往復774更新774公開（full: 右32・左32、残り710は初回込み0B）。詳細261更新262公開（分割1更新2公開）。**1035更新、1036公開**。既存の#1120ゲーム39回の再実行ではない。

| 経路 | #1127静的予算 | 実NMI入口の7cy前→固定RTS完了 | C3/partial時の最少残 | RTS完了時の最少残 |
|---|---:|---:|---:|---:|
| 0B 初回（MASKあり） | 700 | 682 | 1596 | 1590 |
| 0B 定常 | 694 | 673–681 | 1594 | 1588 |
| 左30Bのみ（旧scroll） | 956 | 944 | 1334 | 1328 |
| 右30B＋属性8件 | 1148 | 1128 | 1150 | 1144 |
| 左右60B＋属性8件 | 1404 | 1383–1391 | 884 | 878 |
| 同・逆行のみ | 1404 | 1383–1391 | 884 | 878 |
| 同・強制late後 | 1404 | 1389 | 889 | 883 |

期限はPPUの実scanline/dotからpre-render 261.1までをCPU cyclesへ切り捨て、RTS開始時点の値から6を別途引いた。静的表の暫定32cy（認識など）は固定値でない。実NMI受付7＋wrapper/body/RTI=98、DMA stall=513/514、OAMADDR/DMAの起動12。最終scroll復元はraw絶対LDA/STA×2＋即値0/STA=22、先頭latch読取4で0B経路26、初回MASK分+6。転送時CTRL設定6、列設定16＋30×8=256/列、属性8×24=192。合計0B/初回/左/右＋attr/全=26/32/290/480/736。左だけは旧CellからのCTRL計算とscroll復元で通常のraw headerと2cy違う。markerとRTSは各6。実wait脱出・位相の差は台帳の残差とDMA偶奇に残る。実NMI入口基準と、PPU上の期限までの残時間は同じ起点ではない。

往復の通常側で、cameraと選択は列なし3559–3765、列あり3007–3172（E1を除く）。素直な16bit `(K/16)-7` は無料ではない。実配置でもE1 terrain 2996–3013、attr 1153–1287、header77、内側JSR/RTS等24、計4251–4389（外からのJSRを含めれば+6）。初期化を除きE1の呼出は往復64＋詳細25、入口からのHW stack差8 B、値stack使用なし。OAM pageへの4B設定は31、通常commitは41/列あり308–311。VL決定やfixture/外JSR等はdriverにも含む。実PPU転送開始はこれらの**後**。

更新ごとのwallは前のcommit RTS終了（分割前半はpartial RTS終了）から次の同境界まで、最初は最初のturn入口から。13列が相互排他で、全行で合計がwallと一致する。固定JSRを発行する側に6、RTSは呼ばれる側に6、E1の内側は地形/属性/headerを別計上。DMA256組の読み・書きを含むstall区間とCPU命令を重複させない。NMIで中断した処理は7cy受付からRTI終了まで98を除く。周期台帳は初回turn→最初のNMI、NMI→次のNMI、最後のNMI→idle入口（両端は端数）で、遅延7周期も別行。更新wallはcommit長・次回選択で1frameと一致しない場合がある。NMIは独立PPU frameで毎周期1回、A/X/Y/P/PC/SP復元、レジスタ書込順・tick wrap・idle中継続を実観測。

## 表示・資源と検証範囲

[世界座標oracle](world.lua)、[CPU/PPUバスと時間](observe.lua)、[表示開始・画素](display.lua)。769位置×5step=3845候補で、新旧いずれの可視域にも交換前後の列が入らないことを数式で確認した数であり、3845個のROM実行ではない。各公開で実2KiB nametable＋属性全体、全shadow、実OAM256B（属性実装bit=$E3）、DMAバス256B、PPU latch/CTRL/t/fineX、転送の各byteを照合。旧画面から見えない左30Bのみを物理変化として識別する。値が同じ属性の転送漏れも実バス回数で検出できる。

実画面の色は最初の表示だけを使い、CHRと世界座標が指すNES色→実RGBの1対1対応を確認し、以後は同じ対応で各表示frameの左端・横継ぎ目・右端など54点を独立照合。255→256と511→512はどちらもPPUDATAなし、CTRL $80→$81／$81→$80、scroll低255→0、画面先頭tile29／57。256→257は画面(7,0)でtile29→55（palette 3のまま）を区別するCHR。prerenderの水平copy後かつ垂直copy後のdot305..319で、実v/t/fineXの対応も代表位置で直接確認した（[往復](evidence/round-summary.txt)、[詳細](evidence/detail-summary.txt)）。全64パターンを識別し得るCHR、4palette、sprite65。RGB全画面一致、全PPU/IRQ位相、実機、Windowsネイティブは未検証。

実linkはZEROPAGE $0000..006B=108 B、HW stack page1、OAM page2、TARGET_BSS $0300..050E=527 B、$0610通知・$0611 marker＋$0640既存tick、上記98B+128Bを別所有。HOST_BSS 4227 B（ROM外）、TARGET_CODE 1536＋RODATA 10 B、HOST_ENTRY 78＋CODE 8221＋RODATA 69 B、link実体9914 B、ROM 40976 B。arena容量24576、往復5596 B（空18980）、詳細5704 B（空18872）、含むE1静的表1148 B。基準E1の3765 Bとは**fixtureが違う**。実stack最低は初期化SP=$EF/値2、定常往復$ED/詳細$E9・値3（RESET SP=$FF基準）。実リンクとdigestは各evidenceのlayout/digests JSON参照。

## 判定と引渡し

代表の2px、列60B、OAM 1 sprite、既存周期通知でE3追加は不要候補。#958/#875へは、未決の固定body分岐・反復や汎用queueを導入する理由はこの実測にはないと引き渡す。固定展開が占めるarena、カメラの16bit除算と列準備の主CPU費用は残る。#1128の統合判断で、実際のゲームのピークや動的HUDを**同時に**保証する要件があれば、その具体的な画面契約と最悪入力を別途計測する。

#1120の定常pad待機10396／代表peak初回7129との比較は算術のみ。例えばカメラ3172＋E1最大4389＋commit311＋代表OAM31＋固定転送の差(736−旧HUD162)=8477を単純に引くと1919／−1348 cycles。異なる配置・fixtureの最大の和で、driver差、旧OAM費用、同時HUDの契約は入れていない。実ゲームの残り時間や60Hz保証ではない。

## 再現

Linux、Rust/Cargo 1.100.1、cc65 V2.19 (5552824)、Mesen Agent v0.1.0（配布archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`）、Python 3.12。正式NES CLIと無変更 `crates/vtlxx/tests/common/nes_runner.py` 使用、skipなし。gitにはE1の統合履歴と、既存診断を取得する `experiment/maze-render-872` の固定commitが必要（single-branch cloneの場合は後者をfetch）。

```sh
cargo build --workspace --locked
D=experiments/scroll-1127/present
OUT=$(mktemp -d)
for mode in round detail; do
  python3 "$D/run.py" "$OUT/$mode" "${CARGO_TARGET_DIR:-target}/debug/vtlxx6502" "$mode"
  for file in summary.txt updates.csv periods.csv layout.json; do
    diff "$D/evidence/$mode-$file" "$OUT/$mode/$file"
  done
done
```

ca65/ld65をPATHに、MESEN_AGENTを実行ファイルに設定。実行別の生成source、CHR、ROM、正式link、CLI、Mesen digestを出力する。CLIバイナリのdigestはcheckout/build path等で異なる場合がある。各コースの終了地点をファイル名に含むPNGを正式runnerが保存する（往復x=0、詳細x=512）。画像や音声を組み立てて実行結果の代用にはしていない。

