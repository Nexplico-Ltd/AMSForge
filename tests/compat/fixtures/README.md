# Frozen compatibility fixtures

Each directory `<format>/<version>/` holds artifacts written by the code at baseline, with a
`SHA256SUMS` file. They are never edited: a new version gets a new directory, and changing or
deleting a fixture needs an ADR (`docs/COMPATIBILITY.md`).

Origin of every fixture, and how to read it:

| Fixture | Origin |
| --- | --- |
| `analysis-report/1.0`, `loop-envelope/1.0` | real `amsforge analyze --format json|envelope` on `input.vams` |
| `check-result/1.0` | real `amsforge check` on a synthetic minimal run directory and `spec.json` |
| `harness-output/1.0` | real `harness.py init` and `stage analyze` with the fake `amsforge` of `tests/agent` |
| `ir/1.1`, `ir/1.9` | real `amsforge compile --emit-ir` on `input.vams` |
| `ir/1.0` | legacy module built in code and rendered by the real `render_ir_json` (the compiler no longer emits 1.0) |
| `spec-check-file/1.0` | hand-written to the documented schema (`ref.csv` is a placeholder reference) |
| `simulate-manifest/1.0` | `manifest.json` from the real `build_run_manifest` writer with synthetic tool versions; `trace.dat` and `testbench.cir` are hand-built (no ngspice run) |
| `probe-config/1.0` | hand-written JSON and YAML |
| `probe-recording/1.0` | real recording sink, `prepare_recording` and `render_recording_metadata` on a tiny event project (two observations) |

Output formats are checked as "the current output is a structural superset of the baseline"
(`tests/compat/fixtures.py:is_additive`); values are not compared. Absolute host paths in the
baselines are replaced by `/ABSOLUTE-PATH`. `state.json` of the harness has no `schema_version`
of its own.

Generate a new fixture with `python3 -m tests.compat.generate FORMAT VERSION`; the command
refuses to overwrite an existing one.

`.gitignore` ignores `*.cir`: add such fixture files with `git add -f`. `test_every_fixture_file_is_tracked_by_git` fails when a fixture file exists only on disk.
