# Issue #893: Windows NES 検証の調査記録

このディレクトリは [#893](https://github.com/kkismd/vtlxx/issues/893) の Windows ネイティブ環境における NES 自動検証の成立性調査を保存する。基準 commit は `3ccb6b9267b4787e6010845ca4cd7d865e670f93`。[最終調査報告](https://github.com/kkismd/vtlxx/issues/893#issuecomment-7796767846) と [代表観測](results/observations.md) を参照する。

ここにあるスクリプトは調査当時のままの試作で、正式実装にそのまま採用することを意図していない。既存の製品コード、正式テスト、Lua、fixture の期待値は変更しない。後続は [Tracker #904](https://github.com/kkismd/vtlxx/issues/904)、[runner #905](https://github.com/kkismd/vtlxx/issues/905)、[導入文書 #906](https://github.com/kkismd/vtlxx/issues/906)、[正式受入 #907](https://github.com/kkismd/vtlxx/issues/907) で扱う。

## 環境と取得物

調査時は Windows x64 native、LF checkout、通常 NTFS、Python 3.13.13、Rust/Cargo 1.100.1、VS 2022 MSVC、ca65/ld65 V2.19。`cargo build -p vtlxx --bin vtlxx6502` により基準 commit から debug CLI を生成した。MSVC の linker と Windows SDK、PATH 上の ca65/ld65 が必要。OS と shell によって `python3` や `py` の解決先が異なったため、実行可能な Python 3 のパスを確認する。

外部取得物は収録していない。以下の digest は調査時に配布元 API と照合した SHA-256。

| 取得物 | 版・取得元 | archive SHA-256 |
|---|---|---|
| mesen-agent Windows x64 | [v0.1.0 release](https://github.com/atonamy/mesen-agent/releases/tag/v0.1.0) の `mesen-agent-windows-x64.zip` | `169a1f797fc7104d603a3cee19cbb0b62d44ed32686333eafca1b2295cd756c8` |
| FFmpeg Windows x64 | [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/latest) の `ffmpeg-n8.1-latest-win64-gpl-8.1.zip`、実測 `n8.1.4-41-gffe6cbcbb3-20261216` | `a12c9540a4537fc227af2442ca43a64bae1058790ec93a40186ce409dea24ed2` |

FFmpeg の `latest` は更新されるため同じ URL が同じ内容を返す保証はない。別版を使用する場合は版と digest を記録する。mesen-agent の exe と同じディレクトリに同梱の `MesenCore.dll` を置く。配布条件とライセンスはそれぞれの配布物を確認する。

## 実行準備

Windows の repository root で実行する。スクリプトは調査時の `.tmp/issue-893` を参照するため、保存版は変更せず同じ位置にコピーする。作業ディレクトリは新規に用意し、既存の利用者ファイルを上書きしない。以下のコマンドは同名ファイルのない環境を前提とする。

```powershell
New-Item -ItemType Directory -Force .tmp/issue-893 | Out-Null
Copy-Item experiments/issue-893/*.py .tmp/issue-893/
# mesen-agent を .tmp/issue-893/release に展開し、ffmpeg の bin を PATH に追加する
$env:MESEN_AGENT = (Resolve-Path .tmp/issue-893/release/mesen-agent.exe).Path
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:TEMP = (Resolve-Path .tmp/issue-893).Path
$env:TMP = $env:TEMP
# $env:PATH に展開した ffmpeg の bin と ca65/ld65 を追加する
```

基準 checkout の `target/debug/vtlxx6502.exe`、Python、cc65 と FFmpeg を別途準備する。CLI の ROM 公開は hard link が必要で、調査時の sandbox 内では拒否された。実行環境の承認手順に従い、必要な権限を用いる。agent に渡す ROM、home、Lua、PNG は ASCII path が必要だった。空白だけの path は成功したが、日本語を含む path は固定版 agent と調査環境でエラーになった観測であり、根本原因は未特定。

## 各試作

| ファイル | 目的と実行方法 |
|---|---|
| `portable_probe.py` | 既存 `nes_runner` の process 起動・終了を試作で差し替え、fake に Python interpreter と script を渡す。`python .tmp/issue-893/portable_probe.py fixtures`、さらに `formal`、`static`、`animate`、`controller`、`sound` を個別指定する。 |
| `tree_probe.py` | sleep 親子による直接 kill と Job Object の回収・ログ再オープンを比較する。`python .tmp/issue-893/tree_probe.py`。自分が起動した子の回収を試みる。 |
| `protocol_probe.py` | 空/不正 JSONL、summary・marker、Lua error、終了 status 等の分類を確認する。`python .tmp/issue-893/protocol_probe.py`。 |
| `watchdog_probe.py` | 実 agent の Lua watchdog と内部 timeout を観測する。`python .tmp/issue-893/watchdog_probe.py`。 |
| `process_observe.py` | agent と正式 CLI の子 process を snapshot で観測する。`python .tmp/issue-893/process_observe.py`。CLI の新規 ROM 出力 path が既にあると停止する。 |
| `path_probe.py` | 空白・日本語を含む agent、ROM、home、Lua、PNG path を切り分ける。`python .tmp/issue-893/path_probe.py`。 |

`watchdog_probe.py`、`process_observe.py`、`path_probe.py` は `.tmp/issue-893/fixture.nes` を必要とする。基準 checkout の `crates/vtlxx/tests/fixtures/nes/fixture.s` を ca65、`fixture.cfg` を ld65 で使い生成する。`path_probe.py` はさらに `.tmp/issue-893/日本語 空間/` に `agent 試験.exe` と隣接 `MesenCore.dll`、`ROM 検査.nes`、`Lua 検査.lua` をそれぞれ agent 配布物、fixture ROM、`check.lua` から用意する。`process_observe.py` の `tree-observed-output.nes` は未存在にする。実験では各 run の home と出力が生成される。

Job Object は対象 process の起動**後**に割り当てるため、子 process の生成と競合する。この試作は race-free な process 管理の完成を証明しない。nested Job、割当失敗、正常終了時の残留子、回収完了等の全条件は未確認。直接子のみの kill は孫の回収を保証しない。

調査では上記の隔離試作による Python 直接実行で独立 fixture・正式 ROM・静止画・アニメーション・コントローラ・音声の6系統が成功した。これは Cargo 経由の正式受入ではない。正式 Windows 対応、Linux 必須回帰、エミュレータ精度や NES 実機の保証は示していない。
