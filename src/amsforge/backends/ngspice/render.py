# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic expression rendering from ngspice backend records."""

from __future__ import annotations

from amsforge.backends.ngspice.model import BackendExpr, BackendModule, BackendStatement


def _render_expr(expr: BackendExpr) -> str:
    """Render a lowered expression without consulting source or AMS-IR."""
    if expr.kind == "abstime":
        return "$abstime"
    if expr.kind == "literal":
        return repr(expr.value) if isinstance(expr.value, float) else str(expr.value)
    if expr.kind == "reference":
        return expr.name
    if expr.kind == "unary":
        return f"({expr.operator}{_render_expr(expr.operands[0])})"
    if expr.kind == "binary":
        left, right = (_render_expr(item) for item in expr.operands)
        return f"({left} {expr.operator} {right})"
    if expr.kind == "conditional":
        condition, yes, no = (_render_expr(item) for item in expr.operands)
        return f"({condition} ? {yes} : {no})"
    functions = {
        "probe_v": "V",
        "probe_i": "I",
        "transition": "transition",
        "ddt": "ddt",
        "idt": "idt",
        "floor": "floor",
    }
    if expr.kind in functions:
        return f"{functions[expr.kind]}({', '.join(_render_expr(item) for item in expr.operands)})"
    raise ValueError(f"unrendered backend expression kind: {expr.kind}")


def _render_statement(statement: BackendStatement, depth: int) -> list[str]:
    pad = "  " * depth
    if statement.kind == "contribution":
        return [f"{pad}{_render_expr(statement.target)} <+ {_render_expr(statement.value)};"]
    if statement.kind == "analog_assignment":
        return [f"{pad}{_render_expr(statement.target)} = {_render_expr(statement.value)};"]
    if statement.kind != "if":
        raise ValueError(f"unrendered backend statement kind: {statement.kind}")
    lines = [f"{pad}if ({_render_expr(statement.condition)}) begin"]
    for child in statement.then_statements:
        lines.extend(_render_statement(child, depth + 1))
    lines.append(f"{pad}end")
    if statement.else_statements:
        lines.append(f"{pad}else begin")
        for child in statement.else_statements:
            lines.extend(_render_statement(child, depth + 1))
        lines.append(f"{pad}end")
    return lines


def render_veriloga(module: BackendModule) -> str:
    """Render only lowered backend records as canonical Verilog-A text."""
    lines = ['`include "disciplines.vams"',
             f"module {module.name}({', '.join(module.ports)});"]
    for declaration in module.declarations:
        if declaration.kind == "port":
            direction = getattr(declaration.port_direction, "value", declaration.port_direction)
            lines.append(f"{direction} {declaration.name};")
            lines.append(f"electrical {declaration.name};")
        elif declaration.kind == "electrical":
            lines.append(f"electrical {declaration.name};")
        elif declaration.kind == "parameter":
            lines.append(f"parameter {declaration.value_type.value} {declaration.name} = {_render_expr(declaration.initializer)};")
        elif declaration.kind in {"real", "integer"}:
            lines.append(f"{declaration.kind} {declaration.name};")
        else:
            raise ValueError(f"unrendered backend declaration kind: {declaration.kind}")
    for process in module.processes:
        lines.append("analog begin")
        for statement in process:
            lines.extend(_render_statement(statement, 1))
        lines.append("end")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def render_netlist(module: BackendModule) -> str:
    """Render an inspectable ngspice/OpenVAF OSDI integration template."""
    lines = ["AMSForge OSDI template", ".model af_instance af_model"]
    sources = {backend: source for source, backend in module.names.items()}
    if any("[" in sources.get(port, "") for port in module.ports):
        lines += [f"* af_port{index} {port} {sources[port]}" for index, port in enumerate(module.ports)]
    if module.ports:
        nodes = " ".join(f"af_port{index}" for index in range(len(module.ports)))
        lines.append(f"N1 {nodes} af_instance")
    lines += [".control", "pre_osdi model.osdi", ".endc", ".end"]
    return "\n".join(lines) + "\n"
