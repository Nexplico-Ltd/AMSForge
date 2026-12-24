# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_m62_documents_direct_fst_and_authoritative_recording():
    for name in ('README.md','docs/PROBES.md','docs/ARCHITECTURE.md','docs/PRD.md','docs/ROADMAP.md','docs/CONTAINER_RUNTIME.md'):
        document=read(name)
        assert 'FST' in document,name
        assert 'CSV/VCD' not in document,name
    probes=read('docs/PROBES.md')
    for contract in ('probe-recording.json','probe-observations.ndjson.gz','--tick-period','final-value-per-physical-time','requested_times'):
        assert contract in probes


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_prd_and_roadmap_share_milestone_names():
    prd = read("docs/PRD.md")
    roadmap = read("docs/ROADMAP.md")
    for milestone in ("v0.1", "v0.2", "v0.3", "v0.4", "v0.5"):
        assert milestone in prd
        assert milestone in roadmap


def test_architecture_keeps_container_outside_frontend_semantics():
    architecture = read("docs/ARCHITECTURE.md")
    assert "backend-neutral" in architecture
    assert "container" in architecture.lower()


def test_decisions_record_pinned_iic_runtime():
    decisions = read("docs/DECISIONS.md")
    assert "hpretl/iic-osic-tools" in decisions
    assert "digest" in decisions


def test_v05_is_post_mvp_everywhere():
    prd = read("docs/PRD.md")
    roadmap = read("docs/ROADMAP.md")
    assert "post-MVP" in prd or "post MVP" in prd
    assert "post-MVP" in roadmap or "post MVP" in roadmap


def test_m51_no_go_does_not_claim_prototype_or_performance_acceptance():
    roadmap = read('docs/ROADMAP.md')
    section = roadmap[roadmap.index('## M5.1'):roadmap.index('## M3.3')]
    assert 'Investigation completed with a no-go decision' in section
    assert 'prototype and measurement exit criteria remain unmet' in section
    report = read('docs/acceptance/m51-native-feasibility.md')
    assert 'No qualified speedup' in report
    assert 'ngSpice_Raw_Evt' in report
    assert 'source assignment multiplicity' in report
    assert 'native-double' in read('docs/acceptance/m51-native-mapping.md')


def test_public_release_readiness_follows_mvp_and_precedes_agent_skill():
    for name in ("docs/PRD.md", "docs/ROADMAP.md"):
        document = read(name)
        mvp = document.index("v0.4 — Behavioral CDR and Final MVP Acceptance")
        public = document.index("M4.1 — Public Release Readiness")
        agent = document.index("v0.5 — Agent Skill", public)
        assert mvp < public < agent

        release_gate = document[public:agent]
        for requirement in (
            "Git history",
            "third-party",
            "clean environment",
            "public CI",
            "security reporting",
            "release notes",
        ):
            assert requirement.lower() in release_gate.lower()


def test_v05_development_can_run_parallel_with_m41_without_changing_release_gate():
    documents = {
        name: read(name)
        for name in (
            "docs/PRD.md", "docs/ROADMAP.md", "docs/DEVELOPMENT_HANDOFF.md"
        )
    }
    for name, document in documents.items():
        normalized = " ".join(document.split()).lower()
        assert "v0.5 development may proceed in parallel with m4.1" in normalized
        assert "m4.1 publication and release gates remain required" in normalized

    prd = " ".join(documents["docs/PRD.md"].split()).lower()
    roadmap = " ".join(documents["docs/ROADMAP.md"].split()).lower()
    for document in (prd, roadmap):
        assert "initial increment" in document
        assert "analyze --format json" in document
        assert "diagnostic explanation" in document
        assert "must not change compiler semantics" in document


def test_m22_public_contract_aligns_across_docs():
    for name in ("docs/PRD.md", "docs/ROADMAP.md", "docs/AMS_IR_SPEC.md",
                 "docs/VERILOG_AMS_SUBSET.md", "docs/ARCHITECTURE.md", "README.md"):
        assert "M2.2" in read(name)
    readme = read("README.md")
    assert "amsforge simulate SOURCE --output-dir DIR" in readme
    for artifact in ("model.ir.json", "state.json", "events.ndjson",
                     "assignments.ndjson", "manifest.json"):
        assert artifact in readme
    ir_spec = read("docs/AMS_IR_SPEC.md")
    assert '`kind` (`"blocking_assignment"`)' in ir_spec
    assert '"event_processes"' in ir_spec


def test_m14_docs_describe_verified_simulation_contract():
    readme = read("README.md")
    roadmap = read("docs/ROADMAP.md")
    runtime = read("docs/CONTAINER_RUNTIME.md")

    assert "amsforge simulate SOURCE --testbench DECK --output-dir DIR" in readme
    assert "M1.4" in roadmap
    assert "implemented" in roadmap
    for required in (
        "--testbench",
        "pre_osdi model.osdi",
        ".model af_instance af_model",
        "model.va",
        "model.cir",
        "model.osdi",
        "trace.dat",
        "manifest.json",
        "--read-only",
        "/workspace:ro",
        "/artifacts",
        "/tmp:rw,nosuid,size=64m",
        "sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50",
        "Podman",
        "OpenVAF 23.5.0",
        "transition()",
        "does not approximate",
        "mixed-signal",
    ):
        assert required in readme + runtime


def test_m25_public_docs_align():
    for name in (
        "docs/PRD.md", "docs/ROADMAP.md", "docs/VERILOG_AMS_SUBSET.md",
        "docs/AMS_IR_SPEC.md", "README.md",
    ):
        assert "M2.5" in read(name)


def test_m26_public_contract_aligns_and_preserves_history():
    milestone_docs = (
        "docs/PRD.md", "docs/ROADMAP.md", "docs/VERILOG_AMS_SUBSET.md",
        "docs/AMS_IR_SPEC.md", "docs/ARCHITECTURE.md", "README.md",
    )
    documents = {name: read(name) for name in milestone_docs}
    for name in ("docs/PRD.md", "docs/ROADMAP.md"):
        assert "M2.6" in documents[name]
    assert "--until-tick" in documents["README.md"]

    prd = documents["docs/PRD.md"]
    roadmap = documents["docs/ROADMAP.md"]
    assert "M2.6" in prd and "implemented" in roadmap
    for name in milestone_docs:
        assert "M2.6" in documents[name]

    assert "inclusive" in prd.lower()
    assert "positive delay" in prd.lower()
    assert "1.6" in documents["docs/AMS_IR_SPEC.md"]
    assert "atomic" in documents["docs/ARCHITECTURE.md"].lower()
    assert "Python" in documents["README.md"]

    # M2.5 deferrals are historical and do not override implemented M2.6.
    normalized_prd = " ".join(prd.split())
    normalized_roadmap = " ".join(roadmap.split())
    assert (
        "At the M2.5 checkpoint, recurring processes and edge-trigger "
        "execution remained future work."
    ) in normalized_prd
    assert (
        "At the M2.5 checkpoint, recurring `always`, edge controls, indexed "
        "targets, analog content, and mixed-domain execution remained future "
        "work in v0.2/v0.3."
    ) in normalized_roadmap


def test_m27_edge_event_contract_aligns_across_docs():
    milestone_docs = (
        "docs/PRD.md", "docs/ROADMAP.md", "docs/VERILOG_AMS_SUBSET.md",
        "docs/AMS_IR_SPEC.md", "docs/ARCHITECTURE.md", "README.md",
    )
    documents = {name: read(name) for name in milestone_docs}
    for name in milestone_docs:
        assert "M2.7" in documents[name]
    assert "1.7" in documents["docs/AMS_IR_SPEC.md"]
    assert "posedge" in documents["docs/VERILOG_AMS_SUBSET.md"]
    assert "negedge" in documents["docs/VERILOG_AMS_SUBSET.md"]
    assert "binary" in documents["docs/VERILOG_AMS_SUBSET.md"].lower()
    assert "until_tick" in documents["README.md"]
    assert "atomic" in documents["docs/ARCHITECTURE.md"].lower()


def test_m31_runtime_foundation_is_not_claimed_as_physical_solver_acceptance():
    required = (
        "README.md", "docs/PRD.md", "docs/ROADMAP.md", "docs/ARCHITECTURE.md",
        "docs/COSIM_PROTOCOL.md", "docs/DECISIONS.md", "docs/CONTAINER_RUNTIME.md",
    )
    documents = {name: read(name) for name in required}
    for name in required:
        assert "M3.1" in documents[name]
    assert "Fraction" in documents["docs/COSIM_PROTOCOL.md"]
    assert "one container" in documents["docs/ARCHITECTURE.md"].lower()
    assert "test analog adapter" in documents["docs/ROADMAP.md"].lower()
    assert "ngspice coupling" in documents["docs/PRD.md"].lower()


def test_m32_docs_align_on_shared_adapter_scope():
    required = (
        "README.md", "docs/PRD.md", "docs/ROADMAP.md", "docs/ARCHITECTURE.md",
        "docs/COSIM_PROTOCOL.md", "docs/DECISIONS.md", "docs/CONTAINER_RUNTIME.md",
    )
    documents = {name: read(name) for name in required}
    for name in ("README.md", "docs/PRD.md", "docs/ROADMAP.md"):
        assert "M3.2" in documents[name]
    for name in ("docs/ARCHITECTURE.md", "docs/COSIM_PROTOCOL.md"):
        assert "shared-library" in documents[name].lower()
    prd = " ".join(documents["docs/PRD.md"].lower().split())
    roadmap = " ".join(documents["docs/ROADMAP.md"].lower().split())
    assert "source-level bridge compilation" in prd
    assert "deferred" in prd
    assert "full cdr" in roadmap
    assert "0b4faf30b8627d345e91fb46062ad05e4283dfe0b7b2a112de80c38d58507ac0" in documents["docs/CONTAINER_RUNTIME.md"]
