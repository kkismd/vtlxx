# 同じ製品を作り、同じ結果を照合する

Linux x86-64。Rust 1.101.0、cc65 V2.19（git `555282497c3ecf8b313d87d5973093af19c35bd5`）、Python 3.12.16、py65 1.2.0、Mesen Agent v0.1.0、ffmpeg 7.1.6。Cargo.lock は各 checkout のもの。MESEN_AGENT は [製品fixtureの導入手順](../../../crates/vtlxx/tests/fixtures/nes/README.md) の archive SHA-256 `bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2`、実行ファイル SHA-256 `95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0` を確認する。GUI・録音・実機不要。

## 固定する版

以下と同じ名前で空の作業ディレクトリの下に clone または detached worktree を作る。以降、カレントディレクトリは3 checkout の親。 `PATH` に cc65 の bin、`CC65_HOME` に同じ cc65 の構築済みルートを置く。保存実験の Python を import する際は `PYTHONDONTWRITEBYTECODE=1`。出力ディレクトリは毎回新規とし、ROMを上書きしない。

|ディレクトリ|commit|用途|
|---|---|---|
|old1288|caad3d7d8d4c28bfa2215e613f5587b0f17682f8|保存された固定版・採用前の製品|
|validation1288|5e445526ffc1332d001b037b4516676b8f2ff154|全6件を統合した正式製品|
|exp1288|ee778d7cccb27154140a8dc79bae83db88ec8b9a|保存実験製品、入力・読取り専用の観測器|

```sh
export PYTHONDONTWRITEBYTECODE=1
for d in old1288 validation1288 exp1288; do
  (cd "$d" && cargo build --release --locked --bin vtlxx6502) || exit 1
done
(cd validation1288 && cargo fmt --all -- --check &&
 cargo build --workspace --locked &&
 cargo clippy --workspace --locked --all-targets -- -D warnings &&
 cargo test --workspace --locked -- --test-threads=1)
```

## 正式CLI、PC照合、2種類の横長ROM

下記を空の計測先で実行する。`h.build` は最終ゲームの3 ROMと位置同定専用1 ROMを作る。初期ゲームは後段個別比較の旧テンプレート検査を流用せず、初期の合成器を使う。全系列で合成したUTF-8バイト列とCHRを比較する。NTSC NROMの通常版と限定版だけを実行する。metadata/印付き版は実行せず、印を取り除きJSR/JMPの絶対番地を復元した *全生成列* の一致を確認する。以下はsource/CHR、各ROM・arenaと全行の検算を行う入口であり、保存測定の数値を入力にしない。

```python
from pathlib import Path
import csv, os, sys
w = Path.cwd()
perf = w/"exp1288/experiments/maze-scroll-perf-875"
sys.path.insert(0, str(perf/"hit-x-first"))
import product as h, record_hits as m
g, c = h.g, h.c
for v in ("old1288", "validation1288", "exp1288"):
    cli = w/v/"target/release/vtlxx6502"
    for family in ("initial", "final"):
        out = w/"output"/v/family
        if family == "final":
            p, e, sites, hit = h.build(out, cli, True)
        else:
            p = {k:g.build(out/k, cli, g.compose(k)) for k in ("play","peak","metadata")}
            e = g.directory(p["metadata"]); assert g.directory(p["peak"]) == e
            end = e["idle"]+10-g.BASE
            assert p["play"]["data"][:end] == p["metadata"]["data"][:end] == p["peak"]["data"][:end]
            assert p["play"]["data"][end-10:end] == bytes.fromhex("ad1006aa2902f0f88a60")
            marked,tokens = c.marked(g.compose("play")); c.OPS[0x50]=(2,"BVC")
            sites = c.mapping(p["play"], g.build(out/"map-only",cli,marked), tokens)
        for k in (*p, "map-only"):
            reference = w/"output/old1288"/family/k
            for name in ("integrated.vtl","maze.chr"):
                assert (reference/name).read_bytes() == (out/k/name).read_bytes()
        if v == "exp1288":
            for k in (*p, "map-only"):
                f=w/"output/validation1288"/family/k
                for name in ("integrated.nes","maze.chr","integrated.vtl"):
                    assert (f/name).read_bytes()==(out/k/name).read_bytes()
            continue
        for mode in ("peak","journey","natural"):
            limited=mode=="peak"
            rom=p["peak" if limited else "play"]
            ent=e if limited else {k:v for k,v in e.items() if k not in ("probe","delay")}
            dest=out/("run-"+mode)
            if family=="final":
                rows,summary=m.observe(dest,rom,ent,mode,hit)
                print(v,family,mode,summary["frames"],summary["net"])
            else:
                source=(g.HERE/"observe.lua").read_text()
                if not limited:
                    source=g.unique(source,"assert(nativeLate>0,'natural late frames missing')","do end")
                # No change to game, data/address, rendering, or freshness assertions.
                hdr=m.env(dict(L=g.layout(rom,ent), mode=mode, natural=g.oracle(mode),
                               rows=g.g2.ROWS, OWN=g.g2.OWN))
                logs=m.run(dest,rom,hdr+source,g.FRAMES[mode],g.g2.MARKER)
                rows=[]
                for line in logs.splitlines():
                    if line.startswith("ROW "):
                        a=line[4:].split(",")
                        rows.append(dict(zip(g.FIELDS,[a[0],*map(int,a[1:])],strict=True)))
            if family=="initial":
                prev=rows[0]["frame"]
                for row in rows:
                    row["mode"]=mode
                    row["net"]=row["wall"]-row["wait"]
                    row["interval"]=row["frame"]-prev
                    prev=row["frame"]
            assert len(rows)=={"journey":540,"natural":234,"peak":3}[mode]
            assert all(sum(int(r[k]) for k in g.FIELDS[6:-1])==int(r["wall"]) for r in rows)
            with (dest/"checked.csv").open("w") as f:
                wr=csv.DictWriter(f,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)
```

勝利/敗北/限定に対し1600/800/150 PPUフレームの有限実行。実機フレームとホスト経過時間は別。上の初期版 `nativeLate` の変更は「遅い更新が存在すること」という旧版固有の頻度条件だけを除く。最終版の `record_hits.observe` は同じ調整と、限定でpre-renderの同窓にCPU read callbackを追加する既存の方法を使用。値・画素・入力・IRQ/DMA・ステージ順序を緩和しない。実際に通過した更新を上限超過の推測で置き換えない。

## 画面公開台帳の正規化SHA-256

[measurements.json](measurements.json) の `ledger_digests` は、ヘッダ・CSVの物理的な行順・余剰列を含むファイルSHA-256とは異なる。下記の規則で画面公開台帳の共通部分（各版・各ソースとも777行）を比較する。

1. 経路内の元の公開順を維持し、初期G3の旧CSVに存在しない `mode` を経路名から補う。`net = wall - wait`、`interval = frame - 直前公開のframe` を経路ごとに導出する（初回は0）。既存列があれば導出値と一致することを確認する。経路を混ぜた差分にしない。
2. 全行を `(mode, tag)` の文字列の昇順に並べる（例：tick10はtick2より前）。`mode` は整列キーだが、出力列には含まない。各経路のtagは一意。
3. 出力するのは保存G3の `g.FIELDS` の順で26列、続けて `net,interval` の計28列。tagは文字列のまま、数値は10進の整数文字列（負値は先頭マイナス、空白・小数点なし）。各行をコンマで連結し、行間と最後の1文字はLF（U+000A）。ヘッダ・引用符・BOMなし。全体のUTF-8バイト列をSHA-256にする。`hit_calls/cycles/matches` はこのhashの対象外だが、別途同値検査済み。
4. 保存資料から4digestを再計算する場合、次を3 checkoutの親から実行。最初の引数は今回PRの資料ディレクトリの絶対パス（mainの検証対象checkoutとは別でもよい）。比較対象のCSVは保存実験 `ee778d7c` と今回の採用前×保存最終台帳。

```sh
python3 - /path/to/docs/validation/issue-1288 <<'PY'
from pathlib import Path
from collections import Counter
import csv, hashlib, json, sys

doc=Path(sys.argv[1]).resolve()
archive=Path("exp1288/experiments")
g3=archive/"maze-scroll-1156/integrated/evidence"
perf=archive/"maze-scroll-perf-875"
modes=("journey","natural","peak")
fields=("tag x L dirty frame wall game player actors sight shots contacts "
        "effect camera prepare oam hud wait nmi dma transfer scroll commit "
        "delay driver residual net interval").split()
def read(path, mode=None):
    with path.open(newline="",encoding="utf-8") as f:
        rows=list(csv.DictReader(f))
    if mode is not None:
        for row in rows:
            assert row.get("mode",mode)==mode
            row["mode"]=mode
    return rows
def digest(rows):
    assert Counter(r["mode"] for r in rows)==dict(zip(modes,(540,234,3)))
    prev={}
    for r in rows:  # Derive intervals BEFORE sorting.
        mode,frame=r["mode"],int(r["frame"])
        for k,v in (("net",int(r["wall"])-int(r["wait"])),
                    ("interval",frame-prev.get(mode,frame))):
            assert int(r.get(k,v))==v
            r[k]=str(v)
        prev[mode]=frame
    assert len({(r["mode"],r["tag"]) for r in rows})==777
    lines=[]
    for r in sorted(rows,key=lambda r:(r["mode"],r["tag"])):
        lines.append(",".join(r[k] if k=="tag" else str(int(r[k]))
                              for k in fields))
    return hashlib.sha256(("\n".join(lines)+"\n").encode("utf-8")).hexdigest()
sources={
    "before_initial": [r for m in modes for r in read(g3/(m+".csv"),m)],
    "before_final": read(doc/"baseline-final.csv"),
    "formal_initial": read(perf/"if-equality/evidence/candidate-publications.csv"),
    "formal_final": read(perf/"hit-x-first/evidence/candidate.csv"),
}
expected=json.loads((doc/"measurements.json").read_text())["ledger_digests"]
for key,rows in sources.items():
    value=digest(rows)
    assert value==expected[key],key
    print(key,value)
PY
```

新しく再走した4系列の場合は、上の `sources` を各系列・ソースの `output/<checkout>/<family>/run-<mode>/checked.csv` を経路順で連結したものに置き換える。今回の実測台帳と保存資料の4digestはいずれも一致した。新しい観測結果が違えば保存hashを比較結果で上書きせず、差分の原因を調べる。

## 固定版・資源・動作境界

固定版は各版の `crates/vtlxx/examples/nes/maze/{maze.vtl,maze.chr}`。固定画面は水平ミラー、横長は垂直ミラーなので前者に後者のヘッダ検査を適用しない。

```sh
for d in old1288 validation1288 exp1288; do
  cli="$PWD/$d/target/release/vtlxx6502"
  "$cli" "$PWD/$d/crates/vtlxx/examples/nes/maze/maze.vtl" -o "$PWD/$d-fixed.nes" || exit 1
  python3 "$d/crates/vtlxx/tests/common/nes_maze.py" "$cli" --turns --volleys --endings || exit 1
done
```

- NES raw fileは16 BのiNES header + 32,768 B PRG + 8,192 B CHR。通常製品の link に `ld65 -m cross.map` と `-Ln` の label コピーのみを追加する（`g.build`）。cross実体はld65への同一引数の出力（`-o`）を一時ラッパーでコピーし、ラッパーなしのROMと全byte一致することを確認する。arenaは最後のRTSまでであり、固定領域を含むROMファイル長やBSSの予約量ではない。固定版の同じ map を得る場合は `g.build` の `binary[:8]` 垂直ミラー検査のみを固定版の正式16-byteヘッダ検査へ置換し、他のassertを維持する。
- 3版のraw（未seed）/sim6502製品の実link、各mapと独立コンパイル上限探索： `python3 exp1288/experiments/maze-scroll-perf-875/if-compare/resources.py CHECKOUT CLI ABS_PLAY_DIR NEW_RESOURCE_DIR`。その `compile_stack` は使い捨てのhost側だけでCPUのS最小とcyclesを読み、ROM全byteの一致を確認する。今回、3版×3 sourceにはこのホスト観測器を使い回し、**通常の**CLIで各測定値を `--cycle-limit N` に渡してrc=2・ROMなし、`N+1`で無指定出力と一致することを再確認した。再走時の出力名は個別に指定する。
- 最終版の全9入力は `fire-regression/check.py:ROUTES,capture,verify,cover,row_summary`。位置は `word-immediate/measure_immediate.py:fire_layout` に実製品からの `sites` を与える。行番号300は歴史的なplayerのtryfireを指すので、元の `c.marked(g.compose("play"))[1]` の **shots手続きのtoken列が現在のshots列と一致**することを確認してその列だけの行番号を復元する。呼出直後等の絶対PCは現在のmapで引く。9件すべての論理trace digestとイベントを `fire-regression/ledger.json` と比較する。`hit-x-first/fixtures.py:check,callers` の第6引数newは最終ソースではすべてTrue。負対照は `low-only`, `reverse`。CPU命令を書き換える場合は専用の破棄するfixtureだけで、通常ROMには手を加えない。
- 3製品の局所命令probe：保存実験の `storage-transfer/product_probe.py` に正式CLI/resources/通常play/新規出力を、`word-arithmetic/product_probe.py`, `if-order/probe_order.py`, `if-equality/probe_equality.py` には採用前・正式の各CLIとresources、play、新規出力を指定する。旧storageの比較には `word-arithmetic/product_probe.py:products` に `BODY="&=p [ A=@(AL) @=AH,A ]"` を与え、最終RTS直前に連続する15 B readと17 B writeをproduct labelsの `rt_push/rt_load_storage/rt_store_reg/rt_store_storage` で特定。添字0/2/255で各命令列の末尾まで実行し、対象byte、深さ・Sを確認する。`word-immediate/product_probe.py` の通常CLIは前段でCell同士が採用済みと仮定するため、累積対照では `previous.BODY=IMM_BODY` として `previous.products` から取得した3構成の実列を `immediate(...,baseline=True/False)` で確認する。< / >= の同方向は `&=p [ %=A<Z [ CL=1 ] ]` 等を同じ `previous.products` に渡し、左右に符号付き境界、および255の上下を設定。未実行の経路を0 cyclesとは扱わない。
- 正式製品のRust試験は `cargo test -p vtlxx --locked --bin vtlxx6502 -- --ignored --test-threads=1` と各 `--test <suite>`。対象リスト・件数・再試行は [検証記録](README.md) 。録音試聴は対象外。NESの標準9件は `cargo test -p vtlxx --test nes_emulator --locked -- --ignored --test-threads=1 --skip nes_emulator_sound_example`。標準のホストwatchdogだけが先に切れた場合、同一ROM、同一Lua、同一ゲストフレーム・全assertを保持して明示した有限のホスト期限で再実行し、標準完走と区別する。
