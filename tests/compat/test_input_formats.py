# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import shutil

import pytest

from amsforge.ir.codec import parse_ir_json
from amsforge.ir.validate import IRValidationError
from amsforge.probes.config import parse_probe_config
from amsforge.probes.recording.codec import read_recording_metadata
from amsforge.probes.recording.reader import RecordingReader
from amsforge.spec_check.run import load_run
from amsforge.spec_check.spec import parse_spec
from tests.compat.fixtures import FIXTURES
from tests.spec_check.conftest import make_run


def fixture(fmt, version):
    return FIXTURES / fmt / version


def test_spec_check_file_1_0_is_accepted():
    spec = parse_spec((fixture("spec-check-file", "1.0") / "check.json").read_bytes())
    assert [r.id for r in spec.requirements] == ["peak", "wave"]


def test_simulate_run_directory_1_0_is_accepted():
    run = load_run(fixture("simulate-manifest", "1.0"))
    assert run.manifest["schema_version"] == "1.0" and run.manifest["status"] == "completed"
    import hashlib
    assert run.trace_sha256 == hashlib.sha256((fixture("simulate-manifest", "1.0") / "trace.dat").read_bytes()).hexdigest()


def test_legacy_ir_1_0_is_accepted():
    module = parse_ir_json((fixture("ir", "1.0") / "ir.json").read_text())
    assert module.schema_version == "1.0"


def test_probe_config_1_0_is_accepted_in_json_and_yaml():
    directory = fixture("probe-config", "1.0")
    for name, form in (("probes.json", "json"), ("probes.yaml", "yaml")):
        result = parse_probe_config((directory / name).read_bytes(), format=form, source_path=name)
        assert result.diagnostics == () and result.config.probes[0].selector == "top.x"


def test_probe_recording_1_0_is_read_back():
    directory = fixture("probe-recording", "1.0")
    metadata = read_recording_metadata((directory / "probe-recording.json").read_bytes())
    assert metadata.schema_version == "1.0" and metadata.status == "completed"
    reader = RecordingReader(directory)
    assert [row.value for row in reader.iter_observations()] == [0, 1]


def test_unknown_versions_are_rejected_not_translated():
    spec = json.loads((fixture("spec-check-file", "1.0") / "check.json").read_text())
    spec["schema_version"] = "9.9"
    with pytest.raises(Exception) as error:
        parse_spec(json.dumps(spec).encode())
    assert "schema_version" in str(error.value)
    config = parse_probe_config(b'{"schema_version":"9.9","probes":[{"select":"a","operation":"b"}]}',
                                format="json", source_path="p.json")
    assert config.config is None and "version" in config.diagnostics[0].message
    ir = json.loads((fixture("ir", "1.0") / "ir.json").read_text())
    ir["schema_version"] = "9.9"
    with pytest.raises(IRValidationError, match="unsupported AMS-IR schema version '9.9'"):
        parse_ir_json(json.dumps(ir))


def test_run_directory_with_a_future_manifest_version_is_rejected(tmp_path):
    run = tmp_path / "run"
    shutil.copytree(fixture("simulate-manifest", "1.0"), run)
    (run / "SHA256SUMS").unlink()
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["schema_version"] = "9.9"
    (run / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(Exception) as error:
        load_run(run)
    assert "schema_version 1.0" in str(error.value)
