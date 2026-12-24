# M6.1 Probe Selection and Signal Identity

Status: Approved for implementation
Date: 2026-10-13
Milestone: M6.1, v0.6 Signal Probing and Waveform Tooling

## Purpose and accepted intent

Provide deterministic signal discovery, explicit selection, source/hierarchy
identity, and adapter capability validation before simulation. Users are Python
API consumers, CLI users, and automation authors. Success means an inspectable
inventory and a validated logical probe plan, with explicit failures for invalid,
ambiguous, or unavailable observations.

This document consolidates the accepted brainstorming decisions. The unified
Python core supports CLI and YAML/JSON inputs; identities combine public paths
and deterministic IDs; inventory includes electrical nodes, scalar event
variables, bridge signals, and module-port views. Exact paths and glob selectors
resolve with canonical alias deduplication and structured provenance.

References: `docs/DECISIONS.md`, `docs/PRD.md`, `docs/ROADMAP.md`,
`docs/ARCHITECTURE.md`, `docs/AMS_IR_SPEC.md`, and
`docs/VERILOG_AMS_SUBSET.md`, in the repository's source-of-truth order.

## Scope and architecture

M6.1 owns inventory, selection, static capability checks, serializable validated
plans, revalidation, and content-bound approval of changed plans. M6.2 owns
capture, bounded streaming, timing/initialization records, and CSV/VCD export.
M6.3 owns offline inspection. Branch currents, arbitrary expressions, internal
analog quantities, GUI tools, native runtime discovery, and authentication are
outside M6.1.

```text
Captured sources -> Existing elaboration / validated AMS-IR
                              |
                       SignalInventory
                              |
Config -> SelectorParser -> ProbeResolver
                              |
                 Frozen OperationRegistry
                              |
                     CapabilityResolver
                              |
                   Adapter declarations
                              |
                     ValidationResult
                    /        |        \
                invalid    valid    approval_required
                             |             |
                   ValidatedProbePlan   PendingPlan
                                           |
                                     ApprovalRecord
```

Reuse `ElaboratedDesign.aliases`, `InstanceOrigin`, `NodeOrigin`, captured
sources, validated bridge bindings, and existing project orchestration. Do not
introduce a second elaborator. Frontend semantics, identity, selectors, and
operation definitions remain backend-neutral. Native vector names, solver
commands, and runtime access details remain in adapters.

Inventory is generated lazily after successful elaboration and cached in an
elaboration-scoped observation context. The existing frozen `ElaboratedDesign`
need not be mutated: the context owns its immutable design reference and lazy
inventory. Repeated access through that context reuses the inventory; a new
elaboration creates a new context. No mutable global cache or registry is used.
Bridge configuration is fixed for the context; changing it creates a new context.

## Inventory and canonical identity

An entry contains `id`, `canonical_path`, sorted `aliases`, `kind`,
`port_refs`, source locations, and backend-neutral typed metadata. Kinds are
`electrical_node`, `event_variable`, and `bridge_signal`. Module ports are views
of their underlying entities, with per-view direction and original source span.
Connected electrical aliases share one ID. Connected event aliases share an ID
only when elaboration establishes a shared state slot. Bridge endpoints retain
separate identities from the bridge relation and from each other.

Canonical paths are the minimum public paths under typed segment ordering.
Canonical entity keys use the elaborator's connectivity representative mapped
back to its instance path and original declaration name, plus signal kind.
They must not hash generated `af_sN` names or enumeration indices. Bridge keys
use the explicit bridge identity, direction, and canonical endpoint identities.
The source-level representative is fixed for a given elaborated design; adding
display aliases does not change the entity key. Changes to connectivity or the
representative across design revisions may change IDs, as permitted by the
accepted absence of cross-design persistence guarantees.

IDs are `sig_` followed by the full hexadecimal SHA-256 digest of a
domain-separated, versioned canonical entity key. Unequal keys producing one
ID are an explicit internal collision error. Source paths and spans remain
diagnostic metadata and are not hashed. Same elaborated semantics reproduce
IDs across processes. Voltage and current are distinct operations, never aliases
of one observation quantity.

Inventory JSON begins at `schema_version: "1.0"`. Optional compatible additions
increment MINOR; changes to required fields, types, or identity meaning increment
MAJOR. Compatible inventory readers may ignore unknown optional fields; unknown
major versions fail. Capability data is separate from inventory.

## Selectors and provenance

Python accepts strings or typed segments: `Identifier`, `EscapedIdentifier`,
`WildcardSingle`, and `WildcardRecursive`. CLI/YAML/JSON accept strings. Both
normalize to the same canonical typed selector.

Unescaped dots delimit hierarchy. A standalone `*` matches one complete segment;
`**` matches zero or more complete segments. Partial-segment wildcards, character
classes, and query expressions are unsupported. Verilog escaped identifiers
start with a backslash and end with whitespace; their dots and asterisks are
literal. After their terminating whitespace, only a hierarchy separator or end
of selector is allowed. Malformed or ambiguous syntax fails explicitly. The
selector parser does not expand the frontend's supported language subset: an
unsupported source identifier must still fail frontend validation.

`top.pll.*` selects direct children; `top.**.lock` also matches `top.lock`.
Unknown exact paths produce `PROBE_NOT_FOUND`; zero-match globs produce
`PROBE_NO_MATCH`. Every request is checked even when earlier requests fail.

Resolve public paths to entities, then deduplicate by `(signal_id, operation)`.
Different operations remain distinct. Preserve all matched aliases and structured
selection sources: original text, canonical selector, config file/line/column
when available, matched path, ID, and operation. Sort and deduplicate semantic
selector sets and matched paths deterministically; preserve diagnostic locations
as presentation metadata.

Canonical selectors, resolved IDs, and operations affect semantic plan hashes.
Input order, duplicate entries, equivalent spelling, and file/line/column changes
do not. Glob and enumerated exact selections remain different policies even if
they currently select the same signals.

## Operation registry and capabilities

Core operations are `voltage` for electrical nodes, `event_value` for scalar
event variables, and `bridge_value` for explicit bridge relations. Bridge-value
means the value transferred at the bridge's declared commit boundary, rather
than an invented continuously sampled analog value. Its binding identifies the
source/target roles and required runtime participants.

Registry descriptors define operation meaning, eligible kinds, mandatory
parameters, and required participant roles. Adapters may register additional
descriptors before validation. Build, validate, then freeze; reject conflicting
names, duplicate registration, unknown operations, incompatible kinds, and
missing parameters. Registration order does not affect the registry fingerprint.
An operation registration never establishes actual recording support.

Adapters expose a deterministic read-only capability interface using kind,
operation, and explicit binding metadata. A structured result includes backend,
observability, constraints, reason code, and message. The resolver derives the
required backend set from operation roles and validated elaboration/bridge
bindings. Every required backend must support the request; unrelated backend
limitations do not fail it. No endpoint or capability is inferred from names.

Static validation may use existing lowering/binding evidence without starting a
simulation. Merely having a native voltage vector does not make every source
node observable. Unsupported internal nodes, incomplete mappings, unavailable
operations, and branch-current requests fail clearly. This milestone declares
capability against existing observation primitives; it does not claim M6.2
recording or numerical qualification has occurred.

## Results, configuration, and CLI

Common results contain schema version, diagnostics, status, and either a valid
plan or a separate pending candidate. Status is `valid`, `invalid`, or
`approval_required`. Any validation error takes precedence over approval and
prevents publication of an executable plan. Independent errors are aggregated
in a deterministic semantic order, retaining input/source locations for display.
Diagnostics include code, severity, affected selector/path/ID, location, cause,
and actionable guidance. Ordinary invalid inputs return results; I/O and internal
failures may raise exceptions at the Python boundary.

YAML and JSON share one strict typed configuration model:

```yaml
schema_version: "1.0"
probes:
  - select: "top.pll.vctrl"
    operation: voltage
  - select: "top.cdr.**.lock"
    operation: event_value
```

Reject missing fields, wrong types, duplicate mapping keys, unknown fields,
unsupported versions, and operations. Use safe YAML loading. An empty `probes`
array is invalid; inventory-only use goes through `probe list`. Configuration
accepts only explicitly supported schema versions; it must not ignore future
fields that could alter selection. This differs from optional inventory metadata
forward compatibility. Equivalent YAML and JSON produce the same semantic result.

Expose `amsforge probe list`, `amsforge probe validate`, and
`amsforge probe approve`, reusing existing project capture/elaboration inputs.
The new commands do not create a competing `--design` input convention.
Validate accepts configuration, an optional previous plan and approval records,
and output destinations. Approve accepts a persisted pending candidate, an
explicit matching token, and an approval-record destination. It checks content
integrity; later application rechecks against the current design and adapters.

Exit codes are 0 success, 1 execution/internal error, 2 validation failure,
and 3 approval required. Argparse usage failures retain code 2. Machine-readable
result output is available across commands. Publish JSON artifacts atomically,
preserving pre-existing destinations on failure. An invalid/pending result may
be saved as a result artifact, never as an executable validated plan.

## Fingerprints and serialized plans

Plans carry schema version, canonical selectors/operations, deduplicated probes,
aliases/provenance, required logical backend bindings and capability results,
elaboration fingerprint, normalization version, backend configuration fingerprint,
registry fingerprint, and semantic plan fingerprint. Native commands/vector
names are not part of the backend-neutral public plan.

Elaboration fingerprints hash a typed probe-relevant representation, not generic
IR serialization. Include entity identity, hierarchy, connectivity, kinds, port
directions, aliases, bridge mappings, and binding-relevant lowering facts.
Include all specialized parameter values initially: omit a parameter only when a
deterministic dependency proof establishes it cannot affect those facts. This
conservative rule avoids unsupported assumptions about parameter independence.
Exclude source formatting, file locations, memory addresses, process identity,
and irrelevant behavioral expressions whose exclusion is established by the
explicit extraction contract. Backend binding fingerprints are separate from
frontend semantic identity, keeping ngspice-specific facts in adapters.

All hash inputs use typed canonical JSON: sorted object keys and semantic sets,
UTF-8 without ASCII escaping, compact separators, no nonfinite numbers, explicit
integer/real tags, and finite real values encoded with Python hexadecimal float
strings with negative zero normalized to zero. Hash bytes have no trailing
newline; output files do. Every purpose has a domain tag and normalization version.

M6.1 permits same-normalization-version comparison. Cross-version reuse needs an
explicit tested compatibility contract; none is initially supplied. Unknown plan
major versions cannot be safely read and are rejected. Supported plans with
incompatible normalization or environment fingerprints are revalidated using
their persisted canonical selectors.

## Revalidation, classification, and approval

On elaboration, backend configuration, or registry mismatch, re-resolve selectors
and rerun capability checks. Return `invalid` on any error. Successful revalidation
with equivalent selection policy, effective entities/operations, and bindings
produces a fresh valid plan. Report revalidation; never silently overwrite the old
plan. Do not reuse stale IDs without resolving the stored selectors.

Classify material changes deterministically: added/removed signals, changed
operations/bindings, and changed canonical selector policy require approval.
Glob-to-exact, exact-to-glob, or changed glob scope requires approval even when
the current resolved set is unchanged. Reordering, duplicate removal, and
equivalent typed selector spelling do not. M6.1 does not attempt general glob
language equivalence proofs: unequal normalized selector sets are a policy change.

Structured classifications contain change type, previous/current values,
affected IDs, approval requirement, and reason code. Compare semantic entity
keys and operations, not display labels alone. A material change returns
`approval_required`, a non-executable pending plan, and deterministic token.
One approval covers the whole diff; partial approval is unsupported.

The reusable content-bound token is a domain-separated SHA-256 of prior and
candidate semantic plan content, canonical diff, and current elaboration,
backend, and registry fingerprints. Computability is not consent: explicit token
submission or a matching previously accepted record is mandatory.

Approval records are separate versioned JSON artifacts containing token,
canonical whole-plan diff, bound fingerprints, explicit acceptance, and integrity
digest. The digest uses canonical JSON excluding its own field. Normal workflows
create a new record for changed content instead of modifying an accepted record.
Records may be reused across processes only for identical bound content.
Recompute digest and token and compare current candidate bindings on application;
mismatch fails. SHA-256 detects content inconsistency, not malicious replacement
or approver identity. No central store, signature, or authentication is introduced.

## Verification and acceptance

Inspect and extend existing elaboration, project IR/CLI, bridge configuration,
event, and adapter tests. Add focused coverage for:

- Stable IDs, connected port aliases, distinct bridge endpoints, source spans,
  lazy context reuse, and separation between elaborations.
- Exact/glob/recursive selectors, escaped literals, malformed/ambiguous inputs,
  zero matches, string/typed equivalence, deduplication, and provenance.
- Registry freeze/conflicts/order, operation applicability, required-backend
  checks, unsupported nodes/operations, and incomplete bridge mappings.
- Aggregate diagnostics, three statuses, exit codes, YAML/JSON equivalence,
  duplicate keys, unknown fields, and version compatibility.
- Fingerprint stability across processes and input order; changes to each
  relevant semantic dimension; exclusion of formatting/location metadata.
- Plan round trips, environment mismatch, automatic revalidation, material diffs,
  pending execution rejection, matching approval, stale token/record rejection,
  and canonical integrity checks.
- Atomic artifact publication and preservation of existing output on failure.

M6.1 is accepted when supported signals can be listed and selected through all
interfaces, mappings and adapter requirements are inspectable, unavailable probes
fail explicitly, and valid plans serialize and revalidate deterministically.
Changed selections cannot become executable without matching explicit approval.
Source locations survive all discovery/resolution steps. No passive probe writes
state, generates source triggers, introduces solver stops, or changes event order.
Recording, timing, export, and probe-enabled numerical comparisons remain M6.2
acceptance work. Existing local regressions remain applicable; CI selection
continues to follow ADR-028, including its exclusion of CDR CI tests.

## Planning boundaries and limitations

Plan in testable stages: identity/inventory; selectors/provenance; registry and
adapter capability declarations; validation/serialization; revalidation/approval;
configuration/CLI; regression and public documentation. This is one coherent
observation contract; do not implement recording as part of it.

Existing declaration-index names are insufficient public identities. Port-origin
metadata may need an explicit deterministic elaboration extension; do not infer
lost directions from flattened declarations. Escaped selector syntax does not
authorize new frontend language support. Existing adapter callbacks cover a
restricted observation set; unsupported arbitrary internal nodes remain errors.
Preserved source metadata may vary across workspaces even when semantic hashes
match. Schema stability is promised only under the stated version contracts.
