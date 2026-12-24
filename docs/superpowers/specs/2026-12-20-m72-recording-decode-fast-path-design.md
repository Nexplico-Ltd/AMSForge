# M7.2 Recording Re-read Fast Path Design

Status: approved 2026-12-20 (amended the same day to record the prior attempt and a corrected estimate).

## Intent

M7.2 stays unaccepted because `event-probes-16` missed its frozen target
(`candidate <= 0.90 * control`). A paired re-measurement on current `main`
(Nix, Python event arm, five ordinary trials each, not the formal matrix) gave
7.658 s against a control of 8.404 s, a ratio of 0.911. `mixed-probes-16`
already passes (0.795). This design closes the event gap without changing any
target, validator or artifact byte.

## Finding

About 2.5 s of the 7.66 s is the re-read in `finish_project_recording`
(`probes/recording/project.py`): the run hashes its own recording and decodes
and checks all 64,048 rows. Within that pass, `strict_document`
(`probes/recording/policy.py`) takes 57% of the profiled time. Most of it is the
recursive `visit` walk that enforces a depth limit of 128, a node limit of
100,000, no cycles and string-only keys.

For text parsed by `json.loads` the cycle and key-type checks cannot fail. The
limits cannot fail when:

- `len(text) <= 100000`, because every node occupies at least one character and
  the walk raises only above 100,000 nodes; and
- `text.count('[') + text.count('{') <= 128`, because nesting depth cannot
  exceed the number of containers, and the walk raises only above depth 128.

Both counts over-approximate (brackets inside strings are counted), so the
shortcut is conservative.

## Prior attempt (2026-12-19) and why this differs

An earlier decode fast path (design `2026-12-19-recording-replay-decode-fast-path-design.md`,
record in `docs/acceptance/m82-boundary-measurement.md`) inlined scalar children in the walk,
hoisted field-name sets and precompiled the signal-id pattern. On the M8.2 gate workload
(6,107 rows, 0.25 s replay) it gained 0.02 s and was reverted as below its 0.05 s threshold.
This design differs in two ways: it removes the walk entirely when provably unfireable instead
of making it cheaper, and the workload is `event-probes-16` (64,048 rows, a 2.5 s replay), where
a per-row saving is 10 times larger in absolute terms. From the earlier split (walk about 24% of
the replay unprofiled), the expected saving is about 0.6 s, not the 0.7-1.0 s first estimated.
That estimate is unverified until the paired measurement. The earlier differential test
(`tests/probes/test_decode_equivalence.py`, a frozen copy of the old code) is reused.

## Goals

- Bring `event-probes-16` below the frozen target with margin (aim for a ratio
  near 0.80) by removing provably redundant work from the re-read.
- Keep the accepted and rejected sets of documents identical.

## Non-goals and anti-goals

- No change to frozen targets, tolerances or reference data.
- No skipped, sampled, deferred or trusted-writer validation. The re-read, the
  stream digest check and every per-row check remain.
- No change to recorded bytes, manifests or diagnostics (same error category,
  message and span for every rejected input).
- No Rust-arm or formal Docker/Podman qualification in this unit.

## Approaches

1. **Skip the walk when it provably cannot fire (chosen).** Equivalent by
   construction; largest single cost; small change.
2. Cheapen the write side (encoder, `validate_observation`, trace encoding).
   Larger and riskier; the previous candidate already took the easy gains.
3. Skip, sample or trust the writer for the re-read. Rejected: weakens a
   validator.

## Design

- In the JSON branch of `strict_document`, skip `visit` when both bounds above
  hold. Otherwise run the existing walk unchanged. YAML always walks.
- In `decode_observation`, compute the field-name set once at import (the
  encoder already has `_OBSERVATION_FIELDS`) instead of calling `fields()` per
  row.
- Other costs in the pass (`validate_observation`, `dataclasses.replace`) are
  left alone unless the measurement below misses its goal.

## Tests

- Differential test: for generated and hand-built JSON documents, the shortcut
  and the full walk accept and reject the same inputs with the same error text.
  Include nesting 128/129, 100,000/100,001 nodes, long strings full of
  brackets, duplicate keys, non-finite numbers and malformed JSON.
- Existing recording, codec and decode-equivalence tests pass unchanged.
- Recorded bytes for `event-probes-16` are identical before and after.

## Measurement and acceptance of this unit

Alternating paired runs of `event-probes-16` and `mixed-probes-16` on the
control and the change, same environment as the re-measurement above. The unit
is worth keeping only if the event ratio falls to 0.90 or below with the
mixed scenario not regressing. Formal acceptance still needs the full Docker
and Podman matrix (about 36 minutes per launcher per arm) and is a separate
decision.

## Left to the builder

Exact placement of the shortcut helper, and whether the cached field set lives
in `codec.py` or is shared with the encoder.
