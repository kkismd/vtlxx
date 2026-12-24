# 横スクロール E1: 1 メタタイル列の準備（#1129）

正式コンパイラを変えず、世界64×15の任意列から左右各30タイル、15個のパレット番号、既存の隣接象限を残した属性8件と転送先を準備できた。描画/NMIを止めた単独 NTSC NROM-256 では、代表8列で **4,251–4,389 CPU cycles/列**。これは転送時間ではない。E2ではこの本体を待機前に呼び、完成した出力だけを転送する。製品への採用・固定画面 #1120 との統合は行わない。

## E2 からの呼出し

[tables.vtl](tables.vtl) → [prepare.vtl](prepare.vtl) の順にそのまま連結する。driver や観測用の [fixture.vtl](fixture.vtl) は流用しない。静的表の宣言・同名の手続きの再定義はしない。

- `prepare=()` の入力は **CL**（世界列0..63）と **K**（提案cameraの16 bit値、0..768）。両方とも読み取り専用。物理列と提案cameraは別入力であり、12倍の関係を持つのはfixtureだけ。Lや永続camera用の他の非scratch Cellは保存する。
- 作業用の **下位byteのみ**: A B D E F G H I J M P Q R S T U X。これらの上位byteと他のCell、可変storage、値stackを変えない。stack effect `( -- )`（実測prefix: $1357, $BEEF、深さ2のまま）。内部の呼出しは6502のHW stackを使う。今回の外側JSR直前SP=$F9、入口$F7、最低$EF（入口から8 B、呼出元から10 B）。呼出階層が変わるE2で絶対SPを引き継がない。
- $0660..067D 左30B、$0680..069D 右30B、$06A0..06AE パレット15B、$06B0..06B7 合成済属性8B、$06C0..06C7 属性addr下位8B。$06D0/1 は左hi/lo、D2/3は右hi/lo、D4は共通属性hi、D5は最終CTRL、D6はscrollX。使用出力98 B。属性shadow $0700..077F の128 Bは入力のみ（E2が転送完了時に更新する）。$06D7..06DFや隙間は利用しない。
- 4×256 Bはbankごと列順、各列15 IDと不正値$FF。列の最初に一度だけ4通りからbankを選び、同じbankの15行を固定展開。1行ごとにIDから4タイルとpaletteを共通短表で読み、fixed 8bit writerでCPU RAMへ置く。属性は左右を1度分け、7組+最終1行を処理。左端/右端、別nametable、世界列の再利用、未使用下象限を別々に扱う。実際のPPU/MMIOには触れない。

## 単独測定

全行とも入口から該当手続きのRTS完了まで。地形（bank選択・15行・writer）、属性（shadow読取・合成・destination算出）、headerを**排他的に**計測した。管理24は3つの呼出命令18とprepare自身のRTS 6。外側JSRを含む値は合計+6。RESET時のVBlank待ち・初期化・fixture seed・poison・marker・呼出元は含めない。

| 世界列 | camera | 地形 | 属性 | header | 管理 | 入口→RTS |
|---:|---:|---:|---:|---:|---:|---:|
|0|0|3010|1153|77|24|4264|
|15|180|3013|1274|77|24|4388|
|16|192|2997|1166|77|24|4264|
|31|372|2997|1287|77|24|4385|
|32|384|2997|1153|77|24|4251|
|47|564|2999|1274|77|24|4374|
|48|576|2996|1166|77|24|4263|
|63|756|3001|1287|77|24|4389|

[実配置](evidence/layout.json) と [実行ログ](evidence/results.log)。bank A/B/C/Dのpayload先頭は $9FFD/$A100/$A203/$A306。例: A の実生成は `LDY $31; LDA $9FFD,Y; STA $21; JSR row`（各行10 B）。ページ跨ぎは実Yとオペランドから数え、Aはc=0で12/15、c=15で15/15、Bは0、Cのc=47で2、Dのc=63で5。短表は `LDY zp; CPY #len; BCC +3; JMP bounds; LDA abs,Y; STA zp`。4タイル+paletteは16要素を毎行各1回読むが、この配置の代表値ではindexed readの跨ぎなし。rowputの最初の書込は `LDA $23; LDY $33; STA $0660,Y`。奇数列は上段にも追加の寄与短表を引くため属性が高い。次段のfixtureでROM中の絶対番地やページ条件が変われば再測定する。

正式linkは TARGET_CODE $8000..85FF (1,536 B)、TARGET_RODATA $8600..8609 (10 B)、TARGET_BSS $0300..050E (527 B)、ZEROPAGE $0000..006B (108 B)。$0200 OAM shadow、$0100 HW stack、$0610..061F marker、予約tick $0640、staging・shadow間に重複なし。専用RAMの使用は98 B出力+128 B入力。fixture込みarena 3,765 / 24,576 B（20,811 B空き）。先頭からfixture前まで2,394 B: 静的payload 1,148 B（地形1,024、4タイル+palette 80、index/属性寄与44）、表を飛び越す14 JMP=42 B、再利用する手続き1,190 B、chunk末尾14 B。残り1,371 Bはfixture/driver。CPU RAM追加やコンパイラの変更なし。正式cross link実体9,914 BとROM 40,976 Bは別物。

旧 #759 の4375 cyclesは旧配置で30Bを準備する別の実験。旧動的属性4件4794や静的概算3000+937も今回の閾値ではない。今回の60タイル/8属性/7headerに対する実測をE2の予算に使う。この結果だけで追加の言語機能が必要だとはいえない。固定画面ゲーム全負荷との同時60 HzやVBlank転送成立、任意IRQ/NMI位相、実機、Windowsネイティブは検証していない。

## 再現

基準 `kkismd/vtlxx@2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43`。Linux x86_64, Rust/Cargo 1.100.1、cc65 V2.19 (git 5552824、ca65/ld65表記V2.18)、Python 3.12.16、Mesen Agent v0.1.0 (Linux archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`)。ca65/ld65をPATHに、MESEN_AGENTに同releaseの実行ファイルを指定。既存repository rootから:

```sh
cargo build --workspace --locked
D=experiments/scroll-1127/prepare
OUT=$(mktemp -d)/e1
python3 "$D/run.py" "$OUT" "${CARGO_TARGET_DIR:-target}/debug/vtlxx6502"
python3 "$D/controls.py" "$OUT"
diff "$D/evidence/results.log" "$OUT/results.log"
diff "$D/evidence/controls.log" "$OUT/controls.log"
```

正式CLIで3ファイルを連結した同一sourceを `--target nes-nrom --prg 32 --mirroring vertical`、正式fixtureのCHR、NMI登録なしでビルド。CLIが実行するld65にmap出力を加え、元のlabels/cross.binを保存。実画像のvector、リンクされたtarget、driverの各JSR、静的表のJMPと実payloadを照合。シンボルはROMから追跡し、手書きのROMアドレスで代用しない。[SHA-256一覧](evidence/digests.json) のCLIバイナリdigestはdebugビルドパスに依存する。

既存の `tests/common/nes_runner.py` がMesenを起動し、skipなしで8回の完了を要求。observerは生成用表を読まず世界座標の式から独立に98値を再計算。全ケースで出力を事前に$EEでpoisonし、各出力へのstoreが1回であること、shadow128 B・非対象RAM・全live byte・stack prefixを検査。許可範囲外への書いて戻す操作もRAM書込み監視で拒否する（HW stack pageはSPと変化した範囲を確認）。fixture専用の旧shadowは `1+((37*j+121)%255)`。最終行で読む4つの旧byteは $9A/$9E/$E3/$E7 で下側も識別できる。[負対照](evidence/controls.log) は正常ROMのコピーでbank A/Bを交換、TL/BLを交換、最終の偶数列マスクをFC→CCに変え、それぞれ専用出力照合で失敗した。単なる未実行やrunnerエラーを負対照成功には数えない。
