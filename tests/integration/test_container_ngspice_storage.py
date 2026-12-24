# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Pinned lifecycle acceptance for the patched ngspice shared library."""
import json
import pytest
from tests.integration.cp_pll_containers import prepare


@pytest.mark.parametrize("launcher", ("docker", "podman"))
def test_patched_ngspice_storage_is_scoped_to_circuit(launcher, tmp_path):
    container = prepare(launcher, tmp_path)
    stock = "/opt/amsforge/tools/ngspice-baseline/lib/libngspice.so"
    candidate = "/opt/amsforge/tools/ngspice-storage/lib/libngspice.so.0.0.12"
    reports = []
    for iteration in range(1, 21):
        filename = f"storage-{iteration:02d}.json"
        result = container.command([
            "/opt/amsforge/venv/bin/python", "-B",
            "/workspace/tests/backend/run_ngspice_storage_probe.py", f"/artifacts/{filename}",
            "--stock", stock, "--candidate", candidate,
        ], entrypoint="env")
        report_path = container.artifacts / filename
        if report_path.exists():
            reports.append(json.loads(report_path.read_text()))
        acceptance = {
            "revision": container.revision, "image": container.image,
            "image_id": container.identity, "launcher": launcher,
            "invocations": reports,
            "failed_stock_diagnostics": [
                {"iteration": index, "result": report["stock_result"]}
                for index, report in enumerate(reports, 1)
                if report["stock_result"]["status"] != "passed"
            ],
        }
        (container.artifacts / "acceptance.json").write_text(
            json.dumps(acceptance, sort_keys=True, indent=2) + "\n")
        assert result.returncode == 0, result.stdout + result.stderr + str(report_path)
        assert report_path.exists(), "lifecycle evidence is missing"
        report = reports[-1]
        assert report["candidate_lifecycle_passed"], str(report_path)
        assert report["candidate_manifest_matches"]
        assert report["candidate_isolates_analyses"]
        assert report["candidate_reverse_order_recovers_history"]
        assert report["candidate_pause_storage_bounded"]
        assert report["candidate_pause_callbacks_increase"]
        assert report["candidate_history_matches_baseline"]
        assert report["callback_times_match_requests"]
    assert len(reports) == 20
    assert any(report["stock_leaks_save_none"] for report in reports)


@pytest.mark.parametrize('launcher', ('docker', 'podman'))
def test_streamed_storage_preserves_physical_rc_feedback(launcher, tmp_path):
    from fractions import Fraction
    container = prepare(launcher, tmp_path)
    result = container.command([
        '/opt/amsforge/venv/bin/python', '-B',
        '/workspace/tests/backend/run_ngspice_storage_probe.py', '/artifacts/physical.json',
        '--physical', '--candidate', '/opt/amsforge/tools/ngspice-storage/lib/libngspice.so.0.0.12',
    ], entrypoint='env')
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((container.artifacts / 'physical.json').read_text())
    assert report['ordinary_after_streamed_matches_baseline']
    assert report['ordinary_after_streamed'][0]['native_vector_length'] > 1
    rc = report['streamed_rc']
    assert rc['storage_capability']['capability'] == 'circuit-scoped-save-none-v2'
    assert len(rc['native_storage_lengths']) >= 4
    assert all(length == 1 for length in rc['native_storage_lengths'])
    assert rc['snapshot_preserved'] and rc['rise_detected'] and rc['fall_detected']
    assert rc['sample_history_empty']
    requested = [Fraction(**row['requested']) for row in rc['rational_endpoints']]
    assert requested == [Fraction(1,10**9), Fraction(3,10**9)]
    assert all(row['requested'] == row['observed'] for row in rc['rational_endpoints'])
    report.update(revision=container.revision, image=container.image,
                  image_id=container.identity, launcher=launcher)
    (container.artifacts / 'physical-acceptance.json').write_text(json.dumps(report, sort_keys=True, indent=2)+'\n')
