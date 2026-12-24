# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict explicit source-project loading with immutable captured inputs."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re


@dataclass(frozen=True, slots=True)
class CapturedSource:
    path: Path
    content: bytes
    sha256: str


@dataclass(frozen=True, slots=True)
class ProjectInput:
    top: str
    sources: tuple[CapturedSource, ...]
    manifest_path: Path
    manifest_sha256: str
    manifest_content: bytes = b''


class ProjectError(ValueError):
    def __init__(self, path: Path, pointer: str, message: str):
        self.path, self.pointer = path, pointer
        super().__init__(f"{path}:{pointer}: {message}")


def load_project(path: Path) -> ProjectInput:
    manifest = Path(path).resolve()

    def fail(pointer: str, message: str):
        raise ProjectError(manifest, pointer, message)

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                fail("/", f"duplicate JSON key {key}")
            result[key] = value
        return result

    try:
        content = manifest.read_bytes()
        data = json.loads(content.decode("utf-8"), object_pairs_hook=pairs,
                          parse_constant=lambda value: fail("/", f"non-finite JSON value {value}"))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        fail("/", f"unable to read UTF-8 project JSON: {error}")
    if not isinstance(data, dict) or set(data) != {"schema_version", "top", "sources"}:
        fail("/", "expected exactly schema_version, top, sources")
    if data["schema_version"] != "1.0":
        fail("/schema_version", "unsupported project version")
    if not isinstance(data["top"], str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", data["top"]):
        fail("/top", "expected one module identifier")
    sources = data["sources"]
    if not isinstance(sources, list) or not sources:
        fail("/sources", "expected a nonempty source path array")
    captured, seen = [], set()
    base = manifest.parent
    for index, value in enumerate(sources):
        pointer = f"/sources/{index}"
        if not isinstance(value, str) or not value or "\x00" in value:
            fail(pointer, "expected a relative source path")
        relative = Path(value)
        if relative.is_absolute() or ".." in relative.parts:
            fail(pointer, "absolute paths and path traversal are unsupported")
        try:
            resolved = (base / relative).resolve(strict=True)
            if not resolved.is_relative_to(base):
                fail(pointer, "source path escapes project directory")
            if resolved in seen:
                fail(pointer, "duplicate resolved source path")
            if not resolved.is_file():
                fail(pointer, "source must be a regular file")
            source = resolved.read_bytes()
            source.decode("utf-8")
        except (OSError, UnicodeError, RuntimeError) as error:
            fail(pointer, f"unable to read UTF-8 source: {error}")
        seen.add(resolved)
        captured.append(CapturedSource(resolved, source, hashlib.sha256(source).hexdigest()))
    return ProjectInput(data["top"], tuple(captured), manifest, hashlib.sha256(content).hexdigest(), content)
