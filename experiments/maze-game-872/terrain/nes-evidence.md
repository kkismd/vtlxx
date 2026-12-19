# 正式NES ROMでのRESET観測（候補C）

Linux x64、Python 3.12.16、Rust/Cargo 1.100.1、cc65 V2.19ソース（ca65/ld65自己表示 V2.18 Git 5552824）、Mesen Agent v0.1.0（Linux x64配布archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`、実行ログのMesen core 2.1.1）。ベース `2514e9f2389db20c8207c06dca3af49133dfa35c`。観測時の生成VTL sourceのSHA-256は `044c2ae6663a5165ca35180d55f8c19949da1a1805ef794271bc0e4e6d152d40`。

repository rootで、ca65/ld65をPATHに置き、`MESEN_AGENT` をv0.1.0実行ファイルの絶対パスに設定してから実行する。

```sh
cargo build --locked -p vtlxx --bin vtlxx6502
PYTHONDONTWRITEBYTECODE=1 python3 experiments/maze-game-872/terrain/nes.py \
  "${CARGO_TARGET_DIR:-target}/debug/vtlxx6502" "$(mktemp -d)/run"
```

スクリプトは正式CLIの `--target nes-nrom --chr crates/vtlxx/tests/fixtures/nes/formal.chr --mirroring horizontal` を使用し、`--nmi` は指定しない。CLI自身が起動したld65のmap・labels・link実体を保存し、driver operandを除いてROM runtimeとのバイト一致を確認する。Mesenの起動と成功判定には既存の `tests/common/nes_runner.py` を再利用。出力先には生成source・ROM・map・labels・Lua・JSONLが残る。

ROM SHA-256: `a8ebe7b13887acd4f96903d475f34540d8b1c5a8fc2e70d3914158a7e6898350`（再実行で一致）。

同一linkのsegment map抜粋:

```text
Name                   Start     End    Size
ZEROPAGE              000000  00006B  00006C
TARGET_BSS            000300  00050E  00020F
HOST_ENTRY            000800  00084D  00004E
TARGET_CODE           008000  0086AA  0006AB
TARGET_RODATA         0086AB  0086B4  00000A
ARENA                 009FFA  00FFF9  006000
```

観測先の実RAM `$0610..$0612` はBSS・ZP・CPU stack・OAM shadow・host領域と非重複。ROM vectorはNMI=`$86A4`（未登録RTIのみ）、RESET=`$8641`、IRQ=`$86A5`でlink labelsと一致。driver JSR operandは `$868F -> $A337`。LuaはNMI enable書込みとNMI入口の実行がないことも確認する。

Mesen実行ログ抜粋（終了 `ok=true`, `reason=frame_limit`, `frames_executed=12`, Lua error 0）:

```text
RESET $8641
driver $A337
write $0610=$A5
write $0611=$C3
write $0612=$69
tile call 1: JSR $A1E1 at $A2E5
tile entry 1 at $A1E1
write $0610=$01
tile call 2: JSR $A1E1 at $A30A
tile entry 2 at $A1E1
write $0611=$00
write $0612=$5A
halt $8635 A=00 RAM=01,00,5A
VTLXX_MAZE_NES_COMPLETE
```

壁結果はRESETの初期値0ではなく、mainが先に書いた `$C3` をtile返値0で置換した結果。自己検証では生成sourceの一時コピーで `:=$0611,R` の行だけを削除し、同CLIで生成した別ROM（SHA-256 `d63f6b1e8e600358082ad42501c5e22addc71aa8184744bbeef36f71c8285a11`）を実行した。driverの観測先は変更後のROMの同operandから `$A328` と取り直した。二度目のtileへの到達までは観測され、続くmarker書込みで `poison/result/marker order or value mismatch` が発生し不合格。壁結果を省く誤実装は、markerだけが書かれても成功しない。

この観測は候補Cの2点と正式RESET/driver/正常haltに限る。NESでの全座標・全候補・範囲外の実行、実機、Windows、描画・NMI同期、フレーム費用は未検証。
