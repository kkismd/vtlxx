# 横長 MAZE WARS：試遊候補の横断検証

対象 [#1307](https://github.com/kkismd/vtlxx/issues/1307)、採用 [#1302](https://github.com/kkismd/vtlxx/issues/1302)。遊び方と通常ビルドは[サンプルREADME](../../../crates/vtlxx/examples/nes/maze-scroll/README.md)。ここでは**未変更の製品ROM**と、限界条件を単独で調べる**試験用ROM**を区別する。自動試験はユーザーの試遊・完成判断に代わるものではない。

## 試遊する製品

2026-12-29、Linux x86-64。製品を生成したmainは `4afee652c64ae86a1c4fe6ef8d1db455a1eb93e5`、tree `35e52ae336d52cdca6efd659ab17ad001bc58864`、VTLXX subtree `b6ccf6df476292dab60109d56f9c17580ed3005a`、当時のdocs subtree `61679bc59edb9938a27af786c944804df2b7b397`。保存した実験やテスト用の入力からゲームを組み立てず、正式CLIにサンプルの `.vtl` と隣接CHRを渡した。

| SHA-256 | 値 |
| --- | --- |
| `maze-scroll.vtl` | `18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed` |
| `maze-scroll.chr` | `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5` |
| 遊べるROM | `1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9` |

iNES 40,976 B = ヘッダ16 B + PRG 32,768 B + CHR 8,192 B。mapper 0・垂直ミラー、CHR領域は入力と同一。NMI `$85EB`、RESET `$8596`、IRQ `$85FA`。このROMを試遊対象とし、別driver・状態注入・変異ROMは配布しない。

## 実ROM：自然入力、場面、資源

自然経路は通常1Pパッドのみ。初回の画面を除き、勝利は上16更新→右（0始まり399まで）→左、右・左の期間は31更新ごとにA。敗北は右を保持。各経路でプレイ中Startの無効、終局の最後の公開とPulse 2、静止した結果、Startの解放・押し直し、再プレイの6更新（Start+A保持中の発射なし→A解放→再押下で発射）まで再現。終局から再開すると2面2,048 B・属性、camera、HUDとOAM、入力・弾・得点が初期状態に戻る。

| 経路 | 更新 | 間隔 | 平均 net cycles | 最大 net cycles | 最小VBlank残 cycles |
| --- | ---: | --- | ---: | ---: | ---: |
| 自然勝利（300点） | 427 | 全1 frame | 16,291.46 | 27,349 | 507 |
| 自然敗北（0点） | 233 | 全1 frame | 13,714.40 | 20,709 | 1,053 |
| 人工：限定同時負荷 | 1 | 2 frames | 36,842 | 36,842 | 506 |
| 人工：右NT・camera480からの敗北 | 1 | 1 frame | 22,088 | 22,088 | 1,055 |

![通常入力での勝利427・敗北233更新の費用と入力経路](natural-timeline.svg)

自然勝敗各6更新の再プレイ追加分も全1 frame。net は連続する公開間のCPU時間からfresh待ちを除き、VBlank余裕は公開後からそのVBlank終了まで。タイトル・結果の初期化約60,142〜60,154 cycles（2 frames）、プレイの初期化298,907〜298,908 cycles（10 frames）は通常更新の値ではない。効果音と周期音はAPUレジスタで確認。任意の入力・割込み位相、実機、Windowsネイティブ、聴感は今回の試験範囲外。

公開ごとの[勝利](../issue-1305/win.csv)・[敗北](../issue-1305/loss.csv)・[限定負荷](../issue-1305/peak.csv)・[右NT](../issue-1305/right.csv)・[保持試験](../issue-1305/hold.csv)、[測定した資源](../issue-1305/resources.json)、[実画面5種とクロップ](../issue-1305/README.md#実rom画面)を再生成して一致を確認した。同じROMの同じ測定値を二重に格納しない。別条件の旧48列版や#1303/#1304との微小な差を性能向上とは解釈しない。

- 生成arena 9,060/24,576 B。通常＋固定手続き64/64（空き0）、整数名60＋静的列5/128。共有ZP108 B、target BSS527 B、追加RAMなし。値stack4/16、観測CPU stack最大24 B（起動初期化を除く）。
- 通常のNES CLIは無指定でcycle上限なし。明示上限6,276,593では未公開で終了、6,276,594で同一ROM。実消費6,276,593 cycles。
- 各自然公開の256 Bの実OAMと影OAMを独立ゲーム状態から計算した全枠と照合。その照合済み配置を走査線ごとに数えると最大7、HUDとゲームの重なりは0。7文字とも画面Y224..231（OAM Y=223）、上下8 px除いた画像ではY216..223。

## 地形・ゲーム・描画の試験をつなぐ

1. **地形とゲーム**：[G4b検証器](../issue-1304/verify.py)をG4bの専用checkoutで再実行し、CLIは**今回ビルドしたもの**を使用。旧48列から16・32列（0始まり）だけを除いた644セルと一致、312床全連結・348辺・37閉路。共有壁x15/30の開口は両方ともy1/5/11。全164,864点の表引き、実ROMの952座標・324移動・実背景46列、ゲーム1,639ケース。x255/256・511/512・735/736、方向予約・反転、自機/味方4+4弾、AI、終局優先を含む。左面1セル(2,4)だけを開いた変種も実行し、右面・中央面不変を確認。
2. **現製品への適用根拠**：[geometry.py](geometry.py)が現製品とG4bの元ソース・別々に1セルを変えたソースを正規CLIで4回ビルド。両版とも編集前後の差はROM位置8,391の1 Bだけ（ASCII 0→1）。元/編集後それぞれarena先頭7,627 Bが2版間で完全一致し、ゲーム全手続、地形・移動、背景用の列準備・転送、OAM生成、HUD書込本体を含む。この等価性は**ゲーム本体と列準備の試験**についてのもの。後ろの再配置された手続や新しい場面処理の等価性まで仮定せず、現在のROMで別途検証した。
3. **描画**：[camera.py](camera.py)は全64手続を変更せず、[試験専用root](camera.vtl)に入れ替える。JSR表を持つ**実行しない**別リンクで全手続を同定、変種と正式ROMで命令とデータの先頭8,813 Bが一致。全カメラ0→480→0（初回を含め961公開）で2面2,048 B、scroll、camera/window、OAMとHUD位置を[照合](camera.lua)。左右14回ずつ交換し、交換時60タイル・他は0、各回DMA1回。進行中に6 NMI遅らせても旧画面・実OAM・scrollは保持され、次の公開まで変わらない。別のG4c hold fixtureはstage後8 NMI、性能値には含めない。
4. **人工的な走査線混雑**：通常OAM生成で1発・2発をY223に置き、最後に試験rootのみでゲーム13枠を同じ高さに配置。HUDと重なる7行で候補8/9/20枚を区別。先頭8枚のみのCHR画素をMesen実画素と比較し、選ばれたHUD枠を8走査線合計56/49/7と確認。自然プレイの結果とは別。
5. **誤実装の識別**：地形・描画の保存テストで二重壁、他面コピー、範囲外ガード欠落、HUD旧Y・誤字形・誤Xを識別。現在の場面試験ではPPUDATAの余計な読取り、A入力の旧状態捨て、片側NTだけの初期化、古いOAM・古いscrollを各々異なる診断で検出。実行した変異ROMは製品ではない。

## 回帰試験

整形・locked workspace build・全target Clippy（警告エラー）・通常テストを実行。通常425件、子プロセスの再実行を含む表示は426件、失敗0。同じ配布物に対する追加試験の最終件数とCIは対応PRに記録する。

## 再現

Rust/Cargo 1.101.0、cc65 `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3.12.16、py65 1.2.0、ffmpeg 7.1.6、Mesen Agent v0.1.0（実行ファイルSHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`）。[導入条件](../issue-1288/reproduce.md)に従い `MESEN_AGENT` を実行ファイルの絶対パスに設定。以下はこの検証資料のあるcheckoutから実行する。出力先は毎回新規。

```bash
set -eu
root=$PWD
out=$(mktemp -d)
hist=$out/experiment
hud=$out/g4b
git worktree add --detach "$hist" ee778d7cccb27154140a8dc79bae83db88ec8b9a
git worktree add --detach "$hud" 29ea5ee170ae845192b9111030dd9f8996b8c19b
cargo build --release --locked --bin vtlxx6502
cli=$root/target/release/vtlxx6502
for mode in win loss peak right hold; do
  G4C_RESOURCES=$([[ $mode == win ]] && echo 1 || echo 0) \
    python3 -B docs/validation/issue-1305/verify.py "$hist" "$cli" "$out/$mode" "$mode"
done
for mutant in dummy-read no-edge half-clear stale-oam stale-scroll; do
  G4C_MUTANT=$mutant python3 -B docs/validation/issue-1305/verify.py "$hist" "$cli" "$out/$mutant" loss
done
python3 -B "$hud/docs/validation/issue-1304/verify.py" "$hist" "$cli" "$out/terrain" static geometry game negative
python3 -B docs/validation/issue-1307/geometry.py "$root" "$hud" "$cli" "$out/mapedit"
python3 -B docs/validation/issue-1307/camera.py "$hist" "$cli" "$out/sweep"
python3 -B docs/validation/issue-1307/summary.py "$hist" "$out"
```

固定画面サンプルのsubtreeは保存版 `caad3d7` と同じ `238326db4cb632ce12d88bb7a7cf4cd72f5ae625`。固定版、保存実験、コンパイラの内容はここでは変更しない。横長版の保存参照と完成状態は、ユーザーの試遊結果と完成判断を別途確認してから決める。本報告はM07全体やUGK!移植の完了を意味しない。
