# Rust Mixed Co-Simulation Qualification

Date: 2026-10-20

Frozen product revision: `57087fdf907e6a61fd227893c2ba39581a4f65c3`. Later documentation commits are separate.

Retained evidence: `<amsforge-checkout>/artifacts/acceptance/rust-mixed-20261020/frozen-57087fd`. No release was published.

## Scope and physical gates

Explicit project Rust execution retains the Python coordinator and ngspice adapter. Mixed defaults remain Python. Each launcher runs the same installed cases twice, and each repeat compares actual Python and Rust output byte hashes: RC A2D/D2A feedback, held-real samples with ten exact 49,777-fs clock boundaries, source cross-only, half-step and D2A feedback. Existing native discontinuity/source-cross tests run with required-tool guards and no skips. Source roots retain the 1-fs independent oracle and original solver tolerances. Saved recording evidence is read and Rust source evidence is replayed without importing the extension. Unsupported source and large-feedback refusal controls must publish no result.

## Image and optional package identities

| Launcher | Image ID | Wheel SHA-256 | Sdist SHA-256 |
| --- | --- | --- | --- |
| docker | `sha256:3afad4fe0ae91b097f02ed59ae47f6257f80af6e645b063da5a568aadd3a0d8b` | `833182cf095fbb9726a2a6b963c10d5a6009e52de863c42a8da360a40d146722` | `b1a1f405969c3eb86aa15fe8984e82a8d0556cc8cedba97eaa93086298938cd9` |
| podman | `25d0380f52e769d22aadf41c666f7d5487bb57ec9be01e5935ad536b4e949e0f` | `833182cf095fbb9726a2a6b963c10d5a6009e52de863c42a8da360a40d146722` | `b1a1f405969c3eb86aa15fe8984e82a8d0556cc8cedba97eaa93086298938cd9` |

Both images use Python 3.12.3, rustc/cargo 1.75.0, live protocol 4 and the existing pinned native toolchain. Image build runs the locked native suite. `acceptance.json` retains complete commands, image IDs, harness hash, build identity and per-case canonical hashes. Both repeats and both engine selections must agree.

## Results

- Docker required acceptance: **1 passed in 149.21 s**, including two complete repeats.
- Podman required acceptance: **1 passed in 153.74 s**, including two complete repeats.
- Each engine/repeat executes **21 physical tests**, with **3 legacy cases deselected and no skips**. Eight physical test invocations cover both engines, both repeats and both launchers. Canonical case hashes also match across launchers.
- Locked native suite: **43 passed**, with no failures or ignored tests (`final-native.log`).
- Final installed-wheel/project-CLI and independent Python-only evidence checks: **2 passed in 35.16 s**. The earlier package/CI/install suite covers all 30 cases after the corrected live-protocol assertion; its two final checks passed in 148.78 s.
- Practical broader Python invocation: `15 failed, 3125 passed, 101 skipped, 6 errors in 1345.02s (0:22:25)`. The **21** environment-related failures/errors comprise 18 Git-dependent ADR-031 audit/freeze tests and 3 installed-wheel/revision checks requiring a writable checkout or Git. Their host reruns passed **12 + 6 + 3** tests. Other Git-dependent contract/license checks passed **54 tests, 1 optional skip** on the host. Thus no new unexplained regression remains; this is split-environment coverage, not a claim that the container invocation exited successfully.
- Across the split environments, the 3,304 collected Python cases resolve to **3,200 passed, 102 optional skips, and 2 explicit exclusions** (long full-CDR qualification and the baseline-failing native VCO). This aggregate counts the host replacements once.
- The initial full invocation was stopped during long CDR whole-system qualification before rerunning the practical scope with the review-fixed wheel. The practical invocation excludes that long full-CDR gate, the separately reproduced native VCO baseline failure, and the host contract/license files listed above. Unselected external-container/package cases remain optional skips; the required mixed gates above ran independently and cannot pass through skips.
- The existing native CDR VCO capability test observes **500 transitions instead of 4** in the development builder. The exact test from base `29dfdd5` reproduces the same failure. No tolerance, fixture or golden data was changed; this existing analog capability investigation remains separate.
- Fresh whole-branch review found two Important issues: schema-1.12 delayed edge reactivation and very large rational-time frame sizing. Both were reproduced before fixing, passed afterward, and are included in the revised native/Python verification and frozen physical gates. No deferred minor findings remain.

Full commands and diagnostic output are retained beside `execution-progress.md` and `evidence-index.json`. `packages/` retains the image-built wheel, sdist and build/dependency metadata; their hashes were checked after export. Qualification uses frozen installed product code plus the explicitly mounted, hashed harness. Final documentation-only commits do not alter that code.

## Reproduction

For each launcher, build `tests.integration.rust_runtime_containers.prepare_rust` from the clean frozen revision, then run:

```sh
AMSFORGE_REQUIRE_RUST_MIXED=1 \
AMSFORGE_RUST_MIXED_IMAGE=localhost/amsforge-rust-ci:LAUNCHER-REVISION12 \
AMSFORGE_RUST_MIXED_ARTIFACTS=/absolute/evidence/physics \
PYTHONPATH=src python3 -m pytest -q 'tests/integration/test_container_rust_mixed.py::test_repeated_rust_mixed_acceptance[LAUNCHER]'
```

Missing images/launchers fail under the required guard. Optional unselected container tests are not substitutes for these gates.

## Limits

Pure analog and legacy raw-source Rust mixed execution remain unsupported. No numerical tolerance, independent reference, language subset or synchronization rule was weakened. This qualification establishes correctness for the listed cases, not a mixed speedup, universal analog accuracy, event detection between unobserved solver points, M7.2 acceptance or release readiness. Remote CI configuration was added but its hosted run is not part of this local evidence.
