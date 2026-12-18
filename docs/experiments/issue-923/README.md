# #923 storage byte helper の静的資源評価

基準 main `97c6eb14d87aceef3449ed864089748046eababb`、#890 helper `bf001dd5cefc6bfa5dc6d48a0d8176114cb508b8`、起点 #922 `9ffb4500914bf2cd3e6891c6f315771facd8b7e4`。起点と基準 main の `crates/vtlxx/6502` に差分はない。実験であり正式採用・実装ではない。

## 再現

Windows x64、Python 3.13.13、ca65 / ld65 V2.19 (Git 0264732)。repository root から:

```powershell
python docs/experiments/issue-923/link.py .tmp/issue923
```

#883 の `link.py`（`22ebed3b926cb910323fea31e96e822c3b404246`）と現行 6502 README の正式相当 link 手順を使用。source 順、VTLXX_RAW、NES_CROSS と host の NES_CROSS_HOST、cfg、raw link define は同じ。entropy seed は未定義。B では state object のみを #890 の include 付き source に置換し二重 link しない。`-g` と state listing 出力を追加し private symbol と命令を確認する。出力の map、label、listing を保存した。binary と object は再生成可能。cross の実体は host と target を連結した link 出力で ROM ではない。

## 資源比較（bytes）

| raw | A | B | 増減 |
| --- | ---: | ---: | ---: |
| ENTRY | 17 | 17 | 0 |
| CODE | 8336 | 8418 | +82 |
| RODATA | 50 | 50 | 0 |
| ZEROPAGE | 108 | 108 | 0 |
| BSS（arena 含む） | 29323 | 29323 | 0 |
| arena | 24576 | 24576 | 0 |
| raw 実体 | 8403 | 8485 | +82 |

| NES cross | A | B | 増減 |
| --- | ---: | ---: | ---: |
| HOST_ENTRY | 78 | 78 | 0 |
| HOST_CODE | 6834 | 6834 | 0 |
| HOST_RODATA | 40 | 40 | 0 |
| HOST_BSS | 4227 | 4227 | 0 |
| TARGET_CODE | 1625 | 1707 | +82 |
| TARGET_RODATA | 10 | 10 | 0 |
| TARGET_BSS | 527 | 527 | 0 |
| ZEROPAGE | 108 | 108 | 0 |
| arena | 24576 | 24576 | 0 |
| runtime 予約領域の残容量 | 6551 | 6469 | -82 |

NES runtime 予約は `$8000..$9ff9` の 8186 B。残容量はその中から TARGET_CODE と TARGET_RODATA を引いた値であり、arena ではない。4 entry は read 各26 B、write 各15 B、合計82 Bで静的予想と一致し、追加 RAM/padding はない。#922 の7組における生成文の削減は順に 10/30/21/21/31/20/31 B で、今回の常駐 82 B とは別。未実装 frontend の費用は含まない。

## 配置と重複

両端を含む。raw A の storage は `$934f..$954e`（low `$934f..$944e`、high `$944f..$954e`）、arena `$2ef2..$8ef1`、BSS `$22d3..$955d`。B はそれぞれ storage `$93a1..$95a0`（low `$93a1..$94a0`、high `$94a1..$95a0`）、arena `$2f44..$8f43`、BSS `$2325..$95af`。追加 CODE 82 B に伴い後続の RODATA/BSS 内アドレスが移るがサイズは不変。ZP `$0000..$006b`、stack `$0100..$01ff`、entry `$0200` 以降、service `$ffef..$ffff` と非重複。

NES A/B とも storage `$0300..$04ff`（low `$0300..$03ff`、high `$0400..$04ff`）、runtime BSS `$0300..$050e`、arena `$9ffa..$fff9`。hardware stack `$0100..$01ff`、OAM shadow `$0200..$02ff`、vector `$fffa..$ffff` と重ならない。ZP 使用 `$0000..$006b`、page 全体は予約。runtime BSS 後の内部 RAM `$050f..$07ff` は 753 B。host 側 `$0800` 以降は cross compiler の平坦な host 空間で NES 内部 RAM ではない。

| B entry | raw | NES TARGET_CODE |
| --- | --- | --- |
| load low | `$1e4a..$1e63` | `$819e..$81b7` |
| load high | `$1e64..$1e7d` | `$81b8..$81d1` |
| store low | `$1e7e..$1e8c` | `$81d2..$81e0` |
| store high | `$1e8d..$1e9b` | `$81e1..$81ef` |

各 label と state object の map 上の segment を照合した。NES B TARGET_CODE は `$8000..$86aa`、TARGET_RODATA は `$86ab..$86b4`。

## page crossing と hardware stack

read の `lda rt_storage+offset,x` は absolute indexed。raw B の基底下位 byte は `$a1` なので index 0..94 は跨がず、95..255 は各 read で 1 cycle 増える。raw A の既存 storage 基底は `$4f` で index 177 以上が跨ぐ。NES の `$0300/$0400` は page aligned で全 index で跨がない。store の absolute indexed write に read の page crossing 追加 cycle はない。値 stack の indexed read は ZP 内の 32 B なので正常な深さでは跨がない。

#922 は sim6502 fixture と library の別 link、候補 entry `$1f6b/$1f85/$1f9f/$1fae`、arena `$3232`。当時の map の BSS `$260c` と state object offset `$7083` から storage `$968f..$988e`（low `$968f`、high `$978f`）で、index 113 以上が跨ぐ。測定した I=1 は跨がない。今回の raw B と NES も I=1 では跨がず、他 index の性能差を #922 の測定値に一般化しない。

候補自身に分岐はない。共通 guard の正常分岐は raw `rt_need_one=$1cf7` の `$1cf9 → $1cfe`、`rt_need_two=$1cff` の `$1d03 → $1d08`、NES `$804d → $8052` と `$8057 → $805c` で、いずれも分岐後 PC と宛先は同じ page。#922 guard は `$1e18/$1e20` で同様に跨がない。underflow は guard の JMP であり分岐の page crossing は発生しない。

候補は caller の JSR 2 B と guard の JSR 2 B が同時に生存し、PHA はない。既存監査の runtime 最大 JSR 3段・6 B を超えない。NMI 等を含む既存 README の条件付き stack 評価を変更しない。静的 link と配置の確認であり、runtime 実行成功、NES emulator、実機、ゲーム性能、全 index の cycle 実測は確認していない。
