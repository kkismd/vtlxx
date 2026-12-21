# #1028 固定C3の静的byte列を検査付きで直接読む

[#1013の調査](https://github.com/kkismd/vtlxx/issues/1013#issuecomment-7903096366)を固定ゲームソースのまま実測した。
Aは #1026 統合 `915d27a514bab022ef6253f16a1b87470f86166e` の subtract 構成、Bは同じ隔離ツリーに
[追加パッチ](compiler.patch)だけを適用する。固定ゲーム・製品・CI・既存実験は変更しない。

| 固定cost ROM、ゲーム本体 | A | B | 静的列2箇所の短縮 | 他の配置差 | 純短縮 |
|---|---:|---:|---:|---:|---:|
| 通常（update 2） | 21,954 | 20,747 | 1,208 | −1 | 1,207 (5.50%) |
| ピーク（update 1） | 49,635 | 45,209 | 4,427 | −1 | 4,426 (8.92%) |

ピークはNTSC目安 29,780 cycles に対してなお15,429超過する。描画等込み60 Hzや正式採用を示さない。

## 生成・エラー契約

- 既存frontendは名前種別を解決し、ネストごとに保存したslotを引数式と閉じ括弧の処理後に復元し、
  完了済みの表のstart/lengthを渡す。reader、実index push、型・入力・演算・副作用順には変更がない。
- emitterはactive ownerを確認する。長さ0または257以上は従来の19 B（メタデータ設定＋汎用JSR）。
  1..256だけ25/32 Bの実長を `cc_reserve` で最初の書込みより先に確保する。
  固定prefixはラベル解決済みの命令列を転写、payloadのアドレスと短い表の実長だけを差し込む。
  全長とZP範囲はassertする。コード末尾RTSの予約、freeze→publish、不完全ownerの非実行は従来経路である。
- 最初はdepth=0なら `rt_underflow`。X=2×(depth−1)、top高byteが非0なら `rt_static_bounds`。
  1..255はunsigned Y<lenを確認する。256は全低byteが有効。成功時だけ `LDA abs,Y; STA zp,X`。
  既に確認した高byte 0、depth、先行prefixは変わらない。失敗時は既評価のindexや先行副作用を戻さない。
  新規のruntime helperやNMI共有scratchはない。既存boundsラベルの実験内リンクだけを許す。
- [map・listing・リンク済みfatal命令](evidence/linked-entries.csv)、
  [正式raw CLIが読んだ完成stream](evidence/raw-sites.csv)、
  [全36 NES ROMの実base/命令列](evidence/rom-sites.csv)を照合。
  rawのunderflow/boundsは $23bb/$23d9、NESは $8166/$8184。
  HOST emitterにあるテンプレートの再配置はNESのTARGET_CODEの実体へ向く。test-onlyリンクのアドレスは使わない。

## 費用の帰属

実測した[個別siteとindex列](evidence/local.csv)、[排他的な命令別計時](evidence/instructions.csv)、
[本体差分](evidence/totals.csv)、[site外で単価が変わった全PC](evidence/layout.csv)。
.XCOL のpayload $a0e0、.MAZE は $9ffd。いずれも実データから独立に同定した位置で、配列を移動・複製していない。

| 読み出し | 実行回数 通常/ピーク | A→B 生成 | A→B 通常 cycles | A→B ピーク cycles |
|---|---:|---:|---:|---:|
| .XCOL(W), 256 bytes | 6/22 | 19→25 B | 792→202 | 2,904→743 |
| .MAZE(T), 224 bytes | 6/22 | 19→32 B | 852→234 | 3,124→858 |

Aの132/142 cyclesは即値による表情報の準備20を含む。Bは33/38＋実page差。
#1013の局所試算1,218/4,466から、実際のindexed loadのページ跨ぎ10/39を引くと1,208/4,427。
これらのsiteで正常時のtaken branchページ跨ぎは0。site外は `player` の同じBNEが
$ade9→$adfcへ移って3→4 cycles（通常・ピーク各1回）。それ以外の実行済み命令をowner相対PCで対応付け、
[全PC A](evidence/base-attribution.csv) と [B](evidence/inline-attribution.csv) で残差ゼロ。
W/Tの評価は各load+実pushを含め合計672/2,464 cyclesでA=B。可変storageのlow/high helperは合計126/126で不変。
どちらも静的列の短縮に加えていない。ピークwall 49,755→45,329の双方からNMI 2回120 cyclesを控除した。

| 資源 | A | B |
|---|---:|---:|
| 生成ゲーム本体 / 24 KiB arena使用 | 3,807 / 4,984 B | 3,826 / 5,003 B |
| raw CODE / raw実体(ENTRY+CODE+RODATA) | 9,695 / 9,774 B | 9,820 / 9,899 B |
| NES HOST_CODE / TARGET_CODE | 8,158 / 1,656 B | 8,283 / 1,656 B |
| compile窓（同じ10,658 Bの入力） | 7,223,571 cycles | 7,224,774 cycles |

[segment](evidence/segments.csv)・[生成サイズ](evidence/resources.csv)・[compile](evidence/compile.csv)。
ローカルに増えるのは生成19 B、native/HOST常駐125 B。TARGET_CODE+TARGET_RODATAはbyte一致。
ZP 108 B、raw BSS 29,323 B、HOST/TARGET BSS 4,227/527 B、追加RAM 0。
実行時の局所HW stackはAのJSR read→JSR need_oneの最大4 B（別時点でPHA 1 B）、Bは0 B。
[実SPと値stack](evidence/timing.csv)は通常cost $eb→$eb、ピークcost $e7→$df、実padピーク $e1→$e3、
値stack最大8 Cells。NMI位相が異なるので局所JSR削減から全体のSP改善を推論しない。

compile側は既存value/operandのguardを変更せず、外側slot復帰後のtail JMP。
新規owner検査、全長予約、1 byte書込みは順次leafへのJSR（同時生存は各2 B）で、再帰へ残るframeなし。
従来のguard間上界24 Bに追加不要。compile窓のSPは両版入口 $fb、最小 $ce。
NMI wrapperはCPUの割込frame＋A/X/Y保存＋body JSR 8 Bを用いRTIでP/PCを復帰。
通常側のstack/表/CellをNMIが変更しない既存所有分離、非入れ子NMI・予約RAMの破壊なしを前提に、
[6502 README](../../crates/vtlxx/6502/README.md)の保守上界149 B（IRQ/BRK frame込み）を増やさない。
全割込み位相の実証を意味しない。

## 検証と再現

- [正式sim65](evidence/sim.txt) A/B各14ケース22更新＋合成死亡優先。[正式NES](evidence/nes.txt)各18条件で
  独立25 Cell期待値、RESET→NMI/RTI、実pad strobe＋8 reads、完了→clear→新通知後の公開を検査。
  [全ソース/ROM SHA](evidence/roms.csv)はAの全18件が #1026 の subtract と一致。
- [独立境界216件ずつ](evidence/values.csv)：0/1/224/255/256/257要素、負・高byte・末尾・範囲外、
  $80/$ffのゼロ拡張。初期prefix 0/14/15なら実index push後depth 1/15/16、初期16ならboundsより先にoverflow。
  fatal専用リンクでstatus、継続marker非到達、全live値とindex、全26 Cell、初期値が異なる512 B storage、
  実際に宣言した全payload byteを独立照合した。inactive slotは契約に含めない。
  [名前/入れ子/reader/入力消費](evidence/syntax.csv)のbounds例は先行prefix 29、実入力81がindexとして残る。
- [実emitter・RTS・公開](evidence/tails.csv)：n−1で全byte毒値、nでreadだけ完成・RTS不可・未公開、
  n+1でRTSと公開。新経路のownerなしも未公開のまま拒否。depth0には正規ソースを捏造せずこのbackend fixtureを使う。
  [CPU開始PC→本来のfatal入口/正常RTS直前](evidence/fatal-windows.csv)はdepth0=8、上位非0=23、
  低位範囲外=32 cycles（この配置の分岐ページ差0）。異なる未整列baseの正常試料では実data跨ぎも観測した。
  計測ROMにはこれらのprobeは入れない。
- 実機・Windows・網羅的な割込み位相、製品採用、描画/音声を含む60 Hzは未検証。
  可変storage最適化、8bitへのソース変換、一般helperや共有guardの変更は行っていない。

履歴を含むLinux x64 checkoutで、[#1026と同じ前提ツール](../simple-subtract-1022/README.md#合否と再現)
を用意する。テストは外部ツールを自動取得しない。実コマンド：

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/static-byte-read-1006/run_static.py "$out"
diff -ru experiments/static-byte-read-1006/evidence "$out/evidence"
```

[入力・成果物・ツール版とSHA](evidence/hashes.txt)。ツールが異なる場合にハッシュの一致を仮定しない。
