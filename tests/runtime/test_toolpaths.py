# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from pathlib import Path

import pytest

from amsforge import toolpaths
from amsforge.backends.ngspice import mixed_simulate


def test_default_root(monkeypatch):
    monkeypatch.delenv('AMSFORGE_TOOLS', raising=False)
    assert toolpaths.tool_root() == Path('/opt/amsforge/tools')


def test_env_root_used(monkeypatch, tmp_path):
    monkeypatch.setenv('AMSFORGE_TOOLS', str(tmp_path))
    assert toolpaths.tool_root() == tmp_path


def test_missing_env_root_raises_with_path(monkeypatch, tmp_path):
    missing = tmp_path / 'absent'
    monkeypatch.setenv('AMSFORGE_TOOLS', str(missing))
    with pytest.raises(toolpaths.ToolRootError, match=str(missing)):
        toolpaths.tool_root()


def test_library_path_prefers_explicit_env(monkeypatch, tmp_path):
    monkeypatch.setenv('NGSPICE_SHARED_LIBRARY', '/explicit/libngspice.so')
    monkeypatch.setenv('AMSFORGE_TOOLS', str(tmp_path))
    assert mixed_simulate._library_path() == Path('/explicit/libngspice.so')


def test_library_path_uses_tool_root_candidate(monkeypatch, tmp_path):
    library = tmp_path / 'ngspice-storage/lib/libngspice.so'
    library.parent.mkdir(parents=True)
    library.write_bytes(b'')
    for name in ('NGSPICE_SHARED_LIBRARY', 'AMSFORGE_NGSPICE_SHARED_LIBRARY'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('AMSFORGE_TOOLS', str(tmp_path))
    assert mixed_simulate._library_path() == library
