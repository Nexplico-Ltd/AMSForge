# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest
from amsforge.runtime.event_values import initialize_state
from .test_lower import build

pytestmark=pytest.mark.rust_native


def test_native_initialization_matches_parameter_dependency_order():
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge.runtime.rust_core.wire import decode_wire
    from amsforge_rust_runtime import Core
    module=build('module m; parameter integer A=3, B=A*4; integer x; real r; initial x=B; endmodule')
    state=decode_wire(Core(lower_eligible(module).payload).initial_state())
    assert state==initialize_state(module)
