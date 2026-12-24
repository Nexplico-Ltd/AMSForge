# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Canonical JSON encoding and strict decoding for AMS-IR version 1.0."""

from __future__ import annotations

from dataclasses import asdict
from amsforge.bridges.model import BridgeSpec

import json

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.syntax import PortDirection
from amsforge.ir.model import (
    IRBlockingAssignment, IRContribution, IRDeclaration, IRDelay, IREventCase,
    IREventCaseItem, IREventIf, IREventProcess, IRExpr,
    IRNonblockingAssignment, IREventTrigger,
    IRIf, IRModule, IRProcess,
)
from amsforge.ir.validate import IRValidationError, validate_ir


def _position_to_data(position: SourcePosition) -> dict:
    return {"offset": position.offset, "line": position.line, "column": position.column}


def _span_to_data(span: SourceSpan) -> dict:
    return {"path": span.path, "start": _position_to_data(span.start), "end": _position_to_data(span.end)}


def _expr_to_data(expr: IRExpr) -> dict:
    return {
        "id": expr.id, "kind": expr.kind, "value_type": expr.value_type.value,
        "span": _span_to_data(expr.span), "operands": [_expr_to_data(item) for item in expr.operands],
        "literal_value": expr.literal_value, "symbol": expr.symbol, "operator": expr.operator,
    }


def _declaration_to_data(declaration: IRDeclaration, schema_version: str) -> dict:
    data = {
        "id": declaration.id, "name": declaration.name, "kind": declaration.kind,
        "value_type": declaration.value_type.value, "domain": declaration.domain.value,
        "span": _span_to_data(declaration.span),
        "initializer": _expr_to_data(declaration.initializer) if declaration.initializer is not None else None,
    }
    if schema_version in {"1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9"}:
        data["port_direction"] = (
            declaration.port_direction.value if declaration.port_direction is not None else None
        )
    return data


def _statement_to_data(statement: IRContribution | IRIf) -> dict:
    if isinstance(statement, IRContribution):
        return {"kind": "contribution", "id": statement.id, "span": _span_to_data(statement.span),
                "target": _expr_to_data(statement.target), "value": _expr_to_data(statement.value)}
    return {
        "kind": "if", "id": statement.id, "span": _span_to_data(statement.span),
        "condition": _expr_to_data(statement.condition),
        "then_statements": [_statement_to_data(item) for item in statement.then_statements],
        "else_statements": [_statement_to_data(item) for item in statement.else_statements],
    }


def _event_statement_to_data(statement) -> dict:
    if isinstance(statement, IRDelay):
        return {"kind": "delay", "id": statement.id, "ticks": statement.ticks,
                "span": _span_to_data(statement.span)}
    if isinstance(statement, IREventIf):
        return {
            "kind": "if", "id": statement.id,
            "condition": _expr_to_data(statement.condition),
            "then_statements": [_event_statement_to_data(item) for item in statement.then_statements],
            "else_statements": [_event_statement_to_data(item) for item in statement.else_statements],
            "span": _span_to_data(statement.span),
        }
    if isinstance(statement, IREventCase):
        return {
            "kind": "case", "id": statement.id,
            "selector": _expr_to_data(statement.selector),
            "items": [{
                "id": item.id,
                "labels": None if item.labels is None else [_expr_to_data(label) for label in item.labels],
                "statements": [_event_statement_to_data(child) for child in item.statements],
                "span": _span_to_data(item.span),
            } for item in statement.items],
            "span": _span_to_data(statement.span),
        }
    return {
        "kind": "nonblocking_assignment" if isinstance(statement, IRNonblockingAssignment)
        else "blocking_assignment",
        "id": statement.id, "span": _span_to_data(statement.span),
        "target": _expr_to_data(statement.target), "value": _expr_to_data(statement.value),
    }


def _module_to_data(module: IRModule) -> dict:
    if module.schema_version in {"1.10", "1.11", "1.12"}:
        from amsforge.ir.extended_codec import extended_to_data
        return extended_to_data(module)
    data = {
        "schema_version": module.schema_version, "name": module.name,
        "ports": list(module.ports),
        "declarations": [
            _declaration_to_data(item, module.schema_version) for item in module.declarations
        ],
        "analog_processes": [
            {"id": process.id, "span": _span_to_data(process.span),
             "statements": [_statement_to_data(item) for item in process.statements]}
            for process in module.analog_processes
        ],
        "span": _span_to_data(module.span),
    }
    if module.schema_version in {"1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8"}:
        data["event_processes"] = [
            {"id": process.id, "kind": process.kind, "span": _span_to_data(process.span),
             **({"trigger": None if process.trigger is None else {
                 "edge": process.trigger.edge, "symbol": process.trigger.symbol,
                 "span": _span_to_data(process.trigger.span),
             }} if module.schema_version in {"1.7", "1.8"} else {}),
             "statements": [
                 (_event_statement_to_data(statement) if module.schema_version in {"1.5", "1.6", "1.7", "1.8"} else
                  ({"kind": "delay", "id": statement.id, "ticks": statement.ticks,
                    "span": _span_to_data(statement.span)}
                   if isinstance(statement, IRDelay) else
                   {"kind": ("nonblocking_assignment" if isinstance(statement, IRNonblockingAssignment)
                             else "blocking_assignment"),
                    "id": statement.id, "span": _span_to_data(statement.span),
                    "target": _expr_to_data(statement.target), "value": _expr_to_data(statement.value)}))
                 for statement in process.statements
             ]}
            for process in module.event_processes
        ]
    if module.schema_version == "1.8":
        data["bridges"] = [asdict(b) for b in module.bridges]
    return data


def render_ir_json(module: IRModule) -> str:
    validate_ir(module)
    try:
        return json.dumps(_module_to_data(module), sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False) + "\n"
    except (TypeError, ValueError, OverflowError) as error:
        raise IRValidationError(f"IR cannot be serialized: {error}", module.span) from error


def _fields(value, expected: set[str], label: str) -> dict:
    if not isinstance(value, dict) or set(value) != expected:
        raise IRValidationError(f"invalid {label} fields")
    return value


def _string(value, label: str) -> str:
    if not isinstance(value, str):
        raise IRValidationError(f"invalid {label}")
    return value


def _optional_string(value, label: str) -> str | None:
    return None if value is None else _string(value, label)


def _array(value, label: str) -> tuple:
    if not isinstance(value, list):
        raise IRValidationError(f"invalid {label} array")
    return tuple(value)


def _enum(enum_type, value, label: str):
    try:
        return enum_type(_string(value, label))
    except ValueError as error:
        raise IRValidationError(f"invalid {label}") from error


def _position_from_data(value) -> SourcePosition:
    data = _fields(value, {"offset", "line", "column"}, "source position")
    if any(type(data[key]) is not int for key in data):
        raise IRValidationError("invalid source span position")
    return SourcePosition(data["offset"], data["line"], data["column"])


def _span_from_data(value) -> SourceSpan:
    data = _fields(value, {"path", "start", "end"}, "source span")
    return SourceSpan(_string(data["path"], "source path"),
                      _position_from_data(data["start"]), _position_from_data(data["end"]))


def _expr_from_data(value) -> IRExpr:
    data = _fields(value, {"id", "kind", "value_type", "span", "operands",
                           "literal_value", "symbol", "operator"}, "expression")
    literal = data["literal_value"]
    if literal is not None and type(literal) not in (int, float):
        raise IRValidationError("invalid numeric literal")
    return IRExpr(
        _string(data["id"], "node id"), _string(data["kind"], "expression kind"),
        _enum(ValueType, data["value_type"], "value type"), _span_from_data(data["span"]),
        tuple(_expr_from_data(item) for item in _array(data["operands"], "operands")),
        literal, _optional_string(data["symbol"], "symbol"),
        _optional_string(data["operator"], "operator"),
    )


def _declaration_from_data(value, schema_version: str) -> IRDeclaration:
    expected = {"id", "name", "kind", "value_type", "domain", "span", "initializer"}
    if schema_version in {"1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9"}:
        expected.add("port_direction")
    data = _fields(value, expected,
                   "declaration")
    return IRDeclaration(
        _string(data["id"], "node id"), _string(data["name"], "declaration name"),
        _string(data["kind"], "declaration kind"), _enum(ValueType, data["value_type"], "value type"),
        _enum(Domain, data["domain"], "domain"), _span_from_data(data["span"]),
        _expr_from_data(data["initializer"]) if data["initializer"] is not None else None,
        (_enum(PortDirection, data["port_direction"], "port direction")
         if schema_version in {"1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.8", "1.9"} and data["port_direction"] is not None else None),
    )


def _statement_from_data(value) -> IRContribution | IRIf:
    if not isinstance(value, dict):
        raise IRValidationError("invalid statement")
    kind = value.get("kind")
    if kind == "contribution":
        data = _fields(value, {"kind", "id", "span", "target", "value"}, "contribution")
        return IRContribution(_string(data["id"], "node id"), _expr_from_data(data["target"]),
                              _expr_from_data(data["value"]), _span_from_data(data["span"]))
    if kind == "if":
        data = _fields(value, {"kind", "id", "span", "condition", "then_statements",
                               "else_statements"}, "if statement")
        return IRIf(
            _string(data["id"], "node id"), _expr_from_data(data["condition"]),
            tuple(_statement_from_data(item) for item in _array(data["then_statements"], "then statements")),
            tuple(_statement_from_data(item) for item in _array(data["else_statements"], "else statements")),
            _span_from_data(data["span"]),
        )
    raise IRValidationError("unsupported statement kind")


def _event_statement_from_data(value, schema_version: str):
    if not isinstance(value, dict):
        raise IRValidationError("invalid event statement")
    kind = value.get("kind")
    if schema_version in {"1.5", "1.6", "1.7", "1.8"} and kind == "if":
        data = _fields(value, {"kind", "id", "condition", "then_statements", "else_statements", "span"}, "event if")
        return IREventIf(
            _string(data["id"], "node id"), _expr_from_data(data["condition"]),
            tuple(_event_statement_from_data(item, schema_version)
                  for item in _array(data["then_statements"], "then statements")),
            tuple(_event_statement_from_data(item, schema_version)
                  for item in _array(data["else_statements"], "else statements")),
            _span_from_data(data["span"]),
        )
    if schema_version in {"1.5", "1.6", "1.7", "1.8"} and kind == "case":
        data = _fields(value, {"kind", "id", "selector", "items", "span"}, "event case")
        items = []
        for raw_item in _array(data["items"], "case items"):
            case_item = _fields(raw_item, {"id", "labels", "statements", "span"}, "event case item")
            raw_labels = case_item["labels"]
            labels = None if raw_labels is None else tuple(
                _expr_from_data(item) for item in _array(raw_labels, "case labels")
            )
            items.append(IREventCaseItem(
                _string(case_item["id"], "node id"), labels,
                tuple(_event_statement_from_data(item, schema_version)
                      for item in _array(case_item["statements"], "case statements")),
                _span_from_data(case_item["span"]),
            ))
        return IREventCase(
            _string(data["id"], "node id"), _expr_from_data(data["selector"]),
            tuple(items), _span_from_data(data["span"]),
        )
    if kind == "delay" and schema_version in {"1.3", "1.4", "1.5", "1.6", "1.7", "1.8"}:
        delay = _fields(value, {"kind", "id", "ticks", "span"}, "delay")
        ticks = delay["ticks"]
        if type(ticks) is not int or ticks < 0:
            raise IRValidationError("invalid delay ticks")
        return IRDelay(_string(delay["id"], "node id"), ticks, _span_from_data(delay["span"]))
    assignment = _fields(value, {"kind", "id", "target", "value", "span"}, "event assignment")
    supported_kinds = {"blocking_assignment"}
    if schema_version in {"1.4", "1.5", "1.6", "1.7", "1.8"}:
        supported_kinds.add("nonblocking_assignment")
    kind = _string(assignment["kind"], "event assignment kind")
    if kind not in supported_kinds:
        raise IRValidationError("unsupported blocking assignment kind")
    assignment_type = IRNonblockingAssignment if kind == "nonblocking_assignment" else IRBlockingAssignment
    return assignment_type(
        _string(assignment["id"], "node id"), _expr_from_data(assignment["target"]),
        _expr_from_data(assignment["value"]), _span_from_data(assignment["span"]),
    )


_KNOWN_VERSIONS = frozenset(f"1.{minor}" for minor in range(13))


def _module_from_data(value) -> IRModule:
    if not isinstance(value, dict):
        raise IRValidationError("invalid module fields")
    schema_version = _string(value.get("schema_version"), "schema version")
    if schema_version not in _KNOWN_VERSIONS:
        raise IRValidationError(f"unsupported AMS-IR schema version '{schema_version}'")
    if schema_version in {"1.10", "1.11", "1.12"}:
        from amsforge.ir.extended_codec import extended_from_data
        return extended_from_data(value)
    expected = {"schema_version", "name", "ports", "declarations", "analog_processes", "span"}
    if schema_version in {"1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8"}:
        expected.add("event_processes")
    if schema_version == "1.8":
        expected.add("bridges")
    data = _fields(value, expected, "module")
    processes = []
    for value in _array(data["analog_processes"], "analog processes"):
        item = _fields(value, {"id", "statements", "span"}, "analog process")
        processes.append(IRProcess(
            _string(item["id"], "node id"),
            tuple(_statement_from_data(statement) for statement in _array(item["statements"], "statements")),
            _span_from_data(item["span"]),
        ))
    event_processes = []
    if schema_version in {"1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8"}:
        for item in _array(data["event_processes"], "event processes"):
            event_fields = {"id", "kind", "statements", "span"}
            if schema_version in {"1.7", "1.8"}:
                event_fields.add("trigger")
            event = _fields(item, event_fields, "event process")
            statements = tuple(_event_statement_from_data(raw, schema_version)
                               for raw in _array(event["statements"], "event statements"))
            raw_trigger = event.get("trigger")
            trigger = None
            if raw_trigger is not None:
                trigger_data = _fields(raw_trigger, {"edge", "symbol", "span"}, "event trigger")
                trigger = IREventTrigger(
                    _string(trigger_data["edge"], "trigger edge"),
                    _string(trigger_data["symbol"], "trigger symbol"),
                    _span_from_data(trigger_data["span"]),
                )
            event_processes.append(IREventProcess(
                _string(event["id"], "node id"), _string(event["kind"], "event process kind"),
                statements, _span_from_data(event["span"]), trigger,
            ))
    return IRModule(
        schema_version, _string(data["name"], "module name"),
        tuple(_string(port, "port name") for port in _array(data["ports"], "ports")),
        tuple(_declaration_from_data(item, schema_version)
              for item in _array(data["declarations"], "declarations")),
        tuple(processes), _span_from_data(data["span"]), tuple(event_processes),
        tuple(_bridge_from_data(b) for b in _array(data["bridges"], "bridges")) if schema_version == "1.8" else (),
    )


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise IRValidationError(f"duplicate JSON key '{key}'")
        result[key] = value
    return result


def _invalid_constant(value: str):
    raise IRValidationError(f"non-finite JSON number '{value}'")


def parse_ir_json(text: str) -> IRModule:
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys,
                          parse_constant=_invalid_constant)
    except (TypeError, ValueError, RecursionError) as error:
        if isinstance(error, IRValidationError):
            raise
        raise IRValidationError(f"invalid AMS-IR JSON: {error}") from error
    module = _module_from_data(data)
    validate_ir(module)
    return module


def _bridge_from_data(value) -> BridgeSpec:
    fields = {"id", "direction", "symbol", "channel", "quantity", "threshold", "hysteresis",
              "edge_direction", "value_map", "config_path", "pointer"}
    data = dict(_fields(value, fields, "bridge"))
    pairs = _array(data["value_map"], "bridge value map")
    data["value_map"] = tuple(tuple(_array(pair, "value map pair")) for pair in pairs)
    return BridgeSpec(**data)
