# M4.1 Publication Review

**Status:** In progress; no repository visibility or release publication authorization is implied.
**Review date:** 2026-10-04
**Reviewed publication scope:** Local `main` ending at `221f09a84efe93e6d0fc582cbb5c1cc72c87535d`, its reachable Git history, and the tracked source/documentation/test/benchmark/container files at that revision.
**Intended initial Git ref:** `main`. Do not include other local branches or the stale `origin/main` ref without an explicit scope review. No release tag existed during this review.

## Git history and current-file review

The review enumerated local and remote-tracking refs. Gitleaks 8.30.1 was
downloaded from the official `gitleaks/gitleaks` release and verified against
its published Linux x64 SHA-256:

```text
version: 8.30.1
archive: gitleaks_8.30.1_linux_x64.tar.gz
sha256: 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
```

The history scan used `gitleaks git --log-opts="--all --full-history"` and
the working-tree scan used `gitleaks dir --max-archive-depth=3`. Both returned
exit code 0 with zero findings. Secret output was redacted and captured; no
finding contents or author values were printed. The empty JSON scan report hash
was `37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570`.
Private temporary reports were written to `/tmp/amsforge-m41-gitleaks-history.json`
and `/tmp/amsforge-m41-gitleaks-files.json` and are not release artifacts.

The history contains three distinct commit identities: one GitHub noreply
identity and two identities using other email addresses. The owner explicitly
confirmed that existing author metadata in the `main` history is intended for
public release. Preserve it. This does not include other branches in the
publication scope.

The tracked historical archive
`benchmarks/cdr/reference/history/phase-clamping-v1.tar.gz` is an intentional
preserved reference bundle, not a build output. The initial sdist policy omits
benchmarks and the archive; the GitHub source repository retains them for
qualification history. No submodules or checked-in compiled native binaries
were listed by the file inventory.

The scan covers credential patterns, not every form of confidential or
personal content. Commit-message, benchmark-origin, and publication-rights
review is recorded alongside third-party dispositions below and in the
inventory. Re-scan the final candidate refs and generated distributions after
all M4.1 changes; this result applies only to the revision stated above.

## Review findings

| Area | Finding | Disposition |
| --- | --- | --- |
| Credentials | No Gitleaks findings in the reviewed history or current tree. | No credential remediation identified by this scan. |
| Personal information | Commit metadata contains three identities. | Owner approved preserving existing metadata on `main`; do not rewrite history to remove it. |
| Confidential material | No item was established by the automated scan. | Manual content review continues for external benchmark and tool inputs; scanner success alone is not clearance. |
| Publication rights | Current source excludes copied CP-PLL models under ADR-027; historical commits still contain upstream/adapted copies with incomplete notice evidence. | Blocking for affected public history: obtain adequate rights evidence for intended public refs or use an initial source snapshot excluding affected history. Current-tree exclusion alone does not resolve this finding. |
| Publication rights | Downstream ngspice patches were authored for AMSForge, as confirmed by the owner on 2026-10-10. All eight touched upstream paths use Modified BSD terms under pinned COPYING; original project contributions use the root Apache-2.0 license. | Resolved for patch source distribution: retain `docker/ngspice/NOTICE.md`, source headers, and build-retained upstream notices. Final release publication authorization remains required. |
| Git scope | Local topic branches and a remote-tracking ref are not the proposed publication refs. | Only `main` is currently proposed. Review any additional ref before pushing it. |

## Review identity and re-review

This record was drafted while M4.1 work was isolated at base revision
`221f09a84efe93e6d0fc582cbb5c1cc72c87535d`. Its scan result does not claim
coverage of later commits. Review each added or changed distribution file and
each commit after this base before selecting a release candidate. Then repeat
the full history and archive-aware file scan against the exact intended refs.

Owner confirmation of remaining publication-rights findings, the final
intended refs, and the security reporting channel is outstanding. This is an
engineering publication review, not a legal certification.

## Minimal-container candidate incremental review

Local engineering candidate: `0281b1711f74eaffd4931a88b6c65a9d164caae3`.
This does not select additional public refs or authorize publication.

The added native build inputs are immutable Ubuntu Noble, an authenticated
apt snapshot with direct package pins, fixed OpenVAF/ngspice source archives,
the recorded OpenVAF reference clang patch, and complete built-tool records.
The profiles install the exact Python dependency lock. Native source and
binaries remain outside the Python distributions. Containers are built by
users; no AMSForge image publication is proposed. Exact installed component
license metadata and retained native notices were captured from the locally
built Docker CI image. File-level ngspice evidence is recorded in the inventory;
patch authorship and CP-PLL rights findings remained open at that review date.
The subsequent patch disposition is recorded below.

Gitleaks 8.30.1 separately scanned reachable candidate `HEAD --full-history`,
a clean exported tracked snapshot, and the actual candidate wheel/sdist with
archive depth 3 and complete redaction. All three scans returned exit 0 with
zero findings. Reports are private temporary files, not release artifacts.
The wheel and sdist were separately installed and exercised in clean local
virtual environments without host site packages, including a rebuild from
the actual sdist. Their exact hashes and Python identity are recorded in the
minimal-container candidate record. Local results do not establish hosted
runner qualification, reporting-route activation, or distribution rights.

This result covers the candidate above. A later documentation commit or
selected public ref requires its own incremental review and fresh scan;
artifact hashes must continue to identify the revision that built them.

## Corrected local candidate

Candidate `e3252c0a63e4978d55e38b339e73a94ab825661e` contains the fixture runner
and synthetic pytest root corrections plus earlier candidate documentation.
Its actual wheel/sdist clean installations passed locally and under Docker
and Podman CI Python 3.12.3. Gitleaks reachable HEAD history, clean export and
actual archives each returned exit 0 with zero findings. This result applies
to that candidate, not subsequent policy/documentation commits.

The final host-applicability change limits two native probe scopes to their
existing unavailable-tool reason, and one canonical regeneration test to its
recorded-interpreter mismatch reason. Actual native/reference tests passed
in both pinned images (12 cases per launcher); pure Python RC oracles remain
required. It changes release accounting only. Final refs and distributions
still require fresh scans and complete hosted qualification. CP-PLL attribution
remains unresolved: the upstream README declares MIT, but the copyright-holder
notice has not been supplied. The ngspice patch finding is resolved below.

## ngspice patch authorship confirmation (2026-10-10)

The repository owner confirmed that the three ngspice patches were authored
for AMSForge. This confirmation covers `reset-save-none.patch`,
`external-discontinuity.patch`, and `crossing-refinement.patch`. Their original
project contributions use the root Apache-2.0 license and Nexplico Ltd. notice;
the existing upstream material remains subject to its own terms.

The pinned upstream `COPYING` and all eight touched-file hashes were rechecked.
The [patch notice](../../docker/ngspice/NOTICE.md) preserves the unchanged
Modified BSD license section and touched-file attribution comments. Include
this notice with the public patch files. The proposed scope still consists of
patch source and build instructions; native source, binaries and built images
are outside the release artifacts. The ngspice patch attribution and source
distribution finding is resolved for this scope. CP-PLL attribution, final
candidate review and scans, hosted qualification, security reporting and
release publication authorization remain pending.

## Optional external CP-PLL disposition (2026-10-11)

The owner selected a user-prepared adapted checkout supplied through
`AMSFORGE_CP_PLL_SOURCE_DIR`, with source identities checked against the frozen
hash inventory. Copied upstream/adapted models are excluded from the current
tracked source tree and distributions; AMSForge-authored benchmark infrastructure
and independent references remain. CP-PLL is optional and outside required M4.1
qualification, as recorded in ADR-027. Existing historical measurements remain
historical evidence with their original source identities and numerical limits.

Deleting current files does not delete historical Git copies. The public-ref
rights finding therefore remains pending until adequate rights evidence is
recorded or the initial public scope excludes affected history. No repository
visibility change, history rewrite, or release publication accompanies this
source-scope change.

## Initial public snapshot

The public-ref rights finding can be resolved without rights evidence by publishing an initial source
snapshot that excludes affected history: one parentless commit of the current tree, which already
excludes the copied CP-PLL models (ADR-027). `scripts/release/snapshot.py` builds and verifies it:

```sh
python -m scripts.release.snapshot build --source . --dest DIR --message MSG \
    --author-name NAME --author-email EMAIL
python -m scripts.release.snapshot verify --source . --dest DIR
```

`build` refuses a dirty source, a non-empty destination and a missing author identity (the owner
chooses the public identity; none is assumed), and it verifies its own result. `verify` fails unless
the destination has exactly one commit, only `refs/heads/main`, no tag and no remote, the same tree
as the source `HEAD`, nothing under `benchmarks/cp_pll/adapted/` except `.gitkeep`, and no object whose
SHA-256 matches the frozen copied-model inventory (`benchmarks/cp_pll/external_sources.json`).

Dry run on the current tree (with a placeholder identity, nothing pushed): 1241 files, one commit,
verification passed; the local repository's history still holds earlier commits that touch
`benchmarks/cp_pll/adapted/`, the snapshot holds none.

The snapshot does not replace the owner's decision. Publishing it, choosing the identity and
choosing whether it becomes a new repository or replaces the existing public history remain owner
actions; replacing history is irreversible and is not done by any script here. A snapshot also drops
the earlier commit history from the public repository.

## Final candidate review (2026-12-24)

The owner selected the initial public snapshot, so the history that contains the copied CP-PLL models
is not published. The snapshot uses the owner's GitHub noreply identity and goes to a new
`Nexplico-Ltd/AMSForge` repository; the development repository is kept private as `AMSForge-dev`.
Publication itself is not authorized here. The review covers `99544d7`; `021844a`, the qualified revision, differs from it
only in `docs/release/CHECKLIST.md`.

| Check | Result |
| --- | --- |
| Gitleaks 8.30.1 (archive SHA-256 verified), all local refs with full history | 803 commits, no finding |
| Gitleaks, snapshot commit and its working tree (archive depth 3) | No finding. The directory scan could not read `tests/integration/fixtures/sampled_project.bridges.json` (misdetected as brotli); the Git scan reported no error for it |
| Gitleaks, qualified wheel and sdist (archive depth 3) | No finding |
| Snapshot dry run (placeholder identity, not pushed) | Built and verified; one commit, tree `e4171c088ad4df27cbac4dd379c14bec5eb826b0` |
| Frozen copied-model inventory against all tracked files | No tracked file matches any of the 14 hashes |
| Normalized lines of 20 or more characters from the historical model copies against all tracked files | Three generic matches: two `disciplines.vams` includes and one port declaration in `benchmarks/cdr/source/charge_pump.vams` |
| Non-container tests (`tests` without `tests/container` and `tests/integration`, `-k "not cdr"`) in the source tree and in the snapshot | Same outcome for every test: 3460 passed, 459 skipped, 9 failed. The nine are local: eight event-workload tests and one parser-table staleness test. The hosted `broad` stage had no failure |
| Wheel and sdist members | Package modules, grammar and parser tables, skills, licenses and, in the sdist, the event-runtime source; no generated artifact or CP-PLL model |

Packages built and exercised in clean environments by run 51037989990 on `021844a`
(Python 3.12.3, `ubuntu-24.04`):

```text
14ee61bf5e5307ee262c8296799a41faed7fe2821c2e72fd4a16f1afdc37dcf6  amsforge-1.0.0-py3-none-any.whl
1f2d686dcf1e72130dadc14112f415a93535e52f095f13cc9f6ac02bdf233673  amsforge-1.0.0.tar.gz
```

That run recorded 27 passed `packages` tests, 3995 passed and 100 skipped `broad` tests, and 28
passed `profiles` tests. These hashes are evidence for `021844a`, not for the snapshot commit.

Tool-image notices were read from the local image tagged with toolchain input digest
`137aadde2dfb2c135c19335e071e4ecb1a7c38562d0215c738d1cd22c334ff5d`, the digest the qualification run
built. It is a separate build of the same inputs, not the hosted image itself:

```text
0a6210390a8ad42c031d42c911faf9495873b1dead64fe0edd350d99587850ce  openvaf/share/LICENSE
62c7a1e35f56406896d7aa7ca52d0cc0d272ac022b5d2796e7d6905db8a3636a  openvaf/share/copyright/LICENSE_APACHE
23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3  openvaf/share/copyright/LICENSE_MIT
cafd574024390a2f68d29f16725abee480a0b8eba39ecd8dc78014182451894f  openvaf/share/copyright/LICENSE_BSD3_INSTANT
df9e98a686fad462feeff23d780d733bce3d615e351938ac86ef8119d707da20  ngspice-baseline/share/COPYING
df9e98a686fad462feeff23d780d733bce3d615e351938ac86ef8119d707da20  ngspice-storage/share/ngspice-COPYING
07871cf8ce65c7aa351b42c189d09d62a5bc536404205470b97b6da7ac864309  fst/share/LICENSE
```

Open before publication:

1. Resolved 2026-12-24: the owner confirmed the authorship of the two OpenVAF patches written here and
   approved GPL-3.0 for all three; see the [notice](../../docker/openvaf/NOTICE.md).
2. The snapshot is a new commit. Qualification evidence is bound to one revision, so the full
   qualification must run on the published commit even though its tree was tested before.
3. `SECURITY.md` blocks publication while its pending notice is present, but private vulnerability
   reporting can only be enabled once the repository is public. The owner chose this order on
   2026-12-24: make the repository public, enable reporting and update `SECURITY.md`, run the full
   qualification on that commit, then release.
4. Resolved 2026-12-24: the release notes describe the snapshot instead of open historical copies.
5. Resolved 2026-12-24: by the owner's decision, local home and mount paths in five historical documents
   are replaced with placeholders such as `<amsforge-checkout>`; no result, hash or measurement changed.
   `tests/release/test_local_paths.py` rejects new ones. The design notes stay in the snapshot.

## Publication of the source repository (2026-12-24)

With the owner's authorization, `Nexplico-Ltd/AMSForge` was made public with one commit,
`a1dfd9791c5e3e946682e1041f8ea778304a715e` (tree `e9df795f4651b0769d8fb7f4e053b7a1043eebeb`), after the
snapshot verification and a clean Gitleaks scan. The tree equals development commit `6445b28`. CI passed on
both commits before the change of visibility (runs 51600199054 and 51600065753).
Private vulnerability reporting was then enabled; the GitHub API reports it as enabled, and the public
Security page shows the report link while signed out. `SECURITY.md` names that route.
No version tag, wheel or sdist is released by this step.
