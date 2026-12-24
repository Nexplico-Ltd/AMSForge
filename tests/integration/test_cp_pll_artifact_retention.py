# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from tests.integration.cp_pll_containers import (
    discard_redundant_run_output,
    prune_run_output,
)


def test_prune_run_output_keeps_canonical_artifacts_and_removes_large_traces(tmp_path):
    artifacts = tmp_path / "docker-artifacts"
    output = artifacts / "nominal-1"
    output.mkdir(parents=True)
    (output / "voltages.ndjson").write_text("raw trace\n")
    canonical = {
        "model.ir.json": "{}\n",
        "model.va": "module model; endmodule\n",
        "model.cir": "* inspectable model\n",
        "origin-map.json": "{}\n",
    }
    for name, content in canonical.items():
        (output / name).write_text(content)
    acceptance = artifacts / "nominal-2-acceptance.json"
    acceptance.write_text('{"status":"accepted"}\n')

    prune_run_output(output)

    assert sorted(path.name for path in output.iterdir()) == sorted(canonical)
    assert {name: (output / name).read_text() for name in canonical} == canonical
    assert acceptance.read_text() == '{"status":"accepted"}\n'


def test_discard_redundant_run_output_preserves_sibling_acceptance_report(tmp_path):
    artifacts = tmp_path / "docker-artifacts"
    output = artifacts / "nominal-2"
    output.mkdir(parents=True)
    (output / "voltages.ndjson").write_text("raw trace\n")
    acceptance = artifacts / "nominal-2-acceptance.json"
    acceptance.write_text('{"status":"accepted"}\n')

    discard_redundant_run_output(output)

    assert not output.exists()
    assert acceptance.read_text() == '{"status":"accepted"}\n'


def test_generic_required_native_checks_cannot_skip_a_missing_launcher(monkeypatch,tmp_path):
    import pytest
    from tests.integration import cp_pll_containers
    monkeypatch.delenv("AMSFORGE_REQUIRE_CP_PLL_CONTAINERS", raising=False)
    monkeypatch.setenv("AMSFORGE_REQUIRE_CONTAINER", "1")
    monkeypatch.setattr(cp_pll_containers.shutil, "which", lambda _: None)
    with pytest.raises(pytest.fail.Exception, match="required CP-PLL launcher"):
        cp_pll_containers.prepare("docker", tmp_path)
