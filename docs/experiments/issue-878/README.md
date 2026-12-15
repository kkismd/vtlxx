# #878 storage 配置実験

基準 main `22ebed3b926cb910323fea31e96e822c3b404246`。`state.s` の storage のみ low[256]/high[256] に変更。容量、初期化、guard、stack effect、アクセス順は維持。`rt_regs`、frontend/emitter、Rust は変更していない。正式採用ではない。

## 再現

Linux x86_64、ca65/ld65/sim65 V2.18 (Ubuntu 2.19-1)、Python 3、Rust。repository root で:

```sh
cargo test -p vtlxx --test sim65_runtime -- --ignored
cargo test -p vtlxx --test sim65_frontend -- --ignored
python3 docs/experiments/issue-878/measure.py /tmp/vtlxx-878-measure
mkdir -p /tmp/vtlxx-878-link
python3 docs/experiments/issue-883/link.py /tmp/vtlxx-878-link
MESEN_AGENT=/path/to/mesen-agent cargo test -p vtlxx --test nes_emulator nes_emulator_formal_rom -- --ignored --test-threads=1
```

測定 script は基準の `state.s` を指定 commit から読み、両 image を同じ source 順に個別リンクする。`results.csv` に生成 chunk、run/skip の生値、各 image の空 chunk 校正、差分を記録。各 image の校正は 36 cycles。測定は compile・初期化・観測を除き、生成文中の JSR を含む。初期 A=$1234、I=表の index、storage[I]=$ABCD、下位 stack=$1357。各文・各 index につき別実行で storage、B（read 時）、下位 stack と depth の独立期待値を検査してから計測する。実際の別実行は `cycle_runner.s` の mode 2、期待値失敗は status 92。run/skip/検査の生成 bytes 一致も確認する。

| index | B=@(I) 旧→新 | @=I,A 旧→新 | @=I,@(I)+1 旧→新 |
|---:|---:|---:|---:|
| 0 | 228→224 | 280→273 | 549→538 |
| 1 | 228→224 | 280→273 | 549→538 |
| 127 | 230→224 | 280→273 | 551→538 |
| 128 | 229→224 | 278→273 | 548→538 |
| 255 | 231→226 | 278→273 | 550→540 |

単位 cycles。文の生成 bytes は順に 13、13、26 で不変。helper の再配置に伴い JSR operand は変わる。stack sentinel depth 1 からの追加最大 depth は順に 1、2、3、両方式同じ。

helper 単独は入口〜RTSの命令費用を実 link の命令と成功経路から静的に算出（呼出元 JSR 6 cycles は別）。read: 旧 63 cycles（index 0–127）、64（128–255）に2回の indexed read の各 page crossing を加算、新 59 + 同 crossing。write: 旧 104（0–127）/102（128–255）、新 97。実測の文全体の差と整合するが、helper 単独を独立して cycle runner で計測していない。測定 image の storage は旧 $9674、新 $9654（BSS 開始 + state object offset、各 map）。旧 read は index 127/255 で2回 crossing、新は255で2回 crossing。NES は $0300 で page aligned のためこれらの crossing はない。測定 link の対象 branch は page を跨がない。branch taken の1 cycle と旧下側 store の JMP 3 cycles は page crossing と別。リンク位置次第で観測差は変わる。

## 検証と配置

- 基準と変更後の `sim65_runtime` は各21件合格。`runtime_storage.s` は全256 Cellの low=index XOR $a5、high=index という独立期待値、隣接・0/127/128/255、-1/256/257 read/write alias、下位 stack、別 register/EOF、全域再初期化を2回確認。既存 underflow probe も実行。`runtime_probe.s` の物理観測のみ 0/1/2/3 を 0/256/1/257 に対応させ、期待値と失敗観測を維持。`runtime_static.s` の先頭 byte 参照は変更不要。全 repository の `rt_storage` 参照を検索し、それ以外は state 内部、helper 呼出しまたは履歴資料であることを確認。
- 変更後 `sim65_frontend` 66件合格。正式 NES cross link map は [旧](base-cross.map) / [新](split-cross.map)、raw は [旧](base-raw.map) / [新](split-raw.map)。cross TARGET_CODE 1657→1625 B、TARGET_RODATA 10 B、ZP 108 B、TARGET_BSS 527 B は不変。HOST_CODE 6834 B、HOST_RODATA 40 B、HOST_BSS 4227 B、arena 24576 B は不変。storage $0300–$04ff、TARGET_BSS $0300–$050e、hardware stack $0100–$01ff、OAM $0200–$02ff は重複しない。raw CODE 8368→8336 B、RODATA 50、ZP 108、BSS 29323 B は不変。
- hardware stack: helper の外部 JSR と guard の内部 JSR は各2 B、変更前後同じ。helper 自体に PHA 等の追加はなく、既存 guard と stack 安全性を維持。通常 NMI 再入は保証しない。raw `:` による runtime 予約領域への干渉は既存契約上保証外。
- 固定版 mesen-agent v0.1.0 archive SHA256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2` を確認。変更後の `nes_emulator_formal_rom` 1件合格（登録・未登録、RESET/NMI、DMA/PPU と既存 mutation）。formal.vtl の @=7,73 / B=@(7) を含む。実機、NES 上の index 128/255 は未検証。sim65 全域試験はそれを実機の証拠にしない。

## 評価

変更は追加 RAM や padding なしに通常 storage helper の重複経路を削り、代表文で 3〜13 cycles、target CODE 32 B を削減した。既存意味論内の小さい変更として正式実装の検討を推奨する。ただし helper 単独の独立した実測は未実施であり、上の値は静的算出である。実機と代表ゲーム負荷は未測定。正式採用は #876 で結果レビュー後に別途判断する。
