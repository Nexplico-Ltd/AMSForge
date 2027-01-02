# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic scalar connectivity and instance-specific specialization."""
from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass, replace
import math
import operator

from amsforge.frontend.analyzer import _collect_symbols
from amsforge.frontend.diagnostics import Diagnostic, DiagnosticCategory, Severity, SupportStatus
from amsforge.frontend.project_parser import parse_compilation_unit
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.syntax import (
    DeclarationKind, PortDirection, SyntaxAssignment, SyntaxCall, SyntaxBinary,
    SyntaxConditional, SyntaxContribution, SyntaxDeclaration, SyntaxDeclarator,
    SyntaxIndexedReference, SyntaxLiteral, SyntaxModule, SyntaxReference, SyntaxUnary,
)
from amsforge.frontend.vectors import Vector, VectorError, VectorExpansion, expand_vectors, select_bit
from amsforge.project import CapturedSource, ProjectInput


@dataclass(frozen=True, slots=True)
class InstanceOrigin:
    id: str
    instance_path: tuple[str, ...]
    module_name: str
    original_symbol: str | None
    declaration_span: SourceSpan
    override_span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class NodeOrigin:
    node: object
    origin_id: str


@dataclass(frozen=True, slots=True)
class SymbolAlias:
    instance_path: tuple[str, ...]
    original_symbol: str
    symbol: str
    port_direction: PortDirection | None = None
    declaration_span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class ElaboratedDesign:
    module: SyntaxModule | None
    origins: tuple[InstanceOrigin, ...]
    sources: tuple[CapturedSource, ...]
    diagnostics: tuple[Diagnostic, ...]
    aliases: tuple[SymbolAlias, ...] = ()
    node_origins: tuple[NodeOrigin, ...] = ()
    canonical_symbols: tuple[tuple[str, tuple[tuple[str, ...], str]], ...] = ()


class _Failure(ValueError):
    def __init__(self, message: str, span: SourceSpan):
        self.diagnostic = Diagnostic("AF2100", Severity.ERROR, DiagnosticCategory.STRUCTURE,
                                     message, span, "hierarchy", SupportStatus.INVALID)


def _walk(value):
    if isinstance(value, SourceSpan):
        return
    if is_dataclass(value):
        yield value
        for field in fields(value):
            if field.name != "span":
                yield from _walk(getattr(value, field.name))
    elif isinstance(value, tuple):
        for child in value:
            yield from _walk(child)


class _Constants:
    def __init__(self, module: SyntaxModule, overrides: dict[str, int | float]):
        self.parameters = {
            d.name: (decl.data_type, d) for decl in module.declarations
            if decl.kind is DeclarationKind.PARAMETER for d in decl.declarators
        }
        self.values: dict[str, int | float] = {}
        self.overrides = overrides
        self.visiting: set[str] = set()

    def resolve(self, name: str, span: SourceSpan) -> int | float:
        if name not in self.parameters:
            raise _Failure(f"undefined constant '{name}'", span)
        if name in self.visiting:
            raise _Failure(f"parameter cycle at '{name}'", span)
        if name in self.values:
            return self.values[name]
        kind, declaration = self.parameters[name]
        self.visiting.add(name)
        if name in self.overrides:
            result = self.overrides[name]
        elif declaration.initializer is None:
            raise _Failure("parameter requires a constant initializer", declaration.span)
        else:
            result = self.evaluate(declaration.initializer)
        if kind == "integer":
            if type(result) is not int or not -(1 << 31) <= result < (1 << 31):
                raise _Failure("integer parameter requires a signed 32-bit integer constant", declaration.span)
        elif kind == "real":
            try:
                result = float(result)
                if not math.isfinite(result):
                    raise ValueError()
            except (ValueError, OverflowError):
                raise _Failure("real parameter must be finite", declaration.span)
        else:
            raise _Failure("unsupported parameter type", declaration.span)
        self.visiting.remove(name)
        self.values[name] = result
        return result

    def evaluate(self, node) -> int | float:
        try:
            if isinstance(node, SyntaxLiteral) and type(node.value) in (int, float):
                result = node.value
            elif isinstance(node, SyntaxReference):
                return self.resolve(node.name, node.span)
            elif isinstance(node, SyntaxUnary) and node.operator in {"+", "-", "!"}:
                value = self.evaluate(node.operand)
                result = int(not value) if node.operator == "!" else (value if node.operator == "+" else -value)
            elif isinstance(node, SyntaxConditional):
                result = self.evaluate(node.if_true if self.evaluate(node.condition) else node.if_false)
            elif isinstance(node, SyntaxBinary):
                left = self.evaluate(node.left)
                if node.operator in {"&&", "||"}:
                    result = int(bool(left) and bool(self.evaluate(node.right))) if node.operator == "&&" else int(bool(left) or bool(self.evaluate(node.right)))
                else:
                    right = self.evaluate(node.right)
                    operations = {"+": operator.add, "-": operator.sub, "*": operator.mul,
                                  "/": operator.truediv, "%": operator.mod, "**": operator.pow,
                                  "==": operator.eq, "!=": operator.ne, "<": operator.lt,
                                  "<=": operator.le, ">": operator.gt, ">=": operator.ge}
                    if node.operator not in operations:
                        raise _Failure("unsupported constant operator", node.span)
                    if node.operator in {"/", "%"} and type(left) is int and type(right) is int:
                        quotient = abs(left) // abs(right)
                        if (left < 0) != (right < 0):
                            quotient = -quotient
                        result = quotient if node.operator == "/" else left - quotient * right
                    else:
                        result = operations[node.operator](left, right)
                    if type(result) is bool:
                        result = int(result)
            else:
                raise _Failure("unsupported constant expression", node.span)
            if type(result) not in (int, float) or not math.isfinite(result):
                raise _Failure("invalid constant result", node.span)
            if type(result) is int and not -(1 << 31) <= result < (1 << 31):
                raise _Failure("integer constant outside signed 32-bit range", node.span)
            return result
        except (ZeroDivisionError, OverflowError, TypeError, ValueError) as error:
            if isinstance(error, _Failure):
                raise
            raise _Failure("invalid constant expression", node.span) from error


@dataclass
class _Instance:
    path: tuple[str, ...]
    module: SyntaxModule
    scope: dict
    constants: _Constants
    override_spans: dict[str, SourceSpan]


class _Elaborator:
    def __init__(self, project: ProjectInput):
        self.project = project
        self.modules: dict[str, SyntaxModule] = {}
        self.instances: list[_Instance] = []
        self.parents: dict[tuple, tuple] = {}
        self.order: dict[tuple, int] = {}

    def connect(self, module: SyntaxModule, own: VectorExpansion,
                targets: dict[str, tuple[SyntaxModule, VectorExpansion]]) -> SyntaxModule:
        """Resolve positional connections and bind whole vectors bit by bit, left bound first."""
        def bits(child, binding, port: str, vector: Vector | None):
            value = binding.value
            if isinstance(value, SyntaxIndexedReference) and value.reference.name in own.vectors:
                source = own.vectors[value.reference.name]
                name = select_bit(source, value.indices, value.span)
                if vector is None and source.discrete:
                    directions = {d.port_direction for d in targets[child.module_name][0].declarations
                                  if d.port_direction is not None and any(i.name == port for i in d.declarators)}
                    if PortDirection.INPUT not in directions:
                        raise _Failure("a scalar output cannot drive a discrete vector bit", binding.span)
                names = (name,)
            elif isinstance(value, SyntaxReference) and value.name in own.vectors:
                names = own.vectors[value.name].bits
                if vector is None:
                    raise _Failure(f"vector '{value.name}' cannot connect to scalar port '{port}'", binding.span)
            else:
                names = None
            if vector is None:
                return (replace(binding, name=port, value=SyntaxReference(names[0], value.span)),) if names else (
                    replace(binding, name=port),)
            if names is None or not isinstance(value, SyntaxReference):
                raise _Failure(f"vector port '{port}' requires a whole vector connection", binding.span)
            if len(names) != len(vector.bits):
                raise _Failure(f"vector port '{port}' has {len(vector.bits)} bits but the connection has {len(names)}",
                               binding.span)
            if own.vectors[value.name].discrete != vector.discrete:
                raise _Failure("port connection type mismatch", binding.span)
            return tuple(replace(binding, name=bit, value=SyntaxReference(name, value.span))
                         for bit, name in zip(vector.bits, names))

        instances = []
        for child in module.instances:
            if child.module_name not in targets:
                raise _Failure(f"unresolved module '{child.module_name}'", child.span)
            target, expansion = targets[child.module_name]
            connections = []
            if len(child.connections) > len(target.ports) and child.connections[0].name is None:
                raise _Failure("too many positional connections", child.connections[len(target.ports)].span)
            for index, binding in enumerate(child.connections):
                port = target.ports[index] if binding.name is None else binding.name
                if port not in target.ports:
                    raise _Failure(f"unknown port '{port}'", binding.span)
                connections.extend(bits(child, binding, port, expansion.vectors.get(port)))
            instances.append(replace(child, connections=tuple(connections)))
        return replace(module, instances=tuple(instances))

    def find(self, key):
        parent = self.parents[key]
        if parent != key:
            self.parents[key] = self.find(parent)
        return self.parents[key]

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            first, second = sorted((a, b), key=lambda k: self.order[k])
            self.parents[second] = first

    def validate_module(self, module: SyntaxModule):
        scope, diagnostics = _collect_symbols(module)
        if diagnostics:
            raise _Failure(diagnostics[0].message, diagnostics[0].span)
        symbols = {s.name: s for s in scope.symbols}
        for construct in module.other_constructs:
            if construct.kind != "module_instance":
                raise _Failure(f"unsupported module construct '{construct.kind}'", construct.span)
        for decl in module.declarations:
            for d in decl.declarators:
                if d.dimensions:
                    raise _Failure("array declarations are unsupported", d.span)
        for symbol in symbols.values():
            if symbol.kind == "port_header" or symbol.value_type is ValueType.UNKNOWN:
                raise _Failure("port requires an explicit scalar type or electrical declaration", symbol.span)
            if symbol.port_direction is not None and symbol.domain is not Domain.ANALOG and symbol.value_type is not ValueType.INTEGER:
                raise _Failure("event ports must be scalar integers", symbol.span)
            if symbol.port_direction is PortDirection.INOUT and symbol.domain is not Domain.ANALOG:
                raise _Failure("event inout ports are unsupported", symbol.span)
        for node in _walk(module):
            if isinstance(node, SyntaxIndexedReference):
                raise _Failure("indexed references are unsupported", node.span)
            if isinstance(node, SyntaxReference) and node.name not in symbols:
                raise _Failure(f"undefined symbol '{node.name}'", node.span)
        # Every reference is resolved above, so write targets can be looked up directly.
        for node in _walk(module):
            # A current into an input is a load; only a voltage contribution would drive it.
            if (isinstance(node, SyntaxContribution) and isinstance(node.target, SyntaxCall)
                    and node.target.function.lower() == "v"):
                for ref in _walk(node.target):
                    if isinstance(ref, SyntaxReference) and symbols[ref.name].port_direction is PortDirection.INPUT:
                        raise _Failure("voltage contribution into an input port is unsupported", ref.span)
            if isinstance(node, SyntaxAssignment) and isinstance(node.target, SyntaxReference):
                if symbols[node.target.name].port_direction is PortDirection.INPUT:
                    raise _Failure("event input port cannot have a process writer", node.target.span)
        return symbols

    def instantiate(self, module: SyntaxModule, path: tuple[str, ...], overrides: dict,
                    override_spans: dict, stack: tuple[str, ...]):
        if module.name in stack:
            raise _Failure(f"recursive instance of '{module.name}'", module.span)
        scope = self.validate_module(module)
        constants = _Constants(module, overrides)
        for name in constants.parameters:
            constants.resolve(name, constants.parameters[name][1].span)
        item = _Instance(path, module, scope, constants, override_spans)
        self.instances.append(item)
        for name in scope:
            key = (path, name)
            self.parents[key] = key
            self.order[key] = len(self.order)
        seen = set()
        for child in module.instances:
            if child.name in seen:
                raise _Failure(f"duplicate instance '{child.name}'", child.span)
            seen.add(child.name)
            target = self.modules.get(child.module_name)
            if target is None:
                raise _Failure(f"unresolved module '{child.module_name}'", child.span)
            parameter_names = {d.name for decl in target.declarations
                               if decl.kind is DeclarationKind.PARAMETER for d in decl.declarators}
            child_overrides, spans = {}, {}
            for binding in child.overrides:
                if binding.name in spans:
                    raise _Failure(f"duplicate override '{binding.name}'", binding.span)
                if binding.name not in parameter_names:
                    raise _Failure(f"unknown parameter '{binding.name}'", binding.span)
                child_overrides[binding.name] = constants.evaluate(binding.value)
                spans[binding.name] = binding.span
            connections = {}
            for binding in child.connections:
                if binding.name in connections:
                    raise _Failure(f"duplicate connection '{binding.name}'", binding.span)
                if binding.name not in target.ports:
                    raise _Failure(f"unknown port '{binding.name}'", binding.span)
                if not isinstance(binding.value, SyntaxReference):
                    raise _Failure("scalar port connection requires a declared parent symbol", binding.span)
                connections[binding.name] = binding
            if set(connections) != set(target.ports):
                raise _Failure("missing connection for child port", child.span)
            child_path = (*path, child.name)
            self.instantiate(target, child_path, child_overrides, spans, (*stack, module.name))
            target_scope = self.validate_module(target)
            for port, binding in connections.items():
                parent_symbol, child_symbol = scope[binding.value.name], target_scope[port]
                parent_kind = parent_symbol.domain is Domain.ANALOG
                child_kind = child_symbol.domain is Domain.ANALOG
                if (parent_kind != child_kind or parent_symbol.value_type != child_symbol.value_type
                        or parent_symbol.kind == "parameter"):
                    raise _Failure("port connection type mismatch", binding.span)
                self.union((path, parent_symbol.name), (child_path, port))

    def run(self) -> ElaboratedDesign:
        for source in self.project.sources:
            parsed = parse_compilation_unit(source.content.decode("utf-8"), str(source.path))
            if parsed.diagnostics:
                return ElaboratedDesign(None, (), self.project.sources, parsed.diagnostics)
            for module in parsed.modules:
                if module.name in self.modules:
                    raise _Failure(f"duplicate module '{module.name}'", module.span)
                self.modules[module.name] = module
        parsed_modules = {name: (module, expand_vectors(module)) for name, module in self.modules.items()}
        for _, expansion in parsed_modules.values():
            if expansion.diagnostics:
                return ElaboratedDesign(None, (), self.project.sources, expansion.diagnostics)
        for name, (_, expansion) in parsed_modules.items():
            self.modules[name] = self.connect(expansion.module, expansion, parsed_modules)
        for module in self.modules.values():
            self.validate_module(module)
        if self.project.top not in self.modules:
            any_module = next(iter(self.modules.values()))
            raise _Failure(f"unresolved top module '{self.project.top}'", any_module.span)
        top = self.modules[self.project.top]
        self.instantiate(top, (top.name,), {}, {}, ())
        names = {key: f"af_s{self.order[self.find(key)]}" for key in self.parents}
        declarations, processes, origins, node_origins, aliases = [], [], [], [], []
        emitted: set[str] = set()
        writers = {}
        from amsforge.frontend.edge_ownership import complementary_writers
        output_drivers: dict[str, set[tuple]] = {}
        top_names = {names[((top.name,), name)]: top.name for name in top.ports}

        def origin(node, item, original_symbol=None, override_span=None):
            record = InstanceOrigin(f"o{len(origins)}", item.path, item.module.name,
                                    original_symbol, node.span, override_span)
            origins.append(record)
            node_origins.append(NodeOrigin(node, record.id))

        def flatten_statements(values):
            return tuple(child for value in values for child in
                         (flatten_statements(value) if isinstance(value, tuple) else (value,)))

        def rewrite(value, item):
            if isinstance(value, SourceSpan):
                return value
            if isinstance(value, SyntaxReference):
                return replace(value, name=names[(item.path, value.name)])
            if isinstance(value, tuple):
                return tuple(rewrite(child, item) for child in value)
            if is_dataclass(value):
                rewritten = {f.name: rewrite(getattr(value, f.name), item)
                             for f in fields(value) if f.name != "span"}
                for field in ("statements", "then_statements", "else_statements"):
                    if field in rewritten:
                        rewritten[field] = flatten_statements(rewritten[field])
                return replace(value, **rewritten)
            return value

        initializer_owners = {}
        for item in self.instances:
            for declaration in item.module.declarations:
                for d in declaration.declarators:
                    symbol = item.scope[d.name]
                    if d.initializer is None or symbol.kind == "parameter":
                        continue
                    if symbol.port_direction is PortDirection.INPUT:
                        raise _Failure("input port initializer is unsupported", d.span)
                    internal = names[(item.path, d.name)]
                    if internal in initializer_owners:
                        raise _Failure("multiple connected declaration initializers", d.span)
                    initializer_owners[internal] = (item, d)

        for item in self.instances:
            for name, symbol in item.scope.items():
                internal = names[(item.path, name)]
                aliases.append(SymbolAlias(item.path, name, internal,
                                           symbol.port_direction, symbol.span))
                if symbol.domain is not Domain.ANALOG and symbol.port_direction is PortDirection.OUTPUT:
                    # Interface forwarding without a local writer is not a driver.
                    if any(isinstance(n, SyntaxAssignment) and isinstance(n.target, SyntaxReference)
                           and n.target.name == name for p in item.module.processes for n in _walk(p)):
                        output_drivers.setdefault(internal, set()).add((item.path, name))
                candidates = [(decl, d) for decl in item.module.declarations for d in decl.declarators if d.name == name]
                declaration, d = candidates[-1]
                cloned = replace(d, name=internal)
                if name in item.constants.parameters:
                    cloned = replace(cloned, initializer=SyntaxLiteral(item.constants.values[name], d.initializer.span if d.initializer is not None else d.span))
                else:
                    cloned = replace(cloned, initializer=rewrite(d.initializer, item))
                # Keep an origin for every alias, even if it produces no new state slot.
                origin(cloned, item, name, item.override_spans.get(name))
                declaration_origin = origins[-1].id
                if internal in emitted:
                    continue
                emitted.add(internal)
                owner = initializer_owners.get(internal)
                if owner is not None:
                    owner_item, owner_declarator = owner
                    initializer = rewrite(owner_declarator.initializer, owner_item)
                    cloned = replace(cloned, initializer=initializer)
                    for node in _walk(initializer):
                        if hasattr(node, "span"):
                            origin(node, owner_item, owner_declarator.name)
                    # Replacing the declarator must retain its representative origin.
                    node_origins.append(NodeOrigin(cloned, declaration_origin))
                if symbol.domain is Domain.ANALOG:
                    kind, data_type = DeclarationKind.NET, "electrical"
                elif symbol.kind == "parameter":
                    kind, data_type = DeclarationKind.PARAMETER, declaration.data_type
                else:
                    kind, data_type = DeclarationKind.VARIABLE, symbol.value_type.value
                direction = None
                if internal in top_names:
                    kind = DeclarationKind.PORT
                    # The representative top symbol carries the external direction.
                    root_name = next(p for p in top.ports if names[((top.name,), p)] == internal)
                    direction = self.instances[0].scope[root_name].port_direction
                flattened = SyntaxDeclaration(kind, data_type, (cloned,), declaration.span, direction)
                declarations.append(flattened)
                node_origins.append(NodeOrigin(flattened, declaration_origin))
            for index, process in enumerate(item.module.processes):
                cloned_process = rewrite(process, item)
                for node in _walk(cloned_process):
                    if isinstance(node, SyntaxAssignment) and isinstance(node.target, SyntaxReference):
                        name = node.target.name
                        existing = writers.setdefault(name, [])
                        if cloned_process not in existing:
                            candidates = [*existing, cloned_process]
                            if existing and not complementary_writers(candidates, name):
                                message = "multiple event drivers" if len(output_drivers.get(name, ())) > 1 else "multiple process writers"
                                raise _Failure(message, node.target.span)
                            existing.append(cloned_process)
                processes.append(cloned_process)
                for node in _walk(cloned_process):
                    if hasattr(node, "span") and not isinstance(node, SyntaxReference):
                        origin(node, item)
        for name, drivers in output_drivers.items():
            if len(drivers) > 1:
                raise _Failure("multiple event drivers", top.span)
        flat_ports = tuple(dict.fromkeys(names[((top.name,), name)] for name in top.ports))
        module = SyntaxModule(top.name, flat_ports, tuple(declarations), tuple(processes), top.span)
        canonical_symbols = tuple(dict.fromkeys(
            (names[key], self.find(key)) for key in self.parents))
        return ElaboratedDesign(module, tuple(origins), self.project.sources, (),
                                tuple(aliases), tuple(node_origins), canonical_symbols)


def elaborate_project(project: ProjectInput) -> ElaboratedDesign:
    try:
        return _Elaborator(project).run()
    except (_Failure, VectorError) as error:
        return ElaboratedDesign(None, (), project.sources, (error.diagnostic,))
