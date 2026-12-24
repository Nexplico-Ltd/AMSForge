# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Operation semantics registered once and frozen before validation."""
from dataclasses import dataclass
import re
from .canonical import semantic_digest


@dataclass(frozen=True, slots=True)
class OperationDescriptor:
    name: str
    kinds: tuple[str, ...]
    required_roles: tuple[str, ...]
    parameters: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.name,str) or not re.fullmatch('[a-z][a-z0-9_]*',self.name):
            raise ValueError('invalid probe operation name')
        if not self.kinds or type(self.kinds) is not tuple or any(k not in ('electrical_node','event_variable','bridge_signal') for k in self.kinds):
            raise ValueError('invalid operation signal kinds')
        if not self.required_roles or type(self.required_roles) is not tuple or any(r not in ('event','analog') for r in self.required_roles):
            raise ValueError('invalid operation participant roles')
        if type(self.parameters) is not tuple or any(not isinstance(p,str) or not p for p in self.parameters):
            raise ValueError('invalid mandatory operation parameters')


@dataclass(frozen=True, slots=True)
class FrozenOperationRegistry:
    operations: tuple[OperationDescriptor, ...]

    @property
    def fingerprint(self):
        return semantic_digest('operation-registry',self.operations)

    def get(self,name: str) -> OperationDescriptor | None:
        return next((o for o in self.operations if o.name==name),None)


class OperationRegistry:
    def __init__(self):
        self._operations={}
        self._frozen=False

    def register(self,descriptor: OperationDescriptor) -> None:
        if self._frozen: raise ValueError('operation registry is frozen')
        if not isinstance(descriptor,OperationDescriptor): raise ValueError('operation descriptor required')
        if descriptor.name in self._operations: raise ValueError('duplicate operation registration')
        self._operations[descriptor.name]=descriptor

    def freeze(self) -> FrozenOperationRegistry:
        self._frozen=True
        return FrozenOperationRegistry(tuple(self._operations[n] for n in sorted(self._operations)))


def standard_operations() -> FrozenOperationRegistry:
    registry=OperationRegistry()
    registry.register(OperationDescriptor('voltage',('electrical_node',),('analog',)))
    registry.register(OperationDescriptor('event_value',('event_variable',),('event',)))
    registry.register(OperationDescriptor('bridge_value',('bridge_signal',),('analog','event')))
    return registry.freeze()
