# Post-v0.5 Roadmap Extension Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend ROADMAP and the matching PRD summary with the approved v0.6
through v1.0 sequence, dependencies and qualification criteria.

**Architecture:** This is one coherent documentation change. ROADMAP owns
detailed delivery checkpoints; PRD Section 10 summarizes the same sequence.
Future runtime and integration projects retain separate design and acceptance
cycles.

**Tech Stack:** English Markdown, Git, Python 3 and the existing pytest
documentation suite. No new packages or executable interfaces.

**Spec:** [Post-v0.5 Roadmap Extension](../specs/2026-10-13-post-v05-roadmap-design.md)

## Global Constraints

- The request's M0.5 label is interpreted as the existing v0.5 Agent Skill release.
- Existing M5.1 naming and evidence are retained rather than renumbered.
- M4.1 publication gates remain required before the v0.5 release.
- ADR-027 retains CP-PLL as optional external input.
- ADR-028 excludes CDR tests from CI; this planning update does not add them back.
- No native source mapping or speedup is qualified; prototype, equivalence and
  measurement exit criteria remain unmet.
- Frontend and AMS-IR semantics stay backend-neutral.
- The external co-simulation runtime remains the reference execution path.
- The analog solver remains ngspice.
- No speedup factor is presumed in this roadmap.
- Release labels express delivery order, not dates or claims of implemented support.
- No runtime, CLI, IR schema, accepted architecture decision, golden data, native
  build or CI selection changes are part of this documentation implementation.
- Each future subsystem follows a separate specification/plan cycle.

## Review Focus

The existing tests cover legacy contracts. Use the explicit document reviews in
Steps 4-5 for the following new planning requirements; do not add tests that
merely duplicate reversible prose edits.

1. A reader treating a planned milestone as current support must see explicit
   planned status and evidence-based adoption criteria.
2. A reader choosing Rust must see a conditional runtime experiment, complete
   workload measurement and retained Python reference semantics.
3. A reader choosing XSPICE must see the M5.1 no-go, actual binary capability
   requirements and the prohibition on silent engine fallback.
4. A reader selecting probes must see separate accepted-point, requested-time
   and event observations, plus sampling effects and type limitations.
5. A contributor following PRD must see the same release sequence as ROADMAP,
   without altered MVP acceptance, publication or CI gates.

---

## File Responsibilities

- Modify `docs/ROADMAP.md`, the current `Later Roadmap Candidates` section and
  the insertion point immediately before `M3.3`: delivery order, detailed
  checkpoints, deliverables, tests and exit criteria.
- Modify `docs/PRD.md`, Section 10 between the v0.5 description and the optional
  external CP-PLL paragraph: product summary and accurate M5.1 status.
- Verify with existing `tests/docs/test_milestone_alignment.py` and
  `tests/docs/test_prd_consistency.py`, plus the complete `tests/docs` suite.
- Do not modify tests, README, architecture decisions or implementation files.

### Task 1: Publish the Coherent Post-v0.5 Planning Sequence

**Files:**

- Modify: `docs/ROADMAP.md`
- Modify: `docs/PRD.md`
- Verify: `tests/docs/`

**Interfaces:**

- Consumes: the approved specification, existing M5.1 evidence, existing
  publication gates and source-of-truth ordering.
- Produces: matching English release headings and planning prose. No public
  runtime interface, schema or CLI flag changes.

- [ ] **Step 1: Establish the baseline and capture protected sections.**

Read AGENTS.md, README, PRD, ARCHITECTURE, the approved specification and relevant
ROADMAP sections. Inspect the existing documentation tests. Record the current
revision and worktree status; preserve unrelated changes. Run:

```bash
python3 -m pytest tests/docs -q
```

Expected on the current approved baseline: 23 passing tests. If it fails,
identify the cause before changing planning prose. Use the system Python that
already provides pytest; do not assume a local `.venv` exists.

- [ ] **Step 2: Extend ROADMAP using the approved specification.**

Replace the generic `## Later Roadmap Candidates` block with
`## Post-v0.5 Delivery Sequence`, containing the five-row release table from the
specification and the cumulative/conditional-research rules. Retain the existing
M5.1 section in place. Insert these exact release headings after M5.1 and before
the historical M3.3 section:

```text
## v0.6 — Signal Probing & Waveform Tooling
## v0.7 — Performance Engineering
## v0.8 — ngspice/XSPICE Integration
## v0.9 — Validated Language & Interoperability Expansion
## v1.0 — Stable Engineering Workflow
```

Mark each release `**Status:** Planned.` Use explicit `Dependencies`,
`Deliverables`, `Tests` and `Exit criteria` subsections. Include M6.1-M6.3,
M7.1-M7.3 and M8.1-M8.3 with the names and responsibilities in the specification.
For v0.9 describe candidate tracks requiring individual designs; for v1.0
describe compatibility and workflow stability for the qualified supported subset.

Carry the specification's observation-type distinctions, uninitialized state,
bounded storage, source identity, sampling effects, performance cost separation,
actual versus logical context-switch counts, conditional Rust adoption,
native-equivalence gates and explicit no-go outcomes into the relevant sections.
Link existing feasibility/mapping evidence using paths relative to ROADMAP.
Keep all earlier release sections, M5.1 evidence and historical checkpoint
records unchanged.

- [ ] **Step 3: Align PRD Section 10 with ROADMAP.**

Replace the generic later-candidates paragraph and future-tense M5.1 paragraph
with a concise post-v0.5 summary. Include the same five release names and order,
the chosen observation/performance/integration priority, conditional Rust and
native adoption, and separate design cycles for v0.9 tracks. Identify M5.1 as
investigated with a no-go for direct built-in candidates; retain the unmet
prototype, equivalence and measurement criteria and link its evidence.

Use subordinate prose or a table inside Section 10, preserving the PRD's ten
top-level sections. Preserve the preceding v0.5 paragraphs, the following
optional external CP-PLL paragraph and all remaining checkpoint sections.

- [ ] **Step 4: Review the new milestones against the specification.**

Check each release for a matching title, explicit planned status, dependencies,
deliverables, tests, exit criteria and limitations. Confirm all nine internal
checkpoint IDs appear in ROADMAP. Confirm Rust accelerates measured runtime
work while ngspice remains the analog solver; native adoption requires source
semantics and physical qualification, not merely available model libraries.

Check probing explicitly distinguishes passive observation from behavioral
bridges and documents possible solver-stop effects. Confirm analog/scalar CSV
and supported binary VCD scopes, initialization status, same-time event ordering,
bounded streaming and failure cleanup. Confirm numerical policies and reference
data are preserved. Check relative links resolve and prose contains no unfinished
placeholders, invented CLI flags, selected Rust dependencies or unsupported
performance claims.

- [ ] **Step 5: Verify consistency and protected scope.**

Run:

```bash
python3 -m pytest tests/docs -q
git diff --check
git diff -- docs/ROADMAP.md docs/PRD.md
git status --short
```

Expected: all existing documentation tests pass, no whitespace errors and only
the two intended documentation edits are task changes. Review the diff to
confirm PRD Sections 1-9, M4.1/v0.5 gates, M5.1 no-go evidence and historical
acceptance records are unchanged. Confirm both summaries use identical release
names/order and make no change to ADR-027, ADR-028 or ADR-029. The untracked
`docs/ngspice-47-manual.pdf` remains outside the change. No runtime regression
or physical simulation is needed for this documentation-only task.

- [ ] **Step 6: Commit and report the verified change.**

Stage only the two product documents, inspect the staged diff and commit:

```bash
git add docs/ROADMAP.md docs/PRD.md
git diff --cached --check
git diff --cached --stat
git commit -m "docs: extend roadmap beyond v0.5"
```

Report the updated files, actual passing test count and commit identity. Identify
M6.1 probe selection/identity design as the suggested next engineering task;
the roadmap update itself implements no new signal or execution capability.

## Execution Handoff

Recommended method: native inline execution. The task consists of two coupled
Markdown edits using established tests; delegation would add coordination without
providing independent implementation work. Review this plan and choose the
execution method before editing ROADMAP and PRD.
