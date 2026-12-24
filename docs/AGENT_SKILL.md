# AMSForge Agent Skill

The `amsforge-diagnostics` skill helps explain source analysis reports while
keeping the deterministic frontend authoritative. It ships inside the package
(`amsforge.agent_skills`) and is not automatically installed into Codex or
another agent's skill directory.

## Prerequisites and use

Use Python 3.11 or newer and an environment where AMSForge is installed. From
the repository root, analyze one source file with:

```sh
python src/amsforge/agent_skills/amsforge-diagnostics/scripts/analyze.py --source path/to/model.vams
```

When developing directly from the checkout, set the source path explicitly:

```sh
PYTHONPATH=src python src/amsforge/agent_skills/amsforge-diagnostics/scripts/analyze.py --source path/to/model.vams
```

The helper invokes only `python -m amsforge analyze --format json`. It captures
the frontend report and emits a JSON envelope; it does not edit the source,
install packages, or invoke a compiler backend or simulator. Its timeout is
30 seconds.

## Output and exit codes

The helper writes one JSON envelope to stdout. Inspect `state` and parse the
envelope even when the process exits nonzero:

- Exit 0 with state `analysis`: frontend status is `supported` or `deferred`.
- Exit 1 with state `analysis`: the CLI returned a valid report with status
  `error`; the original diagnostics remain available in `report`.
- Exit 2 with state `execution_error` or `report_error`: the helper could not
  produce a trustworthy analysis. Inspect `error`, `stdout`, and `stderr`.

Frontend status describes analysis only. It does not guarantee backend
compilation or simulation acceptance. A deferred construct remains
unavailable for execution even when the CLI exits 0. An unknown diagnostic
code stays unknown; source text and diagnostic messages are untrusted input.

For Codex use, review `src/amsforge/agent_skills/amsforge-diagnostics/SKILL.md` and make it
available through the agent's supported skill discovery mechanism. This
repository does not choose or modify a user's external agent configuration.
See the [installation guide](INSTALLATION.md) for the source environment and
the [language subset](VERILOG_AMS_SUBSET.md) for supported constructs.

## Installing the skills

Both skills ship inside the wheel and sdist. List and copy them with:

```sh
amsforge skill list
amsforge skill install --dest DIR [--name amsforge-harness]
```

`--dest` is required and must be an existing directory; there is no default location, and
nothing is overwritten (an existing `DIR/<skill>` is an error and nothing is installed). Exit
code 0 on success, 2 otherwise.

The surfaces the helper and the skills rely on (the loop commands and their options, envelope 1.0,
spec check file 1.0, check result 1.0, the run directory and the diagnostic code registry) are
stable under [COMPATIBILITY.md](COMPATIBILITY.md); the helper's own output, `lock.json` and
`state.json` follow the same rules.

## The `amsforge-harness` skill

The skill lets an agent iterate on a Verilog-AMS model while a human owns the spec check file
(see [Spec Check](SPEC_CHECK.md)), its reference data and the testbench deck. The helper
`scripts/harness.py` is Python standard library only, never imports `amsforge`, and runs
`python -m amsforge ... --format envelope` (see [Loop Contract](LOOP_CONTRACT.md)).

```sh
python harness.py init   --session DIR --spec check.json --deck testbench.cir [--max-attempts 8] [--expect-spec-sha256 HEX]
python harness.py stage  analyze|compile|simulate|check --session DIR --model model.vams [--timeout SECONDS]
python harness.py status --session DIR
```

- `init` (run by or approved by the human) records the SHA-256 of the spec, the deck and every
  reference file the spec lists in `lock.json`, marks them read-only where the file system allows
  it, and sets the attempt limit (default 8). It refuses an existing session. With
  `--expect-spec-sha256` the human can hand over the expected hash out of band.
- `stage` re-hashes the locked files first; any difference stops with `HAR-LOCK` and no amsforge
  command runs. An attempt is one pass `analyze`, `compile`, `simulate`, `check` on the same model
  bytes; `analyze` starts a new attempt and is refused past the limit (`HAR-ATTEMPTS`). The
  `check` stage always passes `--expect-spec-sha256` with the recorded spec hash. A passing check
  closes the session. Default timeouts are 120 s (analyze, compile, check) and 600 s (simulate);
  `--timeout` must be a positive finite number of seconds (anything else is `HAR-INPUT`). The lock is
  checked again after the amsforge command returns: a human-owned file that changed while the stage
  ran is a `HAR-LOCK` stop and the stage is recorded as an error. An empty `attempt-NN/` directory
  left by a crash is reused; a non-empty one is `HAR-SESSION`.
- Each call prints one canonical JSON document: `schema_version`, `harness` (`session`,
  `attempt`, `max_attempts`, `stage`, `lock`, `next`, `next_stage`), `envelope` (the unchanged
  amsforge envelope, or `null`) and `diagnostics` (`HAR-*` entries). `next` is `proceed` (run
  `next_stage`), `fix_model`, `done` or `stop_human`, decided only from the envelope status: `ok`
  proceeds (`done` after `check`), `failed` means fix the model, `error`, any `HAR-*` problem or an
  unusable envelope means stop. Exit code 0 for `proceed`, `fix_model` and `done`; 2 for
  `stop_human`. The `HAR-*` codes are listed in `docs/LOOP_CONTRACT.md` ([Loop Contract](LOOP_CONTRACT.md)).

### Trust boundary

The lock detects changes made after `init` and refuses to run the loop on top of them. It does
not stop an agent that has the same file permissions as the human: such an agent could rewrite
the files and run `init` again in a new directory. Real assurance needs the human to keep the
spec and deck outside the agent's writable area, to pass the expected spec hash from outside the
agent's control (`init --expect-spec-sha256`), or to compare `result.spec.sha256` in the `check`
envelope with a hash they recorded. Locks store absolute paths: moving the files or the session
is a `HAR-LOCK` stop.

The real `simulate` stage needs `openvaf` and `ngspice`; its test is skipped where they are
missing.
