# #1143: 常駐する列の先頭を求める費用（実験のみ）

固定スクロール [#1130 の camera](https://github.com/kkismd/vtlxx/blob/79153f64e81e77baadc961b22fc37504ba6d2456/experiments/scroll-1127/present/driver.vtl) から、候補 K (0..768 px) に対する全幅 N = clamp(floor(K/16)−7,0,32) だけを取り出した。前段 [byte](../byte/README.md) と [word](../word/README.md) のパッチは変更せず、隔離ビルドから正式 NES ROM を生成。**この入力では既存の表が最速。byte シフトはわずかな実行費用と引き換えに表をなくせる。word シフトは従来の式をほぼそのまま速くできるが、全幅の比較・代入は残る。** 正式採用は未決。

## 同じ18入力の測定

[全入力の値・費用](evidence/measurements.csv)、[入出力ソース](fixtures.py)、[実生成バイト・アドレスと実リンク](evidence/report.json)。表の B は byte。値 stack に既存の2要素を置き、HW stack は本体入口の SP からの追加使用量。測定は実 CPU で手続き入口から末尾 RTS の**直前**まで。内部の JSR/RTS は含め、外側の呼出・戻り・初期化・観測器は含めない。

|方式（コンパイラ）|変換 B / cycles|clamp B / cycles|本体 B / cycles|表＋跳越 B|完成 arena B|値 stack 追加 / HW追加 B|
|---|---:|---:|---:|---:|---:|---:|
|D0: 現行16bit除算 (C0)|32 / 1561–1761|66 / 556–568|98 / **2118–2329**|0|1200|2 / 6|
|T: 現行byte表引き (C0)|31 / 39–40|36 / 16–33|67 / **55–73**|260+6|1435|0 / 0|
|B: byteシフト (C1)|26 / 42|36 / 16–33|62 / **58–75**|0|1164|0 / 0|
|W: wordシフト (C2)|45 / 315|66 / 556–568|111 / **871–883**|0|1213|2 / 6|

- **D0対W**は元の式の `/16` だけを `>>4` に変更。両者の「変換」は K 読出から商・7減算・Nへのstoreまでの一文。D0で実際の `JSR rt_div` の直前から内部復帰まで1262–1462 cycles。入力ごとに16反復、実際の減算は0..5回、当該配置では減算1回あたり+40 cycles。Wのguard＋4回の分離plane更新は23 B/54 cycles（今回のbranchはページ内、#1142では跨ぎ時55を別測定）。周辺命令も含む本体では同一Kごとに1246–1446 cycles短縮。コンパイラはC1比+119 B。
- **T対B**は同じbyte clamp、同じ全幅結果。両者の「変換」は**商だけ**を全幅Nに入れる4文で、7減算はclamp側に含む。Tの先頭2文（表→NL/TL）は25–26、Bの2文（シフト→NL/TL）は28 cycles。残りのORとNHクリアは14 cycles。Tのpayload先頭は $9FFD/$A100、実 `LDA abs,Y` のページ跨ぎ0または1回、代表18入力の各ケースでTはBより2–3 cycles短い。生成本体の成立branchのページ跨ぎはこの配置で0。静的な他配置の最大値をここでの実測には含めない。Tでは2表のpayload 256+4 B、payloadを飛び越えるJMPが計6 B。Bは生成本体も5 B小さく、**Tより完成arenaを271 B節約**。ドライバ、入力seed、手続き末尾RTS等の残りは4方式とも1102 B。本体+表に加算しており二重計上なし。
- D0対B/Tには演算だけでなくclamp幅と値stack利用法の差も含む。18入力には各境界と x=496 を含み、同一KでD0比Tは2062–2256、Bは2060–2254 cycles短縮。ゲーム全体や一般の16bit除算の結果ではない。

## 意味と測定の識別

静的には0..768の全769入力を4方式の式と独立のclamp式で照合。**769回のROM実行ではない**。実ROMは主比較4方式×18回=72回、旧D0/TをC2の同一sourceでも実行する対照36回、別の受渡しfixture 4方式×3回=12回、計10 ROM・120回の本体実行。別に、同長・同cyclesでBの `STA NH` の宛先だけをNLへ変える破棄用ROMは、上位の毒値が残り専用の `full-width N` 検査で失敗した。すべての本体の入口で N=$FE93、T=$7D14、接頭stack=$1357,$BEEF。終了時に実RAMの全幅N、K・Y・L・W・A・C・Xとprefixの深さ及び全内容を照合した。T/BのTLだけを明示scratchとしTH=$7Dを保持。

[後続処理の受渡し](evidence/handoff.csv)は別のドライバを使い、Y/Lをcommitせず `NL!=LL`・`NL>LL` による列選択と `X=N` の全幅コピーまで実行。255→256は古いL=8からN=9になりCL=40、256→255は9→8でCL=8、256→257は9のままで以前のCL=$EFが残る。Cの上位byteも不変。Y/Wからの候補計算、E1列準備、PPU転送、音声処理は含まない。

[runner](verify.py)が基準から一時git indexにパッチを合成し各working treeと照合。既存productのraw/NES HOST/TARGET/simを同じ順序で実リンク。CLI生成ROMのarenaと正式cross compilerの実生成をバイト照合し、元と同じ先頭文を別コンパイルしてclamp入口を識別。測定用のマーカー命令は挿入しない。[Mesen観測](observe.lua)は実命令の開始時刻、対象RAM、branchの実行先、indexed loadのY、除算反復の実命令、runtime helperも含むSP最低・値depth最大を読む。外部での画面合成や手書き命令列の置換で候補の動作を代用していない。

## 常駐資源とコンパイル

|コンパイラ|raw / sim / NES cross 実体 B|NES HOST CODE / RODATA B|TARGET CODE / RODATA B|
|---|---:|---:|---:|
|C0|9730 / 10260 / 9914|8221 / 69|1536 / 10|
|C1|9838 / 10368 / 10022|8329 / 69|1536 / 10|
|C2|9957 / 10487 / 10141|8440 / 77|1536 / 10|

C1はC0比+108 B、C2はC0比+227 B（追加119 B）。増分はcompiler側であってNES ROM内のTARGET常駐増ではない。各構成ZP/BSSサイズ不変、正式NESのZP108 B/target BSS527 B/arena容量24576 B、新たな専用RAMなし。T/Bで既存のTLを使用することと、専用RAMの確保は別。全linkのsegment address/サイズと実体digestはJSON参照。

18入力プログラム全体のcross compile cyclesはD0 332434、T 558643、B 342347、W 333338。compile時HW stackの入口からの差は順に28/30/30/30 B。raw compile cyclesは332583/558955/342191/333102、HW 26/28/28/28 B。rawはfe_compile_onlyから呼出元return、crossはnes_cross_entryから正常な仮想停止、仮想入力サービス自体はCPU外。18回の定数seedや表宣言など**異なるsource**の費用を含む。C0→C2の**同一旧source**対照ではD0 cross 332434→332803、T 558643→559159、rawは332583→332582、558955→558807。両方とも完成ROM/生成コード/18回の全実行結果・費用はbyte一致又は同値。新parser分岐とコンパイラ配置を含む差で、実行の退行とはしない。

## #1139 / #1128への判断材料

既存語彙だけならTで十分速い。Bは今回の単独箇所でも表266 Bと本体5 Bを節約し、Tとほぼ同じ費用で表のない座標計算を書ける。短いbyteシフトを他箇所でも使うなら比較に値するが、表を多箇所で共有すれば表の固定費は一度で済む。WもD0より速く記述の変更が小さいが、全幅clampの費用が大きく、このカメラだけではBにない常駐+119 B・通常式のparser/guard/word生成経路を必要とはしない。全幅raw値の他用途、式の読みやすさ、正式なRust/6502両実装と横断試験の保守は別の判断軸。限られた実測だけでどちらの幅も採用決定しない。延期しても先行実験はそのまま成立する。

固定 [#1130 台帳の往路 x=496](https://github.com/kkismd/vtlxx/blob/79153f64e81e77baadc961b22fc37504ba6d2456/experiments/scroll-1127/present/evidence/round-updates.csv)（turn 250）のcamera=3172、E1=2996+1287+77+24、commit=311、OAM=31、固定HUDとの差=736−162、同一行の例示合計8472 cycles。今回の同じKではD0/T/B/W本体が2317/70/72/871なので、**切り出したN計算部分の差だけ**をこの行へ機械的に当てはめると8472/6225/6227/7026。例えばBを #1120 の定常待ち10396/初回代表ピーク待ち7129から引くと4169/902 cycles。これは異なるROM/配置・fixtureにまたがる算術で、固定ゲームに実装した残余ではない。元の混合最大8477、driver差、動的HUD/旧OAM、NMI・VBlank制約、同時ピークの出現を実測で置き換えたわけではない。本試験はPPUを統合せず、ゲーム全体の60Hz・実機・Windows・全割込み位相を保証しない。

## 再現

Linux、Rust/Cargo 1.100.1、cc65 5552824、Python 3.12＋py65 1.2.0、Mesen Agent v0.1.0（配布archive SHA256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`）。ca65/ld65/sim65と同ビルドのsim6502.libをPATH/CC65_HOMEから参照し、MESEN_AGENTに絶対パスを設定。製品C0とscroll固定commitを含む実験枝のクリーンなrepoから、次を実行する。

```sh
set -eu
D="$PWD/experiments/shift-1139"
out=$(mktemp -d)
for name in C0 C1 C2; do
  git worktree add --detach "$out/$name" 07491c238248e9ef3e085e358178c409f34af7d3
done
for name in C1 C2; do
  git -C "$out/$name" apply --check "$D/byte/compiler.patch"
  git -C "$out/$name" apply "$D/byte/compiler.patch"
done
git -C "$out/C2" apply --check "$D/word/compiler.patch"
git -C "$out/C2" apply "$D/word/compiler.patch"
python3 -m venv "$out/py"
"$out/py/bin/pip" install py65==1.2.0
"$out/py/bin/python" "$D/compare/verify.py" "$out/C0" "$out/C1" "$out/C2" "$out/results"
for file in report.json measurements.csv handoff.csv; do
  diff "$D/compare/evidence/$file" "$out/results/$file"
done
cd "$out/C0"
cargo fmt --all -- --check
cargo build --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
NES_PYTHON=python3 cargo test -p vtlxx --locked --test nes_emulator -- --ignored --test-threads=1
```

実験と同じtool生成物を使う。パスやビルド違いでツール自体のdigestが異なる場合は、報告の差を無視せず区別する。今回の確認：上記の正式NES比較、C0 fmt/build/Clippy/通常418成功表示、C0正式NES opt-in 6/6成功（失敗・skipなし）。前段C1/C2の網羅的CLI・backend・異常系の再確認はそれぞれの固定統合証跡を使用し、今回一から再実行した件数には加えない。実験パッチを適用しない公開CIと実測は別。
