# 横長迷路のタイトル・結果・再プレイ

対象 [#1305](https://github.com/kkismd/vtlxx/issues/1305)、採用 ADR [#1302](https://github.com/kkismd/vtlxx/issues/1302)。基準 main `b5f5155d69733b8215d0c8d3f0729f0de031db30`、VTLXX subtree `28194c00e5d357174d7f270c7159392ba393e2e8`。前提 [#1304](../issue-1304/README.md) と同じ地形・CHR・ゲーム・スクロール。固定版と保存実験は変更しない。

タイトル／結果はNT0に文字を置き、背景・属性・NT1の残存内容を消去する。全64 OAMをhideし、結果の得点はPHASE/SCOREを保持したまま表示する。通常のゲーム処理は終局更新の公開後にreturn。再帰呼出しはない。開始時の全padをPAD/PREVに保持し、restartは各プレイにつき1回。

通常手続の汎用byte書込は索引付きSTAのdummy readを伴う。初案の実ROMではPPUDATAの読取りでアドレスが進み、一文字ずつ間に空白が入った。固定8bitの `textbyte`・`textaddr`・`textshow` で絶対アドレス書込みを行い、PPUDATAの意図しない読取りを除いた。APU enableも固定書込み。既存playの$4003へのlength reloadは維持。既存文字tile、スコア変換、OAM hide、2面clearを局所共用し、新規RAMを使わない。

## 実ROM画面

タイトル・勝敗・再プレイは独立CHR/OAM画素照合済み。切り取りは同じ全画面の行8〜231。

| 画面 | 全画面256×240 | 上下8px切り取り256×224 |
|---|---|---|
| タイトル | [全画面](title-full.png) | [切り取り](title-crop.png) |
| プレイ | [全画面](play-full.png) | [切り取り](play-crop.png) |
| 勝利 | [全画面](clear-full.png) | [切り取り](clear-crop.png) |
| 敗北 | [全画面](over-full.png) | [切り取り](over-crop.png) |
| 再プレイ | [全画面](replay-full.png) | [切り取り](replay-crop.png) |

## 代表計測

| 経路 | 更新 | 1 frame | 平均 net cycles | 最大 net cycles | 最小VBlank残 |
|---|---:|---:|---:|---:|---:|
| 自然勝利 | 427 | 427 | 16,291.46 | 27,349 | 507 |
| 自然敗北 | 233 | 233 | 13,714.40 | 20,709 | 1,053 |
| 限定同時負荷 | 1 | 0 (2 frames) | 36,842 | 36,842 | 506 |
| 右NTからの限定敗北 | 1 | 1 | 22,088 | 22,088 | 1,055 |

[勝利](win.csv)・[敗北](loss.csv)・[限定負荷](peak.csv)・[右NT](right.csv)の台帳。netはcommit後観測時点間のCPU cyclesからfresh手続入り口〜戻りのwaitを除いた値。#1304の観測区間と細部が異なるので微小差は速度改善と解釈しない。両自然経路の再プレイ追加6更新もすべて1フレーム。画面準備は通常更新とは別。mask off〜表示済みの観測でタイトル・結果は約60,142〜60,154 cycles/2 frames、プレイは298,907〜298,908 cycles/10 frames。

基準ROM SHA-256 `2bbb1ccd3c86171e86068cc42774355fae1af6013e10358750d9f0f119d7e0ac`、新製品 ROM SHA-256 `1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9`。完成arena 9,060/24,576 B（旧8,619）、手続64/64で余裕0、名前付き整数60＋静的列5/128、共有ZP108 B・target BSS527 Bは不変。詳細は [resources.json](resources.json)。compile cycles 6,276,593、明示最小成功上限6,276,594。観測値stack4/16、CPU stack 最大24 B（起動初期化を除く）。

## 検証内容

- 保存実験の独立行優先game modelを採用済み46×14行・spawn座標に適応。自然経路は通常1P入力。各全所有storage・camera/L・両NT 2048 byte・palette・全256 byte影OAMと実OAMを照合。旧G4bと同じ更新相対入力に加えplay中START、Start保持、他ボタンだけ、離して新押下、結果からtitle、再プレイのStart+A保持・release・再押下を実入力で検査する。初回公開時のspawnとPAD/PREV、静止画中の終局状態と効果音非再トリガーを独立検査。
- 各表示はPPUDATAのclear順序・属性・palette・文字の連続番地、PPU latch/NT/fine X/increment、fresh NMI、単一DMA、VBlank内公開を実バスから確認。CHRを独立復号し、静止画と初回プレイ、再プレイの各画素を照合。準備中の影OAMでなくDMA済み実OAMを画素照合に使用する。
- 限定負荷は旧#1304と同じactor/8弾を最初の更新へ注入して測定。別の限定試験は初回projectの前に右側の敵への接触状態を置き、camera480/NT1の画面を実公開し、終局・静止画・再初期化を通す。自然経路と区別する。
- 同じソースの実行しない別ROMで全手続の呼出先を取得し、製品ROMとの全手続の機械列一致とNMI登録先を検査する。64/64なので観測専用手続は追加しない。実行するのは未変更製品ROMのみ（誤実装負対照を除く）。
- 負対照5種類：汎用PPUDATA書込み、PREV保持欠如、片側NTしかclearしない、静止画OAM隠し漏れ、NT0戻り漏れ。別々の変異ROMをビルドし診断を確認する。

従来の[#1303](../issue-1303/README.md)・[#1304](../issue-1304/README.md)の全カメラ往復・注入高さ・NMI待ち検証はその時点の記録として保持する。今回の自然ゲームと限定負荷・右NT fixtureは同じゲーム・循環スクロール、HUDのOAMを確認する。別の [旧画面保持fixture](hold.csv) はtickのstage後にfresh待機6回だけを追加し、tickより前の8,280 B全機械列が製品と一致することを確認した。8 NMIの間、旧両NT・実OAM・scroll・committed cameraが保持され、最後のfresh後に1回だけ新画面を公開した。人工待機のcyclesは通常性能に含めない。今回結果は全入力・全割込み位相、実機、Windowsネイティブ、聴感の保証ではない。ユーザー試遊と固定参照の保存は後続 #1307。

## 再現

Linux x64、Rust/Cargo 1.101.0、cc65 Git 5552824（V2.18表示）、Mesen Agent v0.1.0。Python 3、ffmpegを準備する。repository rootから固定保存実験のcheckoutを使う。

```sh
git worktree add --detach .tmp/g4c-archive ee778d7cccb27154140a8dc79bae83db88ec8b9a
cargo build --release --locked --bin vtlxx6502
export MESEN_AGENT=/absolute/path/to/mesen-agent
G4C_RESOURCES=1 python3 -B docs/validation/issue-1305/verify.py .tmp/g4c-archive target/release/vtlxx6502 .tmp/g4c-win win
for mode in loss peak right hold; do
  python3 -B docs/validation/issue-1305/verify.py .tmp/g4c-archive target/release/vtlxx6502 ".tmp/g4c-$mode" "$mode"
done
for mutant in dummy-read no-edge half-clear stale-oam stale-scroll; do
  G4C_MUTANT="$mutant" python3 -B docs/validation/issue-1305/verify.py .tmp/g4c-archive target/release/vtlxx6502 ".tmp/g4c-$mutant" loss
done
```

出力先は新規ディレクトリ。エミュレータhost期限は600秒・Lua callback期限60秒（復旧後の並列初回16秒期限でhost側の期限超過が起きたため、ROM・ゲストフレーム・全assertを変更せず延長）、ゲスト実行フレーム数はコードで固定する。出力の `updates.csv` に公開台帳、`resources.json` に資源を記録する。title、play、clearまたはover、replay の実ROM画像（256×240と同RGB画素の上下8px切り取り256×224）も保存される。
