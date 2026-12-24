# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Release qualification reports must cover every required gate."""

import json
import copy
from pathlib import Path
import sys

import pytest

from scripts.release.qualification import parse_junit, run_stage, validate_qualification


ROOT = Path(__file__).parents[2]
GATES = json.loads((ROOT / "scripts/release/gates.json").read_text())
REVISION = "a" * 40


def _reports():
    reports = []
    for stage in GATES["stages"]:
        nodes = [f"{prefix}synthetic" for prefix in stage["required_node_prefixes"]]
        command = [*stage['command_prefix'], '--entrypoint', '/opt/amsforge/venv/bin/python', 'image', '-m', 'pytest', 'tests/integration/test_cdr_physical.py', '-q'] if 'command_prefix' in stage else stage['command']
        reports.append({
            "schema_version": "1.0", "stage_id": stage["id"],
            "revision": REVISION, "commands": [{"argv": command, "exit_code": 0}],
            "environment_flags": dict(stage.get("environment_flags", {})),
            "environment_identity": {"id": "synthetic-linux"},
            "collection_command": {"argv": [*command, "--collect-only"], "exit_code": 0},
            "expected_node_ids": list(nodes), "collected_node_ids": list(nodes), "executed_node_ids": list(nodes),
            "skipped_tests": [], "failed_node_ids": [],
            "evidence_hashes": {"manifest.json": "b" * 64},
            "status": "passed",
        })
    return reports


def test_complete_same_revision_inventory_passes():
    result = validate_qualification(_reports(), revision=REVISION, gates=GATES)
    assert result["status"] == "passed"
    assert result["revision"] == REVISION
    assert set(result["stage_ids"]) == {item["id"] for item in GATES["stages"]}
    assert "publication_status" not in result


def test_required_skip_fails():
    reports = _reports()
    node = reports[0]["collected_node_ids"][0]
    reports[0]["executed_node_ids"].clear()
    reports[0]["skipped_tests"] = [{"node_id": node, "reason": "unavailable"}]
    with pytest.raises(ValueError, match="required test"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_missing_collected_gate_fails():
    reports = _reports()
    reports[0]["collected_node_ids"].clear()
    with pytest.raises(ValueError, match="collected"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_mixed_revision_fails():
    reports = _reports()
    reports[-1]["revision"] = "c" * 40
    with pytest.raises(ValueError, match="revision"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_command_or_required_environment_flag_mismatch_fails():
    reports = _reports()
    reports[1]["commands"][0]["argv"] = ["pytest"]
    with pytest.raises(ValueError, match="command"):
        validate_qualification(reports, revision=REVISION, gates=GATES)
    reports = _reports()
    reports[1]["environment_flags"].pop("AMSFORGE_REQUIRE_CONTAINER")
    with pytest.raises(ValueError, match="environment flags"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_incomplete_or_failed_stage_fails():
    with pytest.raises(ValueError, match="missing required stages"):
        validate_qualification(_reports()[:-1], revision=REVISION, gates=GATES)
    reports = _reports()
    reports[-1]["commands"][0]["exit_code"] = 2
    reports[-1]["status"] = "failed"
    with pytest.raises(ValueError, match="failed"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_optional_skip_requires_declared_reason():
    reports = _reports()
    node = "tests/legacy/test_old.py::test_host_tool"
    reports[0]["collected_node_ids"].append(node)
    reports[0]["expected_node_ids"].append(node)
    reports[0]["executed_node_ids"].remove(node) if node in reports[0]["executed_node_ids"] else None
    reports[0]["skipped_tests"] = [{"node_id": node, "reason": "missing old host tool"}]
    with pytest.raises(ValueError, match="optional skip"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_declared_optional_skip_with_exact_reason_passes():
    gates = copy.deepcopy(GATES)
    reports = _reports()
    node = "tests/legacy/test_old.py::test_host_tool"
    reason = "old host tool is intentionally not installed"
    reports[0]["collected_node_ids"].append(node)
    reports[0]["expected_node_ids"].append(node)
    reports[0]["skipped_tests"] = [{"node_id": node, "reason": reason}]
    gates["optional_skips"].append({"node_prefix": node, "reason": reason})
    result = validate_qualification(reports, revision=REVISION, gates=gates)
    assert result["status"] == "passed"


def test_junit_inventory_records_skips_and_failures(tmp_path):
    report = tmp_path / "results.xml"
    report.write_text(
        '<testsuite><testcase classname="tests.unit.test_one" name="ok" />'
        '<testcase classname="tests.unit.test_one" name="skip"><skipped message="host tool missing" /></testcase>'
        '<testcase classname="tests.unit.test_one" name="bad"><failure /></testcase></testsuite>'
    )
    collected, executed, skipped, failed = parse_junit(report)
    assert len(collected) == 3
    assert executed == ["tests/unit/test_one.py::ok", "tests/unit/test_one.py::bad"]
    assert skipped == [{"node_id": "tests/unit/test_one.py::skip", "reason": "host tool missing"}]
    assert failed == ["tests/unit/test_one.py::bad"]


@pytest.mark.parametrize("contents", ["<testsuite />", "<testsuite>"])
def test_empty_or_truncated_junit_is_rejected(tmp_path, contents):
    report = tmp_path / "results.xml"
    report.write_text(contents)
    with pytest.raises(ValueError):
        parse_junit(report)


def test_stage_runner_records_success_and_directory_evidence(tmp_path):
    junit = tmp_path / "results.xml"
    identity = tmp_path / "environment.json"
    output = tmp_path / "report.json"
    stdout, stderr = tmp_path / "stdout.txt", tmp_path / "stderr.txt"
    evidence_dir = tmp_path / "measurements"
    evidence_dir.mkdir()
    (evidence_dir / "trace.bin").write_bytes(b"measurement")
    identity.write_text('{"runtime": "test"}')
    source = (
        "from pathlib import Path; "
        f"Path({str(junit)!r}).write_text('<testsuite><testcase classname=\"tests.unit.test_one\" name=\"ok\" /></testsuite>')"
    )
    result = run_stage(
        stage_id="synthetic", revision=REVISION, argv=[sys.executable, "-c", source],
        junit=junit, identity=identity, output=output, stdout=stdout, stderr=stderr,
        evidence=[evidence_dir], timeout_seconds=10, environment_flag_names=[],
    )
    report = json.loads(output.read_text())
    assert result == 0 and report["status"] == "passed"
    assert report["evidence_hashes"][f"{evidence_dir}/trace.bin"]


def test_stage_runner_retains_timeout_failure(tmp_path):
    identity = tmp_path / "environment.json"
    identity.write_text('{"runtime": "test"}')
    output = tmp_path / "report.json"
    result = run_stage(
        stage_id="synthetic", revision=REVISION,
        argv=[sys.executable, "-c", "import time; time.sleep(2)"],
        junit=tmp_path / "missing.xml", identity=identity, output=output,
        stdout=tmp_path / "stdout.txt", stderr=tmp_path / "stderr.txt",
        evidence=[], timeout_seconds=0.05, environment_flag_names=[],
    )
    report = json.loads(output.read_text())
    assert result == 124 and report["commands"][0]["timed_out"] is True
    assert report["status"] == "failed" and report["report_error"]


def test_stage_runner_hashes_truncated_junit_and_keeps_failure(tmp_path):
    identity = tmp_path / "environment.json"
    identity.write_text('{"runtime": "test"}')
    junit = tmp_path / "results.xml"
    junit.write_text("<testsuite>")
    evidence = tmp_path / "manifest.json"
    evidence.write_text("{}")
    output = tmp_path / "report.json"
    result = run_stage(
        stage_id="synthetic", revision=REVISION, argv=[sys.executable, "-c", "pass"],
        junit=junit, identity=identity, output=output, stdout=tmp_path / "stdout.txt",
        stderr=tmp_path / "stderr.txt", evidence=[evidence], timeout_seconds=10,
        environment_flag_names=[],
    )
    report = json.loads(output.read_text())
    assert result == 1 and report["status"] == "failed"
    assert report["report_error"] and str(junit) in report["evidence_hashes"]
    assert str(evidence) in report["evidence_hashes"]


@pytest.mark.parametrize(
    ("test_name", "launcher"),
    [("test_docker_profile_smoke", "docker"), ("test_podman_profile_smoke", "podman")],
)
def test_required_profile_launcher_cannot_skip(monkeypatch, tmp_path, test_name, launcher):
    from tests.container import test_container_smoke as smoke

    # The broad stage defers image smoke; that setting must not leak into this check.
    monkeypatch.delenv("AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE", raising=False)
    monkeypatch.setenv("AMSFORGE_REQUIRE_CONTAINER", "1")
    monkeypatch.setattr(smoke, "launcher_available", lambda _, *, evidence_path: False)
    target = getattr(smoke, test_name)
    with pytest.raises(pytest.fail.Exception, match="AMSFORGE_REQUIRE_CONTAINER"):
        target("amsforge-ci", "docker/Dockerfile.ci", tmp_path)


def test_stage_timeout_terminates_child_process_group(tmp_path):
    marker = tmp_path / 'child-survived'
    identity = tmp_path / 'identity.json'
    identity.write_text('{"runtime": "test"}')
    child = f'import time; from pathlib import Path; time.sleep(0.8); Path({str(marker)!r}).touch()'
    parent = f'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c",{child!r}]); time.sleep(5)'
    result = run_stage(stage_id='timeout-tree', revision=REVISION,
                       argv=[sys.executable, '-c', parent], junit=tmp_path / 'absent.xml',
                       identity=identity, output=tmp_path / 'report.json',
                       stdout=tmp_path / 'out', stderr=tmp_path / 'err',
                       evidence=[], timeout_seconds=0.4, environment_flag_names=[])
    assert result == 124
    import time
    time.sleep(0.9)
    assert not marker.exists(), 'a timed-out stage left a child running'


def test_broad_allows_exact_declared_optional_skip():
    reports = _reports()
    report = next(row for row in reports if row['stage_id'] == 'broad')
    rule = GATES['optional_skips'][0]
    node = rule['node_prefix']
    report['collected_node_ids'].append(node)
    report['skipped_tests'].append({'node_id': node, 'reason': rule['reason']})
    report['expected_node_ids'] = list(report['collected_node_ids'])
    assert validate_qualification(reports, revision=REVISION, gates=GATES)['status'] == 'passed'


def test_profile_image_smokes_may_skip_only_in_broad_stage():
    gates = copy.deepcopy(GATES)
    reports = _reports()
    broad = next(row for row in reports if row['stage_id'] == 'broad')
    profiles = next(row for row in reports if row['stage_id'] == 'profiles')
    rules = [rule for rule in gates['optional_skips']
             if rule.get('reason') == 'profile image smoke is run in the dedicated profiles stage']
    assert len(rules) == 4

    for rule in rules:
        node = rule['node_prefix']
        broad['collected_node_ids'].append(node)
        broad['expected_node_ids'].append(node)
        broad['skipped_tests'].append({'node_id': node, 'reason': rule['reason']})
        profiles['collected_node_ids'].append(node)
        profiles['expected_node_ids'].append(node)
        profiles['executed_node_ids'].append(node)

    assert validate_qualification(reports, revision=REVISION, gates=gates)['status'] == 'passed'

    node = rules[0]['node_prefix']
    profiles['executed_node_ids'].remove(node)
    profiles['skipped_tests'].append({'node_id': node, 'reason': rules[0]['reason']})
    with pytest.raises(ValueError, match='required test was not executed in profiles'):
        validate_qualification(reports, revision=REVISION, gates=gates)


@pytest.mark.parametrize('option', ['-k', '--ignore=tests/backend', '--deselect=tests/example.py::test_one'])
def test_full_gate_rejects_additional_test_filters(option):
    reports = _reports()
    reports[1]['commands'][0]['argv'] = [*reports[1]['commands'][0]['argv'], option, 'missing']
    with pytest.raises(ValueError, match='command'):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_full_gate_requires_expected_collection_inventory():
    reports = _reports()
    reports[0].pop('expected_node_ids', None)
    with pytest.raises(ValueError, match='expected collection'):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_full_gate_rejects_missing_expected_parameterized_case():
    reports = _reports()
    reports[-1]['expected_node_ids'] = [*reports[-1]['collected_node_ids'], 'tests/container/test_container_smoke.py::test_podman_profile_smoke[amsforge-dev-Dockerfile]']
    with pytest.raises(ValueError, match='collection'):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_stage_records_independent_expected_collection(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'pytest.ini').write_text('[pytest]\n')
    monkeypatch.setenv('PYTEST_ADDOPTS', '-k no_test_matches_this_filter')
    tests = tmp_path / 'tests'
    tests.mkdir()
    (tests / 'test_scope.py').write_text('import pytest\n@pytest.mark.parametrize("value", [1, 2])\ndef test_value(value): assert value > 0\n')
    identity = tmp_path / 'identity.json'
    identity.write_text('{"runtime": "test"}')
    report = tmp_path / 'report.json'
    junit = tmp_path / 'results.xml'
    assert run_stage(stage_id='synthetic', revision=REVISION,
                     argv=[sys.executable, '-m', 'pytest', 'tests', '-q', f'--junitxml={junit}'],
                     junit=junit, identity=identity, output=report, stdout=tmp_path/'stdout', stderr=tmp_path/'stderr',
                     evidence=[], timeout_seconds=30, environment_flag_names=[]) == 0
    data = json.loads(report.read_text())
    assert data['expected_node_ids'] == data['collected_node_ids']
    assert len(data['expected_node_ids']) == 2
    assert data['collection_command']['exit_code'] == 0


def test_collection_timeout_terminates_import_child_processes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tests = tmp_path / 'tests'
    tests.mkdir()
    marker = tmp_path / 'child-survived-collection'
    child = f'import time; from pathlib import Path; time.sleep(3); Path({str(marker)!r}).write_text("alive")'
    (tests / 'test_import.py').write_text(f'import subprocess, sys, time\nfrom pathlib import Path\nPath({str(tmp_path / "collection-started")!r}).touch()\nsubprocess.Popen([sys.executable, "-c", {child!r}])\ntime.sleep(10)\ndef test_one(): pass\n')
    identity = tmp_path / 'identity.json'
    identity.write_text('{"runtime": "test"}')
    result = run_stage(stage_id='synthetic', revision=REVISION,
                       argv=[sys.executable, '-m', 'pytest', 'tests', '-q'],
                       junit=tmp_path/'missing.xml', identity=identity, output=tmp_path/'report.json',
                       stdout=tmp_path/'stdout', stderr=tmp_path/'stderr', evidence=[],
                       timeout_seconds=2, environment_flag_names=[])
    import time
    time.sleep(3.2)
    assert result == 124
    assert (tmp_path / 'collection-started').exists(), 'test did not reach collection import'
    assert not marker.exists(), 'collection timeout left a child process alive'



def test_expected_collection_must_use_the_same_full_command():
    reports = _reports()
    reports[-1]['collection_command']['argv'] += ['-k', 'docker']
    with pytest.raises(ValueError, match='expected collection command'):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_native_absence_does_not_exempt_pure_python_rc_oracle():
    reports = _reports()
    broad = next(report for report in reports if report['stage_id'] == 'broad')
    node = 'tests/backend/test_solver_precision.py::test_rc_oracle_single_pulse_and_release'
    broad['collected_node_ids'].append(node)
    broad['expected_node_ids'].append(node)
    broad['skipped_tests'] = [{'node_id': node, 'reason': 'native compiler/simulator unavailable'}]
    with pytest.raises(ValueError, match='required test'):
        validate_qualification(reports, revision=REVISION, gates=GATES)


@pytest.mark.parametrize("node,allowed", [
    ("tests/integration/test_container_derivatives.py::test_pinned_external_lpf_acceptance[docker]", True),
    ("tests/integration/test_container_derivatives.py::test_pinned_derivative_acceptance[docker]", False),
])
def test_external_model_absence_does_not_waive_independent_derivatives(node,allowed):
    reports = _reports()
    broad = next(report for report in reports if report["stage_id"] == "broad")
    broad["expected_node_ids"].append(node)
    broad["collected_node_ids"].append(node)
    broad["skipped_tests"].append({"node_id": node, "reason": "external CP-PLL sources are not configured"})
    if allowed:
        assert validate_qualification(reports, revision=REVISION, gates=GATES)["status"] == "passed"
    else:
        with pytest.raises(ValueError, match="required test"):
            validate_qualification(reports, revision=REVISION, gates=GATES)


def test_validation_fails_when_compatibility_tests_are_not_collected():
    reports = _reports()
    broad = next(row for row in reports if row["stage_id"] == "broad")
    for key in ("collected_node_ids", "expected_node_ids", "executed_node_ids"):
        broad[key] = [node for node in broad[key] if not node.startswith("tests/compat/")]
    with pytest.raises(ValueError, match="required test prefix was not collected in broad: tests/compat/"):
        validate_qualification(reports, revision=REVISION, gates=GATES)


def test_stage_output_is_streamed_to_files_while_the_command_runs(tmp_path):
    import threading
    import time
    from scripts.release.qualification import _capture_command

    out, err = tmp_path / "logs" / "stage.stdout", tmp_path / "logs" / "stage.stderr"
    script = "import sys,time; print('first line', flush=True); sys.stderr.write('warn\\n'); sys.stderr.flush(); time.sleep(4); print('last')"
    result = {}
    worker = threading.Thread(target=lambda: result.update(
        value=_capture_command([sys.executable, "-c", script], timeout=30, environment=dict(__import__("os").environ),
                               stream_to=(out, err))))
    worker.start()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not (out.exists() and "first line" in out.read_text()):
        time.sleep(0.05)
    assert worker.is_alive(), "the command must still be running when the first line is already on disk"
    assert "first line" in out.read_text() and "warn" in err.read_text()
    worker.join()
    code, text, errors, timed_out = result["value"]
    assert (code, timed_out) == (0, False) and text == "first line\nlast\n" and errors == "warn\n"


def test_streamed_output_survives_a_timeout(tmp_path):
    from scripts.release.qualification import _capture_command

    out, err = tmp_path / "o", tmp_path / "e"
    code, text, errors, timed_out = _capture_command(
        [sys.executable, "-c", "import time; print('partial', flush=True); time.sleep(60)"], timeout=1,
        environment=dict(__import__("os").environ), stream_to=(out, err))
    assert timed_out and code == 124 and "partial" in text and "partial" in out.read_text()
