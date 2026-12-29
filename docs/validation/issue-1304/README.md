# 横長迷路の HUD 移動

[#1304](https://github.com/kkismd/vtlxx/issues/1304) は [採用 ADR #1302](https://github.com/kkismd/vtlxx/issues/1302) の HUD 作業を扱う。比較元は [#1303 の検証](../issue-1303/README.md) の main `6c2060e3f8356c2c658e20dc7dbe8606e141a10e`。

## 表示と操作

OAM 13〜19 の Y を 231 から 223 に変更した。画面上の字形は行224〜231にあり、上下8pxを切り取った表示では最下部の8行に収まる。背景は従来の空白行を使う。5桁の得点、残敵、R/W/D、色、X座標、更新条件は維持した。縦スクロールは0のまま。

正式 CLI の勝敗画像を保存した。切り取り画像は全画面の行8〜231と RGB 全画素が一致する。

| 結果 | 256×240 | 256×224 |
|---|---|---|
| 勝利 | [全画面](win-256x240.png) | [切り取り](win-256x224.png) |
| 敗北 | [全画面](loss-256x240.png) | [切り取り](loss-256x224.png) |

## 実測

| 経路 | 公開更新 | 1フレーム | 平均 net cycles | 最大 net cycles | 最小 VBlank 余裕 |
|---|---:|---:|---:|---:|---:|
| 自然勝利 | 427 | 427 | 16,365.43 | 27,422 | 499 |
| 自然敗北 | 233 | 233 | 13,788.44 | 20,808 | 1,045 |
| 限定同時負荷 | 1 | 0（2フレーム） | 36,940 | 36,940 | 499 |

[勝利](journey.csv)・[敗北](natural.csv)・[限定負荷](peak.csv)・[カメラ往復](fixture.csv)・[高さ注入](height.csv)に公開ごとの台帳を示す。net は公開間の CPU 時間から fresh NMI 待ちを除いた値。初回構築は更新数に含めない。自然入力は #1303 と同じ pad 列を使った。全入力・全割込み位相・実機での60Hzは保証しない。

自然勝敗とカメラ往復では走査線上の最大 sprite 数は7、HUD とゲームの重複は0。合法な y=207 の弾・actor は行207〜214を占め、HUD と分離する。単独 y=223 注入では最大8となった。さらに13個のゲーム sprite を y=223 に置く人工試験では行224〜230で20個となり、先頭8個が選択される。行231では HUD 7個が選択される。実画素を OAM 順と CHR の独立復号で照合した。任意注入時の無干渉は保証しない。

自然勝利では無変化、得点、味方のみ喪失、得点と勝利の同時発生を含む。HUD 更新時の28 byteと無変化時の0 byte、初回の無条件更新を監視した。切り取り画素、固定座標、字形を照合し、旧Y・誤字形・誤Xの負対照を検出した。カメラ0〜480の往復、旧画面保持、地形・ゲーム状態は #1303 と同じ独立モデルで検証した。

## 資源

完成 arena は8,619 / 24,576 B、手続き56 / 64、整数名55と静的列4、ターゲット BSS 527 B、共有 ZP 108 B。追加 RAM は0。compile は5,708,637 cycles、最小成功上限は5,708,638。自然経路の値 stack 最大深さ4、CPU stack 最深書込先は `$01E8`。詳細は [resources.json](resources.json)。

ROM は40,976 B。旧 ROM `267840c754c78e02b266a8bd7a9f886ad0e9c71bf601e831b1e40cb74a32bf2a` との比較で、7個の即値231→223だけが変わった。命令列の長さ、実行処理、資源上限の変更はない。新 ROM は `2bbb1ccd3c86171e86068cc42774355fae1af6013e10358750d9f0f119d7e0ac`。CHR は #1303 と同一。

## 再現

Windows x64 / MSVC、Rust 1.100.1、Python 3.13、cc65、Mesen Agent v0.1.0 で実施した。実行には hard link が可能な作業先、ASCII のエミュレータ用パス、`ca65` と `ld65` が必要。Rust の MSVC 環境は [Windows 作業メモ](../../windows-agent.md)を参照する。

```powershell
git worktree add --detach .tmp/g4b-archive ee778d7cccb27154140a8dc79bae83db88ec8b9a
# MESEN_AGENT に v0.1.0 の実行ファイルの絶対パスを設定する
$env:PYTHONUTF8 = '1'
cargo build --locked --release --bin vtlxx6502
python -B docs/validation/issue-1304/verify.py .tmp/g4b-archive target/release/vtlxx6502.exe .tmp/g4b-results static natural scroll geometry game negative stress resources
```

出力先は未作成のディレクトリを指定する。歴史的な検証コードは固定 worktree から読み、通常 ROM は現行の正式 CLI と配布 CHR で生成する。観測用メタデータ ROM は実行せず、実行する製品コードとの一致を検査する。人工状態は試験 ROM のみに置く。画像は通常入力 ROM の終了画面から取得した。

Windows で fmt、locked workspace build/test、Clippy 全 target の警告エラーを確認した。最初の sandbox 内テストは一時領域で hard link が拒否されたため、作業領域を TEMP に指定した実行可能環境で全体を再実行した。Linux CI、実機、音声の聴感はこの検証では未実施。
