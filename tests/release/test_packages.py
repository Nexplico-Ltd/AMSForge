# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Distribution policy checks for the initial public release."""

import io
from pathlib import Path
import tarfile
import zipfile

import pytest

from scripts.release.package_check import inspect_distributions


TABLES = ("parser-tables.json", "parser-tables-compilation_unit.bin", "parser-tables-start.bin")


def _write_wheel(path: Path, *, version: str = "0.4.0", extra: str | None = None,
                 tables: tuple[str, ...] = TABLES) -> None:
    metadata = (
        "Metadata-Version: 2.1\n"
        "Name: amsforge\n"
        f"Version: {version}\n"
        "Requires-Python: >=3.11\n\n"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("amsforge/__init__.py", '__version__ = "0.4.0"\n')
        archive.writestr("amsforge/frontend/grammar.lark", "start: WORD\n")
        archive.writestr("amsforge/agent_skills/amsforge-diagnostics/SKILL.md", "skill\n")
        for table in tables:
            archive.writestr(f"amsforge/frontend/{table}", "tables")
        archive.writestr("amsforge-0.4.0.dist-info/METADATA", metadata)
        archive.writestr("amsforge-0.4.0.dist-info/WHEEL", "Wheel-Version: 1.0\n")
        archive.writestr("amsforge-0.4.0.dist-info/licenses/LICENSE", "Apache-2.0")
        archive.writestr("amsforge-0.4.0.dist-info/licenses/NOTICE", "AMSForge")
        if extra:
            archive.writestr(extra, "must not ship")


def _write_sdist(path: Path, *, version: str = "0.4.0", extra: str | None = None,
                 tables: tuple[str, ...] = TABLES) -> None:
    entries = {
        "PKG-INFO": f"Metadata-Version: 2.1\nName: amsforge\nVersion: {version}\nRequires-Python: >=3.11\n",
        "pyproject.toml": '[project]\nname="amsforge"\nversion="0.4.0"\n',
        "README.md": "AMSForge",
        "LICENSE": "Apache-2.0",
        "NOTICE": "AMSForge",
        "MANIFEST.in": "include LICENSE NOTICE",
        "requirements.lock": "setuptools==80.9.0\n",
        "src/amsforge/__init__.py": '__version__ = "0.4.0"\n',
        "src/amsforge/frontend/grammar.lark": "start: WORD\n",
        "src/amsforge/agent_skills/amsforge-diagnostics/SKILL.md": "skill\n",
        **{f"src/amsforge/frontend/{table}": "tables" for table in tables},
    }
    with tarfile.open(path, "w:gz") as archive:
        for name, value in entries.items():
            data = value.encode()
            info = tarfile.TarInfo(f"amsforge-0.4.0/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if extra:
            data = b"must not ship"
            info = tarfile.TarInfo(f"amsforge-0.4.0/{extra}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def _distributions(tmp_path, *, wheel_extra=None, sdist_extra=None):
    wheel, sdist = tmp_path / "amsforge-0.4.0-py3-none-any.whl", tmp_path / "amsforge-0.4.0.tar.gz"
    _write_wheel(wheel, extra=wheel_extra)
    _write_sdist(sdist, extra=sdist_extra)
    return wheel, sdist


def test_version_and_required_package_members(tmp_path):
    wheel, sdist = _distributions(tmp_path)

    report = inspect_distributions(wheel, sdist, version="0.4.0")

    assert report["version"] == "0.4.0"
    assert report["wheel_sha256"]
    assert report["sdist_sha256"]
    assert "amsforge/frontend/grammar.lark" in report["wheel_members"]
    assert "LICENSE" in report["sdist_members"]
    assert "NOTICE" in report["sdist_members"]
    assert "requirements.lock" in report["sdist_members"]


@pytest.mark.parametrize("extra", [
    ".env", ".codex/state", "build/lib/amsforge.py", "amsforge/native.so",
    "tests/private.vams", "benchmarks/cdr/source/model.vams", "docker/Dockerfile.ci",
])
def test_distribution_rejects_local_state_and_native_outputs(tmp_path, extra):
    wheel, sdist = _distributions(tmp_path, wheel_extra=extra, sdist_extra=extra)

    with pytest.raises(ValueError, match="distribution member"):
        inspect_distributions(wheel, sdist, version="0.4.0")


def test_distribution_rejects_version_mismatch(tmp_path):
    wheel, sdist = _distributions(tmp_path)
    _write_wheel(wheel, version="0.1.0.dev0")

    with pytest.raises(ValueError, match="version"):
        inspect_distributions(wheel, sdist, version="0.4.0")


def test_base_sdist_allows_only_optional_runtime_source_inputs(tmp_path):
    wheel,sdist=_distributions(tmp_path,sdist_extra='native/event-runtime/src/lib.rs')
    assert 'native/event-runtime/src/lib.rs' in inspect_distributions(wheel,sdist,version='0.4.0')['sdist_members']


@pytest.mark.parametrize('extra',['native/event-runtime/target/debug/generated','native/event-runtime/src/runtime.so','native/unrelated/src/lib.rs'])
def test_base_sdist_rejects_generated_or_unrelated_native_members(tmp_path,extra):
    wheel,sdist=_distributions(tmp_path,sdist_extra=extra)
    with pytest.raises(ValueError,match='distribution member'):inspect_distributions(wheel,sdist,version='0.4.0')


@pytest.mark.parametrize("missing", TABLES)
def test_a_wheel_without_the_parser_tables_is_rejected(tmp_path, missing):
    wheel, sdist = tmp_path / "amsforge-0.4.0-py3-none-any.whl", tmp_path / "amsforge-0.4.0.tar.gz"
    _write_wheel(wheel, tables=tuple(t for t in TABLES if t != missing))
    _write_sdist(sdist)

    with pytest.raises(ValueError, match="wheel is missing required members"):
        inspect_distributions(wheel, sdist, version="0.4.0")


@pytest.mark.parametrize("missing", TABLES)
def test_an_sdist_without_the_parser_tables_is_rejected(tmp_path, missing):
    wheel, sdist = tmp_path / "amsforge-0.4.0-py3-none-any.whl", tmp_path / "amsforge-0.4.0.tar.gz"
    _write_wheel(wheel)
    _write_sdist(sdist, tables=tuple(t for t in TABLES if t != missing))

    with pytest.raises(ValueError, match="sdist is missing required members"):
        inspect_distributions(wheel, sdist, version="0.4.0")
