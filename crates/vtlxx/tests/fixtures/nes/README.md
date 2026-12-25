# NES 自動検証 fixture

独立 assembly fixture と正式 CLI が VTLXX source から生成した ROM の fixture を含む。[mesen-agent v0.1.0](https://github.com/atonamy/mesen-agent/releases/tag/v0.1.0)（GPL-3.0-or-later）、ca65、ld65、Python 3、PNG デコード用 ffmpeg が必要。音声検査は `--audio FILE.wav`、`audio_saved` event、PCM WAV を確認する。バイナリはリポジトリに収録せず、テストは自動取得しない。

[#907](https://github.com/kkismd/vtlxx/issues/907) の正式受入では、基準 commit `3d674e86b806f96d7b43ea0b852121d80ff728d3` に対して `cargo test -p vtlxx --test nes_emulator -- --ignored --test-threads=1` を実行し、Windows 11 x64 native / Rust 1.100.1 MSVC と Linux x64 / WSL2 Ubuntu 24.04 / Rust 1.99.1 の両方で 6 passed、0 failed、0 ignored を確認した。テスト所要時間はそれぞれ 100.99 秒、88.84 秒。固定 mesen-agent v0.1.0、Python、cc65、ffmpeg を使用し、Cargo が選択した debug CLI で ROM を新規生成した。詳細な環境、digest とログは #907 の対応 PR を参照する。

Windows では ASCII 作業 path、LF checkout、hard link が可能な通常 NTFS と実行権限が必要。一般的な Unicode path 対応、NES 実機精度、全 OS 対応、Windows 常時 CI、Windows interactive / raw 対応を示すものではない。

## Linux x64 の導入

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

## Windows x64 native の導入

Windows x64 / MSVC、LF checkout、hard link が使える通常 NTFS と実行権限を用意する。MSVC の準備は [Windows 作業メモ](../../../../../docs/windows-agent.md) を参照。checkout と一時 directory を含め agent に渡す全作業 path を ASCII にする。空白は使用できる。[#893 の調査](https://github.com/kkismd/vtlxx/issues/893#issuecomment-7796767846)では Windows 版 v0.1.0 の非 ASCII ROM、home、Lua、PNG path が失敗した。WAV path は未検証のため同様に ASCII とする。これはエミュレータ検証環境の条件であり、VTLXX 製品全体の Unicode path 制限ではない。自動コピーや短縮名化、path 変換は行わない。

以下は空白を含む作業領域の例。通常 NTFS 上の実際に利用できる場所に置き換える。設定は現在の PowerShell に限る。対象 commit の checkout を用意し、source、CHR、生成 ROM の対応を保持する。

```powershell
$work = 'C:\vtlxx work'
New-Item -ItemType Directory -Force -Path $work, "$work\temp" | Out-Null
git -c core.autocrlf=false clone https://github.com/kkismd/vtlxx.git "$work\checkout"
Set-Location "$work\checkout"
git checkout 'cc487b4178dfb4ecebc794b6a7d32f43d317a6e2' # 対象 commit に置き換える
git config --show-origin --get core.autocrlf
git ls-files --eol
$env:TEMP = (Resolve-Path "$work\temp").Path
$env:TMP = $env:TEMP
$env:NES_PYTHON = 'C:\path to Python313\python.exe' # 実際の Python 3.13 実行ファイルの絶対 path
& $env:NES_PYTHON --version
& $env:NES_PYTHON -c "import tempfile; print(tempfile.gettempdir())"
rustc -vV
Get-Command ca65, ld65, ffmpeg | Select-Object Name, Source
ca65 --version
ld65 --version
ffmpeg -version
```

`rustc -vV` の host が `x86_64-pc-windows-msvc`、`git ls-files --eol` の checkout が LF であることを確認する。ca65、ld65、ffmpeg を導入し、各実行ファイルの directory を現在の shell の `PATH` に追加する（例: `$env:PATH = 'C:\tools\bin;' + $env:PATH`）。Python の tempfile 出力が作成済み ASCII directory を指すことを確認する。`NES_PYTHON` と後述の `MESEN_AGENT` は引数を含まない実行ファイルの絶対 path とする。

固定 release を取得し、digest が一致する場合だけ展開する。展開先は新規 directory とし、3ファイルを一緒に保持する。

```powershell
$archive = "$work\mesen-agent-windows-x64.zip"
$release = "$work\mesen-agent-v0.1.0"
Invoke-WebRequest -Uri 'https://github.com/atonamy/mesen-agent/releases/download/v0.1.0/mesen-agent-windows-x64.zip' -OutFile $archive
$expected = '169a1f797fc7104d603a3cee19cbb0b62d44ed32686333eafca1b2295cd756c8'
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ne $expected) { throw 'mesen-agent SHA-256 mismatch' }
Expand-Archive -LiteralPath $archive -DestinationPath $release
@('mesen-agent.exe', 'MesenCore.dll', 'LICENSE') | ForEach-Object {
    if (-not (Test-Path -LiteralPath (Join-Path $release $_) -PathType Leaf)) { throw "Missing $_" }
}
$env:MESEN_AGENT = (Resolve-Path (Join-Path $release 'mesen-agent.exe')).Path
```

ffmpeg は [公式ダウンロード案内](https://ffmpeg.org/download.html) と、その案内先の一例である [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/latest) を参照し、取得元、使用版、取得 archive の SHA-256（`Get-FileHash -Algorithm SHA256 -LiteralPath <archive>`）を記録し、可能なら archive を保存する。固定版を新たな必須条件とはせず、既存画像検証が成立する別の対応版も使える。[PR #912](https://github.com/kkismd/vtlxx/pull/912) の報告例は `n8.1.4-42-g989534991c-20261217`、archive SHA-256 `1bba16acca5e5eb63e34de4721e8b7f24757bfc45cde7235ac6666ed0df79eed`。latest 配布物は更新されるため再取得物を過去の archive と同一視せず、改めて版・取得元・digest を記録する。

sandbox で hard link が拒否された場合、または Windows Job の作成・割当・再開・回収の管理確立に失敗した場合は、診断とログ、権限を確認し、必要なら承認された通常環境で実行する。公開やプロセス回収の契約を弱めない。Windows で条件を満たせなければ Linux/WSL2 で補完し、対象 commit、source、CHR、生成 ROM の digest と検証条件を記録して Windows native 成功と区別する。

## 実行とログ

リポジトリ root から明示実行する。通常の workspace test は外部エミュレータを必要としない。Linux では上記の展開先を指定する。

```sh
MESEN_AGENT="$agent_dir/release/mesen-agent" cargo test -p vtlxx --test nes_emulator -- --ignored --test-threads=1
```

Windows では上記の環境設定後に次を実行する。

```text
cargo test -p vtlxx --test nes_emulator -- --ignored --test-threads=1
```

明示試験でツール未導入、skip、0件実行を成功扱いしない。

この明示実行は従来の6件と迷路サンプルの独立ビルド・CHR再生成の回帰1件を実行する。音声検査は正式 `vtlxx6502` CLI が生成した `sound.vtl` の ROM を実行し、APUの初期設定と NMI enable 起点の64 frameを検証してから WAV を保存する。PCMの形式・長さと、enable frameからNTSC frame rateで事前に定めた発音・無音 window を解析する。WAV window は発音位置を探して選ばない。テストごとに WAV は Python の一時 directory 配下の `vtlxx-nes-sound-*` に残り、`audio_saved` event と実ファイルを対応させる。代表的な誤実装の検出は、音源未enable・初期値/書込順違い・固定volume・timer不変・無音phase欠落・周期や先頭NMIのずれに対する Lua の毎frame独立期待値、およびレジスタが正しくてもPCMが無音/DC/周波数違いになるケースに対するPCM assertionで確認する。

各実行は Python の `tempfile.gettempdir()` 配下の独立した `vtlxx-nes-*` directory に home と出力を保存する。Windows では上記コマンドで Python が実際に選択した directory を基準に、失敗診断に表示された path の `stdout.jsonl`、`stderr.log`、PNG、WAV を確認する。controller の逆アセンブルは `nmi-disassembly.jsonl` と `disassembly-stderr.log` を確認する。成功時も失敗時も保持するため、確認後は利用者が削除できる。

`fixture.s` は palette、描画に用いる name table、CHR と DMA 元を初期化する。`fixture.cfg` の MAIN/NMI はこの fixture だけの配置で、正式 ROM に流用しない。Lua は frame 4〜11 の連続 NMI をそれぞれ確定し、256 byte の DMA、OAM、PPU 転送の値と順序、main 復帰および VRAM を検査する。DMA 終了と PPU 転送は同一 frame の scanline 242〜260 に限定し、DMA 開始は scanline 241 の dot 1 より後も許容する。厳密な境界 cycle や実機精度を保証しない。最終 DMA write callback の後の PPU 書込み、main 復帰と OAM 値で完了を確認する。`input.s` はコントローラを serial read し、押下・解放を検査する。画面は 256×240、左上 8×8 が黒、残りが RGB `b53120` であることを検査する。色は emulator の palette に依存する。

`examples/nes/controller.vtl` の正式 ROM 検証は、独立した5件目の opt-in test から `tests/fixtures/nes/controller_check.lua` を使って実行する。assembly の `input.s` をサンプル検証の代用にせず、製品 CLI が生成したROMへの標準パッド入力、画面、OAM shadow、各 frame のDMA完了を別々に確認する。

`MUTATION_NO_NMI`、`MUTATION_BAD_DMA`、`MUTATION_LATE`、`MUTATION_SKIP_PPU`、`MUTATION_BAD_IMAGE` は ca65 の `-D NAME=1` で有効化する実 ROM の異常である。中間フレームだけの PPU 欠落も各 NMI の確定時に検出する。実行時間は環境に依存するが、#817 の WSL2 実測では 9 frames 約 0.3 秒、120 frames 約 2.1 秒が目安。CI runner 上の実行は未確認。

`runtime_driver.s` は production の NES RESET、adapter、runtime を実際に link する6種類の driver を提供する。正常復帰と除算ゼロ、入力2種類、出力、entropy 不可を別 ROM で実行し、halt の理由と非復帰を確認する。`runtime_check.lua` は RESET 開始時に全内部 RAM を非ゼロにし、driver 到達時の初期値、PPU と CPU の状態、2回の VBlank、停止前の描画・NMI 有効化と停止後の無効化を検査する。rt_init の作用を識別するため、RAM clear の直後に一部の状態を再び非ゼロにする。map と labels による配置・接続・JSR operand の監査も行う。

`interrupt_driver.s` は production の割込み入口を link する登録 NMI、未登録 NMI、BRK の3種類の ROM を提供する。各 NMI の CPU frame と復帰後のレジスタ、stack、sentinel、body の副作用を確認し、vector と JSR operand は ROM bytes と link label を照合する。body は assembly fixture であり、正式 VTLXX 生成 body や packager による vector 公開の検証ではない。


`formal.vtl` は CLI による正式 ROM 用 fixture であり、上記の独立 assembly ROM とは別物である。同じ source と CHR から NMI 登録あり・なしの ROM を作り、後者でも明示的に NMI を有効化する。`formal.chr` は独立した 8192 B の CHR で、次の方法で再生成できる。

通常手続き内で `A=$12FF AL=AL+1` と `A=$1234 AH=AL` を実行し、それぞれの下位・上位 byte を `$0606..$0609` に記録する。期待値は順に `$00,$12,$34,$34` で、桁上がりの非伝播と同一 Cell 間のコピーを検証する。この部分代入は main 側だけで実行し、NMI は対象の Cell に触れない。#883 当時の cross link の配置は [測定資料](../../../../../docs/experiments/issue-883/cross-current.map) を参照し、target BSS `$0300..$050e` と結果領域が重ならないことを確認した。

```sh
python3 -c 'from pathlib import Path; Path("crates/vtlxx/tests/fixtures/nes/formal.chr").write_bytes(bytes([255])*16 + bytes(8176))'
```

パターン 0 は両 bit plane がすべて 1、残りはすべて 0 である。描画を止めて name table と attribute の 1024 B、全 palette、OAM shadow の 256 B を初期化する。NMI が有効になった後は main が PPU latch、address、scroll を触らない。`$0600..$0603` はそれぞれ定数式の 21、通常 runtime 乗算の 35、storage の読戻し 73、静的 byte 列の読出し 89 を記録する。`$0604` は main、`$0605` は NMI 専用の 1 byte counter であり、NMI は Cell、value stack、runtime scratch を使用しない。shadow の byte 値は offset と等しい。NMI は page 2 の DMA 後、`$2000` に 1, 2, 3 を転送し、scroll を復元する。sprite 描画は無効である。

静的な cycle 見積りと実測は別である。生成 ROM の NMI vector から wrapper を確認し、その JSR operand の body は `LDA/CLC/ADC/STA`、9 組の即値 `LDA` と絶対 `STA`、`RTS` である。body は RTS を含め 72 cycles、CPU interrupt entry を含む wrapper は 48 cycles、DMA は 513/514 cycles なので合計 633/634 cycles。NTSC VBlank 約 2273 CPU cycles との差は理論上約 1639〜1640 cycles だが、中断された命令の残りと PPU 位相を含まない条件付き見積りであり、境界 dot や実機の精度を保証しない。

CPU stack の一般的な条件付き上界は [6502 README](../../../6502/README.md) と #823 の監査に従う。初期 S=$ff、driver 2 B + chunk 2 B + 通常手続き最大64段 128 B + helper 6 B + NMI 8 B + IRQ 3 B = 149 B、S>= $6a。正式生成 body に追加 JSR/PHA はなく、NMI の 8 B は main の生存 frame と重なる。raw access による予約領域破壊がなく、DMC・NMI 入れ子・通常 IRQ を使わない条件である。この fixture の限定観測を全入力や全割込み時点の高水位実測として扱わない。実機では未検証。

#829 / PR #840 の head `5a8536a627c6042ee1f8a991fdf1ee77f3cb0f8c`（merge `ca33326392b5eccbdcb8e737a9c7fdec7cfe4466`）での実装者報告では、Linux x86-64 / WSL2（kernel `6.18.33.2-microsoft-standard-WSL2`）上の上記明示 test が Cargo の選択した `vtlxx6502` を渡し、既定の compile cycle limit で両 ROM を生成した。登録 ROM の SHA-256 は `3c7c68af5feec8636d6313846138ee8e626226874c09dc3c94e502545d5dc491`、未登録 ROM は `e08a51f846fabc62d0f88edb63e60d28229b3c8434779fe45d4b1be1b76d0236`。登録側の vector は `$864b`、その wrapper の JSR operand は `$a001` だった。これらの address は当該 ROM の観測であり固定 ABI ではない。ログと画像の実測例は `/tmp/vtlxx-nes-np4svksl`、未登録側は `/tmp/vtlxx-nes-xu3m83mw` に保存された（作業環境の一時ファイル）。

同実測で enable write は frame 37 の scanline 257 dot 298、frame 100 の entry は 241/27、S=$f6、DMA 開始は 241/155、最終 write は 245/330、scroll 最終 write は 246/115。独立に選んだ frame 100〜107 を各 frame 検査した。256×240 の画像では (16,16)、(100,100)、(200,200) が RGB `b53120`、(8,0) が `000000` だった。色は mesen-agent の palette に依存する。実際に生成した ROM の一時変異では NMI 不成立、DMA page 違い、PPU 転送欠落、1 frame だけの転送欠落、VBlank 超過、CHR 表示差をそれぞれ意図した診断で検出した。正式経路の登録・未登録とこれらの変異を含む実行時間は 15.67 秒だった。これらは emulator 条件下の結果であり、実機挙動は未検証。

同 PR の実装者は既存 fixture と正式 ROM の明示 test を各 1 件成功と報告した。通常 CI の [run #576](https://github.com/kkismd/vtlxx/actions/runs/47787068336) は成功したが、NES 専用 test の実行結果ではない。起動時の PPU write-ignore 期間そのものは現行 agent では再現していない。

NES 専用 CI は現行どおり opt-in とする。独立 job とする場合は Linux x64 runner に cc65、Python 3、ffmpeg と、digest を確認した上記固定 archive の実行ファイル・隣接ライブラリを用意し、既存および正式 fixture の明示 test を実行する。既存 fixture は同環境で 47.61 秒だったため、正式 fixture の 15.67 秒と合わせて 63.28 秒に build・download・runner 起動を加えた費用を見込む。外部 release の可用性と digest 不一致、依存の調達失敗も job の失敗要因になる。実際の GitHub Actions runner での調達・実行は未確認で、必須化は決定していない。
