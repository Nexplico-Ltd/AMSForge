# AGENTS.md --- AI Engineering Contract

This file defines how Codex CLI/Claude Code and other coding agents should work on
AMSForge.

## Communication & Language

1. **Conversation Language**: Reply to the user in Japanese regardless of the language they use in their input.
2. **Documentation Language**: All project documents, code comments, configuration files, and commit messages must be written in pure English.
3. **Japanese Correction**: If the user writes Japanese with incorrect syntax or grammar, politely point out the mistake and provide the correct form before responding.

## Mission

Implement AMSForge incrementally as a reliable engineering tool. Do not
turn the project into an LLM-only source translator. Translation
semantics must live in deterministic, testable code.

## Required Workflow

For every non-trivial change:

1.  Read `README.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, and the
    relevant specification.
2.  Identify the requirement or milestone being implemented.
3.  Inspect existing tests before changing behavior.
4.  Write or update tests for the intended semantics.
5.  Implement the smallest coherent change.
6.  Run focused tests.
7.  Run the broader regression suite when practical.
8.  Update documentation if a public behavior, supported construct, IR
    schema, or architectural decision changes.
9.  Report unsupported assumptions explicitly.

## Hard Rules

-   Never silently translate an unsupported Verilog-AMS construct.
-   Never use an LLM-generated approximation as compiler semantics.
-   Never modify golden/reference data merely to make a failing test
    pass.
-   Never weaken numeric tolerances without documenting the reason.
-   Preserve source locations through parsing and IR generation.
-   Keep front-end semantics independent of ngspice-specific
    implementation details.
-   Backend-specific workarounds belong in backend adapters/lowering
    passes.
-   New supported language constructs require construct-level tests.
-   New cross-domain behavior requires synchronization tests.
-   Prefer small, reviewable commits.

## Source of Truth Order

When requirements conflict, use:

1.  Explicit accepted architecture decision in `docs/DECISIONS.md`
2.  `docs/PRD.md`
3.  Technical specifications in `docs/`
4.  `README.md`
5.  Existing implementation

If code conflicts with the specifications, do not assume the code is
correct.

## Agent Task Template

Before coding, summarize:

``` text
Goal:
Relevant requirement:
Files likely affected:
Tests to add/update:
Risks/ambiguities:
```

After coding, summarize:

``` text
Implemented:
Tests executed:
Results:
Known limitations:
Documentation changed:
Suggested next task:
```

## Definition of Done

A task is not done until: - code is deterministic, - relevant tests
pass, - unsupported cases fail clearly, - documentation remains
consistent, - no generated build artifacts are accidentally committed.

## AI Skill Boundary

The future AMSForge agent skill may: - analyze source files, - explain
diagnostics, - select compilation/simulation workflows, - propose
mappings, - generate test scaffolding, - run supported tool flows, -
interpret correlation reports.

It must not bypass the compiler's supported-subset checks.
