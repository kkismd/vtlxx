# MAZE WARS 横長版：ソースコードの比較

対象：VTLXX `archive/nes-maze-scroll-v1`（e00b63d4ad04a750013e53315db75dbe249e1e5f）の正式 maze-scroll.vtl と、UGK! main 4a02d0409575b92dc4614197166b7d561f75c183 の正式 maze.ugk が import する全5ファイル（maze, renderer, game, movement, terrain）。CHRは両者同一8,192 B。固定版・実験版・テスト入口・README・Python検証用コード・コンパイラ自体は比較対象外。双方の作成時点の正式ROMを対象とする。

## 1. 定量

| 指標 | VTLXX版 | UGK!版 | 読み方 |
|---|---:|---:|---|
| 正式製品ソースファイル | 1 | 5 | UGKはimportによる責務分離 |
| ソース生バイト | 19,772 | 23,763 | +20.2% |
| 物理行 | 752 | 1,017 | +35.2%、表記の差も含む |
| 実質行 | 675 | 943 | +39.7% |
| 空白・コメントを除くソース文字 | 12,894 | 15,278 | +18.5% |
| 手続き定義 | 64 | 39 | −39.1%、UGKのNMI定義を含む |
| うちVTLXX固定8bit手続 | 23 | 0 | UGKは通常/NMI文脈だけで記述 |
| 名前付き整数/読み取り列 | 60 / 5 | 11 / 17 | UGKの14行の地形で列宣言が増える等、同粒度でない |
| 型付きbyte/word変数宣言（大域 / 局所） | 比較不能 | 45 / 53 | VTLXXは共有Cell・storage/別名のため同義でない |
| MMIO・OAM名宣言 | なし | 19 / 1 | VTLXXは設定済み固定アドレス直接記法 |

定義数は到達可能性・実行時呼出回数ではない。生バイトは全ファイルをLFのUTF-8とし、コメント・importを含む。実質行は各言語のコメント（VTLXXは ;、UGKは #）を引用符の外だけで除去し、空行およびコメント扱いのメタ指示行を除いた物理行。文字量はその上で引用符の外の空白を除去したもので、文字列データ・区切り記号・型/名前は含む。語彙や命令の意味が異なるため命令数・認知負荷とは扱わない。UGKの展開後入力23,676 Bとは別指標。

UGK内訳:

| ファイル | bytes | 行 | 実質行 | 手続 |
|---|---:|---:|---:|---:|
| terrain.ugk | 2,340 | 87 | 81 | 1 |
| movement.ugk | 6,793 | 289 | 268 | 12 |
| game.ugk | 4,903 | 217 | 202 | 9 |
| renderer.ugk | 5,758 | 263 | 248 | 10 |
| maze.ugk | 3,969 | 161 | 144 | 7 |

## 2. 同機能の記述比較（静的根拠と評価を分ける）

**状態・寿命・副作用**。VTLXX版はA–Zの共有Cell、下位/上位byte selector、storageの番号・名前付きオフセットで役割を表現し、呼出し時に残存値を保存する必要がある箇所では値stackも使う。MayWrite、LiveOutや専用scratchの意味はコメントで引き継ぐ。UGK!は次のように配列・幅・役割を宣言する（固定RAM。再入・自動初期化・任意動的添字の安全は保証しない）。

```ugk
word pos_x[5];
byte pos_y[5];
byte facing[5];
byte active[5];
byte remaining[5];
```

呼出しで物理レジスタが変更される可能性を `clobber A,X,Y`・戻り値の `out X`、呼出し側の `using X` として扱う。型を明示できるので変数名から役割を追いやすい。一方、通常の配列添字は物理X/Yだけ、動的添字安全はプログラマー責任、前方の完成手続にのみcall可能という制約があり、高級言語並みの抽象化ではない。

**カメラ座標**。VTLXX `project` の初めは符号付き値を活用して短く記述できる。

```vtl
K=@(.PLAYER_X)-124 %=K<0 [ K=0 ] %=K>480 [ K=480 ]
```

UGKの同じカメラX算出はunsigned wordなので減算より先に端を判定し、境界を明示する。

```ugk
proc project_camera(clobber A) {
  if pos_x[0] <= 124 { camera_x = 0; return; }
  if pos_x[0] >= 604 { camera_x = 480; return; }
  camera_x = pos_x[0] - 124;
}
```

UGK側では表示常駐列の計算は別の `stage_scroll` で扱う。VTLXXの `project` の残りも含めた同一目的で比較すべきで、この抜粋の行数だけでは機能量を判定しない。

**ゲーム更新**。VTLXXはスタックから完全padを受け取り、A立上りをCellに計算しstackへ保存、player/actors/sight/shots/contactsを呼ぶ。コメントに「呼出しを跨いでA–Z値は生存しない」という契約。UGKは名前付きlocal、方向入力とA edge、弾作成・前進・接触を手続内で明示し、`while slot < 8` など構造制御と通常callで表す。この明示はコード量増の一因だが、読者が「どの状態がいつ作られ、どこで消費されるか」をソースそのものから追いやすい。

**描画と場面**。VTLXXは固定8bit手続23本を含み、MMIOアドレスを直接記述し、notify型NMIの後に前景のpublishが転送する。UGKは方向付き名前付きMMIO、通常側の完成payload提供→NMIのPPU/OAM/scroll公開→consumedの一方向管理で、未公開中のNMIは入力と通知だけ。NMIの共有範囲と通常側の場面初期化を分ける。単一の一般的なUGK記述で両文脈を扱う（NMI契約は別）。その代わりNMI所有が異なり、VBlank余裕・処理の区間は同じ指標とは限らない。

## 3. プランナー評価

VTLXX版は小さな記述に演算を集約する能力が高く、VTLの表現を熟知した人なら魅力的。ただし長い行、名前のない共有Cell、値幅・生存範囲、通常/固定8bitの違いを同時に追いやすさに課題がある。UGK!版は単純なコード密度で劣る（空白除去後も18.5%増）一方、名前/型/副作用/責務を局所化して39手続にまとめ、一般コードでNESの制約に適合した。手続数削減は要求仕様の省略と同義ではなく、自動の対応テストと実ROM比較を根拠に判定する。

私なら保守や人間/エージェントとの協調開発の題材にはUGK!を推す。これは同一題材での静的な読みやすさの評価であり、計測済み生産性、バグ率、処理系全体の優位性、将来の全プログラムの高速性を証明するものではない。

出典：[VTLXX保存ソース](https://github.com/kkismd/vtlxx/tree/e00b63d4ad04a750013e53315db75dbe249e1e5f/crates/vtlxx/examples/nes/maze-scroll)、[UGK正式ソース](https://github.com/kkismd/vtlxx/tree/4a02d0409575b92dc4614197166b7d561f75c183/crates/ugk/examples/maze-scroll)、[UGK言語ハンドブック](https://github.com/kkismd/vtlxx/blob/4a02d0409575b92dc4614197166b7d561f75c183/crates/ugk/handbook/language.md)。
