# UGK! 正式ROM・限定注入条件

自然勝敗・再プレイの性能分布とは独立した試験である。VTLXX 保存版
`e00b63d4ad04a750013e53315db75dbe249e1e5f` の
[#1305](../issue-1305/README.md) に記載された限定負荷と右NT敗北を、
UGK! 正式ROM (`73174157ac86c94d71cbb74ef83d9c2488e49700c725cd3e34231f738f48e446`、40,976 B) で実行した。
ROMのコードには一切手を加えず、MesenのRAM強制注入を人工条件に限って使用する。

- peak: 開始pad=136、初期5 actorのうち自機だけ (251,180,R) に変更。queue=4 / moving=1 / previous choice=1。8弾を全てactive、R、Y=180、X=24,48,72,96,320,352,384,416 とした。その状態を正式ゲームの初回pad snapshot直前に注入し、通常1P入力の128を一度消費。初期表示camera/window=0/0から、128/1へ公開され、列転送60 byteとDMA 1回を確認。
- right: 自機(660,84,R)、敵4(660,84,U)、他は初期状態、開始pad=136。UGK!の製品初期化はcamera=0 / window=0に固定され、VTLXXの初回project直前に注入する方法では同じ初期右画面にならない。そこで、画面0の初期化を正常に終え、別の人工準備としてCIRAM差分を補い、shadow OAM・ゲーム状態・camera/window=480/14の公開payloadを注入。次の正式NMIで実OAM DMA・スクロールを実行し、最右の初期画面を表示した。この人工準備の時間は比較対象外。続く通常1P入力128の1更新で敗北（phase=2）、camera/window=480/14、列転送0、DMA 1回。初期右画面と最終ゲーム画面の全画素、結果、タイトル復帰、初期pad=137、再プレイ6更新（129,129,128,129,16,128）の状態と公開を確認した。
- 両条件とも歴史オラクルの `ee778d7…/experiments/maze-scroll-1156/game/model.py` の46列対応、保存版の地形・CHR配置を使用。実ROMから期待状態は算出しない。各対象更新の全actor/弾スロット、入力・選択・残量・勝敗・イベント・得点・camera、両CIRAM 2048 B、palette 32 B、shadow/実OAM、実コミットwindow、スクロール、全画素を照合。右NTの静止画と再プレイも同じ参照の独立期待値で検査した。

## 観測値（guest cycles）

| 条件 | world | game | project | foreground | NMI→last PPU | NMI→RTI | VBlank残 |
|---|---:|---:|---:|---:|---:|---:|---:|
| peak | 19,453 | 19,522 | 69 | 26,507 | 2,106 | 2,239 | 157 |
| right | 10,147 | 10,204 | 57 | 14,029 | 1,048 | 1,181 | 1,217 |

- `game`: メインのgame_tick呼出元JSR実行前から対応するRTS完了後まで。内部末尾project_camera呼出しのJSR前→戻りを `project` とし、それを除いた `world` を記録する（ゲーム側の末尾RTSは含む）。
- `fg`: メインのpad snapshot直前→ready=1書込み。測定した両条件でFG中のNMI割込みは0なので、割込み込み／除外による差はない。VTLXXの旧net=commit間wallからfresh全時間を引いた値とは異なる。
- `nmi_lastppu` / `nmi_rti`: NMI routine先頭 `$8120` から最後の期限付きPPU IOの時刻／RTI完了まで（割込み入口前のハードウェア7 cyclesは含めない、DMA停止を含む）。`vblank` は最後のIO時点の scanline/dot からNTSC VBlank終了までのcyclesを算出。
- `interval` / `wall`: 初期画面公開の最後のPPU書込み(peakはshow_screen末尾NMI enable、rightは人工準備後の実NMIによる公開)から最終ゲーム更新公開の最後のPPU書込みまで。peakは2 frame/61,075 cycles。初期画面公開後、製品はまずwait_frameしてからゲーム更新を開始するため、実tick開始→公開はframe番号差1/31,262 cycles、tick前最後のNMI入口→公開はframe番号差1/31,888 cycles。rightは人工初期公開→更新公開1 frame/29,780 cycles、tick開始→公開はframe番号差1/29,624 cycles。いずれも自然公開間の定常FPS分布と混同しない。VTLXXの初期表示の観測末尾や初期wait構造との差を区別し、単純なwall速度倍率は出さない。

生データ: [peak](stress-peak.csv)、[right](stress-right.csv)。右NT人工初期準備を実製品の一般初期化機能として主張しない。両条件の旧版スコープは #1305、UGK! #1360の別人工条件（弾と敵を置くがカメラ転送なし）の計測値は使用しない。任意入力／任意NMI位相、実機、聴感の保証ではない。

## 再現

同一Linux x64、Mesen Agent v0.1.0、py65 1.2.0、正式ビルド済みUGK! ROMを用いる。repository rootで以下を実行する（outは新規ディレクトリ）。

```sh
git worktree add --detach .tmp/stress-model ee778d7cccb27154140a8dc79bae83db88ec8b9a
for mode in peak right; do
  python3 -B docs/validation/issue-1363/stress.py /path/to/official-maze.nes \
    /path/to/mesen-agent .tmp/stress-model ".tmp/ug05-stress-$mode" "$mode"
done
```

ROMハッシュ、歴史オラクルのcheckout、地形の合致を起動前に検査する。
`stress.py` は既存の画素照合コード `ug05_video.lua` と `stress.lua` を結合して観測スクリプトを作成し、Mesen出力 `log.jsonl` とCSVを出力する。正の2経路を再走し、保存CSVとのバイト一致を確認済み。
