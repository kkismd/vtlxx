# #998：段階A、状態転送とフラグ

固定C3でゲーム本体の記述だけを変えると、同じ5体・2弾の通常更新は **105,423 → 60,400 cycles**、4 NPCが同時に中央で選択するピークは **181,167 → 132,603 cycles** になった。どちらも1フレーム約29,780 cyclesには収まらない。実験限定ADR #997、親Tracker #994。後続の入力は [state.vtl](state.vtl) または `measure_state.game()` で取得できる。旧版 [S4.vtl](S4.vtl) は #988 の生成物と保存済み基準の両方に一致する。ゲーム本体だけの[適用可能な差分](state.diff)を添付する。

## 何を移し、何を残したか

|手続き|段階Aの変更と境界|
|---|---|
|actor / actors / nearest|KとLから添字をWLで作り、liveを先に判定。actorが取った座標AL/BLの上位AH/BHを明示的に0にする。nearestは生存候補だけのPL/QLをロードしてPH/QHを0にし、既存の全幅の差・絶対値・和、初期最良距離512、同距離先着を維持する。actorは残歩数HLと目標IL/JLを扱い、7引数をstepへzero-extendして渡す。従来の全幅pop順 G,H,C,B,A を変えず、成功時だけ元のKの位置・方向・REM下位を書く。|
|decide / player / sight|横・縦maskを個別に計算し、同時入力の優先順を維持。playerは偶奇と中点をbyte比較、受取り `Z=~` とmoveの引数は全幅のまま。sightは固定slotと動的slotでlive→座標→方向条件の順と早期returnを維持する。|
|fire / advance / hit / impact|fireは `JL=KL-5 JH=0`、発射座標の旧全幅indexと+4はそのまま。advanceはX/Yと±1を全幅に残し、DLの偶奇はtile呼出しの前と後の両方で計算する。hitの入力A/Bは全幅pop、矩形右・下端の+8を全幅に保つため、敵座標PL/QLにはPH/QH=0を添える。impactのscoreは全幅+100のまま。|
|contacts / resolve / game|contactsは敵位置のPH/QHを0にして全幅のoverlapへ渡す。位置・liveの相手byteを保存する。event各bitは既存の下位にORする。phase、pad、prev、eventは既存の全幅初期化と合法入力で上位0を保つ。`EL=PL^WL&PL` は左結合の (pad XOR prev) AND pad。fire edgeを従来どおりstack prefixに残し、shots・resolveの引数消費、死亡優先、restartに変更はない。|

**step本体はS4と同一**。Hの全幅条件、E/Fの既存の全幅代入・演算と既存のbyte演算、P/Qの移動・戻り値は次段階と混同しない。tileの範囲・テーブル、chooseの順序と座標、overlapの距離・衝突演算もそのまま。restart/setupのREM・phase等の全幅初期化を部分writeに替えていない。既存の25 Cell・物理配置に追加なし。Wは添字・mask・OR一時用でcallをまたいで保存しない。actorのK、shotsのF、contactsのK/F/G/P/Q、advanceのX/Y/D/N/Kについて、それらが必要な呼出しの前後で別手続きの一時値に流用していない。ループやsite単位のコストをこの全体差から逆算はしていない。

## 正しさと個別の負例

#990の正式native/sim65入口、既存のsetup・入力・独立oracleで、両版とも14ケース22更新の全25 Cellとstack（深さ2→番兵4660→深さ1）、合成resolve(1,1)の死亡優先（phase=2、event=16）を確認。[実stdout](evidence/sim.txt)。候補出力とS4の一致だけでは合格にしない。追加の試験はどちらにも同じ状態・操作・独立期待を与える。

- ally中央(84,20)からの最短敵は(148,20)。余分な上位が残る作業レジスタからでも、右へ1進み(85,20)、dir/live=257、REMは**上位も含めて15**、K=1が正しい。試験的にactorのAHまたはBHのクリアを片方ずつ除くと、位置(84,20)、REM=0となり失敗した。
- 空きslot5に(24,24)、右弾を発射。先行event=2に発射マスク1をORして3、score=37、K=5、当該経路の全幅添字J=0。JHクリアを除いた負例では、アドレスの下位が偶然合ってもJに$9900が残る。Jはこの特定経路の診断であり、将来の一般的なcallee保存契約ではない。
- 縦弾(24,24)・方向2は2歩で(24,26)になり、slotのdir/live=258。tileはWをX=24で上書きするため、呼出し後のmask再計算を削除すると記録位置が(24,24)のままで失敗した。
- 最後の敵を倒す既存の幾何条件で初期score=255の独立期待は355、eventはhitとclearを併せて36。全25 Cellを検査する。合法状態に必要な上位0を破ってゲーム全体の入力契約を広げる試験ではない。

## 代表正式NESで測った差

| 指標 | C3/S4 | C3/段階A | 差（A−S4） |
|---|---:|---:|---:|
| 通常：更新2、choose/tile/hit=0/6/4 | 105,423 | 60,400 | −45,023 |
| ピーク：更新1、choose/tile/hit=4/22/4 | 181,167 | 132,603 | −48,564 |
| ゲーム本体のソース（コメント含む、bytes） | 9,319 | 9,567 | +248 |
| 生成ゲーム本体（bytes、#990と同じ定義） | 4,914 | 4,173 | −741 |
| arena使用／予約（bytes） | 6,091／24,576 | 5,350／24,576 | −741／0 |
| 値stackピーク（両更新、Cells） | 8 | 8 | 0 |
| 物理SP最小（通常／ピーク、hex） | E7／E1 | E9／E1 | +2／0 |

表480 B、shell 191 B、driver 88 B、その他418 Bは不変。同じ右入力128・5体・2弾で、1回目は中央選択、2回目は区間移動。各ROM自身のlink・実コードから特定した `JSR game` の直前から復帰先直前までを観測する（入力採取・同期待ちは別）。通常は壁時計105,603−NMI 180（3回）対60,520−120（2回）。ピークは181,527−360（6回）対132,903−300（5回）。全状態とstackのNES照合も既存の独立oracleを使う。[集計CSV](evidence/cost.csv)、[実行窓・呼出し数](evidence/trace.txt)、[S4](evidence/S4-addresses.json)／[段階A](evidence/state-addresses.json)の実PC。段階Aに旧条件列のsite IDや配置を転用していない。

残りのNTSC予算超過は通常30,620、ピーク102,823 cycles。#995の静的な局所概算や将来の段階B/Cの見込みを加算しない。実機・Windows・全割込み位相・ゲーム全負荷は未確認。描画／音声・60 Hz・正式採用を示さない。正式NESの全18条件比較は #1001 の範囲。

## 再現

repo root、#996実験tip `1f4d291744a45a75faf10ce517e23258c1d2c312` 由来。Python 3.12.16、Rust/Cargo 1.100.1、cc65 upstream V2.19（5552824）、Linux x64 Mesen Agent v0.1.0。固定基準 `55d4d2fd33899dec17727fcec0f18bfa318d8b70` に fixed → ordinary → read → write → direct を適用した同一の隔離C3で両者をビルド。Git履歴と初回Cargo依存が必要。

```sh
export CC65_HOME=/path/to/cc65
export PATH="$CC65_HOME/bin:$PATH"
export MESEN_AGENT=/path/to/mesen-agent MESEN_ARCHIVE=/path/to/original.tar.gz
export PYTHONDONTWRITEBYTECODE=1
python3 experiments/byte-first-875/state/measure_state.py /tmp/byte-state-new
diff -ru experiments/byte-first-875/state/evidence /tmp/byte-state-new/evidence
```

出力先には未使用のディレクトリ名を指定。両ゲーム本体・全入力・5パッチ・既存C3・エミュレータ・両ROMのSHA-256は [identity.txt](evidence/identity.txt)。代表ROMはS4 `e4f48efd84c207be70545b09e67ced6fad94496b1d162ad7f764ab8d33e1c562`（#990再現）／段階A `463b0e2fd20f8e2d173fd53c9b16268e7300d111a621e28d8d8f4c6d86c67b90`。#874向け：既存テスト供給と観測器を再利用。試験入力の16進文字は正式文法の大文字に直し、計測入口は既存のmeasureモジュールと衝突しない名前にした。工数は未計測。
