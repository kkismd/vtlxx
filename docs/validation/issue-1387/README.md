# UG05 横スクロール：上段BG HUDを方式Cで表示する

[#1387](https://github.com/kkismd/vtlxx/issues/1387)。**自然勝利427・敗北233・各再開6の672更新すべてが1フレーム**。HUDを下段のスプライト7枚から上段のBG7文字に移した。自然ゲームの世界計算は変わらず平均5,371.3 cycles（再開を除く660更新）。単純なNMI内WaitClear→WaitHitで旧Bと同じ画面を出す。ゲーム自体を速くする施策ではない。

[全画面](records/play-full.png)・[上下8pxクロップ](records/play-crop.png)は同じ正式ROMの同フレーム。クロップしても7文字を失わない。[操作と試遊ガイド](../../../crates/ugk/examples/maze-scroll/scenes.md)／[実装の読み方](../../../crates/ugk/examples/maze-scroll/display.md)。

## 固定した比較条件

- 旧正式C1はmain `a510c74aa9c91fccaecffe899f7ae7f2a93f85b5`（tree `4f38b4af4d38aec4def328f0dca4ed57afde3467`）。研究[#1383](https://github.com/kkismd/vtlxx/issues/1383)のZIPは5,078,197 B、SHA-256 `844ffc69fde2c522f1d37c79173e545ed5ca7e163212f0931a32520314fa62aa`（411 manifest検証）。内包Bの `7b602beda5b9bc15b87055d16cb9bad026f233ba236f734da37e1447b64a6466` から全ファイルを再照合した。C1・B・Cを同じ固定コンパイラで生成し、Cのゲーム4ファイルだけを採用した。ゲーム外のBGM実験・コンパイラ・言語仕様に変更なし。
- 実消費したpad/prev、世界状態・camera/window・ordinalを同じ境界で照合する。上段HUD・表示Y+16・OAM割当の仕様差を除き、C1との世界結果は同一。Cの[勝利](records/win.csv)・[敗北](records/loss.csv)の43列台帳を#1383 Cとの同一性で検査。Cの自然＋再開で、全676画面の独立RGB期待値41,533,440画素が一致する。歴史的C1の全画面をCの期待画像に置き換えない。
- 成果物：16B header＋32KiB PRG＋8KiB CHR。Linux x64、固定NTSC Mesen。フレーム番号はPPUの公開ordinalであり、計測区間のwall cyclesを単純に29,780で割った値ではない。ハードウェアNMI入口と最初のopcode、最後のVBlank必須PPU書込みと可視中のsplit、RTIと前景を区別する。

|正式入口|NES SHA-256|PRG SHA-256|
|---|---|---|
|maze.ugk（タイトル→勝敗→再開）|368cd17c12c48c5ec40c6793607e085052cde41c6924e32a56156da9c684ee1c|c0fdd05e2f4a3ef2e3755fc2d04d56fc823027243870a06021227998f94b264e|
|play.ugk（即プレイ）|48ba040f3d4afb258f36cbd3ec72fe2d081eebf1c9cbd3ea6d4d381c7123ec9b|2d2bcc9d7b5a3dbe8b0c7d784ded879f7167056cb202a9d2c9b39d7004f4145b|

両方のCHRは `70fd52b27f1f0c173a70350501c52a47e05800023c976b34ea9ef769663b3f6d`。CIは両入口のPRGを単独生成し、NESのheader・payload・CHRとバイト照合する。旧タイル0..44を含む全旧バイトを照合し、空き45..58だけが変わることと、14枚各々の最下行が不透明色1となる根拠を [display/display.py](display/display.py) で検査する。

## 何が変わるか

[比較図](comparison.png)・[集計CSV](compare.csv)。自然勝利 / 敗北の最小VBlank余裕は、C1 **1,090 / 1,632**、二時刻方式B **1,045 / 1,461**、方式C **1,063 / 1,479** cycles。Cの自然最大は最後のVBlank必須PPUまで1,200、RTIまで4,269。画面の上を描き始めてから走査線15でスクロールを切り替えるため、**RTIが遅いこととVBlankの書込み期限に遅れることは別**。5経路を強制する通常最重合成では余裕967、RTI 4,273、定常前景用の保守残り29,780−入口15−4,273=25,492。これを自然プレイの計測値としては扱わない。

|費用|C1|B|C|
|---|---:|---:|---:|
|使用PRG（byte）|6,648|7,171|7,043|
|ユーザーRAM（byte）|214|217|216|
|publishの実質行数 / 非空白文字|21 / 245|75 / 1,084|58 / 768|

Cのuser ZP 0、stack上界30B、OAMは14枠（影とDMAは256B）、CHR 8,192B。コンパイラ本体6,065B、ZP119B、maze成功storeまで14,175,223 guest cycles。上段HUDは画面Y8..15。世界のY範囲・当たり判定は変えず表示だけ+16。28×2列転送と必要時7文字転送。スプライト0は背面の固定マーカー、Y14/X64。ready=0でも古い確定カメラで分割し、未公開のゲーム状態・OAM・地形列・HUDデータを読まない。

**画面切替と故障時。** 静止場面ではsplitしない。blank要求→NMIがVBlank中に描画とNMIを止め専用ack→通常側が再構築する。正規ヒットは走査線15 dot65。clear・hitの各待機は255回までで、不発なら3レジスタを書かずに通知・RTIし、次の正常フレームで回復する。[実バス50件](records/bus-summary.csv)で最後のV書込みはdot185..218。通常・応答遅延を含む保守範囲はCTRL123..193、H147..217、V165..235（最悪端に2 dots加えて237、危険な257/258より前）。[クラス・DMA・通常前景命令位相を狭めた区間](records/phase-envelope.csv)の下端とは異なる。独立NMOS試験はmaze/play別々に2,448件（正常2,304、欠落72、stuck 72）で計4,896。PPUフラグ遷移とDMA停止はモデルで、実機全位相の実測ではない。各クラスの[timeout上界](records/timeouts.csv)は最長13,134 cycles、次NMIより前に戻る。マーカーが透明・非表示等の真不発8件と直後回復8件を実ROMで確認する（31 NMI、全件通知1）。旧B限定の異常マーカー資格・時刻埋めは新製品の契約ではない。任意位置のマーカーで正常分割できるとはしない。

## 人工テストは自然経路と別

**旧・同show直後peak（最初の1回）。** 同じ4NPC・8弾・地形列交換、同じ消費pad。C1→C：入力採取からreadyまで26,937→27,100、showから期限PPUまで30,351→30,384、VBlank余裕1,090→1,065、初回公開はともに **1f**。[Cの記録](records/initial-peak.csv)。C1の旧rightはshow直後にcamera480を出した。Cは最初のNMIにあるsplitより前に同じ世界画面を出せないので、**旧起点rightの比較は成立しない**。以下の値で過去の結果を埋めない。

**新・成立済みの同一画面時刻からの診断。** [比較図](steady.svg)・[全列CSV](steady.csv)・[計測コード](steady/run.py)。両方とも **NTSC frame 60・走査線240 dot0（CPU cycle 1,784,330）**。共通画面が本当に出ていることを、実フレームバッファの61,440画素・CIRAM・実OAM・全世界状態で突き合わせた。

|ケース|版|世界|前景（pad→ready、割込除外）|共通起点→期限PPU（wall）|実入力フレーム→公開|期限PPU / RTI|VBlank余裕|
|---|---|---:|---:|---:|---:|---:|---:|
|right 480|C1|10,147|14,459|30,535|1f|631 / 764|1,633|
|right 480|C|10,147|14,016|30,690|1f|785 / 4,268|1,478|
|定常peak|C1|19,453|26,937|31,077|1f|1,172 / 1,305|1,091|
|定常peak|C|19,453|27,100|60,882|**2f**|1,199 / 4,268|1,066|

人工セットアップは次の通り。製品ROMは改変しない。初期の実1入力・1更新が終わってから、C1/Cの同じ人工world/prev・描画下書きとnametableを外部から設定（frame20、各版の正確な時刻は[記録](records/)）。実NMIがOAM・カメラを公開する。前景だけはready待ちの読取りを保留して、40 NMIの間は新しいゲーム更新・パッド採取なし。同じ端フレームで正しい表示を照合して保留を解除。1回の解除NMIを挟み、frame61で同じ実pad=128を1度だけ消費・1更新。rightでは両版ともwindow14/camera480。Cの定常peakでは1回の未公開NMI（前景に4,271 cyclesの割込）があり、旧画面・HUDの実画素・OAM・地形を保持、次の実公開はframe63。共通起点からは2f/3f、**入力フレームからは1f/2f**であり、起点を混ぜない。計測本体にはセットアップ時間・注入・追加のパッド読取りを含めない。これは限定1更新の診断で、全入力・連続人工負荷の保証や、条件を縮小した再最適化ではない。

## 再現・試遊

リポジトリrootからLinux x64、Rust/Cargo 1.101.0、cc65 commit `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3＋py65 1.2.0＋Pillow、Mesen Agent v0.1.0（MesenCore.so同居）を使用。[固定エミュレータ入手手順](../../../crates/ugk/handbook/nes.md#自動で表示を確かめる)。shallow checkoutには上記のC1 commitが必要。

```sh
export MESEN=/absolute/path/to/mesen-agent
# 初めて使う空の出力先（スクリプトが作成する）
bash docs/validation/issue-1387/reproduce.sh /tmp/ug05-c-acceptance full
```

smokeは同じ2入口の正式生成、C1再生成、実バス・有限待機、真不発・変異、初回peak、right・定常peakまで。fullは自然照合・全0..480往復（964公開・971 NMI・28交換・6保持、7,348,224画素）・HUD27/crowd3・パッド256/イベント64・RESET・CPU10・UG04 8＋3・UG05の表示/場面/負例を加える。入力・効果音・scene request/ack・未公開・割込み中の所有を別々に検査する。公設CIにMesenは導入せず、実ROM別測定とRust/UGK CIを区別する。[50 NMI生バス（gzip）](records/raster-bus.csv.gz)・[marker故障生バス（gzip）](records/marker-fault.csv.gz)。

試遊時は場面付きmaze ROMを開き、Start解放→押下、方向転換と発射、右スクロール中の上段7文字、勝敗、タイトル復帰・再開始を確認する。[#1363](https://github.com/kkismd/vtlxx/issues/1363)のユーザー試遊・完成判定は別。物理RESET [#1353](https://github.com/kkismd/vtlxx/issues/1353)、Windowsネイティブ、任意入力・IRQ/NMI全位相、聴感は未確認。旧版C1の配布ROMや保存VTLXXは改変しない。
