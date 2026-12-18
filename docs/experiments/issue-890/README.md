# #890 storage byte view helper の基本契約

基準 main: `97c6eb14d87aceef3449ed864089748046eababb`。試験専用の候補であり、正式構文や製品実装ではない。

`state.s` は既存 runtime を include し、low/high の read/write 4 entry を追加する。read は `rt_need_one` 後、index の下位 byte で既存 `rt_storage` の選択 byte を読み、上位 byte を 0 にして stack top を置換する `(index -- byte)`。write は `rt_need_two` 後、既存 `rt_lhs` / `rt_rhs` の下位 byte を使い選択 byte のみを更新し、depth を2減らす `(index value --)`。両 macro の先頭にそれぞれ guard があり、各2 entryに展開される。追加 storage や永続 scratch はない。

## 再現と結果

Windows x64、Python 3.13.13、ca65 / ld65 / sim65 V2.19 (Git 0264732)。cc65 の `sim6502.lib` が利用可能な環境で repository root から実行する。

```powershell
python docs/experiments/issue-890/check.py $env:TEMP/issue890-check
```

4 image を個別実行し、終了 status と標準出力・標準エラーを確認した。

```text
normal: status 0 (expected 0)
read-underflow: status 1 (expected 1)
write-underflow: status 1 (expected 1)
existing-storage: status 0 (expected 0)
```

`check.s` の正常系では、通常 write した `$1234` / `$ABCD` から各 byte を読む。low `$34` と high `$AB` をそれぞれ `$0034` / `$00AB` として検査し、上下交換と zero extension 漏れを識別する。初期 zero、index 0/127/128/255、alias -1/255・256/0・257/1、write 値 0/255/256/-1、下位 sentinel `$1357`、read depth 不変と write 2消費も確認する。部分 write の後は既存全 Cell read で `$1200`、`$FFCD`、`$0078`、`$12FF` 等を直接照合し、反対 byte の破壊と隣接 127/128 の破壊を識別する。通常 write → byte read と byte write → 通常 read の両方向で同じ storage を確認する。

空 stack の low read と1 Cell不足の high write はそれぞれ独立 image で実行し、既存 `rt_underflow` の sim65 終了 status 1 を確認する。guard から誤って復帰した場合は別 status 90/91 とする。残る2 entry は同じ macro による guard を静的確認した。エラー後の破棄状態は観測しない。

既存 `runtime_storage.s` も同じ既存 runtime とともに実行した。全256 Cell の非対称 pattern、通常 read/write の境界・ring alias、再初期化と下位 stack の既存保証を確認する。この既存試験は新 helper の全域試験ではなく、上記の独立期待値を補完する。

通常文の生成・性能、raw/NES 配置、frontend、採否はそれぞれ #922、#923、#876 の範囲であり未確認。実機でも未確認。
