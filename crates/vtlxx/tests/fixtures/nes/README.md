# NES 自動検証 fixture

これは独立した NROM であり、VTLXX 生成 ROM の検証ではない。Linux x64 用 [mesen-agent v0.1.0](https://github.com/atonamy/mesen-agent/releases/tag/v0.1.0)（GPL-3.0-or-later）を使用する。実行には ca65、ld65、Python 3、PNG デコード用の ffmpeg が必要。Linux x64 以外は未検証。バイナリはリポジトリへ収録せず、テストは自動取得しない。

別の作業領域で release を取得し、展開前に archive の digest を検証する。

```sh
agent_dir=$(mktemp -d /tmp/mesen-agent-v0.1.0.XXXXXX) &&
curl -fL -o "$agent_dir/agent.tar.gz" https://github.com/atonamy/mesen-agent/releases/download/v0.1.0/mesen-agent-linux-x64.tar.gz &&
echo 'bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2  '"$agent_dir"'/agent.tar.gz' | sha256sum -c - &&
mkdir "$agent_dir/release" &&
tar xzf "$agent_dir/agent.tar.gz" -C "$agent_dir/release" &&
printf 'MESEN_AGENT=%s/release/mesen-agent\n' "$agent_dir"
```

テストのたび、指定する実行ファイルと隣接するライブラリが、上で digest を確認した archive の展開物であることを確認する。出力される Mesen core 2.1.1 の表示は agent のバージョンを識別しない。

リポジトリ root から明示実行する。通常の `cargo test` は agent を必要としない。

```sh
MESEN_AGENT="$agent_dir/release/mesen-agent" cargo test -p vtlxx --test nes_emulator -- --ignored --test-threads=1
```

各実行は独立した `/tmp/vtlxx-nes-*` ディレクトリに home、出力、stdout JSONL と stderr を保存する。成功時も失敗時も保持するため、確認後は利用者が削除できる。失敗時には該当ディレクトリを診断に表示する。

`fixture.s` は palette、描画に用いる name table、CHR と DMA 元を初期化する。`fixture.cfg` の MAIN/NMI はこの fixture だけの配置で、正式 ROM に流用しない。Lua は frame 4〜11 の連続 NMI をそれぞれ確定し、256 byte の DMA、OAM、PPU 転送の値と順序、main 復帰および VRAM を検査する。DMA 終了と PPU 転送は同一 frame の scanline 242〜260 に限定し、DMA 開始は scanline 241 の dot 1 より後も許容する。厳密な境界 cycle や実機精度を保証しない。最終 DMA write callback の後の PPU 書込み、main 復帰と OAM 値で完了を確認する。`input.s` はコントローラを serial read し、押下・解放を検査する。画面は 256×240、左上 8×8 が黒、残りが RGB `b53120` であることを検査する。色は emulator の palette に依存する。

`MUTATION_NO_NMI`、`MUTATION_BAD_DMA`、`MUTATION_LATE`、`MUTATION_SKIP_PPU`、`MUTATION_BAD_IMAGE` は ca65 の `-D NAME=1` で有効化する実 ROM の異常である。中間フレームだけの PPU 欠落も各 NMI の確定時に検出する。実行時間は環境に依存するが、#817 の WSL2 実測では 9 frames 約 0.3 秒、120 frames 約 2.1 秒が目安。CI runner 上の実行は未確認。

`runtime_driver.s` は production の NES RESET、adapter、runtime を実際に link する6種類の driver を提供する。正常復帰と除算ゼロ、入力2種類、出力、entropy 不可を別 ROM で実行し、halt の理由と非復帰を確認する。`runtime_check.lua` は RESET 開始時に全内部 RAM を非ゼロにし、driver 到達時の初期値、PPU と CPU の状態、2回の VBlank、停止前の描画・NMI 有効化と停止後の無効化を検査する。rt_init の作用を識別するため、RAM clear の直後に一部の状態を再び非ゼロにする。map と labels による配置・接続・JSR operand の監査も行う。

`interrupt_driver.s` は production の割込み入口を link する登録 NMI、未登録 NMI、BRK の3種類の ROM を提供する。各 NMI の CPU frame と復帰後のレジスタ、stack、sentinel、body の副作用を確認し、vector と JSR operand は ROM bytes と link label を照合する。body は assembly fixture であり、正式 VTLXX 生成 body や packager による vector 公開の検証ではない。
