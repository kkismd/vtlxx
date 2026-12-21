# #1040 迷路の地形判定を8bitで行い、結果を共有Cellに返す

迷路ゲームの通常更新は **12,386 → 10,868**、ピーク更新は **22,192 → 16,530 cycles**。同じコンパイラで、tileとその結果の受け取り方だけを変更した。描画・音声込みの継続60 Hzを示す測定ではない。

## 比較するもの

基準は #1043 統合 `035c322bab8c6c328b0e28a09c4375a9e3a44b96`。A/Bとも [#1039のBコンパイラ](../static-byte-seed-1006/run_seed.py)で独立に実リンクする。Aのゲームは同runnerのBで、未変更のdistance.vtlそのものではない。[18組のAのsourceとROM](evidence/roms.csv)は#1039 Bと一致し、Aの全PC台帳も#1037 Bと一致する（#1039はゲーム未移行）。[変換と後続用の入口](run_result.py)は `game('B')`、`build('B',d)`。Bに新しいcompiler patchはない。

旧Aを**累積変換後**に棚卸しすると、コメントを除いてT/TL/THの使用はtile本体の2行だけ。旧indexを後から使うcallerはない。新しいBも11箇所とも実際にtileを呼び、他の手続きへ展開しない。入力は上位0のW/V、合法範囲は x=0..255, y=0..223。旧Aは `T=(y//16)*16+x//16` を残してstackにflagを1個返す。Bの本体は以下の通り。TLを添字として読んでから同じTLに書き、THも必ず0にして、**全幅Tを0/1のflag** にする。stack effectは `( -- )`。W/Vと他のCellは変更しない。

```text
TL=.XCOL(WL) TL=VL&240|TL TL=.MAZE(TL) TH=0
```

| caller | 結果を使う場所 |
|---|---|
| option 1箇所 | 旧 `%=~` → `%=TL`。壁では順位を更新しない。 |
| move 8箇所 | 各方向の第一probe（4箇所）は `%=TL`。第二probe（4経路）は `^=2` の共通出口に合流するので `S=~` → `S=T`、続く `%=SL` は変更しない。第一拒否・境界skipならSは旧値のまま、第二probeまで進めばSは全幅flag。最後の3値pushは存続。 |
| fire/advance 各1箇所 | tile直後の `G=~` のみ `GL=TL GH=0` に変更。後続のhit引数/結果は従来どおり実stackを使う。 |

## 正しさと失敗時の区別

両版で[sim65各14ケース22更新＋死亡優先](evidence/sim.csv)、[正式NES各18条件](evidence/nes.txt)を独立した旧ゲーム状態25 Cell期待値で検証した。各ROMでRESET、固定NMI（A/X/Y保存→専用通知のみ→復帰・RTI）、新しい通知からのhandoff、pad・遅延条件を確認。[別の観測adapter](result_checks.py)で地図を直接引く期待値を用い、[A/B各58ケース](evidence/probes.csv)のstack深度・prefix各値・生存Cell全幅・storage全512 bytesを確認した。旧fixtureは変更しない。

- tileの端・壁・通路・index≠flag、TL alias、THの非0初期値。Aはprefix15でflagが返り、16なら先頭の実index pushがstatus 2。Bは満杯16でも成功しprefixを維持する。直後に別の実pushを足した負例はそこでstatus 2となり、すでに書き込まれたTは消えない。
- moveは全方向で8×8の占有判定から通路、第一probe拒否、第二probe拒否を選び、戻り3値とSを確認。全方向の境界skipではT/S/W/Vは変化しない。chooseは境界、同点、逆方向、距離の厳密な中点、各方位の候補を独立の地図・座標から照合。
- fire/advanceは通路・壁・境界、非0のGH、発射不能・弾の範囲外・命中とimpactの経路を確認。対象外の内部scratchについて過剰な保存を仮定しない。旧内部stack不足の再現や契約外座標での等価性は要求しない。

## 費用

[排他総計](evidence/totals.csv)、[窓の内訳](evidence/windows.csv)、[生成命令](evidence/generated.csv)。リンク後の各tile（末尾RTS除外）とcaller側の消費命令を特定し、実行PCごとに一度のみ計上。JSR/RTS、以降の分岐を共通部分に残し、A/Bの共通PCを手続き内の相対位置・opcode・helper・訪問数で対応させた。[配置差](evidence/layout.csv)はこの2更新では0。tileの2テーブルは各256/224 B。Bの生成命令は実payloadアドレスで照合し、後者のbounds比較とfatal分岐を残す。

| 計測 | 通常 | ピーク |
|---|---:|---:|
| tile呼出し（move/option/fire/advance） | 2/0/0/4 | 2/16/0/4 |
| tile本体（RTS別） A → B | 1,504 → 256 | 5,517 → 941 |
| caller結果取得 A → B | 329 → 59 | 1,193 → 107 |
| 合計短縮（その他） | **1,518**（0） | **5,662**（0） |

[ゲーム生成](evidence/resources.csv) 3,635→3,588 B（−47）、arena 4,812→4,765 / 24,576 B。tile 85→34 B（末尾RTS含む）、move −1、option −1、fire/advance各+3。raw/sim65/NES crossの[常駐実リンク像](evidence/images.csv)と[セグメント](evidence/segments.csv)は同一、追加RAM 0。load入力+32 B、[compile-only](evidence/compile.csv) 7,380,140→7,400,281 cycles（+20,141）。

[実測時間](evidence/timing.csv)：通常wall/bodyは同じ、ピークwall 22,252→16,590（いずれも通知NMI 1回/60 cyclesを含む）。観測値stack最大は両条件4 Cellsのまま。cost最小HW SP通常EB→EB、ピークE3→E7。padピークE5→E7。物理stackの静的上界ではない。ピーク本体だけならNTSC約29,780の目安まで13,250 cycles。実機・Windows・全割込み位相・描画/音声を含むフレーム期限・正式採用は未確認。

## 再現

履歴つきLinux x86-64 checkout。[#1039の同じ固定ツール](../static-byte-seed-1006/README.md)（cc65 V2.19、Mesen Agent v0.1.0、Rust/Cargo 1.100.1、Python 3.12.16）で、`CC65_HOME`、`PATH`、`MESEN_AGENT`、`MESEN_ARCHIVE` を設定する。

```sh
export PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)
python3 experiments/tile-byte-result-1014/run_result.py "$out"
diff -ru experiments/tile-byte-result-1014/evidence "$out/evidence"
```

A/B/reportを別々に実行する場合は最後にphase名を付け、同じ出力先を用いる。#1041ではこのBのtile本体（TH=0を含む）とoption内の唯一のtile呼出しを参照し、#1040には展開の効果を含めない。
