# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import importlib.metadata
import subprocess
import pytest


def test_missing_extension_is_actionable(monkeypatch):
    from amsforge.runtime.rust_core.loader import load_runtime,RustEngineError
    def missing(name):raise importlib.metadata.PackageNotFoundError(name)
    monkeypatch.setattr(importlib.metadata,'version',missing)
    with pytest.raises(RustEngineError,match='install'):load_runtime()


@pytest.mark.rust_native
@pytest.mark.parametrize('field,value',[('__version__','0.0.0'),('PROTOCOL_VERSION',1),('PROTOCOL_VERSION',True),('__file__','/nonexistent/runtime.so')])
def test_version_protocol_binary_mismatch_fails(monkeypatch,field,value):
    import amsforge_rust_runtime
    from amsforge.runtime.rust_core.loader import load_runtime,RustEngineError
    monkeypatch.setattr(amsforge_rust_runtime,field,value)
    with pytest.raises(RustEngineError):load_runtime()


def test_default_python_does_not_import_extension():
    import sys
    command='from amsforge.runtime.rust_core import lower;from amsforge.runtime import EventSession;import sys;assert "amsforge_rust_runtime" not in sys.modules'
    result=subprocess.run([sys.executable,'-c',command],capture_output=True,text=True)
    assert result.returncode==0,result.stderr


@pytest.mark.rust_native
def test_live_protocol2_binary_is_rejected(monkeypatch):
    import amsforge_rust_runtime
    from amsforge.runtime.rust_core.loader import load_runtime, RustEngineError
    monkeypatch.setattr(amsforge_rust_runtime, 'PROTOCOL_VERSION', 2)
    with pytest.raises(RustEngineError, match='protocol'):
        load_runtime()


def test_live_protocol3_is_rejected(monkeypatch):
    from types import SimpleNamespace
    from amsforge.runtime.rust_core import loader
    import amsforge
    monkeypatch.setattr(loader.importlib.metadata, 'version', lambda _: amsforge.__version__)
    monkeypatch.setattr(loader.importlib, 'import_module', lambda _: SimpleNamespace(__version__=amsforge.__version__, PROTOCOL_VERSION=3))
    with pytest.raises(loader.RustEngineError, match='protocol'):
        loader.load_runtime()
