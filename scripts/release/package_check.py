# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Inspect wheel and source archive members before attaching a release."""

from __future__ import annotations

import argparse
import hashlib
from email.parser import Parser
import json
from pathlib import Path, PurePosixPath
import tarfile
import zipfile


_PARSER_TABLES = ("parser-tables.json", "parser-tables-compilation_unit.bin", "parser-tables-start.bin")
_SOURCE_ROOT_FILES = {
    "LICENSE", "MANIFEST.in", "NOTICE", "README.md", "pyproject.toml",
    "requirements.lock",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_name(name: str, *, distribution: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        raise ValueError(f"unsafe distribution member: {name}")
    lowered = name.lower()
    forbidden_parts = {".env", ".codex", ".claude", ".superpowers", "build", "tests", "benchmarks", "docker"}
    if forbidden_parts.intersection(part.lower() for part in path.parts):
        raise ValueError(f"distribution member is outside the package policy: {name}")
    if lowered.endswith((".so", ".dll", ".dylib", ".pyd", ".pyc", ".raw")):
        raise ValueError(f"distribution member is outside the package policy: {name}")
    if "__pycache__" in path.parts or path.name.startswith(".env"):
        raise ValueError(f"distribution member is outside the package policy: {name}")
    return path


def _wheel_metadata(archive: zipfile.ZipFile, names: set[str], version: str) -> str:
    metadata_files = [name for name in names if name.endswith(".dist-info/METADATA")]
    if len(metadata_files) != 1:
        raise ValueError("wheel must contain exactly one dist-info/METADATA")
    metadata = Parser().parsestr(archive.read(metadata_files[0]).decode("utf-8"))
    if metadata.get("Name", "").lower().replace("_", "-") != "amsforge":
        raise ValueError("wheel project name must be amsforge")
    if metadata.get("Version") != version:
        raise ValueError(f"wheel version must be {version}")
    if metadata.get("Requires-Python") != ">=3.11":
        raise ValueError("wheel Requires-Python must be >=3.11")
    required = {
        "amsforge/__init__.py", "amsforge/agent_skills/amsforge-diagnostics/SKILL.md", "amsforge/frontend/grammar.lark", *(f"amsforge/frontend/{t}" for t in _PARSER_TABLES),
        metadata_files[0], metadata_files[0].removesuffix("METADATA") + "WHEEL",
    }
    if not required.issubset(names):
        raise ValueError(f"wheel is missing required members: {sorted(required - names)}")
    licenses = {name.rsplit("/", 1)[-1] for name in names if ".dist-info/licenses/" in name}
    if not {"LICENSE", "NOTICE"}.issubset(licenses):
        raise ValueError("wheel must carry LICENSE and NOTICE")
    for name in names:
        if not (name.startswith("amsforge/") or ".dist-info/" in name):
            raise ValueError(f"distribution member is outside the package policy: {name}")
    return metadata_files[0]


_RUST_SOURCE_ROOT = 'native/event-runtime/'
_RUST_ROOT_INPUTS = {'Cargo.toml','Cargo.lock','pyproject.toml','rust-toolchain.toml','build-requirements.lock','dependencies.json','README.md','LICENSE','NOTICE'}


def _rust_source_member(relative: str) -> bool:
    if not relative.startswith(_RUST_SOURCE_ROOT):return False
    rest=relative[len(_RUST_SOURCE_ROOT):]
    return rest in _RUST_ROOT_INPUTS or (rest.startswith('src/') and len(PurePosixPath(rest).parts)==2 and rest.endswith('.rs'))


def _sdist_members(archive: tarfile.TarFile, version: str) -> tuple[set[str], str]:
    root = f"amsforge-{version}"
    members: set[str] = set()
    seen_names: set[str] = set()
    for member in archive.getmembers():
        path = _validate_name(member.name, distribution="sdist")
        if len(path.parts) < 2 or path.parts[0] != root:
            if not (member.isdir() and path.parts == (root,)):
                raise ValueError(f"sdist member has an unexpected root: {member.name}")
        if member.name in seen_names:
            raise ValueError(f"sdist contains duplicate distribution members: {member.name}")
        seen_names.add(member.name)
        if member.isdir():
            relative_dir = PurePosixPath(*path.parts[1:]).as_posix() if len(path.parts) > 1 else ""
            if relative_dir and not (
                relative_dir in {"src", "src/amsforge", "src/amsforge.egg-info", "native", "native/event-runtime", "native/event-runtime/src"}
                or relative_dir.startswith("src/amsforge/")
                or relative_dir == "amsforge.egg-info"
            ):
                raise ValueError(f"distribution member is outside the package policy: {member.name}")
            continue
        if not member.isfile():
            raise ValueError(f"sdist member must be a regular file: {member.name}")
        relative = PurePosixPath(*path.parts[1:]).as_posix()
        allowed = (
            relative in (_SOURCE_ROOT_FILES | {"PKG-INFO", "setup.cfg"})
            or _rust_source_member(relative)
            or relative.startswith("src/amsforge/")
            or relative.startswith("src/amsforge.egg-info/")
            or relative.startswith("amsforge.egg-info/")
        )
        if not allowed:
            raise ValueError(f"distribution member is outside the package policy: {member.name}")
        members.add(relative)
    required = _SOURCE_ROOT_FILES | {"PKG-INFO", "src/amsforge/__init__.py", "src/amsforge/agent_skills/amsforge-diagnostics/SKILL.md",
                                     "src/amsforge/frontend/grammar.lark",
                                     *(f"src/amsforge/frontend/{t}" for t in _PARSER_TABLES)}
    if not required.issubset(members):
        raise ValueError(f"sdist is missing required members: {sorted(required - members)}")
    pkg_info_member = archive.getmember(f"{root}/PKG-INFO")
    if pkg_info_member.size > 2 * 1024 * 1024:
        raise ValueError("sdist PKG-INFO metadata is unexpectedly large")
    pkg_info = archive.extractfile(pkg_info_member)
    if pkg_info is None:
        raise ValueError("sdist is missing PKG-INFO")
    metadata = Parser().parsestr(pkg_info.read().decode("utf-8"))
    if metadata.get("Name", "").lower().replace("_", "-") != "amsforge":
        raise ValueError("sdist project name must be amsforge")
    if metadata.get("Version") != version:
        raise ValueError(f"sdist version must be {version}")
    if metadata.get("Requires-Python") != ">=3.11":
        raise ValueError("sdist Requires-Python must be >=3.11")
    return members, f"{root}/PKG-INFO"


def inspect_distributions(wheel: Path, sdist: Path, *, version: str) -> dict:
    """Validate actual archive contents and return stable release evidence."""
    wheel, sdist = Path(wheel), Path(sdist)
    if not wheel.is_file() or not sdist.is_file():
        raise ValueError("both wheel and sdist must exist")
    with zipfile.ZipFile(wheel) as archive:
        raw_names = [name for name in archive.namelist() if not name.endswith("/")]
        if len(raw_names) != len(set(raw_names)):
            raise ValueError("wheel contains duplicate distribution members")
        wheel_members = set(raw_names)
        for name in wheel_members:
            _validate_name(name, distribution="wheel")
        _wheel_metadata(archive, wheel_members, version)
    with tarfile.open(sdist, "r:gz") as archive:
        sdist_members, _ = _sdist_members(archive, version)
    return {
        "version": version,
        "wheel": wheel.name,
        "wheel_sha256": _sha256(wheel),
        "wheel_members": sorted(wheel_members),
        "sdist": sdist.name,
        "sdist_sha256": _sha256(sdist),
        "sdist_members": sorted(sdist_members),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--sdist", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report = inspect_distributions(args.wheel, args.sdist, version=args.version)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
