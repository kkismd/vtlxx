# 代表観測

詳細は [Issue #893 最終調査報告](https://github.com/kkismd/vtlxx/issues/893#issuecomment-7796767846) を正本とする。以下は同報告と当時の実行出力の抜粋・要約で、追加実験や独立再検証の結果ではない。

## 6系統

| 直接実行の probe | 結果 | 所要時間 |
|---|---|---:|
| fixtures | 正常、NMI/DMA/遅延/PPU欠落・画像変異、入力異常、runtime 6種、interrupt 3種を検査 | 48.552秒 |
| formal | 登録/未登録 NMI、NMI/DMA/PPU/画像等の代表変異を検査 | 20.167秒 |
| static | 90/150 frame の画像と安定性を検査 | 4.771秒 |
| animate | NMI 64 frame と3段階の画像を検査 | 8.887秒 |
| controller | 入力・解放、画像、NMI 逆アセンブルを検査 | 10.373秒 |
| sound | APU 64 frame、WAV/PCM と無音窓を検査 | 2.960秒 |

画像変異は `pixel (0,0) mismatch`、正式 ROM の1 frame 欠落は `wrong value frame 104` と診断された。これらは試作を介した既存検査であり、Cargo 経由の正式受入ではない。

## process と timeout

制御可能な親子 fixture で直接親を kill / wait しても子が生存し、その後自分が起動した子を明示的に終了した。Job Object 試作で親子の終了、ログの保持と再オープンを確認した。実際の正式 CLI 実行では ca65 と ld65 を子として観測し、agent の短時間観測では子を検出しなかった。snapshot は短命な子を完全に列挙する保証ではない。

Lua 無限ループは watchdog により `verification`、agent 内部 watchdog は `internal_timeout`、外部 sleep は `external_timeout` と識別した。空/不正 JSONL、summary の欠落/重複、marker の欠落/重複、frame 不一致、非zero終了、起動不能も分類を確認。試作の Job 割当は起動後で競合が残る。ca65/ld65 自体を hang させた外部 timeout や全 nested Job 条件は未実施。

## path と成果物

日本語を含む ROM、home、Lua、PNG の各 path は、固定版 agent で exit 3 と `No mapping for the Unicode character exists in the target multi-byte code page` を返した。実行ファイルの日本語 path 自体と空白のみの path は成功した。観測環境固有の結果であり根本原因は未特定。

正式 CLI は基準 commit の Windows debug build、SHA-256 `4d8a5557f1fe630482952ee7aef9de147842117e8ce0c4700a3f43f56030d4d9`。新規生成して agent に渡した ROM の SHA-256 は次のとおり。

| ROM | SHA-256 |
|---|---|
| formal 登録 | `1111a715491b63c90935d69eefa4c5360524262236b1cd6868e1e14566850e21` |
| formal 未登録 | `3ee3fc1a183771a5303af9793d36a4792fba848df19431e3ca2c933f91cd3f86` |
| static | `77fc2d15a89ace878c15b326e208eec220fd2dd7aa24599932de52ea2b733f1f` |
| animate | `c8b468f94c7c198ca6c242d0c5d0703ecc5b06fb17dde068a15c51275e02f7c3` |
| controller | `c7306df4e603e1288418ae6f3d240e8eab0260528df13f051826e5be6e53d335` |
| sound | `bc039460fdf9d602bd2bf9a1c86d2142dfd6337a2157a72411b1d74843dd8aa8` |
