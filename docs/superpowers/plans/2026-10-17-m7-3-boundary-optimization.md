# M7.3 Boundary Optimization Plan (revision 2 of the Rust event core candidate)

Status: **complete. Final post-review revision `bdabc01` passed the full gates and
both-launcher qualification. The owner instructed completion on 2026-10-17;
ADR-030 adopts the optional event-only engine. Python remains the default and
reference implementation. Historical revision `1586ab7` and failed attempt 1
remain in the acceptance record.**

Related: [M7.3 design](../specs/2026-10-16-m7-3-rust-event-core-design.md),
[original plan](2026-10-16-m7-3-rust-event-core.md),
[acceptance record](../../acceptance/m73-rust-event-core.md),
[handoff](../../M73_HANDOFF.md).

## 1. Why a revision is needed

Revision 1 (candidate revision `0e16e01`) completed the Docker matrices: 112 of 112
trials succeeded in each arm. The comparison status is **failed**. The primary
targets were missed by a wide margin: `event-delay-1` and `event-horizon-200000`
ran at 2.57x and 2.58x of the Python control instead of at most 0.80x, and RSS rose
about 30% in every event scenario. Podman was not measured. That result stands and is
retained as attempt 1. This plan describes a second candidate revision, not a
relaxation of any frozen target.

### Measured cost breakdown (Docker, instrumented trial, `event-delay-1`, 20,000 ticks)

| Cost (seconds) | Python control | Rust revision 1 |
| --- | --- | --- |
| Total execution scope | 33.95 | 70.87 |
| Interpreter dispatch (exclusive) | 18.86 | - |
| Wire decode (`json.loads` with object hook) | - | 28.69 |
| Record replay and validation (`_replay`, exclusive) | - | 19.69 |
| Native `advance` (includes rendering the JSON payload) | - | 12.95 |
| Trace JSON encoding (`trace.encode`) | 8.99 | 8.52 |
| Recorder append (`recording.append`) | 1.05 | 1.03 |
| Other execution overhead | about 5.3 | about 0.5 |

Transfer volume was 712,852,567 bytes in 3,165 batches for 1,960,098 trace records
(about 364 bytes per record). A host cProfile run (2,000 ticks) agrees: native
`advance` is about 3.5x faster than the Python dispatcher, but the Python side
decodes about 1.9 million tagged objects and re-validates about 324,000 rows, which
costs more than the interpreter work it replaced.

Instrumented timings include measurement overhead; they locate costs and do not
replace the ordinary-sample comparison.

### Conclusion

The Rust core is not the bottleneck. The bottleneck is that every record crosses the
boundary as tagged JSON, is rebuilt into a Python dict, is validated again, and is
then JSON-encoded a second time by the trace sink. Any design that still builds a
Python object per trace record cannot reach the 0.80x target, because the trace
encoder alone costs about 9 s of the 25 s control.

## 2. Design options considered

| Option | Python work per record | Estimated ratio to control | Verdict |
| --- | --- | --- | --- |
| A. Compact binary columns, Python still builds dicts and encodes | dict build and JSON encode remain | about 0.8-1.0 (marginal at best) | Rejected |
| B. Rust renders the final canonical trace lines; Python writes bytes and receives only the commits a recorder watches | none for trace records | about 0.35-0.55 | **Proposed** |

Estimate for B (seconds, instrumented): other overhead 5.3 + native compute and
rendering (to be measured in Task 1) + trace write 0.4 + recorder 1.0 gives roughly
12-17 s against a 34 s control, with roughly 27 s as the budget for 0.80x. The
estimate leaves margin for the unknown native cost. If Task 1 shows native compute
and rendering alone exceed 12 s, stop and record a no-go instead of continuing.

## 3. Required owner decision: a design amendment

Option B contradicts two sentences of the approved design, so it needs an explicit
amendment before any code is written:

1. "Keep canonical JSON serialization ... in their existing Python components."
   Option B moves the byte rendering of the two event traces into Rust. Equivalence
   stays testable: every rendered line must be byte-identical to the Python
   `TraceSink` encoder output, including the project mapper.
2. The adapter "replays" every record into the sinks and validates each one. Option B
   replaces per-record validation with batch-level invariants plus differential
   byte-equality tests. The extension is a pinned first-party artifact checked by
   digest, so this changes defense in depth, not the trust model.

Everything else is preserved: Python remains the default and the reference; no
fallback; exact event order; assignment-before-observation order; commit sequence;
bounded batches; deterministic artifacts; frozen targets and tolerances.

If the owner declines the amendment, the recommended outcome is to record the no-go
for revision 1 (Option A cannot meet the target by the estimate above).

## 4. Architecture of revision 2

**Rendering templates.** Python derives, for each event identity and trace kind, a
line template by encoding a real sample record with the actual sink encoder and
mapper, using placeholder integers, then splitting at the placeholders. Rust fills in
only the numeric fields. This makes byte equality hold by construction for key order,
escaping, separators and mapper behavior, for both the project sinks (sorted keys)
and the single-source legacy sinks (event keys in their historical order).

**Numbers.**
- Tick, delta and insertion sequence render as arbitrary-precision decimal.
- Reals render exactly as `repr(float)` does in Python: shortest round-trip digits, with
  Python's switch to exponent form below 1e-4 and at or above 1e16, `-0.0`, and
  integral values keeping `.0`. Rust gets the shortest digits from its own
  `LowerExp` formatting and applies Python's layout rules.
- Integers render as signed decimal.

**Batch format (private protocol 2).** One binary frame per call: a fixed header
(batch status, completed dispatches, trace line counts, byte lengths, first and last
event coordinates, first and last commit sequence), the event-line blob, the
assignment-line blob, then compact commit tuples only for targets the consumer
declared at construction (the recorder's watched symbols; none if no recorder).
Commits carry the global sequence, so omitted commits never renumber it.
An error record, if any, follows a valid prefix exactly as before.

**Python side.** `RustEventSession` validates the header and batch-level invariants:
status and counts, line counts equal newline counts, coordinates strictly after the
previous batch, commit sequence continuity, bounds, and that no data follows a
terminal error. It then appends the two blobs to the sinks without decoding them and
builds `EventCommit` objects only for the watched commits. `TraceSink` gains a
bytes-append method that keeps its lock, buffering, fsync and abort behavior.

**Memory.** Transfer memory stays bounded by the batch limits (4,096 dispatches,
1,024 records, 1 MiB defaults, to be revisited only if Task 7 shows per-call overhead
matters). No second full trace is retained. The RSS regression budget (control plus
max(5%, 4 MiB)) applies unchanged; revision 1 exceeded it by about 30%, so RSS is an
explicit checkpoint gate.

**Versioning and provenance.** The private protocol number becomes 2, the extension
distribution version is bumped, and engine provenance evidence records both. Saved
manifests from revision 1 must remain readable as historical evidence or fail
clearly; they must not validate as revision 2.

## 5. Tasks

Each task follows the project contract: write the failing test first, implement the
smallest change, run focused tests, and keep unsupported cases failing clearly.

1. **Native cost floor (stop/go gate 1).** Add a Rust benchmark that runs the
   `event-delay-1` program with output disabled, then with line rendering, at the
   production horizon. Report engine time and rendering time. Gate: engine plus
   rendering at most 6 s of the 34 s instrumented control equivalent (about 4.5 s
   ordinary). Otherwise stop and record a no-go.
2. **Amendment.** Done: design addendum added to the specification and attempt 1
   recorded in the acceptance record. No ADR entry is added, because an ADR is
   accepted only on adoption.
3. **Python-equivalent real and integer formatting in Rust.** Differential tests
   against `json.JSONEncoder` for integers (full signed 32-bit range), reals
   (subnormals, +/-0.0, 1e-5, 1e-4, 9.999999999999999e15, 1e16, powers of two,
   random bit patterns), and arbitrary-precision ticks.
4. **Template derivation and line rendering.** Property tests: for random events and
   assignments, the Rust line equals the Python sink output byte for byte, for the
   project mapper path and the single-source legacy path, including origin-mapped
   identities.
5. **Protocol 2 frame and Rust writer.** Cargo tests for frame layout, bounds,
   oversized single records, error-after-prefix, and pause/resume across forced batch
   splits.
6. **Python adapter and sink integration.** Batch-invariant validation, `TraceSink`
   bytes append, watched-commit delivery to the recorder, both publishers (project and
   single source). Corrupted frames (bad counts, truncated blobs, regressed
   coordinates, extra data after error) must raise `RustEngineError` and close the
   session.
7. **Parity suite.** Rerun and extend the existing parity tests: traces, assignments,
   state, observations and compressed recordings byte-identical per route; failure
   prefixes and spans identical; batch-size invariance; extended error parity.
8. **Host checkpoint (stop/go gate 2).** On the host, run `event-delay-1` at 2,000
   ticks for both engines (unprofiled, five repetitions) and compare RSS. Gate:
   wall ratio at most 0.70 and RSS within the frozen budget. Otherwise stop. Host
   timing is a screen only and never replaces the container matrices.
9. **Hygiene before measurement.** Commit everything, keep the tree clean, rebuild
   Docker and Podman images from the final revision, rerun the installed-container
   smoke (8 cases), FST (7), profiles, the focused suite, and the broad suite. This
   step previously caught a real defect (a manifest cross-check broke project runs),
   so it is mandatory. Disk space is tight (about 9-11 GB free on each filesystem):
   archive and delete each matrix's raw trials after its comparison is produced, and
   keep summaries, inputs and logs.
10. **Qualification.** Four sequential 112-trial matrices (Docker Python, Docker Rust,
    Podman Python, Podman Rust) with a new evidence root and the unchanged frozen
    criteria; never overwrite or retry attempt 1. Then `compare_rust` per launcher and
    the semantic and synchronization checks. About 2.7 hours with nothing else
    running (note the host currently runs a VPN client that uses about one core;
    disclose it or stop it with the owner's consent).
11. **Record and review.** Update the acceptance record with attempt 1 (failed, with
    the cost breakdown above) and attempt 2 (actual results), then request one fresh
    whole-branch review of the new boundary. Record a go or no-go. An ADR is accepted
    only on passing gates and the owner's approval.

## 5a. Gate 1 result (Task 1, executed 2026-10-17, host, Rust 1.75.0, release build)

`event-delay-1` at the production horizon (20,000 ticks, 680,034 dispatches), measured
with `native/event-runtime/examples/floor.rs` (`--features bench`, never in a wheel):

| Measurement | Seconds |
| --- | --- |
| Engine only, no record construction | 0.57 |
| Synthetic line rendering for 1.96 M trace lines (200 MB, template plus decimal numbers) | 0.14 |
| Engine plus rendering floor | about 0.7 |
| Revision 1 records built as `serde_json::Value`, then discarded | 9.4 |
| Revision 1 records built and serialized (matches Docker `rust.advance` 12.9 s instrumented) | 11.0 |

Gate (at most 4.5 s ordinary): **passed with more than 6x margin.** Nearly all of the
revision 1 native cost is per-record `Value` construction and JSON serialization, which
the Option B design removes. The rendering figure is synthetic (integer fields only);
Task 3 measures real-number formatting and Task 8 measures the real pipeline.

## 5b. Progress and Gate 2 result (executed 2026-10-17, host, Rust 1.75.0)

Tasks 1-8 are implemented: native number rendering (Task 3, 5 million values fuzzed
against `repr(float)` with zero mismatches), derived line templates and the native
writer (Tasks 4-5), protocol 2 frames, the Python adapter with batch-level validation
and corrupted-frame tests (Task 6), and the parity suite (Task 7: 591 passed, 5 skipped;
cargo tests pass). Documented deviations from the plan text:

- The extension distribution version was not bumped. The private protocol number (now 2)
  and the extension digest already identify the revision, and the distribution version
  must match the base package version.
- The instruction table protocol number also became 2, so one private protocol number
  covers both directions; revision 1 manifests (protocol 1) no longer validate.

Gate 2 (host screen, `event-delay-1`, five alternating repetitions per engine):

| Measurement | Python | Rust revision 2 |
| --- | --- | --- |
| Wall median, 2,000 ticks | 3.03 s | 1.26 s (ratio 0.42; gate at most 0.70) |
| Wall, 20,000 ticks, one run | 23.8 s | 5.46 s (ratio 0.23) |
| Peak RSS, 2,000 ticks | 45.5 MB | 46.0-46.5 MB (+1-2%; budget +max(5%, 4 MiB)) |
| events, assignments, state, compressed observations | - | byte-identical |

A first RSS reading was +5 MB. It came from `runtime_identity()` reading the whole
5.2 MB extension into memory to hash it; hashing now streams the file (test added).
Gate 2: **passed.** Host timing is a screen only; the container matrices decide.

## 6. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Float formatting differs from Python in rare cases | Task 3 differential tests over adversarial and random bit patterns; any mismatch is a stop condition |
| Mapper or key-order differences between routes | Templates come from the real encoder (Task 4), not a reimplementation |
| Removing per-record validation hides an extension bug | Byte-equality differential suite, batch invariants, pinned digest; disclosed in the acceptance record |
| Native cost floor already too high | Gate 1 stops the work early and cheaply |
| Host speedup does not carry to containers | Gate 2 is only a screen; the matrices decide |
| Measurement invalidated by late edits | Freeze code after Task 9; documentation-only commits afterward, stated in the record |
| Disk exhaustion during matrices | Archive-and-delete policy in Task 9 |

## 7. Out of scope

Mixed or analog Rust acceleration, relaxing any frozen target or tolerance, changing
the scenario set, making Rust the default, and any ADR acceptance without passing
gates and the owner's approval.

## 8. Effort estimate

Tasks 1-8: engineering work with two early stop gates. Tasks 9-11: about 1 hour of
image builds and gates plus about 2.7 hours of matrices, then a record and a review.

## 9. Evidence retained from attempt 1

Compressed archives and checksums are in `artifacts/m73-evidence/` (git-ignored):
`docker-control.tar.zst`, `docker-candidate.tar.zst`,
`docker-gates-and-compare.tar.zst`, `docker-environment.json`, `SHA256SUMS`.
Profiles are in `artifacts/m73-profile/`.
