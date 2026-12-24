# Recording replay decode fast path: design

Status: awaiting approval. Size: small change (one module pair, no schema or behavior change).

## Intent

`validate_worker_result` takes 0.39 s of a 2.05 s gate-workload run (M8.2 `m82-rc-feedback`,
`--cosim-backend rust-native`). 0.25 s of that is the parent re-reading and re-validating all
6,107 recorded observations (2.2 MB, about 40 microseconds per row) in
`RecordingReader.iter_observations`. That replay is the parent's independent check on an
untrusted worker, so it must stay. The goal is to make the same checks cheaper, never to make
them fewer.

Measured split of the 0.25 s replay (best of 5, in-process):

| Piece | Time |
| --- | ---: |
| `json.loads` of every row | 0.034 s |
| `strict_document` (parse plus structure walk) | 0.094 s |
| `decode_observation` (adds dataclass build and `validate_observation`) | 0.209 s |
| Whole `iter_observations` (adds sequence, ordering and signal checks) | 0.248 s |

The structure walk in `strict_document` makes about 19 recursive calls per row, almost all on
scalar children. `decode_observation` rebuilds the dataclass field-name set on every row, and
`validate_observation` calls `re.fullmatch` with a pattern string on every row.

## Goals

- Reduce the replay by about 0.1 s (about 5% of end-to-end) with byte-for-byte identical
  accept and reject behavior.
- Prove the equivalence with a differential test, not by inspection.

## Non-goals and anti-goals

- No sampling, skipping or weakening of any validator, and no trust in the worker's own digest
  as a substitute for replay (AGENTS.md hard rules).
- No schema, format or error-message change. A row that was rejected with a given error
  class, code and message must be rejected with exactly the same.
- No parallelism or multiprocessing (spawn cost exceeds the 0.25 s being saved; the work is
  GIL-bound).
- Not in scope: the other 0.15 s of validation (re-elaboration, `prepare_saved_recording`,
  hashing), and `_revalidate_native_worker` (0.06 s).

## Approaches considered

- A. Same checks, cheaper decode (chosen): keep every check, remove per-row recomputation and
  per-scalar recursion, guard with a differential test. Estimated gain 0.08 to 0.12 s.
- B. Overlap the replay with the other validation work: the rest is CPU-bound Python under
  the GIL, so the gain is below 0.05 s. Rejected.
- C. Stop: legitimate, but A is cheap enough and testable.
- Rejected outright: sampling or skipping the replay, or trusting the worker's digest.

## Design

Three mechanical changes, all semantics-preserving:

1. `policy.strict_document`: in the nested `visit`, handle scalar children inline instead of
   recursing. For a scalar child, do exactly what the recursive call did first: increment
   `count`, and raise the same `ValueError('configuration nesting or expansion limit')` if
   `depth + 1 > 128` or `count > 100000`. Containers (`dict`, `list`) still recurse, including
   the cycle and non-string-key checks. This benefits every `strict_document` caller.
2. `codec.decode_observation`: replace the per-row `{field.name for field in fields(Observation)}`
   and the per-row `required` set literal with module-level constants computed once (the module
   already caches `_OBSERVATION_FIELDS`).
3. `codec.validate_observation`: use a module-level precompiled pattern for the signal identity
   instead of `re.fullmatch` with a pattern string. The pattern text is unchanged.

Nothing else in `validate_observation`, `rational`, `iter_observations` or the reader changes.

## Verification

- Differential test (`tests/probes/test_decode_equivalence.py`): the test file keeps
  a reference copy of the previous `strict_document` and `decode_observation` (frozen, labelled
  as the oracle) and asserts, for every input, either equal decoded rows or an identical
  exception class, `code` and message. Inputs: rows produced by `encode_observation` for every
  operation and acquisition, plus mutations of each: delete each field, add an unknown field,
  duplicate a key, replace each value by each other JSON type, `NaN` and `Infinity` literals,
  nesting depth 128, 129 and 130, node count at 99,999, 100,000 and 100,001, invalid UTF-8,
  empty and non-object lines, and an oversized record.
- The existing recording, probes and inspection tests must pass unchanged.
- Gain measurement: the 10-pair alternating end-to-end A/B used for the earlier changes,
  plus the in-process replay timing, recorded in the acceptance document. If the gain is
  under 0.05 s, the change is reverted and recorded as not worthwhile.
- Full non-container, non-CDR suite on the branch before merging, run before the merge this
  time.

## Risks

- This is security-relevant decoding. Mitigation: the differential test, and keeping the
  change to constant hoisting and inlined scalar handling with no logic rewrite.
- The gain may be smaller than estimated. Mitigation: the revert rule above.
