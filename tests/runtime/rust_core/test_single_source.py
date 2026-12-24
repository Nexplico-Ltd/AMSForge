# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest

def test_identity_change_during_single_source_run_is_a_rust_engine_error(tmp_path,monkeypatch):
    import amsforge.runtime.rust_core.single_source as single
    from amsforge.runtime.rust_core.loader import RustEngineError
    class FakeSession:
        def __init__(self,module,*,event_sink,assignment_sink):pass
        def next_time(self):return None
        def run_through(self,tick):pass
        def state_json(self):return '{}'
        def close(self):pass
    identities=iter([{'v':1},{'v':2}])
    monkeypatch.setattr(single,'RustEventSession',FakeSession)
    monkeypatch.setattr(single,'runtime_identity',lambda:next(identities))
    module=type('M',(),{'event_processes':[]})()
    stage=tmp_path/'stage';stage.mkdir()
    with pytest.raises(RustEngineError,match='identity'):single.run_rust_source(module,stage,until_tick=None)
