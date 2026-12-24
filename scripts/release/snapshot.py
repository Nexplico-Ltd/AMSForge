# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Build and verify an initial public snapshot: one commit of the current tree, no earlier history.

The snapshot answers the publication-rights finding about historical CP-PLL copies without rights
evidence: no earlier commit is published. Building never pushes or publishes anything, and it
never invents an author identity; the owner supplies it.

    python -m scripts.release.snapshot build --source . --dest DIR --message MSG \
        --author-name NAME --author-email EMAIL [--date ISO8601]
    python -m scripts.release.snapshot verify --source . --dest DIR
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

INVENTORY = "benchmarks/cp_pll/external_sources.json"
ADAPTED = "benchmarks/cp_pll/adapted"


class SnapshotError(Exception):
    pass


def _git(cwd, *args, env=None, binary=False):
    full = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, **(env or {})}
    run = subprocess.run(["git", *args], cwd=cwd, env=full, capture_output=True)
    if run.returncode != 0:
        raise SnapshotError(f"git {' '.join(args)} failed: {run.stderr.decode(errors='replace').strip()}")
    return run.stdout if binary else run.stdout.decode().strip()


def verify_snapshot(source, dest) -> dict:
    """Return {"ok", "problems", ...}; never raises for a failed check."""
    source, dest = Path(source), Path(dest)
    problems = []
    try:
        commits = int(_git(dest, "rev-list", "--all", "--count"))
        if commits != 1:
            problems.append(f"the snapshot must hold exactly one commit, found {commits}")
        if _git(dest, "tag"):
            problems.append("the snapshot must have no tag")
        if _git(dest, "remote"):
            problems.append("the snapshot must have no remote")
        branches = _git(dest, "for-each-ref", "--format=%(refname)").split()
        if branches != ["refs/heads/main"]:
            problems.append(f"the snapshot must have only refs/heads/main, found {branches}")
        tree = _git(dest, "rev-parse", "HEAD^{tree}")
        if tree != _git(source, "rev-parse", "HEAD^{tree}"):
            problems.append("the snapshot tree differs from the source HEAD tree")
        try:
            inventory = json.loads(_git(dest, "show", f"HEAD:{INVENTORY}", binary=True))
            copied = set(inventory["files"].values())
        except (SnapshotError, ValueError, KeyError):
            copied = None
            problems.append(f"the copied-model inventory {INVENTORY} is missing or unreadable")
        hits = []
        if copied is not None:
            objects = _git(dest, "cat-file", "--batch-all-objects", "--batch-check").splitlines()
            for line in objects:
                sha, kind, _size = line.split()
                if kind == "blob" and hashlib.sha256(_git(dest, "cat-file", "blob", sha, binary=True)).hexdigest() in copied:
                    hits.append(sha)
        if hits:
            problems.append(f"{len(hits)} object(s) match the copied-model inventory")
        adapted = [p for p in _git(dest, "ls-tree", "-r", "--name-only", "HEAD", ADAPTED).splitlines()
                   if p != f"{ADAPTED}/.gitkeep"]
        if adapted:
            problems.append(f"files under {ADAPTED}: {adapted}")
    except SnapshotError as exc:
        problems.append(str(exc))
    return {"ok": not problems, "problems": problems}


def build_snapshot(source, dest, *, message, author_name, author_email, date=None) -> dict:
    source, dest = Path(source), Path(dest)
    if not author_name or not author_email:
        raise SnapshotError("an author name and email are required; the owner chooses the public identity")
    if _git(source, "status", "--porcelain"):
        raise SnapshotError("the source checkout must be clean (no modified or untracked files)")
    if dest.exists() and any(dest.iterdir()):
        raise SnapshotError(f"destination {dest} is not empty")
    created = not dest.exists()
    dest.mkdir(parents=True, exist_ok=True)
    try:
        archive = _git(source, "archive", "HEAD", binary=True)
        with tempfile.TemporaryDirectory() as scratch:
            tar = Path(scratch) / "tree.tar"
            tar.write_bytes(archive)
            subprocess.run(["tar", "-xf", str(tar), "-C", str(dest)], check=True)
        _git(dest, "init", "-q", "-b", "main")
        _git(dest, "add", "-A", "-f")  # -f keeps tracked files that .gitignore matches
        identity = {"GIT_AUTHOR_NAME": author_name, "GIT_AUTHOR_EMAIL": author_email,
                    "GIT_COMMITTER_NAME": author_name, "GIT_COMMITTER_EMAIL": author_email}
        if date:
            identity.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        _git(dest, "commit", "-q", "-m", message, env=identity)
        report = verify_snapshot(source, dest)
        if not report["ok"]:
            raise SnapshotError("snapshot verification failed: " + "; ".join(report["problems"]))
    except BaseException:
        if created:
            shutil.rmtree(dest, ignore_errors=True)
        else:
            for item in dest.iterdir():
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        raise
    return {"commit": _git(dest, "rev-parse", "HEAD"), "tree": _git(dest, "rev-parse", "HEAD^{tree}"), "dest": str(dest)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    verify = commands.add_parser("verify")
    for command in (build, verify):
        command.add_argument("--source", default=".")
        command.add_argument("--dest", required=True)
    build.add_argument("--message", required=True)
    build.add_argument("--author-name", required=True)
    build.add_argument("--author-email", required=True)
    build.add_argument("--date")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            result = build_snapshot(args.source, args.dest, message=args.message, author_name=args.author_name,
                                    author_email=args.author_email, date=args.date)
        else:
            result = verify_snapshot(args.source, args.dest)
    except SnapshotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
