# Harness procedure reference

## Session layout

```text
SESSION/
  lock.json            human-owned file paths and SHA-256 values, max attempts
  state.json           attempt number, stage statuses, model hash, closed flag
  attempt-01/
    analyze.envelope.json  compile.envelope.json  simulate.envelope.json  check.envelope.json
    backend/             compile output
    run/                 simulate output (what check reads)
```

`lock.json` and `state.json` are helper files: reading is fine, editing them
is forbidden. The `check` stage always passes `--expect-spec-sha256` with the
spec hash recorded at `init`.

## Output

One JSON document per call: `schema_version`, `harness` (`session`, `attempt`,
`max_attempts`, `stage`, `lock`, `next`, `next_stage`), `envelope` (the unchanged
amsforge envelope or `null`) and `diagnostics` (`HAR-*` entries with `code` and
`message`). Exit code 0 for `proceed`, `fix_model` and `done`; 2 for `stop_human`.

## Helper codes

| Code | What to do |
| --- | --- |
| `HAR-LOCK` | A human-owned file changed or is missing. Stop; do not restore it yourself. |
| `HAR-ORDER` | Stage out of order or repeated. Run the stage named by `next_stage`, or start `analyze`. |
| `HAR-ATTEMPTS` | The attempt limit is used up. Stop and report the last diagnostics. |
| `HAR-MODEL-CHANGED` | The model changed since `analyze`. Start a new attempt with `analyze`. |
| `HAR-CLOSED` | The check already passed. Report the result. |
| `HAR-TIMEOUT` | A stage exceeded its time limit. Stop and report. |
| `HAR-ENVELOPE` | amsforge produced no usable envelope. Stop and report the excerpt. |
| `HAR-SESSION` | The session is missing, exists, or its files cannot be used. Stop. |
| `HAR-INPUT` | An argument or input file is invalid. Fix the call, not the human files. |

amsforge diagnostic codes (`AF####`, `CHK-*`) are listed in `docs/LOOP_CONTRACT.md`
of the AMSForge repository; key on the code, not the message.
