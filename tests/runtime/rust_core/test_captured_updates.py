# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Every transport issuance owns its captured value, delay, and event identity."""
import pytest
from .project_cases import project_module
from .reference import capture_native, capture_python
from tests.runtime.test_computed_delays import variable
pytestmark = pytest.mark.rust_native


def test_transport_updates_capture_without_waiting(tmp_path):
    module = project_module(tmp_path, 'module top; integer rhs=1,x=0; initial begin x <= #(3) rhs; rhs=0; x <= #(4) rhs; rhs=9; end endmodule')
    native, core = capture_native(module, (3,4))
    assert native == capture_python(module, (4,))
    assert [(r['tick'], r['value']) for r in native['assignments'] if r['target']==variable(module,'x')] == [(3,1),(4,0)]
    assert core.next_time() is None


def test_repeated_statement_updates_keep_every_value(tmp_path):
    module = project_module(tmp_path, 'module top; integer x=0,n=0; always begin #1 n=n+1; x <= #(3) n; x <= #(3) 0; end endmodule')
    native, _ = capture_native(module, (6,))
    assert native == capture_python(module, (6,))
    assert [(r['tick'],r['value']) for r in native['assignments'] if r['target']==variable(module,'x')] == [(4,1),(4,0),(5,2),(5,0),(6,3),(6,0)]


def test_rhs_error_precedes_invalid_delay(tmp_path):
    module = project_module(tmp_path, 'module top; integer x=0; initial begin x=1; x <= #(-1) (2147483647+1); end endmodule')
    native, core = capture_native(module, (0,))
    assert native == capture_python(module, (0,))
    assert '32-bit' in native['error'][0]
    assert len(native['assignments']) == 1
    with pytest.raises(ValueError, match='terminal'):
        core.advance(1)


@pytest.mark.parametrize('limits', [dict(max_records=1),dict(max_records=2,max_payload_bytes=1000),dict(max_dispatches=1)])
def test_captured_identity_survives_batch_splits(tmp_path, limits):
    module = project_module(tmp_path, 'module top; integer x=0,n=0; always begin n=n+1; x <= #(3) n; #1; end endmodule')
    native, core = capture_native(module, (0,3,120), **limits)
    assert native == capture_python(module, (120,))
    ids = [r['event_id'] for r in native['events'] if r['event_id'].startswith('captured:')]
    assert ids == [f'captured:{n}' for n in range(118)]
    assert core.next_time() == 121


def test_zero_delayed_update_is_nba_and_preserves_ordinary_nba(tmp_path):
    module = project_module(tmp_path, 'module top; integer x=0,y=0; initial begin x <= #(0) 1; x<=2; y=x; x <= #(0) 3; end endmodule')
    native, _ = capture_native(module, (0,))
    assert native == capture_python(module, (0,))
    assert [r['phase'] for r in native['events']] == ['active','nonblocking-update','nonblocking-update','nonblocking-update']
    assert list(native['state'].values()) == [3,0]


def test_transport_real_value_preserves_captured_signed_zero(tmp_path):
    import struct
    module = project_module(tmp_path, 'module top; real rhs=-0.0,x; initial begin x <= #(1) rhs; rhs=1.0; end endmodule')
    native, _ = capture_native(module, (1,))
    assert native == capture_python(module, (1,))
    assert struct.pack('>d', native['state'][variable(module,'x')]) == bytes.fromhex('8000000000000000')
