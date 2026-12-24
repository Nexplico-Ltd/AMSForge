# Shipped LALR parser tables: design

Status: awaiting approval. Size: a project (new generated artifact, loader, guards, release
checks), though each part is small.

## Intent

Every CLI process builds the Lark LALR tables for `grammar.lark` once, and that build takes
about 0.205 s, about 10% of the 2.03 s M8.2 gate workload (`m82-rc-feedback`,
`--cosim-backend rust-native`). Loading prebuilt tables takes 0.016 s. A spike (throwaway, not
merged) measured an end-to-end gain of 0.202 s (median, 10 of 10 alternating pairs) and 0 parse
differences across 6,248 `.va`, `.vams` and `.v` files in the repository (813 of which fail
identically under both parsers).

The earlier attempt to persist the parser was rejected because `Lark.save()` output is not
byte-reproducible. The spike found why, and that it does not matter for correctness: Lark gives
tokens, LALR states and grammar-rule references integer ids in set-iteration order, which varies
between processes even with a fixed `PYTHONHASHSEED`. The tables themselves are a deterministic
automaton. Renumbering by token name, rule content and breadth-first state order gave one
identical canonical form from five saves (493 states, all reachable), and the lexer terminals,
rules and options also matched once references were resolved.

## Goals

- Save about 0.2 s per CLI process by loading committed tables instead of building them.
- Make the committed tables provably equivalent to `grammar.lark` in a deterministic test, since
  the bytes cannot be compared.
- Never change parse behavior, and never let a stale or foreign blob be used silently.

## Non-goals and anti-goals

- No runtime cache: the process never writes tables anywhere (no hidden state, no temp-directory
  pickle that another user could replace).
- No grammar change, no change to `parse_*` results, positions or errors.
- No byte-reproducible generation; that is not needed and not possible with Lark 1.x.
- Not a failure if tables are unavailable: the parser must still work by building them.

## Approaches considered

- A. Ship canonically verified tables, load with a hash-checked fallback (chosen).
- B. Lark's own `cache=` file: pickle in a writable temporary directory, hidden per-user state,
  a code-execution risk if the file is replaced, and the first run still pays the build. Rejected.
- C. Committed generated Python or Lark "standalone" parser: also not byte-reproducible, and a
  large generated source file replaces the data file with no verification gain. Rejected.
- D. Stop: legitimate, but the gain is the largest remaining parent cost and the guard is cheap.

## Design

**Artifacts** (package data in `src/amsforge/frontend/`):
- `parser-tables-<start>.bin` for `<start>` in `compilation_unit` and `start`, each the raw
  output of `Lark.save()` for the grammar built with the same options as today
  (`parser="lalr"`, `propagate_positions=True`). About 160 KB each.
- `parser-tables.json`: `{"format": 1, "lark_version": "1.3.1", "grammar_sha256": ..., "tables":
  {"<start>": {"file": ..., "sha256": <of the blob>, "canonical_sha256": <of the canonical form>}}}`.
  Mark `*.bin` as binary in `.gitattributes`.

**Loader** (`frontend/parser._parser`, the only place that builds a parser). On the first call
for a start rule, try to load, otherwise build exactly as today:
1. Load `parser-tables.json`; require `format == 1`, `lark_version == lark.__version__`, and
   `grammar_sha256 ==` the SHA-256 of the grammar text already read.
2. Read the blob, require its SHA-256 equals the recorded one, then `Lark.load(BytesIO(blob))`.
3. Any mismatch or error (missing file, bad JSON, version skew, load failure) falls back to
   `Lark(grammar, ...)`. The fallback is silent at runtime; the tests below make it loud.
Memoization and locking are unchanged. The blobs are Lark pickle, trusted exactly as the source
tree is trusted: they ship in the same package as the code and are integrity-checked against the
metadata that ships with them.

**Canonical form and generator** (`scripts/parser_tables.py`, importable by tests):
- `canonical_sha256(parser_or_blob)`: resolve memo references, then hash a JSON form with tokens
  by name, states numbered breadth-first from the start state with edges sorted by token name,
  reduce actions keyed by the resolved rule content, plus the resolved lexer configuration,
  rules and options. This is the spike's `canon.py` and `rest.py`, productionized.
- `python -m scripts.parser_tables` regenerates the blobs and the metadata. `--check` exits
  non-zero if they are stale and writes nothing.

**Guards** (`tests/frontend/test_parser_tables.py`):
1. Staleness: the metadata `grammar_sha256` equals the SHA-256 of `grammar.lark`; for each start
   rule, the canonical hash of a freshly built parser equals both the recorded canonical hash and
   the canonical hash of the committed blob. This is the proof that the shipped tables belong to
   this grammar.
2. Equivalence: a loaded and a built parser give equal trees or equal errors on a corpus of the
   repository's real sources (the project fixtures and the frontend test inputs).
3. Use: with a matching Lark version, `_parser` returns a loaded parser (no build); this fails if
   the fast path silently stops working.
4. Fallback: with a changed grammar hash, a different Lark version, a corrupted blob, or a missing
   file, `_parser` still returns a working parser, and the corrupted blob is not loaded.
5. The existing parser tests, including the memoization tests, pass unchanged.

**Release and docs**:
- Add both blobs and the metadata to `[tool.setuptools.package-data]`, to the required members in
  `scripts/release/package_check.py` (wheel and sdist), to `scripts/release/package_smoke.py`, and
  to `tests/release/test_package_smoke.py`.
- ADR-042 in `docs/DECISIONS.md`: shipped generated tables, why bytes are not compared, and the
  fallback policy. An acceptance addendum with the measured gain.
- Contributor note: a grammar change requires `python -m scripts.parser_tables`; the staleness
  test says so in its failure message.

## Verification

- The five guard tests above, plus the existing suite.
- The 10-pair end-to-end A/B on the gate workload against `main`. Revert rule: if the gain is
  under 0.1 s, do not merge.
- Release checks (package check and smoke tests) pass with the new files.
- Full non-container, non-CDR suite on the branch before merging.

## Risks

- A 320 KB binary in git, with noisy diffs on regeneration. Mitigation: it changes only when the
  grammar changes, and review relies on the canonical-hash test, not on reading the bytes.
- `Lark.load` is tied to the Lark version, and `pyproject.toml` allows `>=1.2,<2`. Mitigation: the
  exact version is recorded and the fallback covers every other version, at the old cost. The
  tables were generated on one Python version; they contain only dictionaries and strings, and the
  equivalence test runs on whichever Python the suite uses.
- Silent fallback could hide a lost speedup. Mitigation: guard 3.
- Pickle from a package file is only as trustworthy as the package; anyone who can edit it can
  already edit the code.
