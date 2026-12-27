# P2-A1: 単独の全幅Cell加減算代入（#1200）

同じ横長迷路の自然勝利の最大ゲーム更新は **46,647 → 37,176 cycles**。全幅Cell同士の減算39回が10,257 → 780 cyclesになり、この更新の画面公開は3フレームから2フレームへ早まった。自然勝利539更新のうち1フレームで収まった回数は111 → 272。ただし2フレームを要する更新も267回あり、60 Hz達成ではない。

[ADR #1199](https://github.com/kkismd/vtlxx/issues/1199) の実験限定。#1012の再調査であり、旧C3の定数減算（#1021/#1057）の製品保留を取り消すものではない。今回は全幅Cell同士だけで、ゲームの書換え、定数、自己±1、bit演算、一般stack算術（#955）、新構文やmainへの採用を含まない。

## 対象と実装

通常driver・手続き・blockの既存文 `D=L+R` / `D=L-R` で、各字が単独の全幅Cellのときだけ生成する。D/L/Rは同一でもよい。行末だけでなく既存の正規区切り・真EOFで完結する。複合・括弧・selector・即値・名前・入力・storage・stack-root等は非対象。直接コピー・定数代入、#1190 IF、#1196転送も従来どおり。

- frontendは既存の `cell_atom` で左の裸Cellを読み、通常の代入候補で先読みが二項 `+`/`-` の場合だけ左IDと解決した演算を保持。右が裸Cellかつ `direct_destination` の既読の文末条件を満たすときだけ確定する。右がbyteか全幅だが継続する場合は既読の左・右・演算を従来順で生成して元のoperandへ復帰。右が他のvalueなら旧左を生成し、候補を消し演算番号を一時退避してから通常readerへ入る。追加の読戻し/仮emit/汎用IR/専用RAMなし。IFの保留と混ざらない。CPUフラグは式の外に公開しない。
- emitterはactive owner・種別・3つのCell番号を確認後、実長13 Bを一括予約。CLC/SEC、低byteのLDA/ADCまたはSBC/STA、上位の同命令（初期carryを再設定しない）を出す。LDA/STAはcarryを保存。Cellは同一wordか非重複なので低位の先行storeは上位を壊さない。D=0の既存前提、NMIのレジスタ/所有分離を維持。16bit storeの原子性は保証しない。
- 実際のpush/popには引き続き既存チェックを使う。未確定の旧loadに仮の7 Bを予約しない。3072回の `A=0` 後に空き0 Bで `D=L-R` を真EOFとした正式sim65は基準/候補とも132（容量）。同じsourceで申告長が1過大なら132→129（右Cell隣接selectorの識別でtransportが先に確定）。空き十分なら両方0/129、不正suffix `!` は両方130、非対象 `D=L+1` と余剰commaは空き0なら両方132。確定したfatalで中止し、失敗したownerやruntimeを実行しない。
- stack監査：`value` のguardから直接候補へはtail jump。演算を読む既存operator→takeは逐次、次のCellを読むピークはJSR cell_atom 2 + IDのPHA 1 + JSR peek 2 + 既監査9 = 14 B。このframeはemit時に生存しない。非Cell fallbackは演算のPHA 1 + JSR value 2で次のguardに到達。直接emit→owner検査・予約・raw writeは逐次JSRで追加のPHAなし。候補生成命令自体にJSR・値stackはなく、既存コンパイルguard K=24 / S>=25を維持。割込み任意位相の保証ではない。

## 正式NES A/B

基準は #1196 統合 `38fcaeebd53bf79e9577dc07d6aee8914579c566`。ゲーム・入力・CHRが同じ別checkoutの正式CLIを使用。5箇所（nearest 2、hit 1、overlap 2）はすべて減算。各22 B→13 B、263→20 cycles、内部helper込み7→0 JSR。自然・限定を問わず加算の対象siteは0。加算は下記の3製品probeでのみ測定し、ゲームの便益には数えない。

| 更新 | 対象減算回 | 対象cycles 旧→新 | ゲーム更新 | tick壁時間 | NMI回 | 待機cycles | DMA手続cycles | VBlank残 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 勝利193 | 39 | 10,257→780 | 46,647→37,176 | 89,320→59,534 | 3→2 | 26,083→5,865 | 531→532 | 1,048→1,055 |
| 勝利229 | 12 | 3,156→240 | 19,595→16,684 | 59,534→59,538 | 2→2 | 26,094→29,009 | 531→531 | 1,050→1,051 |
| 勝利360 | 10 | 2,630→200 | 17,144→14,716 | 60,086→60,090 | 2→2 | 22,486→24,917 | 531→532 | 507→498 |
| 発射32 | 6 | 1,578→120 | 14,085→12,633 | 29,766→29,754 | 1→1 | 3,676→5,117 | 532→531 | 1,048→1,054 |
| 命中195 | 26 | 6,838→520 | 28,815→22,501 | 59,540→59,540 | 2→2 | 14,984→21,298 | 531→531 | 1,048→1,051 |
| 限定同時2 | 21 | 5,523→420 | 44,883→39,786 | 89,882→89,878 | 3→3 | 21,793→26,886 | 531→531 | 501→505 |

対象差は正式ROMのPCトレースから割込みを除外して再計算した。自然193の9,477は#1187の事前見積と一致するが、ゲーム差は9,471。限定同時はゲーム差5,097、対象差5,103。それぞれ再配置等を含む全体差、待機やNMIを含むwallとは別である。非対象3,196命令はbyte一致、309命令は対応する内部JMP/JSRの絶対番地だけが異なる。静的表も一致。旧#1190/#1196や自己+1の見積を加算していない。

| 経路 | 更新/公開 | 公開間隔1/2/3フレーム：旧→新 | 平均更新/s（60 Hz換算） | 最大ゲーム更新 | 最小VBlank残 |
|---|---:|---|---:|---:|---:|
| 自然勝利 | 539/540 | 111/426/2 → 272/267/0 | 33.37→40.12 | 46,647→37,176 | 499→498 |
| 自然敗北 | 233/234 | 173/60/0 → 219/14/0 | 47.71→56.60 | 32,882→26,813 | 1,039→1,039 |
| 限定同時（注入あり） | 2/3 | 1/0/1 → 1/0/1 | 自然平均外 | 44,883→39,786 | 501→505 |

各版777公開を既存G3の独立oracleで確認。実pad、所有Cell・人物/弾/得点/終了、CIRAM・OAM・PPU・画素、非負のVBlank残、通知と公開順を検証。NMI 98 cycles、DMA転送513/514。値stack最大4で不変、最深CPU stackは勝利 $01E6→$01E8、敗北/限定 $01E8のまま。全入力・全位相、実機、Windows native、録音・試聴は未確認。

## 費用と判断

- 正式リンクのraw実体10,745→10,991 B、sim6502実体11,275→11,521 B、NES HOST_CODE 9,228→9,474 B。全構成CODE +246 B（#1190/#1196と累計+1,034 B）。RODATA、ZP/BSS、NES TARGET CODE/RODATA 1,536/10 B、arena容量24,576 Bは不変。生成arena 8,751→8,706 B（5×9 B）。コンパイル5,858,504→5,855,318 cycles、同値の明示limitで失敗・+1で成功・無制限とROM一致、最低compiler Sは両版 $D5。
- 3製品で実生成した加減算の両符号と別名を確認。基準は各22 B・263 cycles、候補は各13 B・20 cycles。probeはリンク済みの実アドレスとコードをNMOS CPUで実行（旧helperを含み外側RTS除外）。加算・減算とも高byte前にCLCを注入した負対照が正しい256でなく0になる。追加commaを無視するfrontend変異は `D=L-R,S` の出力42,5を5,91に変えて検出。深さ0/15/16、全26宛先・セル同一/別・prefix、符号・carry/borrow・wrap、非対象suffix/byte/入力/実overflow/underflow、真EOF/transport、両演算の残12/13/14 Bや不正owner/種別/Cellを検査。
- このゲームには全幅Cell同士の減算を実装する根拠がある。加算は同じ経路の符号選択であり、加算だけの常駐増分は分離測定していない。常駐+246 Bとfrontendの局所保留が必要で、CPU負荷が残るため、本結果を全幅算術一般や製品採用へ外挿しない。

## 再現

Linux x86-64、Rust/Cargo 1.101.0、cc65 V2.19 Git5552824、Mesen Agent v0.1.0（実行ファイルSHA256 95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0）、Python 3.12.16、py65 1.2.0。cc65・RustをPATHに置き、MESEN_AGENTを絶対パスに設定する。G3 source/CHR digestはbaseline/candidate.json内、通常ROM SHA256は c0203b31e754a4ecc82ad5a4ccee691e6d3cd60cf3cf87dd5c4e846cda83bff8 → 619f38290490660301ae8d6003a41de135019501e8f7a101e62c5c7ce76150e1。製品・ラベル・配置と各site/更新/経路の内訳は同梱証跡参照。

~~~~sh
# repository root。新規一時領域に2版の全成果を生成する。
D=$(mktemp -d)
git worktree add --detach "$D/old" 38fcaeebd53bf79e9577dc07d6aee8914579c566
cargo build --locked --manifest-path "$D/old/Cargo.toml" --bin vtlxx6502
cargo build --locked --bin vtlxx6502
P=experiments/maze-scroll-perf-875/word-arithmetic
R=experiments/maze-scroll-perf-875/if-compare/resources.py
python3 -B "$P/measure_arithmetic.py" "$D/base" "$D/old/target/debug/vtlxx6502" "$D/old" --baseline
python3 -B "$P/measure_arithmetic.py" "$D/new" target/debug/vtlxx6502 . --compare-with "$D/base"
python3 -B "$R" "$D/old" "$D/old/target/debug/vtlxx6502" "$D/base/play" "$D/base-res"
python3 -B "$R" . target/debug/vtlxx6502 "$D/new/play" "$D/new-res"
python3 -B "$P/product_probe.py" "$D/old/target/debug/vtlxx6502" target/debug/vtlxx6502 "$D/base-res" "$D/new-res" "$D/new/play" "$D/probes" > "$D/probes.json"
cmp "$P/evidence/baseline.json" "$D/base/summary.json"
cmp "$P/evidence/candidate.json" "$D/new/summary.json"
cmp "$P/evidence/baseline-resources.json" "$D/base-res/resources.json"
cmp "$P/evidence/candidate-resources.json" "$D/new-res/resources.json"
cmp "$P/evidence/product-probes.json" "$D/probes.json"
~~~~
