# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
from amsforge.backends.ngspice.mixed_simulate import _library_path


def test_library_resolution_prefers_minimal_production_over_historical(monkeypatch):
    monkeypatch.delenv('NGSPICE_SHARED_LIBRARY', raising=False)
    monkeypatch.delenv('AMSFORGE_NGSPICE_SHARED_LIBRARY', raising=False)
    monkeypatch.delenv('AMSFORGE_TOOLS', raising=False)
    available = {'/opt/amsforge/tools/ngspice-storage/lib/libngspice.so',
                 '/foss/tools/ngspice/lib/libngspice.so.0.0.12'}
    monkeypatch.setattr(Path, 'is_file', lambda path: str(path) in available)
    assert _library_path() == Path('/opt/amsforge/tools/ngspice-storage/lib/libngspice.so')


def test_explicit_library_selection_retains_precedence(tmp_path, monkeypatch):
    selected = tmp_path / 'selected.so'
    selected.write_bytes(b'explicit library fixture')
    monkeypatch.setenv('NGSPICE_SHARED_LIBRARY', str(selected))
    monkeypatch.setenv('AMSFORGE_NGSPICE_SHARED_LIBRARY', '/opt/amsforge/tools/ngspice-storage/lib/libngspice.so')
    assert _library_path() == selected
