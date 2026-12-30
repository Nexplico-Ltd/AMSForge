# Loop Contract

The loop contract lets an AI agent drive the pure-analog verification loop
(`analyze`, `compile`, `simulate`, `check`) from machine-readable results. It
adds an opt-in `--format envelope` to each command; default text output and exit
codes are unchanged. See the [design](superpowers/specs/2026-12-20-loop-contract-design.md),
ADR-044 and [Spec Check](SPEC_CHECK.md).

```sh
amsforge analyze model.vams --format envelope
amsforge compile model.vams --backend ngspice --output-dir backend --format envelope
amsforge simulate model.vams --testbench deck.cir --output-dir run --format envelope
amsforge check --run run --spec check.json --format envelope
```

Scope: standalone pure-analog sources. `--project`, `--bridges`, event-only and mixed
sources, and the options `--until-tick`, `--event-engine`, `--cosim-backend`,
`--solver-profile`, `--probe-plan` and `--recording-policy` are refused with a text error
and exit 2 (no JSON).

## Envelope

Exactly one canonical JSON document on stdout, nothing on stderr.

```json
{
  "schema_version": "1.0",
  "tool": {"name": "amsforge", "version": "0.4.0"},
  "command": "simulate",
  "stage": "ngspice",
  "status": "failed",
  "exit_code": 1,
  "diagnostics": [{"code": "AF7004", "severity": "error", "origin": "tool",
                   "message": "ngspice failed: analysis failed", "span": null}],
  "artifacts": [],
  "logs": [{"tool": "ngspice", "stream": "stderr", "excerpt": "analysis failed",
            "truncated": false, "total_bytes": 15}],
  "result": null
}
```

- `stage`: where the run stopped or finished: `analyze`, `ir`, `backend`, `source`,
  `testbench`, `openvaf`, `ngspice`, `output`, `simulate`, `check`.
- `origin`: `frontend`, `lowering`, `tool` or `check`. `span` is the source span object or `null`.
- `exit_code` is the process exit code of the same invocation and is informational;
  `status` is authoritative.
- `artifacts` lists published files (`role`, `path` as given on the command line, `sha256`).
  It is empty on failure.
- `logs` exist only for the `openvaf` and `ngspice` stages: the last 4096 bytes of each tool
  stream as UTF-8, with `truncated` and the true `total_bytes`. A failed `simulate` still
  publishes nothing on disk. Excerpts and messages may contain host paths and are not redacted.
- `result` holds the stage's native payload: the analysis report (`analyze`) and the check
  result (`check`). For `analyze` the envelope `diagnostics` mirrors the report's frontend
  diagnostics; for `check` requirement diagnostics stay inside `result`.

## Status mapping

`ok`: the stage's product can go to the next stage. `failed`: the model or its inputs are at
fault and the diagnostics say what to fix. `error`: AMSForge could not decide (I/O, missing
tool, internal failure); stop and report to a human.

| Stage outcome | status |
| --- | --- |
| analyze report `supported` | `ok` |
| analyze report `deferred` (exit 0), `unsupported`, `invalid`, `error` | `failed` |
| compile or simulate: IR build, lowering, AMS-IR validation failure | `failed` |
| simulate: openvaf or ngspice exited nonzero, no `model.osdi`, no analysis rows | `failed` |
| simulate: deck not UTF-8 or not binding the generated model (stage `testbench`, `AF7002`) | `failed` |
| simulate: source not valid UTF-8 | `failed` |
| unreadable or missing source, tool not found, output parent missing or destination exists, `OSError` | `error` |
| check `pass` / `fail` / `error` | `ok` / `failed` / `error` |
| check input errors (invalid spec, unsupported run); `result` is `null` | `error` |

Mixed-domain sources fail `simulate` with `AF5001` and exit code 2; every other failure of
`compile` and `simulate` exits 1; `check` exits 0, 1, 2 for `ok`, `failed`, `error`. The exit
code inconsistencies of the text commands (1 versus 2) are documented, not fixed.

## Code registry

Every diagnostic code that `src/` can emit is listed here (`HAR-*` codes come from the agent harness helper, not from amsforge); `tests/docs` fails when a code is
missing. Codes are active unless marked retired.

| Code | Meaning | Status |
| --- | --- | --- |
| `AF1001` | invalid syntax (also a source file that cannot be read in the text path) | active |
| `AF1002` | unexpected character | active |
| `AF1003` | unterminated construct | active |
| `AF1004` | unsupported preprocessor directive or macro | active |
| `AF1005` | invalid numeric literal | active |
| `AF2001` | duplicate or conflicting declaration | active |
| `AF2002` | undefined symbol | active |
| `AF2003` | operand or value that must be numeric is not | active |
| `AF2004` | invalid assignment or contribution target | active |
| `AF2005` | invalid event delay or empty delayed body | active |
| `AF2006` | indexed assignment target is unsupported | active |
| `AF2007` | case statement has more than one default item | active |
| `AF2008` | always process has a path without a positive delay | active |
| `AF2009` | invalid edge-triggered process | active |
| `AF2010` | invalid use of `ddt` in an analog process | active |
| `AF2011` | invalid vector range, index or initializer | active |
| `AF2100` | hierarchy or elaboration failure | active |
| `AF3001` | unsupported construct | active |
| `AF3002` | construct deferred to a later milestone (message names it) | active |
| `AF3003` | unsupported expression or construct | active |
| `AF3004` | unsupported event statement or array declaration | active |
| `AF3005` | unsupported use of a vector | active |
| `AF4001` | construct invalid in this expression or statement context | active |
| `AF4002` | statement kind not allowed in this process domain | active |
| `AF4003` | invalid process kind | active |
| `AF5001` | AMS-IR cannot be built or the source domain mix is not supported | active |
| `AF5002` | AMS-IR construction failed validation (reported at its source span) | active |
| `AF5101` | event execution error | active |
| `AF6001` | backend lowering error | active |
| `AF7001` | source file unreadable or not valid UTF-8 | active |
| `AF7002` | testbench deck invalid or not binding the generated model | active |
| `AF7003` | openvaf failed or could not be run | active |
| `AF7004` | ngspice failed or could not be run | active |
| `AF7005` | output could not be published | active |
| `AF7006` | AMS-IR failed validation | active |
| `CHK-SPEC-INVALID` | spec file violates schema 1.0 | active |
| `CHK-SPEC-HASH` | spec SHA-256 differs from `--expect-spec-sha256`, or the option is malformed | active |
| `CHK-RUN-INVALID` | manifest, deck hash or trace binding missing or inconsistent | active |
| `CHK-RUN-UNSUPPORTED` | the run is not a pure-analog `simulate` run | active |
| `CHK-TRACE-INVALID` | `trace.dat` is not a complete transient wrdata trace | active |
| `CHK-SIGNAL-UNKNOWN` | signal not in the trace | active |
| `CHK-SIGNAL-AMBIGUOUS` | signal name appears more than once in the trace header | active |
| `CHK-WINDOW-EMPTY` | no usable trace points inside the window | active |
| `CHK-NO-CROSSING` | the requested edge is not completed inside the window | active |
| `CHK-EDGE-POINTS` | too few trace points inside the edge | active |
| `CHK-LEVELS` | `"auto"` levels on a flat signal | active |
| `CHK-GAIN-DOMAIN` | zero input swing or mean, or no decibel value for the ratio | active |
| `CHK-REF-INVALID` | reference CSV malformed or not loaded | active |
| `CHK-REF-HASH` | reference file differs from its declared SHA-256 | active |
| `CHK-REF-SPAN` | trace time outside the reference time span | active |
| `CHK-OUTPUT` | `--output` destination exists or its parent is missing | active |
| `CHK-IO` | unreadable, unsafe or oversized input file | active |
| `HAR-LOCK` | a human-owned file differs from the session lock or is missing | active |
| `HAR-ORDER` | harness stage out of order or repeated within an attempt | active |
| `HAR-ATTEMPTS` | the harness attempt limit is reached | active |
| `HAR-MODEL-CHANGED` | the model file changed since `analyze` within an attempt | active |
| `HAR-CLOSED` | the harness session is closed after a passing check | active |
| `HAR-TIMEOUT` | a harness stage exceeded its time limit | active |
| `HAR-ENVELOPE` | amsforge produced no usable envelope for a harness stage | active |
| `HAR-SESSION` | harness session missing, already existing or unusable | active |
| `HAR-INPUT` | invalid harness argument or input file | active |

## Stability policy

- A diagnostic code is never reused for a different meaning and never silently removed.
  A retired code stays in this table marked `retired`. Message text is not part of the
  contract: agents must key on `code`.
- Envelope schema 1.0: adding optional fields, new `stage` or `origin` values or new codes is
  a minor change, and readers must ignore unknown fields. Removing or renaming a field or
  changing the meaning of `status` is a major change with a new `schema_version` and an
  overlap period of at least one release.
- Nested native schemas under `result` (analysis report 1.0, check result 1.0) keep their own
  versions and policies.
- This policy covers the envelope and the codes only. The wider CLI, configuration and
  artifact compatibility policy is [COMPATIBILITY.md](COMPATIBILITY.md); where the two differ,
  that document applies.

## The agent loop

Each step: read `status`; act only on `code`.

1. `analyze` → `failed`: fix the model using the diagnostics; do not continue.
2. `compile --backend ngspice` → `failed`: fix the model.
3. `simulate` with the human-written deck → `failed`: fix the model using the log excerpts.
4. `check` with the human-written spec file (pin it with `--expect-spec-sha256`) → `failed`:
   fix the model.
5. `error` at any stage, or exit 2 with stdout that is not JSON: stop and report to a human.

The agent must never edit the spec check file, its limits, tolerances or reference data, or
the deck's analysis settings: those are human-owned, and `failed` means "fix the model",
never "relax the check". The attempt limit and stopping rule are enforced by the `amsforge-harness` skill helper (see [Agent Skill](AGENT_SKILL.md)).
