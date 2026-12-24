# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""ngspice and Verilog-A backend lowering."""

from amsforge.backends.ngspice.lower import BackendLoweringError, lower_ngspice
from amsforge.backends.ngspice.render import render_netlist, render_veriloga
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import (
    A2DSchmittState, NgspiceA2DConfig, NgspiceCosimConfig, NgspiceD2AChannel,
)

__all__ = [
    "A2DSchmittState", "BackendLoweringError", "NgspiceA2DConfig",
    "NgspiceAnalogAdapter", "NgspiceCosimConfig", "NgspiceD2AChannel",
    "lower_ngspice", "render_netlist", "render_veriloga",
]
