# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json

import pytest

from amsforge.project import ProjectError, load_project


def manifest(tmp_path, **changes):
    (tmp_path / "a.vams").write_text("module m; endmodule")
    data = dict(schema_version="1.0", top="m", sources=["a.vams"])
    data.update(changes)
    path = tmp_path / "project.json"
    path.write_text(json.dumps(data))
    return path


def test_project_captures_original_bytes_and_hashes_once(tmp_path):
    path = manifest(tmp_path)
    project = load_project(path)
    original = b"module m; endmodule"
    (tmp_path / "a.vams").write_bytes(b"changed")
    assert project.top == "m"
    assert project.sources[0].content == original
    assert project.sources[0].sha256 == hashlib.sha256(original).hexdigest()
    assert project.sources[0].path == (tmp_path / "a.vams").resolve()
    assert project.manifest_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("changes", [
    {"schema_version": "2.0"}, {"top": ""}, {"top": "bad.name"},
    {"sources": []}, {"sources": ["missing.vams"]}, {"sources": ["../a.vams"]},
    {"sources": ["a.vams", "./a.vams"]}, {"sources": [True]},
    {"sources": "a.vams"}, {"unknown": 1},
])
def test_strict_project_manifest(tmp_path, changes):
    with pytest.raises(ProjectError) as error:
        load_project(manifest(tmp_path, **changes))
    assert str(tmp_path / "project.json") in str(error.value)


def test_reject_duplicate_keys_nonutf8_and_directory(tmp_path):
    path = manifest(tmp_path)
    path.write_text('{"schema_version":"1.0","top":"m","top":"n","sources":["a.vams"]}')
    with pytest.raises(ProjectError, match="duplicate"):
        load_project(path)
    path = manifest(tmp_path)
    (tmp_path / "a.vams").write_bytes(b"\xff")
    with pytest.raises(ProjectError, match="UTF-8"):
        load_project(path)
    path = manifest(tmp_path, sources=["."])
    with pytest.raises(ProjectError, match="regular"):
        load_project(path)


def test_reject_absolute_and_symlink_escape(tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside.vams")
    outside.write_text("module other; endmodule")
    try:
        with pytest.raises(ProjectError):
            load_project(manifest(tmp_path, sources=[str(outside)]))
        (tmp_path / "link.vams").symlink_to(outside)
        with pytest.raises(ProjectError, match="escape"):
            load_project(manifest(tmp_path, sources=["link.vams"]))
    finally:
        outside.unlink()
