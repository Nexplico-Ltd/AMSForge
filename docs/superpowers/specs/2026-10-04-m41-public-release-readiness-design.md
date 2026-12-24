# M4.1 Public Release Readiness Design

Date: 2026-10-04
Status: Approved conversational design; written specification awaiting review.

## Intent and agreed scope

Prepare the accepted v0.4 MVP for a public GitHub source release that a new
contributor can install, exercise, and validate. Release readiness must have
reviewable evidence for publication rights, package contents, documentation,
and clean-environment checks. The governing requirements are PRD Section 10,
M4.1, and the matching ROADMAP milestone; accepted decisions remain authoritative.

The user selected GitHub source publication with wheel and sdist attached to
the release. Containers are provided through pinned build instructions. The
user selected ordinary checks on pull requests and complete qualification on
release candidates and the published revision. The conversational design,
including proposed initial version `0.4.0`, was approved on 2026-10-04.

MVP acceptance remains recorded in `docs/acceptance/v04-mvp.md`. This milestone
does not expand compiler, IR, backend, or synchronization semantics. PyPI,
published container images, adoption metrics, and the v0.5 agent skill are
outside the initial release scope.

## Current baseline

The package metadata and `src/amsforge/__init__.py` currently use `0.1.0.dev0`.
There is no tracked `.github` workflow directory or security reporting policy.
Both container profiles install the application and exact dependencies, build
the pinned patched ngspice library, and provide installed headless workflows.
Existing documentation and container tests establish patterns to extend.

Accepted physical evidence is cumulative and revision-specific. The final MVP
record includes a broad run with a subsequently corrected test fixture; it
does not claim one final completely passing broad invocation. M4.1 requires
fresh complete applicable qualification of the release revision.

## Approach and alternatives

Use existing packaging, tests, source snapshot export, and container profiles,
adding explicit release checks and evidence records. Keep one source revision
as the identity connecting the release candidate, attached packages, and CI.
This minimizes new infrastructure while exercising actual distributed files.

Publishing to PyPI would add registry credentials and package publication
operations. Publishing container images would additionally distribute the
large upstream tool and PDK filesystem. Both are deferred by the selected
scope. Running complete physical qualification on every PR is also deferred
in favor of the user-selected release gates.

## Publication and third-party review

Create a tracked review record covering current tracked files and all history
reachable from refs intended for publication. Record the exact commit, reviewed
refs, review methods and tool versions, findings, remediation, and reviewer.
Inventory remaining local refs and explicitly decide which are published;
unreviewed refs must not enter the initial push. Inspect deleted and historical
content, commit messages, author metadata, binary/archive contents, benchmark
origins, and any submodule or externally imported source identities.

Review credentials, confidential material, personal information, and rights to
publish. Normal author attribution requires a documented disposition rather
than automatic removal. Automated scans support manual review and cannot alone
prove publication rights. Do not put secret values or confidential excerpts
into tracked findings or public logs. Use paths, object IDs, categories, and
redacted descriptions; retain sensitive evidence privately when needed.

Maintain a third-party inventory with origin/version, license evidence,
modifications, attribution, artifact inclusion, and redistribution disposition.
Cover Python dependencies, benchmark models and data, archived references,
OpenVAF, ngspice and downstream patches, and the base image's tools and PDKs.
Distinguish code shipped inside a package or source archive from dependencies
downloaded when building a container. No umbrella-license claim is permitted.
Record uncertainty as an unresolved blocker for the affected release content;
do not describe this engineering review as a legal certification.

Blocking findings stop publication. Prepare specific remediation first.
Credential revocation, history rewriting, deletion of evidence, and other
irreversible external actions require separate authorization. Re-scan the
actual replacement refs and artifacts after remediation.

## Package and documentation contract

Set package metadata, runtime version, release notes, and release tag to the
same initial version, `0.4.0`. Document the relation to the accepted MVP and
state the supported subset and fixed noise-free CDR qualification limits.

Build wheel and sdist from a clean source revision. The wheel includes runtime
modules, the parser grammar, and required license/notice metadata. The sdist
includes the files needed to build the wheel, license/notice material, and a
defined source manifest. The full repository archive is the documented entry
point for benchmarks, tests, and container builds; wheel installation must not
promise those repository assets. Inspect actual archive members against an
explicit manifest policy, excluding local agent state, credentials, run output,
compiled native binaries, caches, and accidental build products. Preserve
intentional tracked fixtures and the historical reference archive.

Verify wheel installation and a wheel rebuilt from sdist in separate clean
environments, outside the checkout and without `PYTHONPATH` or editable imports.
Check reported version, import location, CLI startup, grammar availability,
analysis, IR compilation, and a small event-only simulation with deterministic
expected results. Provide a self-contained example in the installation guide.
Native analog and CDR execution use the separately documented pinned container
workflow. Record build dependencies and distribution SHA-256 checksums.

Update README, contributor and installation guidance, release notes, and a
release checklist. Add `SECURITY.md` with a confirmed private reporting channel
and accurate supported-version policy. The reporting contact is a required
owner decision before release; do not invent an address or response commitment.
Preserve technical specifications and explain existing unsupported behavior.

## Public CI and complete qualification

Configure GitHub Actions with ordinary PR and default-branch checks for
documentation consistency, host-applicable tests, distribution construction,
archive inspection, and isolated installation smoke workflows. Fork PR jobs
must run without release credentials or access to privileged machines.

Provide complete qualification through an explicit release-candidate workflow
and a public default-branch run after visibility changes. Both use the exact
revision being qualified. Complete checks include the full applicable test
suite, existing CDR and CP-PLL primary physical gates, and Docker/Podman pinned
headless checks for the development and CI profiles. Execute heavy gates
sequentially and retain the existing two-job native build limit.

Use a fresh runner environment and clean exported source contexts. First
measure whether hosted runner storage, runtime, container engines, and network
access meet the existing workflow requirements. Runner capacity remains an
implementation prerequisite, not an assumed fact. If insufficient, present a
concrete alternate runner proposal for approval; it must isolate execution of
untrusted code and preserve clean-environment provenance.

Required physical checks must fail when their launcher or capability is absent.
Maintain an explicit applicability/skip inventory: optional legacy or host
capabilities may skip with a recorded reason, but release-required gates may
not. Splitting broad regression and expensive primary gates into separate jobs
is acceptable only when their recorded union covers the entire applicable
suite at the same revision. A candidate fails if any required job fails.

Record environment manifests, dependency pins, revision, container/native
identities, executed commands, results, skip dispositions, and package hashes.
Store bounded, reviewed CI evidence without sensitive data. Track a concise
acceptance record linking public workflow runs and summarizing coverage.
Successful PR checks alone do not establish release qualification.

## Release flow and completion

1. Complete and record publication and third-party review; resolve blockers.
2. Prepare versioned packages, documentation, release notes, and CI.
3. Qualify the clean release candidate and inspect its exact distributions.
4. Present the concrete reviewed revision, publication refs, distribution hashes,
   and checks for separate authorization to change visibility and publish.
5. Run public CI on the published revision and record its successful completion.

The current request authorizes design and subsequent approved implementation,
not visibility changes, pushes, tags, or release publication. Publication can
be performed by the owner or through an explicitly authorized later action.
If public CI fails, M4.1 remains incomplete; remediate, qualify the new revision,
and ensure the public evidence and release artifacts refer to the same revision.

M4.1 exits only with completed reviews, no unresolved blocking findings,
passing clean installation and package smoke checks, complete applicable tests,
passing pinned container workflows, accurate versioned release artifacts, and
a successful public CI run on the published revision. Before publication,
report the state as candidate readiness with the public gate pending.

## Implementation boundaries and validation

Likely changes include `pyproject.toml`, `src/amsforge/__init__.py`, package
manifest configuration if needed, `.github/workflows/`, release helper scripts,
README, CONTRIBUTING, SECURITY, installation and release documents, review and
acceptance records, and focused tests under packaging/documentation/CI areas.
Reuse existing container helpers and product tests. No product semantic change
or reference-data regeneration is planned.

Add semantic checks for version consistency, distribution contents, isolated
installed CLI behavior, release-required gate enforcement, and manifest/evidence
identity. Run focused checks before full candidate qualification. Treat tests
that discover unrelated product failures as release blockers and assess their
fixes separately rather than changing specifications or numeric tolerances.

Open owner inputs are the security reporting channel, confirmation of any
publication-rights findings, and final publication authorization. Infrastructure
capacity and actual archive inclusion are to be established during implementation.
The next stage after written-spec approval is a detailed implementation plan.
