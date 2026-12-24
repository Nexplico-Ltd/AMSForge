# Docker Synchronization Investigation: Non-Executable Temporary Objects

Date: 2026-10-27.
Status: Root cause established by controlled mount-option tests. Corrected Docker
physical probes and repeated RC execution pass. No product/runtime code changed.

## Finding

The previously reported Docker synchronization failure was caused by the auxiliary
validation command's temporary-filesystem options. In the measured Docker
configuration, `--tmpfs /tmp:rw,size=256m` produces a `noexec` mount. OpenVAF
successfully compiled the OSDI object into pytest's default `/tmp` workspace, but
ngspice could not map that object for execution.

The retained native messages show the first failure:

```text
Error opening osdi lib ".../model.osdi": ...: failed to map segment from shared object
Error: Library .../model.osdi couldn't be loaded!
```

The later messages report unknown model `af_model`. No initialization-data or
voltage callbacks arrive, leaving the adapter's initial values and vector set
empty. The final exception, `missing or nonfinite source cross voltage`, is a
secondary symptom. This evidence does not establish a synchronization algorithm,
callback ABI, or analog-equation defect.

The earlier M8.1 record accurately retained failed runs but classified the
remaining limitation too broadly as an unqualified Docker synchronization path.
This follow-up corrects that interpretation without changing historical logs,
qualification indexes, numeric criteria, golden data, or compiler semantics.

## Controlled comparison

All comparisons use immutable image
`sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f`
and the unchanged source at `f9565c8`. The selected single case is
`test_initial_zero_touch_and_plateau_have_one_opposite_departure[step0]` from
`tests/backend/test_ngspice_source_cross_physical.py`.

| Launcher and temporary mount | Observed outcome |
| --- | --- |
| Docker, `rw,size=256m` | Mount contains `noexec`; OSDI loading fails; source-cross initialization fails. |
| Docker, `rw,exec,size=256m` | Mount has no `noexec`; unchanged test passes. |
| Podman, `rw,size=256m` | Mount has no `noexec`; unchanged test passes. |
| Podman, `rw,noexec,size=256m` | Same OSDI mapping failure and secondary source-cross exception reproduce. |

Mount options were read from `/proc/mounts`. These are measured properties of
this environment, not a claim about every Docker/Podman configuration.

Initial diagnostic runs passed while recording raw callbacks. Those runs also
set pytest's base temporary directory to the executable `/artifacts` bind mount.
That location change was a confound; the result was not evidence of a timing race.
The subsequent single-variable `exec`/`noexec` comparison establishes the cause.
A failure-only pytest hook then captured the original ngspice error messages
without changing production callback implementations.

## Correct execution conditions

Generated native objects must reside on a filesystem from which the loader can
map executable segments. For these pytest fixtures, an executable artifact bind
mount can hold generated objects while `/tmp` keeps its existing mount policy:

```sh
python -m pytest tests/backend/test_ngspice_source_cross_physical.py \
  --basetemp /artifacts/physical -q -p no:cacheprovider
```

The existing safe OSDI symlink under `/tmp` does not change the target file's
mount policy. Moving only the symlink does not make a non-executable target
loadable.

Alternatively, an explicitly executable temporary mount supports tests that
compile and load directly under `/tmp`:

```sh
docker run --rm --network none --read-only --user 0:0 \
  --tmpfs /tmp:rw,exec,nosuid,size=256m \
  -v CHECKOUT:/workspace:ro -v ARTIFACTS:/artifacts -w /workspace \
  -e PYTHONPATH=/workspace/src:/workspace -e PYTHONDONTWRITEBYTECODE=1 \
  -e AMSFORGE_REQUIRE_NGSPICE_COSIM=1 \
  --entrypoint /opt/amsforge/venv/bin/python \
  sha256:25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f \
  -m pytest tests/backend/test_ngspice_source_cross_physical.py \
  tests/backend/test_ngspice_crossing_physical.py \
  tests/backend/test_ngspice_discontinuity_physical.py \
  -k 'not legacy' -q -p no:cacheprovider
```

`CHECKOUT` and `ARTIFACTS` denote absolute host directories; create the writable
artifact directory first. This is a corrected temporary validation invocation,
not a global Docker configuration change or a new default runtime policy.

## Verification

With `rw,exec,nosuid,size=256m` on `/tmp`:

- The original single Docker case also passes without instrumentation when
  `/tmp` remains `noexec` and `--basetemp /artifacts/artifact-control` is used.
- All 21 existing source-cross, crossing and discontinuity physical tests pass
  in Docker; 3 legacy cases remain deselected by the unchanged selection.
- `tests/backend/run_ngspice_cosim.py` completes twice through `1/250`.
- `synchronization.ndjson`, `events.ndjson`, `assignments.ndjson` and `state.json`
  are byte-identical across the two RC runs.
- The Podman negative control with explicit `noexec` fails as expected and
  records the same native loader error. It is an intentional control, not a
  passing execution result.

Local raw evidence is retained under
`artifacts/docker-sync-tmpfs-20261027/` in the implementation worktree. It includes
mount records, plain and instrumented runs, failure-state messages, generated
fixtures, both RC runs, and a hash index. These are local retained artifacts,
not newly published CI/release evidence. The evidence-index SHA-256 is
`b2527d33e5845f44e4c03767d2961021b7c05c5d1642f72cd27c54639ceb023d`.

The repository's existing runtime, test assertions, numerical tolerances, build
pins and reference files are unchanged. M8.1's frozen wheel and acceptance index
remain unchanged. Full source/profile rebuilding, M8.2 native code-model mappings
and M8.3 adoption remain outside this investigation. An optional future change
could surface native OSDI loading errors earlier than the downstream missing
voltage diagnostic; it is not needed to correct this invocation.
