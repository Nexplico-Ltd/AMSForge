# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime.cosim_contracts import A2DNotification, AnalogArrival


def event_module(source: str):
    return build_event_ir(analyze_text(source, "cosim.vams"))


class ScriptedAnalogAdapter:
    """Deterministic test adapter with a caller supplied crossing script."""

    def __init__(self, crossings=()):
        self.crossings = list(crossings)
        self.time = Fraction(0)
        self.updates = []
        self.limits = []
        self.calls = []

    def initialize(self, a2d, d2a):
        self.calls.append(("initialize", Fraction(0)))
        values = tuple(A2DNotification(binding.id, 0) for binding in a2d)
        return AnalogArrival(Fraction(0), values)

    def advance(self, limit):
        self.calls.append(("advance", limit))
        self.limits.append(limit)
        if self.crossings and self.crossings[0].time <= limit:
            arrival = self.crossings.pop(0)
            self.time = arrival.time
            return arrival
        self.time = limit
        return AnalogArrival(limit, ())

    def apply_updates(self, time, updates):
        self.calls.append(("apply", time, tuple(updates)))
        self.time = time
        self.updates.append((time, tuple(updates)))

    def reevaluate(self, time):
        self.calls.append(("reevaluate", time))
        self.time = time
        return AnalogArrival(time, ())


class FeedbackAnalogAdapter(ScriptedAnalogAdapter):
    """Emit one clock edge after a selected D2A output is applied."""

    def __init__(self, trigger_value, bridge_id):
        super().__init__()
        self.trigger_value = trigger_value
        self.bridge_id = bridge_id
        self.pending = None

    def initialize(self, a2d, d2a):
        self.calls.append(("initialize", Fraction(0)))
        return AnalogArrival(Fraction(0), tuple(A2DNotification(item.id, 0) for item in a2d))

    def apply_updates(self, time, updates):
        super().apply_updates(time, updates)
        if any(update.value == self.trigger_value for update in updates):
            self.pending = A2DNotification(self.bridge_id, 1)

    def reevaluate(self, time):
        self.calls.append(("reevaluate", time))
        notification = () if self.pending is None else (self.pending,)
        self.pending = None
        return AnalogArrival(time, notification)
