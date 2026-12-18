# Windows ネイティブ環境の作業メモ

この文書は、Windows 上で作業するエージェントが、セッションをまたいで開発環境を確認するための入口です。共通の作業ルールは [AGENTS.md](../AGENTS.md)、実装と実行方法は [VTLXX 実用 README](../crates/vtlxx/README.md) を参照してください。環境は変わるため、作業開始時に実際のコマンドとバージョンを確認し、この文書の記述だけで利用可能と判断しません。現在の対象範囲と進捗は [#611](https://github.com/kkismd/vtlxx/issues/611)、Windows の NES エミュレータ検証の進捗は [Tracker #904](https://github.com/kkismd/vtlxx/issues/904)、導入と実行方法は [NES fixture README](../crates/vtlxx/tests/fixtures/nes/README.md) を確認してください。

## 作業開始時

- `git status --short`、branch、HEAD と最新 main、対象 issue・ADR・`AGENTS.md` を確認する。
- LF checkout を使う。`git config --show-origin --get core.autocrlf` と `git ls-files --eol` で確認し、改行設定の変更やチェックアウトし直しの前には未保存の変更を確認する。
- Rust/Cargo、`rustfmt`、Clippy、C++ Build Tools、`ca65`、`ld65`、`sim65`、`sim6502.lib` の有無と PATH を確認する。`sim65` と `sim6502.lib` は独立 sim65 試験に必要で、製品ホストの実行手段ではない。
- ファイルや環境変数の場所はマシンごとに異なる。`Get-Command cargo, rustc, ca65, ld65, sim65` と各 `--version` を使って確認する。

2026年12月の #611 調査環境では、Rust は `%USERPROFILE%\.cargo\bin`、cc65 は `D:\programs\cc65` にあり、ユーザー PATH にそれぞれの `bin` が設定されていました。cc65 の `CC65_HOME`、`LD65_LIB`、`LD65_CFG` もユーザー環境変数に設定済みでした。VS 2022 の開発環境を明示して Rust をビルドし、通常シェルでは別の Visual Studio のリンクエラーを観測しています。これらはその環境の記録であり、別マシンや後のセッションでは確認し直してください。サンドボックスのネットワーク、外部ツール実行、ファイル公開の制限も、対象環境で確認します。

## Rust のビルドとテスト

Windows の Rust MSVC toolchain には Visual C++ のリンカーと Windows SDK が必要です。複数の Visual Studio がある環境では、通常シェルで別の版のリンカーが選ばれ、`msvcrt.lib` が見つからないことがあります。対象の x64 Native Tools Command Prompt を使うか、VS 2022 Build Tools が既定の場所にある場合は PowerShell から次のように実行できます。

```powershell
cmd.exe /c 'call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" && set "PATH=%USERPROFILE%\.cargo\bin;%PATH%" && cargo build -p vtlxx && cargo test --workspace'
```

Cargo が PATH にない場合は、新しい端末でユーザー環境変数を読み直すか、`%USERPROFILE%\.cargo\bin` をそのコマンドの PATH に追加します。`cargo fmt --all -- --check` と `cargo clippy --workspace --all-targets -- -D warnings` も変更内容に応じて確認します。必須検証の対象と方法は担当 issue と [CI](../.github/workflows/rust.yml) で確認し、ignored・未実行・失敗を成功扱いしません。

PR #894 の head `857605c` では、Windows x64 / VS 2022・Rust 1.100.1 の厳格 Clippy で `raw_link_args` と `build_image` の `dead_code` エラーを確認しました。これは当時の記録です。Windows の非対話実行を有効にした現在は両関数が使われます。Windows の結果は Linux で実行される必須 CI の結果と区別してください。

## 6502 と NES の検証

`vtlxx6502` は Windows x64 native / MSVC で開発利用向けの非対話実行と NES ROM 生成に対応します。interactive / raw は Linux 限定です。NES の公開には hard link が可能な通常 NTFS 等と権限が必要で、失敗時の上書き fallback はありません。Windows の Rust ビルドや独立 sim65 fixture の成功を、製品 CLI や NES エミュレータの動作確認と混同しません。対応の根拠は [#896](https://github.com/kkismd/vtlxx/issues/896) を参照してください。

Windows x64 native の NES エミュレータ検証は、固定 agent と ASCII 作業 path 等の条件下で正式 Cargo 入口の6系列を受入済みです。対象 commit、Linux での回帰結果、導入条件と既知の制約は [NES fixture README](../crates/vtlxx/tests/fixtures/nes/README.md) を参照してください。

Windows の正式 CLI は `cargo test -p vtlxx --test mos6502_cli -- --ignored --test-threads=1` および `cargo test -p vtlxx --test native6502_cli -- --ignored --test-threads=1` で検証できます。NES 公開試験は hard link を許可する環境で実行してください。`cargo test -p vtlxx --bin vtlxx6502 -- --ignored --test-threads=1` の独立 fixture の一部は Windows 非対応のため、対象と結果を個別に記録してください。repository の LF checkout 要件は NES source の LF / CRLF 対応を制限しません。Windows で未実施の Linux 必須検証は Linux で補完します。

独立 sim65 の実行例は次のとおりです。`ca65`、`ld65`、`sim65` と `sim6502.lib` が利用可能な端末で実行します。

```powershell
cargo test -p vtlxx --test sim65_6502 -- --ignored --test-threads=1
cargo test -p vtlxx --test sim65_runtime -- --ignored --test-threads=1
```

Windows ではテストやツールの OS 依存による失敗があり得ます。失敗・実行件数・ignored と環境を記録し、Linux の必須 native 試験を Windows の部分的な成功で置き換えません。担当作業に Linux や NES エミュレータでの検証が必要なら、その環境で補完し、未実施の検証は明記します。NES の導入条件と明示試験は [NES fixture README](../crates/vtlxx/tests/fixtures/nes/README.md) を参照してください。[#893](https://github.com/kkismd/vtlxx/issues/893) は過去の調査証跡です。

過去の Windows 環境の実測、使用版、制約、隔離試作の結果は [#611 の調査報告](https://github.com/kkismd/vtlxx/issues/611#issuecomment-7758149220) と[追補](https://github.com/kkismd/vtlxx/issues/611#issuecomment-7758268426)を参照してください。これらは調査時点の証跡であり、現在の環境や仕様を保証するものではありません。
