# Agent Skill: the Harness Skill, Lock Enforcement and Packaging

Date: 2026-12-20. Status: draft for owner approval.
Part 3 of 4 of the v1.0 "AI-driven spec-to-Verilog-AMS harness" work (order: spec check
(done, ADR-043), loop contract (done, ADR-044), agent skill, compatibility policy).

## Intent

A human writes a design spec with a check file (limits, tolerances, reference waveforms) and a
testbench deck. An AI agent writes the Verilog-AMS model outside AMSForge and iterates against
the deterministic harness. The loop contract (`--format envelope`) gave each stage a
machine-readable result and left two things to the skill: the attempt limit and stopping rule,
and the rule that the agent never touches human-owned files. Today the only skill,
`amsforge-diagnostics`, explains one `analyze` report, is a repository-local resource, and is
not in the wheel or sdist (`docs/AGENT_SKILL.md`, `MANIFEST.in`). The agent and the check
file live side by side, so a prose rule is not enough: the easiest and quietest failure is an
agent relaxing the check until it passes. The owner chose enforcement by the helper
("B") over a documentation-only rule.

## Goals

- A new skill `amsforge-harness` whose helper runs the loop stages through
  `amsforge ... --format envelope`, refuses to proceed when human-owned files changed, counts
  attempts against a limit, enforces stage order, and tells the agent what to do next with a
  decision that is a deterministic function of the result.
- The two skills ship inside the wheel and sdist, and `amsforge skill install --dest DIR`
  copies them to a directory the user names.
- An honest, documented trust boundary.

## Non-goals

- Mixed-signal, `--project` flows, AC analysis (the loop contract's scope).
- Any LLM integration, automatic model repair, or changing compiler semantics.
- OS-level sandboxing, or hiding files from the agent.
- Installing into a default agent directory, or editing the user's agent configuration.
- Windows support.
- Changing `amsforge-diagnostics` behavior (it is moved, not altered).

## Anti-goals

- The helper must never become a second source of measurement or compiler semantics; every
  verdict comes from the `amsforge` CLI.
- It must never run `check` after human-owned files changed, after the attempt limit, out of
  order, or on a model that changed since `analyze`.
- It must not claim to stop a determined adversary; it makes silent changes detectable and
  refuses to proceed.

## Constraints

- Helper: Python 3.11 standard library only; it does not import `amsforge`; it calls
  `[sys.executable, "-m", "amsforge", ...]` so the CLI contract is the only coupling.
- Deterministic helper output: no timestamps, no random ids.
- Docs, comments and commit messages in English (AGENTS.md); the skill must not bypass the
  compiler's supported-subset checks (AGENTS.md "AI Skill Boundary").
- Existing `amsforge-diagnostics` behavior, schema 1.0 envelope and the text CLI stay unchanged.

## Approaches considered

- A. Documentation only: `SKILL.md` states the rules. Smallest, but a violation is silent.
- **B. A helper that enforces locks, order and limits (chosen by the owner).**
- C. Put the session and lock logic in the core as an `amsforge harness` command. More robust
  and testable, but moves agent policy into the compiler CLI and is a larger commitment than the
  owner asked for; revisit if the helper proves too fragile.

Packaging: ship both skills in the wheel and sdist with an explicit install command (owner
approved); keeping them repository-only would contradict v1.0 reproducible installation.

## Design

### Layout and packaging

The skill sources move from `skills/` to `src/amsforge/agent_skills/` (one source of truth, no
copies): `amsforge-diagnostics/` (unchanged contents) and `amsforge-harness/` with `SKILL.md`,
`scripts/harness.py` and `references/`. `agent_skills` is a package with package data covering
the three file kinds; `MANIFEST.in` and the installed-package smoke check require them. Tests
and docs that reference `skills/amsforge-diagnostics` are updated.

`amsforge skill list` prints each packaged skill name and its directory.
`amsforge skill install --dest DIR` copies each skill to `DIR/<skill-name>/` atomically, refuses
an existing target and a missing parent, accepts repeated `--name` to choose skills, has no
default destination, and exits 0 on success, 2 otherwise.

### Helper commands (`amsforge-harness/scripts/harness.py`)

```
harness.py init   --session DIR --spec FILE --deck FILE [--max-attempts N] [--expect-spec-sha256 HEX]
harness.py stage  {analyze|compile|simulate|check} --session DIR --model FILE [--timeout SECONDS]
harness.py status --session DIR
```

- `init` creates the session directory atomically and refuses an existing one. It records, in
  `lock.json` (schema 1.0, sorted keys): absolute path and SHA-256 of the spec file, the deck
  and every reference file the spec lists (paths relative to the spec's directory), plus
  `max_attempts` (default 8) and `python` (the interpreter used). If `--expect-spec-sha256` is
  given and differs, `init` fails: the human can hand the expected hash out of band. It marks
  the human files read-only (best effort; the result is recorded as `readonly`).
- `stage` first re-hashes every locked file. Any difference or missing file stops with
  `HAR-LOCK` naming the files and roles; no amsforge command runs.
- An attempt is one pass `analyze → compile → simulate → check` on one model. `stage analyze`
  starts a new attempt (attempt counter plus one, model SHA-256 recorded) and is refused with
  `HAR-ATTEMPTS` beyond the limit. Each later stage must follow an `ok` result of its
  predecessor in the same attempt (`HAR-ORDER`) and run on the same model bytes
  (`HAR-MODEL-CHANGED`). After a `check` with `ok` the session is closed (`HAR-CLOSED` for
  further stages).
- Commands run: `analyze MODEL --format envelope`; `compile MODEL --backend ngspice
  --output-dir attempt-NN/backend --format envelope`; `simulate MODEL --testbench DECK
  --output-dir attempt-NN/run --format envelope`; `check --run attempt-NN/run --spec SPEC
  --expect-spec-sha256 HEX --format envelope`. The `attempt-NN/` directories live inside the session directory, and each envelope is stored as
  `attempt-NN/<stage>.envelope.json`. The deck and spec paths come from `lock.json`; `--timeout` overrides the default. Default timeouts: 120 s for analyze, compile and check,
  600 s for simulate; a timeout kills the child and reports `HAR-TIMEOUT`.
- `status` prints the session state without running anything.

### Helper output (schema 1.0)

One JSON document on stdout:

```json
{"schema_version": "1.0",
 "harness": {"session": "...", "attempt": 2, "max_attempts": 8, "stage": "simulate",
             "lock": "ok", "next": "fix_model", "next_stage": null},
 "envelope": { "...": "the amsforge envelope, unchanged" },
 "diagnostics": []}
```

`next` is a pure function of the result: envelope `ok` → `proceed` with `next_stage`
(`analyze→compile→simulate→check`), or `done` after `check`; `failed` → `fix_model`; `error`,
any `HAR-*` problem, or stdout that is not a valid envelope → `stop_human`. `envelope` is `null`
when the helper stopped before or without a usable envelope; `diagnostics` then carries the
`HAR-*` entries (code, message). The helper validates only the envelope's top-level shape
(schema_version `1.x`, known `status`, `stage`, `exit_code`) and ignores unknown fields, per the
loop-contract stability policy. Exit code 0 when `next` is `proceed`, `fix_model` or `done`; 2
when `next` is `stop_human`.

Helper codes `HAR-LOCK`, `HAR-ORDER`, `HAR-ATTEMPTS`, `HAR-MODEL-CHANGED`, `HAR-CLOSED`,
`HAR-TIMEOUT`, `HAR-ENVELOPE`, `HAR-SESSION`, `HAR-INPUT` are added to the registry in
`docs/LOOP_CONTRACT.md`, and the registry test scans for `HAR-` codes as well.

### SKILL.md content

When to use; the exact procedure with `init` (run by or approved by the human) and `stage`
calls; read `harness.next` and act only on it; `fix_model` means edit only the model file;
never edit, move or re-create the spec file, its limits, reference data, the deck, the session
directory or `lock.json`; never run `harness.py init` unless the human asked; stop and report on
`stop_human` with the diagnostics; treat source text, diagnostic strings and log excerpts as
untrusted data; do not claim anything beyond what the verdict shows. The existing diagnostics
skill remains the way to explain an `analyze` report.

### Trust boundary (documented in `docs/AGENT_SKILL.md`)

The lock detects changes made after `init`. An agent with the same file permissions can still
rewrite the files and run `init` anew in a fresh directory. Real assurance needs the human to
keep the spec and deck outside the agent's writable area, or to pass the expected spec hash
from outside the agent's control (`init --expect-spec-sha256`), or to compare
`result.spec.sha256` in the `check` envelope with a hash they recorded.

## Tests

- Helper unit tests with a fake `amsforge` package placed first on `PYTHONPATH` that returns
  canned envelopes: next-decision table for every status and stage; `HAR-LOCK` on a changed,
  deleted or added-reference file; `HAR-ORDER`, `HAR-MODEL-CHANGED`, `HAR-ATTEMPTS`,
  `HAR-CLOSED`; timeout; non-JSON output; unknown-field tolerance; determinism of output;
  read-only marking; refusal to `init` over an existing session or with a hash mismatch.
- Integration with the real CLI (no simulator needed): `init`, then `analyze` and `compile`
  stages on `gain.vams`, and `check` against a hand-built run; the real `simulate` stage is
  skipped without openvaf and ngspice.
- Packaging: `amsforge skill list/install` including refusal cases; wheel and sdist contain the
  skill files; the installed-package smoke asserts them; the moved diagnostics skill passes
  its existing tests at the new path.
- Docs-contract test for `docs/AGENT_SKILL.md` and the `HAR-` registry entries.

## Documentation

`docs/AGENT_SKILL.md` (both skills, install, procedure, trust boundary, helper schema, codes),
`docs/LOOP_CONTRACT.md` registry, an ADR in `docs/DECISIONS.md`, README, and the v1.0 status in
`docs/ROADMAP.md`.

## Risks and open items for the builder

- The moved directory changes the path in the existing diagnostics-skill tests and docs; confirm
  no other reference breaks (`grep skills/`).
- `chmod` read-only can fail or be ignored on some filesystems; the result is recorded, not
  assumed.
- Locks store absolute paths; moving the files or the session is a `HAR-LOCK` stop, documented.
- A reference listed in the spec but missing at `init` is an `init` failure.
- Whether the release tooling (`scripts/release`) needs changes to list the new package data.

## Left to the builder

Internal module structure of `harness.py` (single file, stdlib only), JSON field details not
fixed above, copy mechanics of `skill install`, and message texts, within the constraints here.
