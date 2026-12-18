# #922 storage byte access の通常文比較

基準 main `97c6eb14d87aceef3449ed864089748046eababb`、#890 の変更しない helper `bf001dd5cefc6bfa5dc6d48a0d8176114cb508b8`。これは候補構文の実装や採用判断ではない。

| 操作 | 現行 bytes | 候補 bytes | 現行 cycles | 候補 cycles | 削減 cycles | 現行 stack peak | 候補 stack peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B=@L(I) | 23 | 13 | 410 | 222 | 188 | 2 | 1 |
| B=@H(I) | 43 | 13 | 1976 | 222 | 1754 | 2 | 1 |
| @L=I,1 | 36 | 15 | 710 | 239 | 471 | 3 | 2 |
| @H=I,1 | 36 | 15 | 710 | 239 | 471 | 3 | 2 |
| @L=I,@L(I)+1 | 57 | 26 | 1185 | 526 | 659 | 4 | 3 |
| @H=I,@L(I) | 36 | 16 | 1391 | 326 | 1065 | 3 | 2 |
| @L=I,(@L(I)+1)/2 | 67 | 36 | 2536 | 1877 | 659 | 4 | 3 |

stack peak は既存 sentinel より上の Cell 数。実行開始時に sentinel が1 Cellあるので、全体の最大深さは表の値に1を足す。命令列の各 JSR を decode し、各 primitive の stack effect を積算した。値は同一の試験 image と I=1 に限る。現行文が添字を再評価する差も含み、透過的な最適化の効果とは限らない。

## 方法と正しさ

#878 保存 commit `73b0921b35faaf1d318936980206ec97c74dbd34` の `measure.py` / `cycle_runner.s` の、コンパイルした chunk を出力し、同一 image で run/skip 差を取る方式と初期化・sentinel を利用した。runner は対象結果の照合と呼出先指定のために変更した。#883 保存 commit `22ebed3b926cb910323fea31e96e822c3b404246` も参照した。#890 の state.s をそのまま link する。

現行文は正式 compiler の出力。候補は `results.csv` の source を正式 compiler で生成し、instruction 境界を LDA immediate / LDX immediate / JSR / 最終 RTS として走査する。対象 JSR の元の宛先と数を検証して low/high 用 entry にだけ書き換え、実際に出力された変更後の chunk 全体が期待された置換と一致することを確認する。その他の operand、算術、評価順序は元の生成列を使用する。各ケースで run/skip と正しさ確認は同一 chunk。RTS は hex に含め、bytes からは1 byteを除き、cycles は empty 校正で driver 呼出しを除く。

各方式の実行後、独立期待値で B または対象 Cell を確認し、read の Cell 保持、write の他方 byte、sentinel `$1357`、文全体の stack effect を検査した。期待 Cell は順に `$1234`、`$ABCD`、`$1201`、`$0134`、`$1200`、`$CDCD`、`$1280`、read の B は `$0034`、`$00AB`。さらに正の `$1234` の上位抽出 `$0012` を両方式で確認した。最後のケースの `$1280` は 255+1 が16bitで評価されることを識別する。

## 生値と再現

`results.csv` に各 source、生成 hex、パッチ位置、run/skip、空 chunk の run/skip と校正値、cycles、stack peak を保存した。全ケースで今回の empty skip=332785、run=332821、校正=36 cycles。算式は run−skip−校正。compile、初期化、dump、正しさ観測は差分から除かれる。別の再現環境では配置や cycle が変わり得るため、再度校正する。

Windows x64、Python 3.13.13、ca65 / ld65 / sim65 V2.19 (Git 0264732)、sim6502.lib を使用。repository root から:

```powershell
python docs/experiments/issue-922/measure.py .tmp/issue922
```

exit status 0、14方式の独立期待値と追加の正の上位抽出を確認。出力 directory に CSV、map、label と image が作られる。記録時の `cc_arena=$3232`、既存 load/store `$1E9C/$1EB7`、候補 load low/high `$1F6B/$1F85`、store low/high `$1F9F/$1FAE`。配置と入力により indexed access 等の page crossing が cycle に影響し得る。raw/NES の link・資源・実機、別添字や全 Cell の性能、helper 単独費用は未測定。正式配置の評価は #923 の対象。
