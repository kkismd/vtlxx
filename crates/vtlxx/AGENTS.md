# VTLXX 固有の AGENTS.md

この文書は `crates/vtlxx/` に関する設計・実装・テスト・レビューに適用する。リポジトリ共通の [AGENTS.md](../../AGENTS.md) と併せて確認する。対象が VTLXX である限り、ファイルを編集しない設計・調査・issue・PR レビューや、VTLXX に関係するルート文書・CI 等の作業にも適用する。以下は従来のルート規則を処理系固有の契約として移したものであり、他の処理系への適用を意味しない。

## プロジェクトの位置付け

VTLXX は、Classic VTL の簡潔なプログラミングモデルを発展させた、小型コンピュータ向けの実験的な言語およびコンパイラである。旧称 ECVTL（Extended Classic VTL）の言語仕様・Rust参照実装・actual 6502ネイティブコンパイラを正式なVTLXXとして継承する（採用ADR #540）。

Rust実装は言語意味論のreference implementation / executable specificationとして扱い、6502実装との可搬な意味論の一致を確認する。限られたメモリ・I/O環境への移植可能性、明快な責務分担、小さな機構、既存の失敗時契約を重視する。

M01の独立した極小シード辞書からのbootstrap計画は廃番であり、自己ホスト・ソース処理自己拡張はVTLXXの必須完成条件ではない。将来の再検討には具体的な用途と独立のResearch/ADRを必要とする。M01の過去ADRやコードを現行VTLXXの仕様として暗黙に適用しない。名称移行中の旧crate/path/CLIはTracker #541の計画に従い、実際のコードが変更されるまでは現行名称を使う。

## 実用上の入口

VTLXX の source surface、実行方法、記述例、formatting rule を扱う場合は、[README.md](README.md) を実用入口として確認する。README は探索と実用上の案内であり、設計判断・現在の開発段階・現在の実装事実の正本を置き換えない。

## VTLXX 固有の設計原則

* stack effectで説明できるものは可能な限りその形で定義し、実行時値とコンパイル用状態の所有主体を区別する。
* machine-level valueは特別扱いを要しないなら通常のCellとして扱う。
* Rust参照実装と6502コンパイラで可搬な意味論を共有する一方、OSやUART等に依存するI/Oはtarget-private adapterへ置く。
* early binding、完成後公開、OwnerDiscard、IncrementalCommit / WholeProgramCompileRun、stack safety等の現行契約は対象 profile の採用ADRに従い維持する。
* 未決事項や新しい機構を実装上の都合だけで確定仕様にしない。小型CPUへの移植可能性と既存workloadの継続動作を、実装技巧より優先する。
* 自己ホストや段階的bootstrapを将来検討する場合は、現行VTLXXへの必須機構追加とせず、具体用途に基づく独立Research/ADRで評価する。

## VTLXX 固有の新機構の判断基準

* C / assembly / NMOS 6502でも自然に表現・検証できるか。
* stack effect、machine state、失敗時の状態契約として説明できるか。

## VTLXX 固有の実装上のガードレール

issue または採用済み ADR に根拠がない限り、次のような変更を先回りして導入しない。

* Rust と 6502 の言語意味論を別々の仕様として再定義すること

次に影響する変更は実装都合だけで決めない（ルートの共通規則も適用する）。

* primitive の stack effect
* Cell の意味
* Rust と 6502 で共通にする言語意味論

## VTLXX の profile に応じた失敗時保証

失敗時に保証する範囲は、CPU や実装言語ではなく、対象 profile の採用 ADR、状態の寿命、失敗後の公開・利用契約から判断する。正常コンパイル中に必要な不変条件、失敗後も保持・再利用する状態、破棄が確定した内部状態を区別する（#219、#221）。

* 正常コンパイル中の完成後公開、early binding、owner-local scope、完成済み成果物の保護、未解決参照や不正な操作の拒否、物理安全性を維持する。通常の成功経路、該当する negative case、完成・公開・中止の制御フローと責務の確認で検証する。
* 致命的なコンパイルエラーが確定したら、採用 ADR に従って原因と診断に必要な情報を保持し、処理を中止する。失敗した未完成 owner を完成・公開・実行しない。完成処理自体が失敗した場合も公開・実行へ進まない。先行確定済み成果物や実行結果の保持、実行開始時点、中止・復帰の方法は対象 profile の契約に従う。失敗経路でも物理安全性を維持する。
* 破棄が確定した内部状態について、採用 ADR が要求しない rollback、内容・整合性の事後保証、同一 owner / session の回復・再開を追加保証または必須テストにしない。診断や採用済みの保証の検証に不要な事後観測、そのためだけの probe、API、追加チェックを要求しない。正常時に必要な検査や、失敗後も保持する状態の保証を緩和するものではない。回復可能な失敗については採用 ADR の回復契約を維持する。

現行の profile では、回復方針と成果物の確定・実行時点を次のように区別する。

* Rust（OwnerDiscard + WholeProgramCompileRun、#743）: 全 source のコンパイル成功後に runtime を開始する。コンパイル失敗時は今回の runtime を開始しない。`Machine::execute_source` は Machine を消費し、正常時だけ同じ Machine を返す。compile/runtime error 時は Machine を破棄し、runtime error までに発生した外部副作用は巻き戻さない。正常時の再利用では定義、静的 byte データ、実行状態と provider の既存契約を維持する。破棄する状態の回復や事後観測は要求しない。
* 6502（OwnerDiscard + WholeProgramCompileRun、#219、#221、#649）: 確定した fatal の最初の原因を診断し、全 runtime を開始せずに compile session を破棄する。安全な caller 復帰または規定の HALT、メモリ範囲・wrap・stack の物理安全性を維持する。正常時の全 template 事前予約等も採用 ADR に従う。破棄確定後の compiler-private な code（既存完成 code を含む）、binding、table、cursor、scratch 等について事後の内容・整合性を要求しない。正常コンパイル中の公開保護や物理安全性を緩和するものではない。

全 runtime 非開始は WholeProgramCompileRun の保証であり、一般に IncrementalCommit では先行確定済みの runtime 実行があり得る。実装 issue、着手前レビュー、PR レビュー、テスト設計では対象 profile の契約を適用する。個別の保証は採用 ADR を正本とし、本書で新たな profile や回復契約を定めない。

