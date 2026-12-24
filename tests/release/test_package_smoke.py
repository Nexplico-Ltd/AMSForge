# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Installed-package smoke checks outside the source checkout."""

from pathlib import Path
import shutil
import os
import subprocess
import sys
import tarfile
import venv
import zipfile

import pytest

from scripts.release.package_smoke import smoke_installed
from scripts.release.package_check import inspect_distributions


ROOT = Path(__file__).parents[2]


def _install_checkout_copy(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "source"
    shutil.copytree(ROOT / "src", source / "src")
    for name in ("pyproject.toml", "README.md", "LICENSE", "NOTICE", "MANIFEST.in", "requirements.lock"):
        shutil.copy2(ROOT / name, source / name)
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    subprocess.run(
        [sys.executable, "-c", "from setuptools.build_meta import build_sdist; import os, sys; os.chdir(sys.argv[1]); build_sdist(sys.argv[2])",
         str(source), str(wheelhouse)], check=True, capture_output=True, text=True,
    )
    sdist_path = next(wheelhouse.glob("*.tar.gz"))
    extracted = tmp_path / "sdist"
    extracted.mkdir()
    with tarfile.open(sdist_path, "r:gz") as archive:
        archive.extractall(extracted, filter="data")
    sdist_root = next(extracted.iterdir())
    rebuilt_wheels = tmp_path / "rebuilt-wheels"
    rebuilt_wheels.mkdir()
    subprocess.run(
        [sys.executable, "-c", "from setuptools.build_meta import build_wheel; import os, sys; os.chdir(sys.argv[1]); build_wheel(sys.argv[2])",
         str(sdist_root), str(rebuilt_wheels)], check=True, capture_output=True, text=True,
    )
    wheel = next(rebuilt_wheels.glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert "amsforge/frontend/grammar.lark" in names
        assert "amsforge/agent_skills/amsforge-diagnostics/SKILL.md" in names
        for table in ("parser-tables.json", "parser-tables-compilation_unit.bin", "parser-tables-start.bin"):
            assert f"amsforge/frontend/{table}" in names, table
        assert any(name.endswith(".dist-info/licenses/LICENSE") for name in names)
        assert any(name.endswith(".dist-info/licenses/NOTICE") for name in names)
    environment = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True, system_site_packages=True, symlinks=True).create(environment)
    python = environment / "bin/python"
    subprocess.run(
        [str(python), "-m", "pip", "install", "--no-deps", "--force-reinstall", str(wheel)],
        check=True, capture_output=True, text=True,
    )
    return python, wheel, sdist_path


def test_installed_smoke_is_independent_of_checkout(tmp_path):
    python, _, _ = _install_checkout_copy(tmp_path)
    workspace = tmp_path / "outside-checkout"
    workspace.mkdir()

    report = smoke_installed(python, workspace, version="1.0.0")

    assert report["version"] == "1.0.0"
    assert str(python.parent.parent) in report["module_path"]
    assert report["analysis_status"] == "supported"
    assert report["ir_schema_version"] == "1.2"
    assert report["state"] == {"P": 2, "x": 3, "y": 4}
    assert report["repeat_artifacts_match"] is True


def test_installed_smoke_rejects_wrong_version(tmp_path):
    python, _, _ = _install_checkout_copy(tmp_path)
    workspace = tmp_path / "outside-checkout"
    workspace.mkdir()

    with pytest.raises(RuntimeError, match="version"):
        smoke_installed(python, workspace, version="9.9.9")


def test_installed_smoke_rejects_missing_grammar(tmp_path):
    python, _, _ = _install_checkout_copy(tmp_path)
    environment = python.parent.parent
    grammar = environment / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages/amsforge/frontend/grammar.lark"
    grammar.unlink()
    workspace = tmp_path / "outside-checkout"
    workspace.mkdir()

    with pytest.raises(RuntimeError, match="grammar"):
        smoke_installed(python, workspace, version="1.0.0")


def test_sdist_rebuild_is_installable(tmp_path):
    python, wheel, sdist = _install_checkout_copy(tmp_path)
    distribution_report = inspect_distributions(wheel, sdist, version="1.0.0")
    workspace = tmp_path / "outside-checkout"
    workspace.mkdir()

    report = smoke_installed(python, workspace, version="1.0.0")

    assert report["analysis_status"] == "supported"
    assert report["state"] == {"P": 2, "x": 3, "y": 4}
    assert distribution_report["version"] == "1.0.0"


@pytest.fixture(scope='session')
def release_wheelhouse(tmp_path_factory):
    configured = os.environ.get('AMSFORGE_PACKAGE_WHEELHOUSE')
    if configured:
        return Path(configured).resolve()
    directory = tmp_path_factory.mktemp('release-wheelhouse')
    subprocess.run([sys.executable, '-m', 'pip', 'download', '--only-binary=:all:',
                    '--retries', '1', '--timeout', '15', '--dest', str(directory),
                    '-r', str(ROOT / 'requirements.lock')], check=True, capture_output=True, text=True, timeout=120)
    return directory


def test_actual_release_distributions_install_without_host_packages(tmp_path, release_wheelhouse):
    from scripts.release.package_install import qualify_distributions
    _, wheel, sdist = _install_checkout_copy(tmp_path / 'build')
    wheelhouse = release_wheelhouse
    report = qualify_distributions(wheel, sdist, tmp_path / 'qualification', wheelhouse, version='1.0.0')
    assert report['wheel']['analysis_status'] == report['sdist']['analysis_status'] == 'supported'
    assert report['wheel_sha256'] and report['sdist_sha256']
    assert report['system_site_packages'] is False


def test_actual_release_wheel_missing_cli_module_fails(tmp_path, release_wheelhouse):
    from scripts.release.package_install import qualify_distributions
    _, wheel, sdist = _install_checkout_copy(tmp_path / 'build')
    damaged = tmp_path / wheel.name
    with zipfile.ZipFile(wheel) as source, zipfile.ZipFile(damaged, 'w') as target:
        for name in source.namelist():
            if name != 'amsforge/cli.py':
                target.writestr(name, source.read(name))
    wheelhouse = release_wheelhouse
    with pytest.raises(RuntimeError, match='command failed'):
        qualify_distributions(damaged, sdist, tmp_path / 'qualification', wheelhouse, version='1.0.0')


def test_installed_inspection_has_no_checkout_dependency(tmp_path):
    python,wheel,sdist=_install_checkout_copy(tmp_path)
    report=smoke_installed(python,tmp_path/'outside',version='1.0.0')
    assert report['inspection']['values']==[None,0,0,1,0]
    assert report['inspection']['matched_assignments']==4
    assert report['inspection']['repeat_bytes_match'] is True
    with zipfile.ZipFile(wheel) as archive:
        names=archive.namelist()
        inspection=[n for n in names if n.startswith('amsforge/probes/inspection/') and n.endswith('.py')]
        assert {Path(n).name for n in inspection} == {"__init__.py", "alignment.py", "commands.py", "inputs.py", "model.py", "publish.py", "query.py", "render.py", "service.py", "store.py"}
        assert not any(n.endswith(('.sqlite','.spool','.fst','.vcd')) for n in names)
    with tarfile.open(sdist,'r:gz') as archive:
        assert len([n for n in archive.getnames() if '/src/amsforge/probes/inspection/' in n and n.endswith('.py')])==10


def test_installed_smoke_rejects_missing_parser_tables(tmp_path):
    python, _, _ = _install_checkout_copy(tmp_path)
    environment = python.parent.parent
    frontend = environment / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages/amsforge/frontend"
    (frontend / "parser-tables-start.bin").unlink()
    workspace = tmp_path / "outside-checkout"
    workspace.mkdir()

    with pytest.raises(RuntimeError, match="parser tables"):
        smoke_installed(python, workspace, version="1.0.0")


def test_installed_smoke_rejects_unusable_parser_tables(tmp_path):
    python, _, _ = _install_checkout_copy(tmp_path)
    environment = python.parent.parent
    frontend = environment / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages/amsforge/frontend"
    blob = frontend / "parser-tables-compilation_unit.bin"
    data = bytearray(blob.read_bytes())
    data[len(data) // 2] ^= 0xFF
    blob.write_bytes(bytes(data))
    workspace = tmp_path / "outside-checkout"
    workspace.mkdir()

    with pytest.raises(RuntimeError, match="parser tables"):
        smoke_installed(python, workspace, version="1.0.0")
