# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic expansion of fixed-width vectors into scalar signals.

``[a:b]`` becomes ``name[a] ... name[b]``, left bound first. Source identifiers cannot contain
brackets, so an expanded name never collides with a declared one. Instance connections keep whole
vectors, because binding them needs the vectors of the child module as well.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass, replace

from amsforge.frontend.diagnostics import Diagnostic, DiagnosticCategory, Severity, SupportStatus
from amsforge.frontend.source import SourceSpan
from amsforge.frontend.syntax import (
    DeclarationKind, SyntaxAssignment, SyntaxBinary, SyntaxConditional, SyntaxExpression,
    SyntaxIndexedReference, SyntaxInstance, SyntaxLiteral, SyntaxModule, SyntaxReference, SyntaxUnary,
)

MAX_VECTOR_WIDTH = 1024
_DISCRETE_TYPES = frozenset({"logic", "reg", "bit", "wire"})
_ONE_BIT_OPERATORS = frozenset({"==", "!=", "<", "<=", ">", ">=", "&&", "||"})


@dataclass(frozen=True, slots=True)
class Vector:
    name: str
    left: int
    right: int
    discrete: bool

    @property
    def bits(self) -> tuple[str, ...]:
        step = 1 if self.left <= self.right else -1
        return tuple(f"{self.name}[{i}]" for i in range(self.left, self.right + step, step))


@dataclass(frozen=True, slots=True)
class VectorExpansion:
    module: SyntaxModule
    vectors: dict[str, Vector]
    diagnostics: tuple[Diagnostic, ...] = ()


class VectorError(ValueError):
    def __init__(self, diagnostic: Diagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


def _invalid(message: str, span: SourceSpan) -> VectorError:
    return VectorError(Diagnostic("AF2011", Severity.ERROR, DiagnosticCategory.SEMANTIC,
                                  message, span, "vector", SupportStatus.INVALID))


def _unsupported(message: str, span: SourceSpan) -> VectorError:
    return VectorError(Diagnostic("AF3005", Severity.ERROR, DiagnosticCategory.SUPPORT,
                                  message, span, "vector", SupportStatus.UNSUPPORTED))


def _constant(node: SyntaxExpression) -> int | None:
    if isinstance(node, SyntaxLiteral):
        return node.value if type(node.value) is int else None
    if isinstance(node, SyntaxUnary) and node.operator in {"+", "-"}:
        value = _constant(node.operand)
        return None if value is None else value if node.operator == "+" else -value
    if isinstance(node, SyntaxBinary) and node.operator in {"+", "-", "*"}:
        left, right = _constant(node.left), _constant(node.right)
        if left is None or right is None:
            return None
        return left + right if node.operator == "+" else left - right if node.operator == "-" else left * right
    return None


def _collect(module: SyntaxModule) -> dict[str, Vector]:
    vectors: dict[str, Vector] = {}
    scalars: set[str] = set()
    for declaration in module.declarations:
        if declaration.kind not in {DeclarationKind.PORT, DeclarationKind.NET, DeclarationKind.VARIABLE}:
            continue
        data_type = declaration.data_type.strip().lower()
        for item in declaration.declarators:
            if not item.dimensions:
                if item.name in vectors:
                    raise _invalid(f"declarations of '{item.name}' have different ranges", item.span)
                scalars.add(item.name)
                continue
            is_port = declaration.kind is DeclarationKind.PORT
            if data_type not in _DISCRETE_TYPES | {"electrical"} and not (is_port and not data_type):
                if is_port:
                    raise _unsupported(f"vector ports of type '{data_type}' are unsupported", item.span)
                continue  # Arrays keep their existing unsupported diagnostic.
            if any(d.span.start.offset >= item.span.start.offset for d in item.dimensions):
                raise _unsupported("ranges after the signal name are unsupported", item.span)
            if len(item.dimensions) != 1:
                raise _unsupported("multidimensional vectors are unsupported", item.span)
            dimension = item.dimensions[0]
            left, right = _constant(dimension.left), _constant(dimension.right)
            if left is None or right is None:
                raise _unsupported("vector bounds must be integer constants", dimension.span)
            if abs(left - right) >= MAX_VECTOR_WIDTH:
                raise _unsupported(f"vectors wider than {MAX_VECTOR_WIDTH} bits are unsupported", dimension.span)
            previous = vectors.get(item.name)
            if item.name in scalars or previous is not None and (previous.left, previous.right) != (left, right):
                raise _invalid(f"declarations of '{item.name}' have different ranges", item.span)
            discrete = data_type in _DISCRETE_TYPES or (previous is not None and previous.discrete)
            vectors[item.name] = Vector(item.name, left, right, discrete)
            if item.initializer is not None:
                value = _constant(item.initializer)
                if not discrete or value is None:
                    raise _unsupported("a vector initializer must be an integer constant on a discrete vector",
                                       item.initializer.span)
                if not 0 <= value < 1 << (abs(left - right) + 1):
                    raise _invalid(f"initializer {value} does not fit '{item.name}[{left}:{right}]'",
                                   item.initializer.span)
    return vectors


def select_bit(vector: Vector, indices: tuple[SyntaxExpression, ...], span: SourceSpan) -> str:
    """Return the scalar name of one constant bit select."""
    if len(indices) != 1:
        raise _unsupported(f"'{vector.name}' has one dimension", span)
    index = _constant(indices[0])
    if index is None:
        raise _unsupported("vector indices must be integer constants", indices[0].span)
    if not min(vector.left, vector.right) <= index <= max(vector.left, vector.right):
        raise _invalid(f"index {index} is outside '{vector.name}[{vector.left}:{vector.right}]'", span)
    return f"{vector.name}[{index}]"


def expand_vectors(module: SyntaxModule) -> VectorExpansion:
    """Replace the vectors of one module by scalars; report the first unsupported use."""
    try:
        vectors = _collect(module)
        if not vectors:
            return VectorExpansion(module, {})
        return VectorExpansion(_expand(module, vectors), vectors)
    except VectorError as error:
        return VectorExpansion(module, {}, (error.diagnostic,))


def _expand(module: SyntaxModule, vectors: dict[str, Vector]) -> SyntaxModule:
    discrete_bits = {bit for vector in vectors.values() if vector.discrete for bit in vector.bits}

    def one_bit(node) -> bool:
        if isinstance(node, SyntaxLiteral):
            return type(node.value) is int and node.value in (0, 1)
        if isinstance(node, SyntaxReference):
            return node.name in discrete_bits
        if isinstance(node, SyntaxUnary):
            return node.operator == "!"
        if isinstance(node, SyntaxConditional):
            return one_bit(node.if_true) and one_bit(node.if_false)
        return isinstance(node, SyntaxBinary) and (
            node.operator in _ONE_BIT_OPERATORS
            or node.operator in {"&", "|", "^"} and one_bit(node.left) and one_bit(node.right))

    def rewrite(value):
        if isinstance(value, (SourceSpan, SyntaxInstance)):
            return value
        if isinstance(value, tuple):
            return tuple(rewrite(item) for item in value)
        if isinstance(value, SyntaxReference):
            if value.name in vectors:
                raise _unsupported(f"vector '{value.name}' must be used one bit at a time", value.span)
            return value
        if isinstance(value, SyntaxIndexedReference) and value.reference.name in vectors:
            return SyntaxReference(select_bit(vectors[value.reference.name], value.indices, value.span), value.span)
        if isinstance(value, SyntaxAssignment) and value.indices and value.target.name in vectors:
            name = select_bit(vectors[value.target.name], value.indices, value.target.span)
            result = replace(value, target=replace(value.target, name=name), indices=(),
                             value=rewrite(value.value), delay=rewrite(value.delay))
            if name in discrete_bits and not one_bit(result.value):
                raise _unsupported("a vector bit can be assigned only a value that is provably 0 or 1",
                                   value.value.span)
            return result
        if is_dataclass(value):
            return replace(value, **{f.name: rewrite(getattr(value, f.name))
                                     for f in fields(value) if f.name != "span"})
        return value

    def scalars(item):
        """Split one declarator; the right bound is the least significant initializer bit."""
        bits = vectors[item.name].bits
        value = None if item.initializer is None else _constant(item.initializer)
        return tuple(replace(item, name=bit, dimensions=(), initializer=None if value is None else
                             SyntaxLiteral(value >> (len(bits) - 1 - position) & 1, item.initializer.span))
                     for position, bit in enumerate(bits))

    declarations = tuple(replace(declaration, declarators=tuple(
        scalar for item in declaration.declarators
        for scalar in (scalars(item) if item.name in vectors else (rewrite(item),))
    )) for declaration in module.declarations)
    ports = tuple(bit for name in module.ports
                  for bit in (vectors[name].bits if name in vectors else (name,)))
    return replace(module, ports=ports, declarations=declarations, processes=rewrite(module.processes))
