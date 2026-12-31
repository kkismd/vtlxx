# 同じ横長MAZE WARSをVTLXXとUGK!で動かす（#1363）

[性能比較](performance.md) ／ [コード比較](code-comparison.md) ／ [同じ入力で対応付けた672更新](paired.csv) ／ [場面切替](blank.csv) ／ [人工限定負荷](stress.md)。これは言語一般のベンチマークではなく、この2本の配布ROM・この入力での比較である。

## 比較対象

| | 保存版VTLXX | UG05 UGK!試遊候補 |
|---|---|---|
| リビジョン | [e00b63d](https://github.com/kkismd/vtlxx/tree/e00b63d4ad04a750013e53315db75dbe249e1e5f/crates/vtlxx/examples/nes/maze-scroll) | [4a02d04](https://github.com/kkismd/vtlxx/tree/4a02d0409575b92dc4614197166b7d561f75c183/crates/ugk/examples/maze-scroll) |
| 製品入口 | maze-scroll.vtl | maze.ugk（play.ugkではない） |
| 形式 | iNES | NES 2.0 |
| 正式ROM SHA-256 | `1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9` | `73174157ac86c94d71cbb74ef83d9c2488e49700c725cd3e34231f738f48e446` |

いずれもNTSC、NROM-256、縦ミラー（横並び2面）、40,976 B（ヘッダ16 B、PRG 32,768 B、CHR 8,192 B）。両版を別CLIで再生成し、CHRはSHA-256 `7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5` で一致。基準を示すための証跡であり、ROM/CHR/過去の固定参照を変更しない。

## 何を揃えたか

1. ゲームが実際に受け取ったパッドを、各ROMの更新番号で照合した。開始の全bitは勝利24＝Start+上、敗北136＝Start+右。勝利は上16更新、続いて右、更新401から左。右/左ではゼロ始まりの更新番号が31の倍数のときだけA。敗北は右保持。どちらも5回目・最後の更新だけStartを加える。各再プレイの開始は137＝Start+右+A、続く6回は129,129,128,129,16,128。結果は300点勝利と0点敗北。履歴の別入力試験の値をこの列に転記していない。
2. 両ROMは独立した歴史モデル・マップからの期待値に照合した。pair.pyでも2モデルの表現を正規化し、actor5体、弾8個（生存・向き・位置等）、入力予約、前回pad・移動状態、得点・phase・event・cameraを照合する。UGKの内部ABIや影RAMの番地をVTLXXと同一とはしない。通常公開のたびに全CIRAM/属性、影/実OAM、カメラ/窓、PPU状態と入力・効果音の書込みを各ROMで検証。全画面は別途、同じ意味の場面・選択した更新でCHRと実OAMまたは保存画像に照合（全672フレームのRGBを照合したという意味ではない）。
   **共通の撮影点での相互比較:** 各経路のタイトル・勝利/敗北、勝利経路tick377（スクロール）／敗北経路tick1、両経路再プレイtick6の全画面と上下8pxクロップは両ROMでRGB全バイト一致（各経路4場面×2サイズで計16組）。[再プレイ6更新目](replay-6-full.png)・[同crop](replay-6-crop.png)はこの入力での実画面で、#1362における別の再プレイ列の画像とは区別する。他の一致画像を二重に保存しない。
3. 共通の世界更新は旧game手続の呼出し命令から戻りまで、新game_tickの同区間から末尾project_cameraの呼出し命令から戻りまでを引く。両版とも外側JSR/RTS込み、描画・カメラ投影・待ちを除外。観測した世界更新へのNMI中断は0。旧projectはカメラと列窓、新project_cameraはカメラのみなので、カメラ込み数値の比は示さない。
4. 共通の表示境界は最後の期限付きPPU書込み。wallは直前の表示境界からのCPU経過（割込み・DMA・待ちを含む）、frame数は同じ地点のPPU frame countの差。余裕は最後の実書込みからVBlank終端までの `((261−scanline)×341+1−dot)//3` cycles。旧commit復帰の余裕とも新NMIのRTI復帰とも異なる。初回はプレイ画面準備の最終書込みが起点なので、定常の第2更新以降と分離した。勝敗それぞれの初回と再プレイの初回は旧1・新2フレーム。UGKでは最初のプレイ画面表示後のwait_frameで入力を待ち、その次のNMIが最初のゲーム更新を公開する。開始を除けば自然658/658、再プレイ10/10の全連続更新が両ROMで1フレームであった。初回を含む自然660/660が両方1フレームだった、とはしない。
5. 旧net＝commit観測点間のwallからfresh呼出し内を除いた値。新fg＝pad snapshotからready store、新NMI＝割込み入口から最終PPU/RTI。通常側とNMI側の分担が違う。いずれも個別の内訳であり、互いに割ったり、VBlank余裕やFPSと同一視したりしない。描画OFF→ONは両製品の$2001書込み間。初期RESET・初回titleはこの比較に足さない。

## 配置・コンパイルの費用

| 指標 (bytes、cycles) | VTLXX | UGK! |
|---|---:|---:|
| ユーザー生成物 使用/容量（空き） | arena 9,060/24,576 (15,516) | user PRG 6,486/32,250 (25,764) |
| 固定コードと予約 | TARGET_CODE 1,536 + RODATA 10、runtime予約8,186、vectors 6 | RESET 52 + runtime 89、先頭予約512、vectors 6 |
| ゲームRAM | TARGET_BSS 527 | 通常ユーザー割当213 |
| ZP、shadow OAM | コンパイル/runtime時間共有を含む108、OAM 256 | user ZP 0、runtime予約2、OAM 256 |
| CPUハードスタック | 自然経路観測最大24、別に値stack 4/16 Cell | 自然経路観測16、静的上界28、値stackなし |
| コンパイラ | HOST_ENTRY 78／CODE 9,670／RODATA 95、BSS 4,227 | image 6,065／内部ZP119、workへ1,812個の異なる書込み先 |
| コンパイル入力 | 19,772 B | 展開後23,676 B |
| コンパイル時間（ゲストCPU） | 6,276,593 cycles | 11,990,311 cycles |

余りはその**割当領域内**の空き。VTLXXのBSSにはゲーム専用に限らない汎用storageが入る。UGKのRAM213 Bはプログラム静的割当で、コンパイラwork distinctは同時生存量ではない。ZP/OAM/stackやコンパイラBSSを重ねて合計しない。VTLXXのコンパイルは固定旧製品の既存の[明示上限二分探索](../issue-1305/README.md)による。同じSHA・配置を再確認。UGKは独立NMOSでローダ済みの平坦入力から成功storeまで実測し、正式CLIのPRGと全バイト照合した。開始・入力サービスが異なり、同じPCのコンパイル待ち時間や言語全体の倍率ではない。[保存版の配置](../issue-1305/resources.json)・[候補側の配置とstack上界](../../../crates/ugk/examples/maze-scroll/scenes.md)も参照。

## 再現方法

Linux x64、Rust/Cargo 1.101.0、cc65 Git `555282497c3ecf8b313d87d5973093af19c35bd5`、Python 3.12.16・py65 1.2.0・Pillow 13.0.0、固定[Mesen Agent](../../../crates/ugk/handbook/nes.md#自動で表示を確かめる) v0.1.0（実行ファイルSHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0`）。データ採取とモデルの検査はホスト側。新旧のゲスト時間はhost wall timeと区別する。

```sh
# 比較資料のあるrepo rootから。outと各runは毎回新規。
root=$(pwd); out=$(mktemp -d); v=$root/docs/validation/issue-1363
git worktree add --detach "$out/old" e00b63d4ad04a750013e53315db75dbe249e1e5f
git worktree add --detach "$out/model" ee778d7cccb27154140a8dc79bae83db88ec8b9a
(cd "$out/old" && cargo build --locked --release --bin vtlxx6502)
(cd crates/ugk && cargo build --locked --release)
vt=$out/old/target/release/vtlxx6502; ug=$root/crates/ugk/target/release/ugk6502
ref=$out/old/crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl
"$vt" "$ref" -o "$out/old.nes"
"$ug" compile "$root/crates/ugk/examples/maze-scroll/maze.ugk" --format nes --mirroring vertical \
  --chr-bin "$root/crates/ugk/examples/maze-scroll/maze-scroll.chr" -o "$out/new.nes"
sha256sum "$out/old.nes" "$out/new.nes"
export MESEN_AGENT=/absolute/path/to/mesen-agent
for mode in win loss peak right hold; do
  python3 -B "$v/old-observe.py" "$out/old" "$out/model" "$vt" "$out/vt-$mode" "$mode"
done
for mode in win loss; do
  python3 -B "$v/new-natural.py" "$ug" "$MESEN_AGENT" "$ref" "$out/ug-$mode" "$mode"
done
python3 -B "$v/pair.py" "$out/vt-win" "$out/vt-loss" "$out/ug-win" "$out/ug-loss" "$out/paired" "$out/model"
for mode in peak right; do
  python3 -B "$v/stress.py" "$out/new.nes" "$MESEN_AGENT" "$out/model" "$out/ug-$mode" "$mode"
done
```

[旧観測点の追加](old-observe.md)・[人工条件の注入と測定](stress.md)。自然入力では製品への状態注入は行わない。既存の[即プレイ独立試験](../../../crates/ugk/examples/maze-scroll/display.md)と[場面テスト](../../../crates/ugk/examples/maze-scroll/scenes.md)も再走。0→480→0（961公開・28列交換）、6 NMI保持、同一走査線8/9/20体、pad全256通り、表示7＋場面9の実ソース負対照を識別。UGK workspaceのdebug/releaseは各83テスト成功、fmt/build/Clippyも成功。これらの人工公開を自然勝利・敗北に足さない。旧#1305の5負対照も識別。地形・移動・世界更新のCPU回帰と10負対照、64通りの効果音優先順位も確認した。

## 試遊の判断

[起動と操作](../../../crates/ugk/examples/maze-scroll/scenes.md) ／ [タイトル](../issue-1362/title-full.png)・[スクロール中](../issue-1362/play-full.png)・[勝利](../issue-1362/clear-full.png)・[敗北](../issue-1362/over-full.png)・[クロップ](../issue-1362/)。Startを離してから押す → 方向転換・横スクロールとA押し直しの射撃 → 終局でHUD・音を確認 → Startでタイトル、再度Startで再プレイ。427回の自動入力を人間が再現する必要はない。

自動検証は人間の試遊ではない。UG05完成判断、物理実機（#1353）、聴感、Windowsネイティブ、任意の入力・割込み位相の保証は含まない。試遊の結果と明示判断まで #1363 / #1356 はopen、保存タグを作り直さない。
