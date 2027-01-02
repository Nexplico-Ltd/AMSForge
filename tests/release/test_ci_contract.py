# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Public CI must be read-only and full qualification must be sequential."""

import json
from pathlib import Path
import re
import shlex

import yaml
import pytest


ROOT = Path(__file__).parents[2]
STAGES = ["packages", "broad", "profiles"]
PR_TEST_PATHS = [
    "tests/frontend",
    "tests/ir",
    "tests/runtime",
    "tests/bridges",
    "tests/benchmarks",
    "tests/backend/test_cli.py",
    "tests/backend/test_expressions.py",
    "tests/backend/test_lower.py",
    "tests/backend/test_mixed_compile.py",
    "tests/backend/test_netlist.py",
    "tests/backend/test_provenance.py",
    "tests/backend/test_source_compile.py",
    "tests/backend/test_veriloga.py",
    "tests/backend/test_native_capability.py",
    "tests/backend/test_native_characterization.py",
    "tests/backend/test_native_lower.py",
    "tests/backend/test_native_experiment.py",
    "tests/container/test_container_contract.py",
    "tests/agent",
    "tests/docs",
    "tests/compat",
    "tests/integration/test_default_event_engine.py",
    "tests/release/test_ci_contract.py",
    "tests/release/test_qualification.py",
    "tests/release/test_release_docs.py",
    "tests/release/test_version_consistency.py",
    "tests/release/test_runner_measure.py",
]
CI_CDR_EXCLUSION = ["-k", "not cdr"]


def _workflow(path):
    return yaml.load((ROOT / path).read_text(), Loader=yaml.BaseLoader)


def test_pr_workflow_is_unprivileged():
    source = (ROOT / ".github/workflows/ci.yml").read_text()
    workflow = yaml.load(source, Loader=yaml.BaseLoader)
    assert "pull_request" in workflow["on"]
    assert "pull_request_target" not in workflow["on"]
    assert workflow["permissions"] == {"contents": "read"}
    assert "secrets." not in source
    assert workflow["jobs"]
    for job in workflow["jobs"].values():
        assert job["runs-on"] == "ubuntu-24.04"
        assert job.get("permissions", {"contents": "read"}) == {"contents": "read"}
        assert not re.search(r"uses:\s*[^\s]+@(?![0-9a-f]{40}\b)", yaml.dump(job))
    matrix = workflow["jobs"]["checks"]["strategy"]["matrix"]["python-version"]
    assert matrix == ["3.11", "3.12"]
    assert any(
        step.get("name") == "Build and inspect wheel and sdist"
        for step in workflow["jobs"]["checks"]["steps"]
    )


def test_full_workflow_uses_exact_revision_and_all_stages():
    source = (ROOT / ".github/workflows/release-qualification.yml").read_text()
    workflow = yaml.load(source, Loader=yaml.BaseLoader)
    assert "workflow_dispatch" in workflow["on"]
    assert workflow["on"]["workflow_dispatch"]["inputs"]["candidate_sha"]["required"] == "true"
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert set(jobs) == set(STAGES) | {"validate"}
    gates = yaml.safe_load((ROOT / "scripts/release/gates.json").read_text())
    assert [item["id"] for item in gates["stages"]] == STAGES
    expected_needs = [None, "packages", "broad"]
    for stage, needs in zip(STAGES, expected_needs):
        job = jobs[stage]
        if stage == "profiles":
            assert job["needs"] == "broad"
        elif needs:
            assert job["needs"] == needs
        checkout = [step for step in job["steps"] if step.get("uses", "").startswith("actions/checkout@")]
        assert checkout and checkout[0]["with"]["ref"] == "${{ inputs.candidate_sha }}"
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"])
    assert jobs["validate"]["needs"] == "profiles"
    validate_checkout = next(step for step in jobs["validate"]["steps"] if step.get("uses", "").startswith("actions/checkout@"))
    assert validate_checkout["with"]["ref"] == "${{ inputs.candidate_sha }}"
    validate_text = "\n".join(step.get("run", "") for step in jobs["validate"]["steps"])
    assert "scripts.release.qualification validate" in validate_text


def test_m41_gate_runs_profiles_without_physical_benchmark():
    workflow = _workflow(".github/workflows/release-qualification.yml")
    jobs = workflow["jobs"]
    assert "cp-pll" not in jobs
    assert set(jobs) == {"packages", "broad", "profiles", "validate"}
    assert jobs["profiles"]["needs"] == "broad"
    assert jobs["profiles"]["if"] == "${{ inputs.run_physical && needs.broad.result == 'success' }}"
    assert jobs["validate"]["if"] == "${{ inputs.run_physical && needs.profiles.result == 'success' }}"
    broad_env = next(step["env"] for step in jobs["broad"]["steps"] if "env" in step)
    assert "AMSFORGE_REQUIRE_CP_PLL_CONTAINERS" not in broad_env
    assert broad_env["AMSFORGE_REQUIRE_CONTAINER"] == "1"
    assert broad_env["AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS"] == "1"
    profile_env = next(step["env"] for step in jobs["profiles"]["steps"] if "env" in step)
    assert profile_env["AMSFORGE_REQUIRE_CONTAINER"] == "1"
    assert profile_env["AMSFORGE_PROFILE_PHYSICAL"] == "0"


def test_pr_checks_run_the_fast_core_suite():
    workflow = _workflow('.github/workflows/ci.yml')
    command = next(step['run'] for step in workflow['jobs']['checks']['steps']
                   if 'python -m pytest' in step.get('run', ''))
    argv = shlex.split(command)
    assert argv == ['python', '-m', 'pytest', *PR_TEST_PATHS, *CI_CDR_EXCLUSION, '-q']


def test_m41_broad_stage_excludes_benchmark_and_verification_suites():
    gates = yaml.safe_load((ROOT / "scripts/release/gates.json").read_text())
    broad = next(stage for stage in gates["stages"] if stage["id"] == "broad")
    assert broad["command"][-3:] == ["--ignore=tests/verification", "-k", "not cdr"]
    workflow = _workflow(".github/workflows/release-qualification.yml")
    command = next(step["run"] for step in workflow["jobs"]["broad"]["steps"]
                   if "--stage-id broad" in step.get("run", ""))
    assert "--ignore=tests/verification" in command
    assert '-k "not cdr"' in command


def test_every_m41_pytest_stage_filters_benchmark_tests():
    gates = yaml.safe_load((ROOT / "scripts/release/gates.json").read_text())
    for stage in gates["stages"]:
        command = stage["command"]
        assert "-k" in command and command[command.index("-k") + 1] == "not cdr"
    workflow = _workflow(".github/workflows/release-qualification.yml")
    for stage in ("packages", "broad", "profiles"):
        command = "\n".join(step.get("run", "") for step in workflow["jobs"][stage]["steps"])
        assert '-k "not cdr"' in command


def test_native_build_evidence_is_scoped_to_each_qualification_job():
    workflow = _workflow('.github/workflows/release-qualification.yml')
    assert 'AMSFORGE_BUILD_EVIDENCE_DIR' not in workflow.get('env', {})
    for stage in STAGES[1:]:
        job = workflow['jobs'][stage]
        assert job['env']['AMSFORGE_BUILD_EVIDENCE_DIR'] == f'${{{{ github.workspace }}}}/artifacts/native-builds/{stage}'


def test_broad_pytest_temporary_files_are_outside_uploaded_artifacts():
    workflow = _workflow('.github/workflows/release-qualification.yml')
    steps = workflow['jobs']['broad']['steps']
    command = next(step['run'] for step in steps if '--stage-id broad' in step.get('run', ''))
    assert '--basetemp="$RUNNER_TEMP/broad-pytest"' in command
    assert '--evidence artifacts/broad-pytest' not in command
    cleanup_index = next(
        index for index, step in enumerate(steps)
        if step.get('name') == 'Remove broad pytest temporary files'
    )
    upload_index = next(
        index for index, step in enumerate(steps)
        if step.get('name') == 'Upload broad-stage evidence'
    )
    cleanup = steps[cleanup_index]
    assert cleanup['if'] == 'always()'
    assert 'rm -rf -- "$RUNNER_TEMP/broad-pytest"' in cleanup['run']
    assert cleanup_index < upload_index


def test_final_validation_only_checks_required_stage_reports():
    workflow = _workflow('.github/workflows/release-qualification.yml')
    command = '\n'.join(step.get('run', '') for step in workflow['jobs']['validate']['steps'])
    assert 'scripts.release.qualification validate' in command
    assert 'physical-summary.json' not in command
    assert 'observations(' not in command


def test_release_workflow_has_no_physical_benchmark_jobs_or_input():
    workflow = _workflow('.github/workflows/release-qualification.yml')
    inputs = workflow['on']['workflow_dispatch']['inputs']
    assert 'run_cdr' not in inputs
    assert {'packages', 'broad', 'profiles', 'validate'} == set(workflow['jobs'])
    source = (ROOT / '.github/workflows/release-qualification.yml').read_text()
    assert 'Run pinned Docker CDR gate' not in source
    assert 'Run pinned Podman CDR gate' not in source
    decision = (ROOT / 'docs/DECISIONS.md').read_text()
    assert 'ADR-028 supersedes that gate definition' in decision
    assert 'No CI workflow runs CDR tests' in decision
    assert 'pytest -k "not cdr"' in decision
    gates = yaml.safe_load((ROOT / "scripts/release/gates.json").read_text())
    assert all("cdr" not in item["node_prefix"].lower() for item in gates["optional_skips"])


def test_release_packages_qualifies_the_actual_uploaded_archives():
    workflow = _workflow('.github/workflows/release-qualification.yml')
    command = '\n'.join(step.get('run', '') for step in workflow['jobs']['packages']['steps'])
    assert 'scripts.release.package_install' in command
    assert '--wheel "$wheel" --sdist "$sdist"' in command
    assert '--wheelhouse artifacts/package-dependencies' in command
    assert '--report artifacts/packages/installed-smoke.json' in command


def test_final_validation_uses_the_three_stage_gate():
    workflow = _workflow('.github/workflows/release-qualification.yml')
    command = '\n'.join(step.get('run', '') for step in workflow['jobs']['validate']['steps'])
    assert 'scripts.release.qualification validate' in command
    assert 'physical-summary.json' not in command


@pytest.mark.parametrize('launcher', ['docker', 'podman'])
def test_profile_observation_comparison_rejects_cross_profile_drift(monkeypatch, launcher):
    from tests.container import test_container_smoke as smoke
    monkeypatch.setattr(smoke, '_PHYSICAL_OBSERVATIONS', {})
    assert hasattr(smoke, '_remember_physical_observations')
    observations = {'nominal-1': {'trace': 'same'}, 'nominal-2': {'trace': 'same'}, 'refined': {'trace': 'refined'}}
    smoke._remember_physical_observations('amsforge-dev', launcher, observations)
    drift = {**observations, 'refined': {'trace': 'drift'}}
    with pytest.raises(AssertionError, match='observations differ'):
        smoke._remember_physical_observations('amsforge-ci', launcher, drift)


def test_release_checks_make_profiles_optional_without_benchmark():
    workflow = _workflow(".github/workflows/release-qualification.yml")
    option = workflow["on"]["workflow_dispatch"]["inputs"]["run_physical"]
    assert option["type"] == "boolean"
    assert option["required"] == "false"
    assert option["default"] == "false"
    for stage in ("packages", "broad"):
        assert "if" not in workflow["jobs"][stage]
    assert "run_cdr" not in workflow["on"]["workflow_dispatch"]["inputs"]
    assert workflow["jobs"]["profiles"]["if"] == "${{ inputs.run_physical && needs.broad.result == 'success' }}"
    assert workflow["jobs"]["validate"]["if"] == "${{ inputs.run_physical && needs.profiles.result == 'success' }}"


def test_partial_release_checks_report_their_scope():
    workflow = _workflow(".github/workflows/release-qualification.yml")
    summary = next(step for step in workflow["jobs"]["packages"]["steps"]
                   if step.get("name") == "Report partial check scope")
    assert summary["if"] == "${{ !inputs.run_physical }}"
    assert "$GITHUB_STEP_SUMMARY" in summary["run"]
    assert "packages and broad regression only" in summary["run"]
    assert "Set run_physical=true to complete the M4.1 CI gate" in summary["run"]
    profile_summary = next(step for step in workflow["jobs"]["profiles"]["steps"]
                           if step.get("name") == "Report CDR exclusion")
    assert "$GITHUB_STEP_SUMMARY" in profile_summary["run"]
    assert "CDR tests are excluded from CI" in profile_summary["run"]


def test_external_cp_pll_skips_are_explicitly_scoped():
    import json
    gates = json.loads((ROOT / "scripts/release/gates.json").read_text())
    broad = next(stage for stage in gates["stages"] if stage["id"] == "broad")
    assert "AMSFORGE_REQUIRE_CP_PLL_CONTAINERS" not in broad["environment_flags"]
    assert "--ignore=tests/integration/test_container_cp_pll_closed_loop.py" not in broad["command"]
    skips = {rule["node_prefix"] for rule in gates["optional_skips"]
             if rule["reason"] == "external CP-PLL sources are not configured"}
    assert "tests/integration/test_container_derivatives.py::test_pinned_external_lpf_acceptance" in skips
    assert "tests/integration/test_container_derivatives.py::test_pinned_derivative_acceptance" not in skips
    assert all("::test_" in node for node in skips)


def test_native_investigation_skips_are_scoped_to_unselected_experiments():
    import json
    gates = json.loads((ROOT / 'scripts/release/gates.json').read_text())
    reason = 'native XSPICE experiment requires explicit pinned image selection'
    rules = [rule for rule in gates['optional_skips'] if rule['reason'] == reason]
    assert {rule['node_prefix'] for rule in rules} == {
        'tests/integration/test_container_native_capability.py::test_container_native_capability_reruns',
        'tests/integration/test_container_native_comparison.py::test_container_native_rejection_is_explicit',
        'tests/integration/test_container_native_comparison.py::test_container_external_reference_is_explicitly_unqualified',
    }
    assert all(rule['stage_id'] == 'broad' for rule in rules)
    assert all('AMSFORGE_REQUIRE_NATIVE_XSPICE' not in stage['environment_flags']
               for stage in gates['stages'])


def test_profile_image_smokes_run_once_in_the_dedicated_profiles_stage():
    import json
    gates = json.loads((ROOT / "scripts/release/gates.json").read_text())
    workflow = _workflow(".github/workflows/release-qualification.yml")
    broad = next(stage for stage in gates["stages"] if stage["id"] == "broad")
    profile_env = next(step["env"] for step in workflow["jobs"]["profiles"]["steps"] if "env" in step)
    expected = {
        "tests/container/test_container_smoke.py::test_docker_profile_smoke[amsforge-dev-Dockerfile]",
        "tests/container/test_container_smoke.py::test_docker_profile_smoke[amsforge-ci-docker/Dockerfile.ci]",
        "tests/container/test_container_smoke.py::test_podman_profile_smoke[amsforge-dev-Dockerfile]",
        "tests/container/test_container_smoke.py::test_podman_profile_smoke[amsforge-ci-docker/Dockerfile.ci]",
    }
    rules = [rule for rule in gates["optional_skips"]
             if rule.get("reason") == "profile image smoke is run in the dedicated profiles stage"]
    assert {rule["node_prefix"] for rule in rules} == expected
    assert all(rule["stage_id"] == "broad" for rule in rules)
    assert broad["environment_flags"]["AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE"] == "1"
    assert "AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE" not in profile_env
    assert profile_env["AMSFORGE_PROFILE_PHYSICAL"] == "0"


def test_native_workflow_requires_rust_mixed_correctness():
    workflow=_workflow('.github/workflows/ci.yml')
    job=workflow['jobs'].get('native')
    assert job is not None, 'native correctness job is missing'
    assert job['env']['AMSFORGE_REQUIRE_RUST_RUNTIME']=='1'
    assert job['env']['RUSTUP_TOOLCHAIN']=='1.75.0'
    commands='\n'.join(step.get('run','') for step in job['steps'])
    assert 'scripts.release.build_rust_runtime' in commands
    for path in ('tests/runtime/rust_core','tests/verification/test_rust_mixed_evidence.py',
                 'tests/integration/test_rust_mixed_selection.py','tests/release/test_rust_mixed_install.py'):
        assert path in shlex.split(commands.replace('\\\n',' ')), path
    assert 'AMSFORGE_REQUIRE_NGSPICE_COSIM' not in job['env']


def test_native_ci_installs_default_worker_and_tests_implicit_selection():
    job = _workflow('.github/workflows/ci.yml')['jobs']['native']
    assert job['env']['AMSFORGE_REQUIRE_NATIVE_WORKER'] == '1'
    commands = '\n'.join(step.get('run', '') for step in job['steps'])
    assert 'cargo fetch --locked --manifest-path native/cosim-worker/Cargo.toml' in commands
    assert 'scripts.release.build_cosim_worker --output artifacts/cosim-worker' in commands
    assert 'artifacts/cosim-worker' in commands and 'GITHUB_PATH' in commands
    assert 'tests/integration/test_default_native_cosim.py' in commands
    assert 'tests/integration/test_cosim_backend_selection.py' in commands


def test_pr_fast_set_runs_the_compatibility_tests():
    assert "tests/compat" in PR_TEST_PATHS
    workflow = _workflow('.github/workflows/ci.yml')
    command = next(step['run'] for step in workflow['jobs']['checks']['steps']
                   if 'python -m pytest' in step.get('run', ''))
    assert "tests/compat" in shlex.split(command)


def test_broad_stage_requires_the_compatibility_tests():
    gates = yaml.safe_load((ROOT / "scripts/release/gates.json").read_text())
    broad = next(stage for stage in gates["stages"] if stage["id"] == "broad")
    assert "tests/compat/" in broad["required_node_prefixes"]


def test_profiles_stage_includes_the_loop_gate():
    gates = yaml.safe_load((ROOT / "scripts/release/gates.json").read_text())
    profiles = next(stage for stage in gates["stages"] if stage["id"] == "profiles")
    assert "tests/container/test_loop_gate.py" in profiles["command"]
    assert "tests/container/test_loop_gate.py::" in profiles["required_node_prefixes"]
    workflow = _workflow(".github/workflows/release-qualification.yml")
    command = next(step["run"] for step in workflow["jobs"]["profiles"]["steps"]
                   if "--stage-id profiles" in step.get("run", ""))
    assert "tests/container/test_loop_gate.py" in command


def test_workflows_read_the_package_version_instead_of_pinning_it():
    import re
    for path in (".github/workflows/ci.yml", ".github/workflows/release-qualification.yml"):
        text = (ROOT / path).read_text()
        assert not re.search(r"--version\s+[0-9]", text), f"{path} pins a package version"
        assert 'tomllib.load(open("pyproject.toml","rb"))["project"]["version"]' in text, path
        assert '--version "$VERSION"' in text, path


def _steps(job):
    return _workflow(".github/workflows/release-qualification.yml")["jobs"][job]["steps"]


def test_heavy_jobs_free_runner_disk_before_installing_anything():
    for job in ("broad", "profiles"):
        steps = _steps(job)
        names = [step.get("name", "") for step in steps]
        index = next(i for i, step in enumerate(steps) if "Free preinstalled runner software" in step.get("name", ""))
        run = steps[index]["run"]
        for path in ("/usr/share/dotnet", "/usr/local/lib/android", "/opt/ghc"):
            assert path in run, (job, path)
        assert "hostedtoolcache/Python" not in run, "removing the toolcache would break setup-python"
        first_install = next(i for i, step in enumerate(steps) if "pip install" in step.get("run", "") or "apt-get" in step.get("run", ""))
        assert index < first_install, (job, names)
        assert "df -h" in run and "artifacts/" in run, "the freed space must be recorded as evidence"


def test_heavy_jobs_record_a_disk_trace_that_survives_a_full_disk():
    for job in ("broad", "profiles"):
        steps = _steps(job)
        trace = next(step for step in steps if "Start disk trace" in step.get("name", ""))
        run = trace["run"]
        assert "artifacts/disk-trace.log" in run and "df -h" in run and "system df" in run
        assert "while" in run and "&" in run, "the trace runs in the background"
        main = next(i for i, step in enumerate(steps) if "--stage-id" in step.get("run", ""))
        assert steps.index(trace) < main
        upload = next(step for step in steps if "upload-artifact" in step.get("uses", ""))
        assert upload.get("if") == "always()"


def test_broad_stage_installs_the_rust_runtime_and_the_cosim_worker():
    workflow = _workflow(".github/workflows/release-qualification.yml")
    job = workflow["jobs"]["broad"]
    assert job["env"]["RUSTUP_TOOLCHAIN"] == "1.75.0"
    assert job["env"]["AMSFORGE_REQUIRE_RUST_RUNTIME"] == "1"
    assert job["env"]["AMSFORGE_REQUIRE_NATIVE_WORKER"] == "1"
    assert job["env"]["AMSFORGE_REVISION"] == "${{ inputs.candidate_sha }}"
    steps = job["steps"]
    runtime = next(i for i, s in enumerate(steps) if "scripts.release.build_rust_runtime" in s.get("run", ""))
    worker = next(i for i, s in enumerate(steps) if "scripts.release.build_cosim_worker" in s.get("run", ""))
    main = next(i for i, s in enumerate(steps) if "--stage-id broad" in s.get("run", ""))
    assert runtime < worker < main
    assert "rustup toolchain install 1.75.0" in "".join(s.get("run", "") for s in steps[:runtime + 1])
    assert "GITHUB_PATH" in steps[worker]["run"]


def test_broad_stage_installs_the_pinned_native_tools_on_the_runner():
    text = (ROOT / ".github/workflows/release-qualification.yml").read_text()
    broad = text.split("\n  broad:\n")[1].split("\n  profiles:\n")[0]
    install = broad.index("scripts/release/install_native_tools.sh docker /opt/amsforge")
    assert install < broad.index("Run required broad suite")
    for needed in ("libklu2", "/opt/amsforge/tools/openvaf/bin", "/opt/amsforge/tools/ngspice-baseline/bin",
                   "AMSFORGE_NGSPICE_SHARED_LIBRARY=", "AMSFORGE_NGSPICE_BASELINE_LIBRARY=",
                   "AMSFORGE_NATIVE_COSIM_WORKER=", "AMSFORGE_RUST_RUNTIME_WHEEL=",
                   "AMSFORGE_REQUIRE_NATIVE_COSIM_ABI=1", "AMSFORGE_REQUIRE_FST_TOOLS=1",
                   "AMSFORGE_REQUIRE_NATIVE_RC_RUNNER=1", "AMSFORGE_REQUIRE_RUST_PACKAGES=1"):
        assert needed in broad, needed


def test_native_tool_installer_builds_the_locked_toolchain_from_committed_files():
    text = (ROOT / "scripts/release/install_native_tools.sh").read_text()
    for needed in ("git -C", "archive HEAD", "toolchain.py", "input-digest",
                   "docker/toolchain/Dockerfile", "localhost/amsforge-toolchain:", "/opt/amsforge/tools"):
        assert needed in text, needed


def _broad_skip_is_optional(node: str, reason: str) -> bool:
    gates = json.loads((ROOT / "scripts/release/gates.json").read_text())
    return any(node.startswith(rule["node_prefix"]) and reason == rule["reason"]
               and rule.get("stage_id") in (None, "broad") for rule in gates["optional_skips"])


def test_inputs_a_public_runner_cannot_have_are_optional_broad_skips():
    for node, reason in (
        ("tests/backend/test_native_cp_pll_acceptance.py::test_external_source_fingerprints",
         "external CP-PLL sources are not configured"),
        ("tests/nix/test_openvaf.py::test_compiled_output", "nix with /nix mount is required"),
    ):
        assert any(rule["node_prefix"].startswith(node.split("::")[0]) and rule["reason"] == reason
                   for rule in json.loads((ROOT / "scripts/release/gates.json").read_text())["optional_skips"]), node


def test_tool_dependent_core_tests_may_not_be_skipped_in_the_broad_stage():
    for node, reason in (
        ("tests/runtime/test_native_cosim_parity.py::test_parity",
         "Pinned native header is not installed in this host environment."),
        ("tests/spec_check/test_end_to_end.py::test_end_to_end", "requires openvaf and ngspice on PATH"),
        ("tests/agent/test_harness_integration.py::test_loop", "openvaf and ngspice are not installed"),
        ("tests/probes/test_fst_export.py::test_export", "pinned FST tools are unavailable"),
    ):
        assert not _broad_skip_is_optional(node, reason), node


def test_test_module_names_are_unique_for_whole_suite_collection():
    # The broad stage collects tests/ in one process, where pytest imports a file by its path below
    # the nearest parent without __init__.py. Pull-request CI never collects all directories at once.
    modules = {}
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        root = path.parent
        while (root / "__init__.py").is_file():
            root = root.parent
        modules.setdefault(path.relative_to(root).as_posix(), []).append(path.relative_to(ROOT).as_posix())
    assert {name: paths for name, paths in modules.items() if len(paths) > 1} == {}
