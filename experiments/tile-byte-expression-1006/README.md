# #1030: 同じコンパイラで地形インデックスを既存の8bit式に書く

固定ゲームの内部手続き `tile` の1文を書き換えると、通常更新で **2,171 cycles**、4体が交差点で方向を選ぶピーク更新で **7,979 cycles** 短縮した。#1029で既に短縮した静的表readを再計上していない。製品採用や一般式の変換規則ではない。

| 正式NES・更新本体（NMI除外） | A: #1029統合 | B: ソース変更のみ | 式の短縮 | 配置による増加 | 純短縮 |
|---|---:|---:|---:|---:|---:|
| 通常（update 2、tile 6回） | 20,747 | 18,576 | 2,178 | 7 | 2,171 |
| ピーク（update 1、tile 22回） | 45,209 | 37,230 | 7,986 | 7 | 7,979 |

## 何を変えたか

`49cc9238e651c253eae87a49f4110f30fad43303` の[元ソース](../byte-first-875/distance/distance.vtl)と
[#1029](../static-byte-read-1006/)の `inline` 実適用patch鎖からA/Bを独立ビルドする。
[runner](run_tile.py)が各入力の作業コピーで `&=tile` 内の一意な文だけを置換する。

```diff
   V=~
   W=~
-  T=(V&240)+.XCOL(W)
+  T=.XCOL(W) TL=VL&240|TL
   ~=.MAZE(T)
```

`XCOL` の全256 byteは0..15。`T=.XCOL(W)` の全幅代入でTHは0になり、既存の左結合byte式は
`LDA VL; AND #$F0; ORA TL; STA TL` を生成する。VLは不変、右辺のTLは直前に読み出した列。
行部分と列部分に共通するビットはなく、#997の合法入力（zero-extended x=0..255、y=0..223）では加算とORは等しい。
`x>>4` による表の置換、専用primitive、共有guardや新helper、callerの変更はない。

| 観測範囲 | 検証 |
|---|---|
| 合法入力の全数 | [ホスト側](tile_checks.py)で元ソースのXCOL/MAZEによる加算・ORと、別の[地図](../maze-game-872/terrain/maze.txt)に座標から直接アクセスした期待値を比較。57,344点＝壁33,536＋通路23,808。[結果](evidence/host.csv)。全点の機械実行ではない。 |
| 実生成コードの境界 | [private sim65 各36件](evidence/probes.csv)。p=0/14、x=15/16、239/240、255、y=207/208、223等。T/THを含む全26 Cellと512 B storageを異なる値で初期化し、halt直前に全live prefix・全Cell・storageを独立期待と照合。合法時は入口p+2→復帰p+1。戻り値0/1、W/V/T全幅を確認。inactive stack slotは比較しない。観測器はこの試験の終了adapterだけにあり、計測ROMには含まれない。 |
| sim65ゲーム | 両版[14ケース22更新＋合成死亡優先](evidence/sim.txt)。個々の[入力・出力SHA](evidence/sim.csv)。 |
| NESゲーム | [両版各18条件](evidence/nes.txt)は同一の25 Cell独立期待、合法座標/地図、実padのstrobeと8回読出し、RESET/NMI/RTI、完了・clear後の新通知・公開を既存runnerで確認。入力とリプレイのケースは#1029と同じ。Aは[全18 source/ROM SHA](evidence/roms.csv)が#1029の **inline** と一致。両版とも既存コンパイラが手続きと終端RTSを生成・公開した後のROMを実行した。 |

**異常状態は一般には透過でない。** W高位≠0（256, $FFFF）なら両版ともbounds status 7で、Tは未変更、V/Wのpopと元prefixを維持する。ただしAのlive stackは `prefix,(V & 240),W`、Bは `prefix,W`。合法Wでy低位224..255なら計算済みTを残してMAZEがstatus 7。V高位はVに残るがindexには寄与しない。入口depth 0/1ではstatus 1で、depth 1だけは先行V書込みが残る。p=15/16からの実引数push overflowはtile入口前の別経路（status 2）。これらを一律「一致」と判定していない。

BではTの書込みが2段階になる。固定shellのNMIはA/X/Yを退避し `notify` の `LDA #1; STA $0610; RTS` のみを呼び、Y/X/Aを戻してRTIで元のP/PCを復帰する。全36 ROMでリンク後の命令列を照合した。`notify` はT/W/Vやlive stackを読まず変更しない。任意の非同期観測者、別のNMIハンドラ、全割込み位相には一般化できない。

## どこで時間が変わったか

[実PCの命令列](evidence/generated.csv)と[実訪問の排他台帳](evidence/windows.csv)でV/W引数pop、2つの実index push、2つのrange-checked read、移動したT全幅store、式、帰りのRTSを別々に数えた。外側のcaller/calleeも[通常・ピークの全PC](evidence/B-attribution.csv)に含む。式はAの離れた2窓合計20 B/374 cycles→Bの8 B/11 cycles（1回363短縮）。tile本体は通常4,378→2,200、ピーク16,055→8,069 cycles。T全幅storeは両版55 cycles/回。`XCOL/MAZE`の実index列と[分岐・data page跨ぎ](evidence/reads.csv)は両版同じ（read合計436/1,601 cycles）。[配置差](evidence/layout.csv)は両更新とも `hit` のBCCが+8、`player` のBNEが−1。#955の算術helper最適化は使用していない。

[壁時計とNMI](evidence/timing.csv)は別集計。ピーク45,329→37,290 wall cyclesにはNMI 120→60を含み、更新本体の短縮として数えない。通常は両版NMI 0。値stack最大8 Cells。cost最小HW SPは通常$EB→$EB、ピーク$DF→$E7、padピーク$E3→$E3。割込み位相を含む観測値であり、一般的な上界の改善ではない。

[生成ゲーム本体](evidence/resources.csv)は3,826→3,814 B、arena使用5,003→4,991 B／24,576 B、shell 191 B、driver 88 B。ソースは5 B長くなり、load入力の[compile単独](evidence/compile.csv)は7,224,774→7,227,826 cycles（+3,052）、入口SP $FB／最小$CE。ROMコンテナは両版40,976 B。[常駐リンク](evidence/segments.csv)はraw CODE 9,820 B、NES HOST_CODE 8,283 B／TARGET_CODE 1,656 B、ZP 108 B、TARGET_BSS 527 Bで不変。実リンクrawイメージ、NES cross host/targetイメージ、sim65 compilerイメージは両版同一。追加RAM 0。

NTSCの約29,780 cycles/frameに対して、ピークの更新本体だけでも7,450 cycles超える。実機・Windows・全割込み位相・描画/音声を含む60 Hzは未確認。ゲーム/言語の正式採用、他タスクは対象外。

## 再現

Linux x64、履歴付きcheckoutに[#1029と同じツール](../static-byte-read-1006/README.md#検証と再現)を用意する。[入力・ツール・リンクのSHAと版](evidence/hashes.txt)。

```sh
export CC65_HOME=/path/to/cc65 PATH="/path/to/cc65/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/agent.tar.gz
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/tile-byte-expression-1006/run_tile.py "$out"
diff -ru experiments/tile-byte-expression-1006/evidence "$out/evidence"
```

途中まで実行するときは最後に `A`、`B` または `report` を指定。A/Bは空の出力先で各1回、reportは両版の生成後に実行する。
