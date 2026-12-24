# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Freeze the inputs of an ADR-031 qualification and prove the product tree is unchanged."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from amsforge.performance.codec import require
from .loaded_code import identity


def _git(repo: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', str(repo), *arguments], capture_output=True, text=True)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _wheel_identity(wheel: Path) -> dict:
    with tempfile.TemporaryDirectory() as directory, zipfile.ZipFile(wheel) as archive:
        archive.extractall(directory)
        return dict(sha256=_sha256(wheel), loaded_code_sha256=identity(Path(directory)/'amsforge')['sha256'])


def build_freeze(repo: Path, candidate_base: str, wheels: dict[str, Path], files: list[Path]) -> dict:
    repo = Path(repo).resolve()
    require(not _git(repo, 'status', '--porcelain').stdout.strip(), 'clean committed source tree')
    head = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    base = _git(repo, 'rev-parse', '--verify', candidate_base+'^{commit}')
    require(base.returncode == 0, 'candidate base revision exists')
    base = base.stdout.strip()
    require(_git(repo, 'merge-base', '--is-ancestor', base, head).returncode == 0, 'candidate base is an ancestor of HEAD')
    changed = _git(repo, 'diff', '--name-only', base, head, '--', 'src', 'native')
    require(changed.returncode == 0 and not changed.stdout.strip(), 'product tree (src, native) equals the candidate base')
    require(set(wheels) == {'before', 'after'}, 'before and after wheels')
    return dict(revision=head, candidate_base=base, product_tree_equal=True,
                wheels={role: _wheel_identity(Path(path)) for role, path in sorted(wheels.items())},
                files={Path(path).resolve().relative_to(repo).as_posix(): _sha256(path) for path in sorted(map(Path, files))})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--candidate-base', required=True)
    parser.add_argument('--wheel-before', type=Path, required=True)
    parser.add_argument('--wheel-after', type=Path, required=True)
    parser.add_argument('--file', type=Path, action='append', default=[])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        freeze = build_freeze(args.repo, args.candidate_base, dict(before=args.wheel_before, after=args.wheel_after), args.file)
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(freeze, indent=2, sort_keys=True)+'\n')
            stream.flush()
            os.fsync(stream.fileno())
        return 0
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        print('Freeze: '+str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
