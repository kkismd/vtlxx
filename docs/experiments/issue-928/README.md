# #928: 通常 storage byte view の正式実装を検証

採用 [#924](https://github.com/kkismd/vtlxx/issues/924)、Tracker [#862](https://github.com/kkismd/vtlxx/issues/862)。Rust 参照、製品 NMOS 6502、正式 NES ROM を代表 source で検証した。実測の対象は完成済み #925–#927 を含む main `cb551b4ae8c4674c9b323153371c6975d8538a0f` の製品コード。#928 はテスト・資料のみで製品コードは変更しない。

## 資源と NES の観測領域

[maps.txt](maps.txt) は基準 main `97c6eb14d87aceef3449ed864089748046eababb`（A）と正式実装後（B）の、両方とも製品 source だけを組み立てた map の segment 表。#923 / #883 の link 手順を再利用し、raw は `VTLXX_RAW` / load $0200 / service $FFEF、NES cross は同じ define / host・target 分離 / cfg。環境は Debian 13 x86_64、cc65 release tag V2.19 (git `5552824`、ツール表示 V2.18)、Rust/Cargo 1.100.1、Python 3.12.16。

| 場所 | A → B (B) | 内訳 |
| --- | ---: | --- |
| raw CODE | 8336 → 8529 | runtime #926 +82、frontend #927 +111 |
| NES TARGET_CODE | 1625 → 1707 | runtime #926 +82 |
| NES HOST_CODE | 6834 → 6945 | frontend #927 +111 |
| raw RODATA / ZP / BSS | 50 / 108 / 29323 | 不変 |
| NES HOST_RODATA / HOST_BSS | 40 / 4227 | 不変 |
| NES TARGET_RODATA / TARGET_BSS / ZP | 10 / 527 / 108 | 不変 |
| arena / storage | 24576 / 512 | 両ターゲット不変 |

raw の storage は $934F..$954E → $9410..$960F、arena は $2EF2..$8EF1 → $2FB3..$8FB2、BSS は $22D3..$955D → $2394..$961E。後続領域の移動は +193 B、追加割当はない。raw の BSS 後から service 前までの未使用アドレス範囲は $955E..$FFEE → $961F..$FFEE（27281 → 27088 B）。NES は storage $0300..$04FF、BSS $0300..$050E、arena $9FFA..$FFF9 で開始位置も不変。NES runtime 予約 $8000..$9FF9 内の残容量は 6551 → 6469 B、内部 RAM の runtime BSS 後 $050F..$07FF は 753 B（fixture の使用分を差し引く前）。NMI wrapper / stack / OAM / runtime BSS / 既存結果 $0600..$0609 と重ならない $0610..$0615 に main 結果を置き、NMI から通常 helper は呼ばない。

4 entry（load low/high, store low/high）は raw $1EB9/$1ED3/$1EED/$1EFC、NES TARGET_CODE $819E/$81B8/$81D2/$81E1。追加 helper は caller + guard の JSR で最大 4 B、既存 6 B 内。compile 側は [stack 監査](../../ecvtl-6502-stack-guard.md) の K=24 / S>=25（#927）を維持。

## 代表文 7 組

[results.csv](results.csv) に全14行の source、生成 hex、run/skip 生値、empty の両値、校正値、差分 cycles、生成 bytes と静的 stack peak を保存。bytes は末尾 RTS を除き、peak は下位の sentinel の上の Cell 数。#922 (9ffb450) の旧対照・独立期待値・ケースごとの初期 Cell を維持し、I=1 で測定した。負の $ABCD と正の $1234 の上位 byte を確認した。各ケースの Cell、read の B、sentinel、最終 stack depth が独立期待値と合うことを mode 2 で先に確認してから測った。

| 正式構文 | bytes 旧→新 | cycles 旧→新 | peak 旧→新 |
| --- | ---: | ---: | ---: |
| `B=@L(I)` | 23→13 | 410→222 | 2→1 |
| `B=@H(I)` | 43→13 | 1976→222 | 2→1 |
| `@L=I,1` | 36→15 | 710→239 | 3→2 |
| `@H=I,1` | 36→15 | 710→239 | 3→2 |
| `@L=I,@L(I)+1` | 57→26 | 1185→526 | 4→3 |
| `@H=I,@L(I)` | 36→16 | 1391→326 | 3→2 |
| `@L=I,(@L(I)+1)/2` | 67→36 | 2536→1877 | 4→3 |

#922 と異なり A/B の chunk は同一の製品 compiler が生成し、JSR や他の opcode/operand に書込みは行わない。各 run/skip は同じ sim6502 image・source・初期条件から開始し、出力した chunk が検証時も含め完全に同じことを確認する。mode の差だけで生成 driver を呼ぶ。空 source の chip cycles は 333139/333175 で、改めて測定した差 36 を各 `run-skip` から引く（既存値の流用ではない）。同じ image で storage $970E..$990D、arena $32B1..$92B0、guard $1E59/$1E61、4 helper $1FAC/$1FC6/$1FE0/$1FEF。旧 #922 runner の配置（storage $968F、arena $3232）とは異なる。I=1 は storage indexed read の page を跨がず、guard の正常分岐も同一 page。raw B は storage 下位 $10 で I=1 は跨がず、NES は page aligned。sim65 の配置や index を変えて同じ cycle 数を保証しない。

## 再現手順

リポジトリ root から実行（ca65 / ld65 / sim65、Python 3 を PATH に置く）。

```sh
out=$(mktemp -d)
mkdir "$out/base"
git archive 97c6eb14 crates/vtlxx/6502 | tar -x -C "$out/base"
python3 docs/experiments/issue-928/link.py "$out/link" "$out/base" .
python3 docs/experiments/issue-928/measure.py "$out/measure"
diff -u docs/experiments/issue-928/results.csv "$out/measure/results.csv"
cargo test -p vtlxx --locked --test native6502_cli -- --ignored
# MESEN_AGENT を pinned v0.1.0 に設定（fixtures/nes/README.md）。
cargo test -p vtlxx --locked --test nes_emulator nes_emulator_formal_rom -- --ignored
```

前者の native suite で同一 source を Rust Machine / 正式 CLI に与え、独立出力に照合した。正式 NES fixture は NMI 登録あり／なしの両方で RESET→main の storage 結果を観測し、既存の OAM DMA・PPU・割込み復帰・画像・意図的な失敗ケースを維持。67回目の意図的 PPU 欠落は新 fixture では frame 105 に現れた（従来の assertion は 104）。欠落チェックは観測窓 100–107 内の発生を要求し、特定の frame 番号を要求しない。

Mesen Agent v0.1.0、FFmpeg 7.1.6 で両 ROM と既存の負例を確認した。ROM SHA-256 は登録あり `9b99405e48d625e557207db93a527ed67331c5576639163098621ce5a98afeeb`、登録なし `7f8ec7eedb8eec2599c1cfb92ba724c76b34f489426bbc4886943dbe564562a3`。

#924/#862 の正式接続、#872/#875 の通常処理・表現/局所高速化の評価へ、上記のコードサイズ、値 stack と代表 cycles を引き渡す。個別文の sim6502 測定であり、NES の cycle 比、ゲーム全体、全 index、実機、NMI と通常処理間の共有は未検証。
