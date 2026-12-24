# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Readers for ngspice wrdata transient traces and two-column reference CSV files."""
from dataclasses import dataclass
import math

from .errors import CheckError

_HINT = "the deck must contain 'set wr_singlescale' and 'set wr_vecnames' before wrdata and run a transient analysis"


@dataclass(frozen=True)
class Trace:
    names: tuple[str, ...]
    times: tuple[float, ...]
    columns: tuple[tuple[float, ...], ...]

    def signal(self, name: str) -> tuple[float, ...]:
        matches = [i for i, n in enumerate(self.names) if n == name]
        if not matches:
            raise CheckError("CHK-SIGNAL-UNKNOWN", f"signal '{name}' not in trace; available: {', '.join(self.names)}")
        if len(matches) > 1:
            raise CheckError("CHK-SIGNAL-AMBIGUOUS", f"signal '{name}' appears {len(matches)} times in the trace")
        return self.columns[matches[0]]


def _number(text: str, code: str, label: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise CheckError(code, f"{label}: not a number: {text!r}") from exc
    if not math.isfinite(value):
        raise CheckError(code, f"{label}: nonfinite number: {text!r}")
    return value


def parse_trace(content: bytes) -> Trace:
    try:
        lines = content.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise CheckError("CHK-TRACE-INVALID", "trace.dat is not UTF-8 text") from exc
    lines = [line for line in lines if line.strip()]
    if not lines:
        raise CheckError("CHK-TRACE-INVALID", "trace.dat is empty")
    header = lines[0].split()
    if header[0] != "time":
        raise CheckError("CHK-TRACE-INVALID", f"trace.dat is not a transient trace (first column {header[0]!r}); {_HINT}")
    if header.count("time") != 1:
        raise CheckError("CHK-TRACE-INVALID", f"trace.dat has several time columns; {_HINT}")
    if len(header) < 2:
        raise CheckError("CHK-TRACE-INVALID", "trace.dat has no signal columns")
    if len(lines) < 3:
        raise CheckError("CHK-TRACE-INVALID", "trace.dat needs at least two data rows")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        fields = line.split()
        if len(fields) != len(header):
            raise CheckError("CHK-TRACE-INVALID", f"trace.dat line {number}: expected {len(header)} columns, found {len(fields)}")
        rows.append([_number(f, "CHK-TRACE-INVALID", f"trace.dat line {number}") for f in fields])
    times = tuple(row[0] for row in rows)
    if any(b < a for a, b in zip(times, times[1:])):
        raise CheckError("CHK-TRACE-INVALID", "trace.dat times decrease")
    columns = tuple(tuple(row[i] for row in rows) for i in range(1, len(header)))
    return Trace(tuple(header[1:]), times, columns)


def parse_reference_csv(content: bytes) -> tuple[tuple[float, ...], tuple[float, ...]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeError as exc:
        raise CheckError("CHK-REF-INVALID", "reference CSV is not UTF-8 text") from exc
    lines = [line for line in text.splitlines() if line.strip()]
    if lines:
        first = lines[0].split(",")
        try:
            float(first[0])
        except ValueError:
            lines = lines[1:]
    times, values = [], []
    for number, line in enumerate(lines, 1):
        fields = line.split(",")
        if len(fields) != 2:
            raise CheckError("CHK-REF-INVALID", f"reference CSV row {number}: expected 2 columns, found {len(fields)}")
        times.append(_number(fields[0].strip(), "CHK-REF-INVALID", f"reference CSV row {number}"))
        values.append(_number(fields[1].strip(), "CHK-REF-INVALID", f"reference CSV row {number}"))
    if len(times) < 2:
        raise CheckError("CHK-REF-INVALID", "reference CSV needs at least two data rows")
    if any(b <= a for a, b in zip(times, times[1:])):
        raise CheckError("CHK-REF-INVALID", "reference CSV times must strictly increase")
    return tuple(times), tuple(values)
