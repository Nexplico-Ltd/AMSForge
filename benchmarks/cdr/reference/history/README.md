# Preserved phase-clamping reference

`phase-clamping-v1.tar.gz` preserves every tracked `benchmarks/cdr` file at
code revision `99d7850048f113e87074d718f76b39bb71f3e1e8`, before the approved
reference repair. Members are relative to the benchmark root and retain exact
original bytes, including source, policy, golden, stimulus and provenance.

This historical baseline discards positive phase remainder at each crossing.
It is retained for integrity checks and reproduction, and is not the current
qualification reference. The independently reproduced defect and authorization
are recorded in `docs/acceptance/cdr-clock-crossing.md` and ADR-025.
