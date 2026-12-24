# Contributing to AMSForge

For a clean installation and the supported example, start with
[docs/INSTALLATION.md](docs/INSTALLATION.md). Host tests use Python 3.11 or
newer and the exact versions in `requirements.lock`:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e . --no-deps --no-build-isolation
PYTHONPATH=src:. .venv/bin/python -m pytest tests -q
```

Release changes must preserve the package version, distribution-content
policy, and public qualification gates. Pull-request CI does not replace the
full Docker/Podman physical qualification required for a release candidate.
See [the 1.0.0 release checklist](docs/release/CHECKLIST.md).

AMSForge welcomes contributions in parsers, language semantics,
mixed-signal runtime design, ngspice/VAF integration, verification,
documentation, and benchmark models.

## Contribution Priorities

The early project prioritizes correctness over language coverage. A
small construct with strong tests is more valuable than broad but
ambiguous compatibility.

## Pull Request Expectations

A pull request that changes behavior should include: - motivation, -
relevant requirement/specification, - implementation summary, - tests, -
compatibility impact, - documentation changes, - known limitations.

Language support changes must update `docs/VERILOG_AMS_SUBSET.md`.

AMS-IR schema changes must update `docs/AMS_IR_SPEC.md`.

Synchronization changes must update `docs/COSIM_PROTOCOL.md`.

Architecturally significant decisions should be recorded in
`docs/DECISIONS.md`.

## Testing Layers

1.  Unit tests
2.  Per-construct language tests
3.  IR golden tests
4.  Backend lowering tests
5.  Runtime synchronization tests
6.  End-to-end integration tests
7.  CDR benchmark correlation tests

## Coding Guidance

Prefer typed interfaces, deterministic outputs, structured diagnostics,
explicit error types, and machine-readable reports. Avoid embedding
backend behavior in parser code.

## License

AMSForge is licensed under the [Apache License, Version 2.0](LICENSE).
By submitting a contribution, you agree that it is licensed under the
same terms, per Section 5 of the Apache License 2.0.
