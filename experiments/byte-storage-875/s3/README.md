# #978: 定数準備を除いたゲーム入力 S3

#970/#969 の実験限定ADR #977（旧 #971 を置換）に従う。#980 統合後の `3b1ad4d968e8c10492e653193f04d5414ccf984d` を基点とし、S2の保存物・既存oracle・コンパイラpatchは変更しない。

**結論:** 本体の byte 転送のうち39箇所（実行36行）で定数準備を69文除去。358行のまま、ASCII 9,686 → 9,266 B（2コメントの直接変更レジスタ補正を含む）。#972で増えた83文のうち14文が残る。ゲーム用の物理RAM・状態・ABIを変更していない。これはソースの差であり、生成コードや速度の測定ではない。

|owner|変更箇所|除去した準備文|理由|
|---|---:|---:|---|
|actor|2|2|敵中心分岐のIL/JLの添字1。全I/J初期化はstepの引数に必要なので残す|
|impact / fire / advance|1 / 1 / 2|1 / 1 / 2|LIVEの定数値0/1のみ直接指定。選択したslotの添字計算は保持|
|restart|28|56|7 slot × 4フィールド。添字・値とも既知、元の実行順と反対byteを保持|
|player|3|3|固定添字1/1/8。move成功時のAL/BL/ZLは動的値|
|resolve / contacts|1 / 1|2 / 2|slot0/1のLIVE解除、添字・値とも既知|

[変換器と #975 用の入力関数](game_s3.py) の対象は #972 のこの入力のみ。数字は十進0..255として検査し、その場のリテラルにする。追加の名前解決・定数集合・一般式は導入しない。[S2→S3の全差分](evidence/S2-S3.diff)、[独立したS3本体](evidence/S3.vtl)、[変更表](evidence/changes.tsv)（S2部品の行、変更文列と削除数を記録）。14ケースの実setupもそれぞれ28転送・56準備文削除（1ケースあたり336 B減、34行のまま）。同じsetupの重複や補助fixtureをゲーム本体の件数に足していない。既存の全Cellの残量・スコア等はそのまま書く。

**一時byteの生存範囲:** 定数のみのrestart/setupは転送時2→0 byte。player/actorの固定添字は1→0、impact/advanceとfire非命中枝の定数値は2→1（残るWLは動的添字）。fireの方向コピー `WL=JL+8 WH=@L(WL) WL=KL+8 @L=WL,WH` はそのまま。WHは読み出しから書込みまで生き、最後にWL/WHが同時に必要なため、ゲーム全体の転送用ピークは**2→2 byte**。元のtileはW全体を入口で上書きし、その値は呼出元の入力でない。変更箇所の準備と転送の間に呼出し・分岐・loop端なし。新たな退避・再配分・別フィールドへの部分書込み・演算変更なし。これらは通常手続き内の変更で、固定8bitの後続 `~` を消費する転送は変更しない。NESの固定入力shell自身も不変。全I/Jを使うactor、fireコピー、全幅比較や関数引数・観測を含む37個の通常部分read（既存3 seed以外）は、定数が出現するというだけでは移さない。新規適用siteなし。

## 何と比較したか

固定基準 `55d4d2fd33899dec17727fcec0f18bfa318d8b70` から作ったC0。隔離アーカイブに #959 fixed→ordinary、#973 read、#974 write の順で4 patchを適用したC2（すべて #974 保存hashと照合）。Linux、Python 3.12.16、cc65 V2.19 / Git 5552824。各正式native/sim65 image、版、patch SHAは[report](evidence/report.txt)。S2 `4deb652f…704fd`、S3 `9b1a99ca…9249e`。組立後の**実入力**の省略なしSHA・行数・byte数は[inputs.tsv](evidence/inputs.tsv)。本文無関係の状態を観測するように書き換えていない。

- C2/S2・C2/S3・C0/S3をそれぞれ独立に実行。[全stdout](evidence/verification.tsv) は #972 に封印した期待（#946の独立ケース表→各更新後の全 `@0..24`、深さ2・prefix 4660・深さ1）と一致。各組14ケース22更新＋合成死亡優先 `2,16`＋補助6件。C0もS3の全く同じ通常テスト入力を受理した。ただし旧意味論で同じ結果を与える対照であり、C2の直接生成の証拠ではない。
- 追加でC2/S3のsetupとrestart直後に packed XY=5140、DIR/LIVE=257を確認。直前のWをそれぞれ `$5AC3` / `$A53C` とし、両byteがそのまま。既存のactorのpoisonとfireコピーのWL/WH直接観測も削除していない。
- 識別力を別の一時入力で確認（誤変換はcommitしない）。actor-poisonは正解 `36,20,2,4660` に対し、I/J全幅初期化をlowだけにすると `31268,19220,2,4660`、Yをlow planeにすると `36,36,2,4660`、Xの添字を2にすると `84,20,2,4660`。fire-copyの正解 `-23293,31491,13,3,4660` に対し、動的転送先を8固定にすると `-23293,31489,8,3,4660`、取得WHを0にすると `-23293,31488,13,0,4660`。全てコンパイルだけなら成功する。
- `game_s3.game()` / `setup(*initial)` / `nes_source(key, physical=False, late=False)` が #975 の入口。既存NES供給から標準14＋boot/cost/pad/lateの18組を組立。C1用の固定shellをC2に使い、bootだけはsetupでなくS3のrestartを実行する入力。元の観測・入力・NMIコードは不変。ここでNES ROM生成・実走はしていない。

## 再現

cc65のbinをPATHへ、cc65ルートをCC65_HOMEへ設定。repo rootから実行し、新規出力先を使う。#972の検証出力が既にあれば先頭のpython実行を省略可。#978側では再棚卸しせず、再利用する実入力すべてを既存manifestのSHAと照合する。

```sh
p=experiments/byte-storage-875
export PYTHONDONTWRITEBYTECODE=1
python3 "$p/check_sources.py" /tmp/byte-storage-972-ref
python3 "$p/s3/verify_s3.py" /tmp/byte-storage-978-new /tmp/byte-storage-972-ref
diff -ru "$p/s3/evidence" /tmp/byte-storage-978-new/evidence
```

別の新規出力先で実行して6証跡ファイルはbyte一致した。#874: #972の固定したsource/oracle、cc65、#946/#959の入力関数と#974 patch一覧を再利用。試作時に既存fixtureのsource.pyと同名moduleが衝突したため、専用module名に分離した。作業時間、cycles、60Hz、実機、Windows、割込み位相、#975の統合性能、正式採用は未評価。
