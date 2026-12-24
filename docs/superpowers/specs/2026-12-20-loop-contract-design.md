# Loop Contract: Stage Envelope and Schema Policy

Date: 2026-12-20. Status: draft for owner approval.
Part 2 of 4 of the v1.0 "AI-driven spec-to-Verilog-AMS harness" work (order: spec check
(done, ADR-043), loop contract and schema policy, agent skill, compatibility policy).

## Intent

An AI agent converts a human-written spec to Verilog-AMS outside AMSForge and uses AMSForge
as the deterministic harness. The agent drives the stages itself (owner choice: "A, the agent
calls each command in turn"): analyze, compile, simulate, check. Today only `analyze` and
`check` return structured results. `compile` and `simulate` fail with free-form stderr text
(`file:line:col: error: AF5001: ...`, `amsforge simulate: ngspice: ...`), exit codes for the
same kind of failure are 1 or 2 depending on the path (`src/amsforge/cli.py`), a failed
`simulate` publishes no directory so the tool log is lost, and the vocabularies differ
(`supported/deferred/unsupported/invalid` against `pass/fail/error`). An agent parsing that
is fragile. This design gives every stage of the pure-analog loop one machine-readable
envelope with one status vocabulary, and states what AMSForge promises not to change.

## Goals

- `--format envelope` on `analyze`, `compile`, `simulate` and `check` prints one JSON
  envelope to stdout with a shared top level: tool identity, command, stage reached,
  `status` (`ok`, `failed`, `error`), diagnostics, artifacts, bounded log excerpts and the
  stage's native result.
- Failures of `compile` and `simulate` carry structured diagnostics with stable codes and,
  where the frontend or lowering knows it, the source span.
- A failed `simulate` returns bounded excerpts of the tool logs inside the envelope while
  still publishing nothing on disk.
- A written stability policy for diagnostic codes and loop-contract schemas, enforced by a
  test that every emitted code is registered.
- A short written procedure for the agent loop (what to do on `ok`, `failed`, `error`).

## Non-goals

- A single `gate`/orchestrating command (owner chose agent-driven stages).
- Any change to default text output, default exit codes, `analyze --format json`, the
  native `check` result, or any existing schema. The envelope is opt-in and additive.
- Mixed-signal and project (`--project`) flows, AC analysis, new verification semantics.
- The agent skill itself (part 3) and the broader CLI/config/artifact compatibility policy
  (part 4). This design's policy covers only the loop-contract envelope and diagnostic codes.

## Anti-goals

- The agent must never be told to change anything human-owned: the spec check file, its
  limits and tolerances, reference data, the testbench deck's analysis settings. The
  procedure says `failed` means "fix the model", never "relax the check".
- No guessing: where a failure cannot be classified, status is `error` with a code, never
  `ok` and never a invented `failed` cause.
- Log excerpts must not turn into an unbounded channel: fixed size, no raw binary.

## Constraints

- Python 3.11 standard library only; new code in `src/amsforge/loop_contract/`, wired into
  `cli.py` with minimal edits. Frontend semantics stay independent of ngspice details
  (AGENTS.md): tool-stage diagnostics are produced by the command layer, not the frontend.
- Existing tests for text output and exit codes must stay green unchanged.
- Docs, comments and commit messages in English.

## Approaches considered

- **1. Common envelope around unchanged native results (chosen by the owner).** `analyze`
  and `check` keep their native schemas, embedded under `result`. Costs a nested document and
  a status mapping table; breaks nothing.
- 2. Per-stage native schemas only plus a mapping document. Least code, but the agent keeps
  per-stage branching, which defeats the goal.
- 3. One new schema replacing all stage outputs. Cleanest, but a major change to the
  published `analyze` schema 1.0 and the new `check` 1.0.

Log handling: bounded excerpts inside the envelope (owner choice) rather than a retained
failure directory, which would break "a failed run publishes nothing".

## Design

### Flag

`--format {text,envelope}` is added to `compile` and `simulate` (default `text`);
`envelope` is added to `analyze` (`text,json,envelope`) and to `check` (new
`--format {native,envelope}`, default `native`, which is today's output). `--format json` on
`analyze` keeps meaning the native report. In envelope mode stdout carries exactly one
canonical JSON document and nothing is written to stderr except argparse usage errors, which
occur before the format is known; such failures exit 2 with text and no JSON, and the
procedure treats "exit 2 and stdout not JSON" as a harness error.

### Envelope (schema 1.0)

```json
{
  "schema_version": "1.0",
  "tool": {"name": "amsforge", "version": "0.4.0"},
  "command": "simulate",
  "stage": "ngspice",
  "status": "failed",
  "exit_code": 1,
  "diagnostics": [
    {"code": "AF7004", "severity": "error", "origin": "tool",
     "message": "ngspice exited with status 1", "span": null}
  ],
  "artifacts": [{"role": "ir", "path": "out.ir.json", "sha256": "..."}],
  "logs": [{"tool": "ngspice", "stream": "stderr", "excerpt": "...",
            "truncated": true, "total_bytes": 90321}],
  "result": null
}
```

- `exit_code` is the process exit code the same invocation returns; it is informational
  and `status` is authoritative. Default (text) exit codes are unchanged.
- `stage` is where the run stopped or finished: `analyze`, `ir`, `backend`, `source`,
  `testbench`, `openvaf`, `ngspice`, `output`, `check`.
- `origin` is `frontend`, `lowering`, `tool` or `check`. `span` is the existing span object
  (`file`, `start_offset`, ... ) or `null`.
- `artifacts` paths are written as given on the command line. It lists files the stage published, with SHA-256 (compile `--emit-ir`: the IR
  file; `--backend`: `model.va`, `model.cir`; simulate: files of the run directory;
  check with `--output`: the result file). Empty on failure.
- `logs` is present only for tool stages. Each excerpt is the last 4096 bytes of the stream
  decoded as UTF-8 with replacement (boundary-safe), with `truncated` and the true
  `total_bytes`. Maximum two streams per tool, tools `openvaf` and `ngspice`.
- `result` holds the stage's native payload when one exists: the analysis report for
  `analyze`, the check result for `check`; `null` otherwise.

### Status mapping

`ok`: the stage's product can be given to the next stage. `failed`: the model or its
inputs are at fault and the diagnostics say what to fix. `error`: AMSForge could not decide
(I/O, missing tool, internal failure); the agent stops and reports to a human.

| Stage outcome | status |
| --- | --- |
| analyze status `supported` | `ok` |
| analyze status `deferred`, `unsupported`, `invalid`, `error` | `failed` |
| compile or simulate: `IRBuildError`, `BackendLoweringError`, `IRValidationError`, `EventExecutionError` | `failed` |
| `SimulationError` stage `source`, `testbench`, `openvaf`, `ngspice` | `failed` |
| `SimulationError` stage `output`, unreadable source file, `OSError` | `error` |
| check status `pass` / `fail` / `error` | `ok` / `failed` / `error` |
| check input errors (invalid spec, unsupported run, ...; no native result) | `error`, `CHK-*` diagnostic, `result: null` |

(analyze `deferred` exits 0 today but is `failed` here because a deferred construct is
unavailable for execution; `exit_code` shows the real value.)

### Diagnostics

Frontend, IR and lowering diagnostics keep their `AF####` codes and spans, converted from
the existing diagnostic objects. New tool-stage codes (my call; `AF####` codes in `src/` and `docs/` end at `AF6001` today, so
`AF7xxx` is free): `AF7001` source unreadable, `AF7002` testbench invalid, `AF7003`
openvaf failed, `AF7004` ngspice failed, `AF7005` output could not be published. Check
diagnostics keep `CHK-*` codes. For `check` and `analyze`, envelope `diagnostics` holds
run-level diagnostics only; per-requirement and per-construct diagnostics stay inside
`result`, so nothing is duplicated.

### Stability policy (docs/LOOP_CONTRACT.md)

- A diagnostic code is never reused for a different meaning and never silently removed;
  retired codes stay in the registry marked retired. Message text is not part of the
  contract; agents must key on `code`.
- Envelope schema 1.0: adding optional fields or new enum values of `stage`, `origin`, new
  codes is a minor change (readers must ignore unknown fields); removing or renaming a field
  or changing the meaning of `status` is a major change with a new `schema_version` and a
  documented overlap period of at least one release.
- Nested native schemas (`result`) keep their own versions and policies.
- The registry is a table in `docs/LOOP_CONTRACT.md`; a test extracts every `AF####` and
  `CHK-*` literal from `src/` and fails when one is missing from the table.

### The agent loop (documented procedure)

1. `analyze` → on `failed`, fix the model using diagnostics; do not proceed.
2. `compile --backend ngspice` → on `failed`, fix the model.
3. `simulate` with the human-written deck → on `failed`, fix the model using the log
   excerpts; the deck's analysis settings are human-owned.
4. `check` with the human-written spec file (optionally pinned with `--expect-spec-sha256`)
   → on `failed`, fix the model; never edit the spec file, limits or reference data.
5. `error` at any stage, or exit 2 with non-JSON stdout: stop and report.
The attempt limit and stopping rule belong to the agent skill (part 3).

## Tests

- Envelope builder and validator: required fields, types, status/stage enums, excerpt
  truncation at 4096 bytes without splitting a UTF-8 sequence, `total_bytes`, canonical
  output and determinism.
- Per command, through `main([...])`: `analyze` (supported, deferred, invalid), `compile`
  (`--emit-ir` and `--backend`: success with artifact hashes; frontend failure with code
  and span; lowering failure), `simulate` (tool-stage failures with the tool subprocess
  replaced by a failing fake: `openvaf`, `ngspice` with log excerpts; `output` as `error`),
  `check` (pass, fail, error). Envelope `result` equals the native output of the same run.
- Regression: default text and exit codes of the existing CLI tests are unchanged; a test
  asserts `analyze --format json` bytes are identical before and after.
- Registry test (above) and a docs-contract test for `docs/LOOP_CONTRACT.md`.
- A synthetic loop test: `analyze` and `compile --emit-ir` on `gain.vams`, then `check` on a
  hand-built run, all in envelope mode; the real `simulate` end to end is skipped without
  openvaf and ngspice, as in the spec check.

## Documentation

New `docs/LOOP_CONTRACT.md` (envelope schema, mapping table, code registry, stability
policy, the loop procedure), an ADR in `docs/DECISIONS.md`, README and `docs/SPEC_CHECK.md`
cross references, and the v1.0 status line in `docs/ROADMAP.md`.

## Risks and open items for the builder

- Re-confirm `AF7001`–`AF7005` are still unused when implementing.
- `SimulationError` stage `source` and `testbench` meaning: confirm they are model/input
  faults (`failed`), as assumed in the mapping.
- Log excerpts and messages may contain absolute paths of the host; they are not redacted.
- Some existing failure paths print and `return 1` directly in `cli.py`; routing them
  through the envelope should be a small adapter, not a rewrite of those paths.
- Exit-code inconsistencies (1 versus 2) are documented, not fixed (non-goal).

## Left to the builder

Module layout inside `loop_contract/`, the adapter shape between exceptions and envelope,
canonical formatting details, and the registry table layout, within the constraints above.
