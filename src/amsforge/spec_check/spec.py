# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict parsing of spec check files (schema 1.0)."""
from dataclasses import dataclass
from decimal import Decimal
import math
from pathlib import PurePosixPath
import re

from amsforge.verification.jsonio import strict_json
from amsforge.verification.model import VerificationError

from .errors import CheckError

SCALAR_KINDS = ("rise_time", "fall_time", "gain", "final_value", "min_value", "max_value")
KINDS = SCALAR_KINDS + ("waveform_band",)
_COMMON = {"id", "kind", "window"}
_ALLOWED = {
    "rise_time": _COMMON | {"signal", "levels", "thresholds", "min", "max", "min_edge_points"},
    "fall_time": _COMMON | {"signal", "levels", "thresholds", "min", "max", "min_edge_points"},
    "gain": _COMMON | {"output", "input", "unit", "basis", "min", "max"},
    "final_value": _COMMON | {"signal", "min", "max"},
    "min_value": _COMMON | {"signal", "min", "max"},
    "max_value": _COMMON | {"signal", "min", "max"},
    "waveform_band": _COMMON | {"signal", "reference", "band"},
}
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_TIME = re.compile(r"^[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?$")
_SHA = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Window:
    start: float
    stop: float


@dataclass(frozen=True)
class Requirement:
    id: str
    kind: str
    window: Window
    signal: str | None = None
    output: str | None = None
    input: str | None = None
    levels: tuple[float, float] | str = "auto"
    thresholds: tuple[float, float] = (0.1, 0.9)
    min: float | None = None
    max: float | None = None
    unit: str = "V/V"
    basis: str = "peak_to_peak"
    min_edge_points: int = 5
    reference_path: str | None = None
    reference_sha256: str | None = None
    band_abs: float | None = None
    band_rel: float | None = None


@dataclass(frozen=True)
class Spec:
    requirements: tuple[Requirement, ...]


def _bad(message: str) -> CheckError:
    return CheckError("CHK-SPEC-INVALID", message)


def _number(value, label: str) -> float:
    try:
        ok = type(value) in (int, float) and math.isfinite(value)
        result = float(value) if ok else None
    except OverflowError:
        ok = False
    if not ok:
        raise _bad(f"{label}: expected a finite number")
    return result


def _string(value, label: str) -> str:
    if type(value) is not str or not value:
        raise _bad(f"{label}: expected a non-empty string")
    return value


def _object(value, fields: set[str], label: str) -> dict:
    if type(value) is not dict or set(value) != fields:
        raise _bad(f"{label}: expected an object with exactly {sorted(fields)}")
    return value


def _window(value, label: str) -> Window:
    value = _object(value, {"from", "to"}, f"{label}.window")
    bounds = []
    for key in ("from", "to"):
        text = value[key]
        if type(text) is not str or not _TIME.match(text):
            raise _bad(f"{label}.window.{key}: expected a nonnegative decimal string in seconds")
        bounds.append(float(Decimal(text)))
    if bounds[0] > bounds[1]:
        raise _bad(f"{label}.window: 'from' is after 'to'")
    return Window(*bounds)


def _requirement(raw, index: int) -> Requirement:
    label = f"requirements[{index}]"
    if type(raw) is not dict:
        raise _bad(f"{label}: expected an object")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise _bad(f"{label}.kind: expected one of {list(KINDS)}")
    unknown = set(raw) - _ALLOWED[kind]
    missing = {"id", "kind", "window"} - set(raw)
    if unknown or missing:
        raise _bad(f"{label}: unknown fields {sorted(unknown)} / missing fields {sorted(missing)} for kind {kind}")
    ident = raw["id"]
    if type(ident) is not str or not _ID.match(ident):
        raise _bad(f"{label}.id: expected a name matching {_ID.pattern}")
    fields: dict = {"id": ident, "kind": kind, "window": _window(raw["window"], label)}
    if kind == "gain":
        for key in ("output", "input"):
            if key not in raw:
                raise _bad(f"{label}: gain requires '{key}'")
            fields[key] = _string(raw[key], f"{label}.{key}")
        fields["unit"] = raw.get("unit", "V/V")
        fields["basis"] = raw.get("basis", "peak_to_peak")
        if fields["unit"] not in ("V/V", "dB"):
            raise _bad(f"{label}.unit: expected 'V/V' or 'dB'")
        if fields["basis"] not in ("peak_to_peak", "mean"):
            raise _bad(f"{label}.basis: expected 'peak_to_peak' or 'mean'")
    else:
        if "signal" not in raw:
            raise _bad(f"{label}: {kind} requires 'signal'")
        fields["signal"] = _string(raw["signal"], f"{label}.signal")
    if kind in SCALAR_KINDS:
        for key in ("min", "max"):
            if key in raw:
                fields[key] = _number(raw[key], f"{label}.{key}")
        if "min" not in fields and "max" not in fields:
            raise _bad(f"{label}: expected 'min', 'max' or both")
        if "min" in fields and "max" in fields and fields["min"] > fields["max"]:
            raise _bad(f"{label}: 'min' is above 'max'")
    if kind in ("rise_time", "fall_time"):
        if "levels" in raw:
            levels = raw["levels"]
            if levels != "auto":
                levels = _object(levels, {"low", "high"}, f"{label}.levels")
                low, high = _number(levels["low"], f"{label}.levels.low"), _number(levels["high"], f"{label}.levels.high")
                if not low < high:
                    raise _bad(f"{label}.levels: 'low' must be below 'high'")
                levels = (low, high)
            fields["levels"] = levels
        if "thresholds" in raw:
            thresholds = _object(raw["thresholds"], {"low", "high"}, f"{label}.thresholds")
            low, high = _number(thresholds["low"], f"{label}.thresholds.low"), _number(thresholds["high"], f"{label}.thresholds.high")
            if not 0 < low < high < 1:
                raise _bad(f"{label}.thresholds: expected 0 < low < high < 1")
            fields["thresholds"] = (low, high)
        if "min_edge_points" in raw:
            points = raw["min_edge_points"]
            if type(points) is not int or points < 2:
                raise _bad(f"{label}.min_edge_points: expected an integer >= 2")
            fields["min_edge_points"] = points
    if kind == "waveform_band":
        for key in ("reference", "band"):
            if key not in raw:
                raise _bad(f"{label}: waveform_band requires '{key}'")
        reference = _object(raw["reference"], {"path", "sha256"}, f"{label}.reference")
        path = _string(reference["path"], f"{label}.reference.path")
        posix = PurePosixPath(path)
        if posix.is_absolute() or ".." in posix.parts:
            raise _bad(f"{label}.reference.path: must be relative without '..'")
        if type(reference["sha256"]) is not str or not _SHA.match(reference["sha256"]):
            raise _bad(f"{label}.reference.sha256: expected 64 lowercase hex digits")
        band = _object(raw["band"], {"abs", "rel"}, f"{label}.band")
        tolerances = [_number(band[key], f"{label}.band.{key}") for key in ("abs", "rel")]
        if min(tolerances) < 0:
            raise _bad(f"{label}.band: tolerances must be >= 0")
        fields.update(reference_path=path, reference_sha256=reference["sha256"],
                      band_abs=tolerances[0], band_rel=tolerances[1])
    return Requirement(**fields)


def parse_spec(content: bytes) -> Spec:
    try:
        raw = strict_json(content, "spec")
    except VerificationError as exc:
        raise _bad(str(exc)) from exc
    if type(raw) is not dict or set(raw) != {"schema_version", "requirements"}:
        raise _bad("spec: expected an object with exactly schema_version and requirements")
    if raw["schema_version"] != "1.0":
        raise _bad("spec: unsupported schema_version")
    if type(raw["requirements"]) is not list or not raw["requirements"]:
        raise _bad("spec: requirements must be a non-empty list")
    requirements = tuple(_requirement(item, i) for i, item in enumerate(raw["requirements"]))
    ids = [r.id for r in requirements]
    if len(set(ids)) != len(ids):
        raise _bad("spec: duplicate requirement id")
    return Spec(requirements)
