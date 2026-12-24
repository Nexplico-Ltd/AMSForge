# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Generate and verify the shipped Lark LALR parser tables.

``Lark.save()`` output is not byte-reproducible: Lark numbers tokens, states and rule
references in set-iteration order. The tables themselves are a deterministic automaton, so
equivalence is checked on a canonical form (tokens by name, states breadth-first from the
start state with edges sorted by token name, reduce actions keyed by resolved rule content,
plus the resolved lexer configuration, rules and options), never on bytes.

Regenerate after any change to ``grammar.lark`` or a Lark upgrade::

    python -m scripts.parser_tables          # rewrite the blobs and metadata
    python -m scripts.parser_tables --check  # report stale tables, write nothing
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import io
import json
from pathlib import Path
import pickle
import sys

import lark
from lark import Lark

FORMAT = 1
STARTS = ("compilation_unit", "start")
FRONTEND = Path(__file__).resolve().parents[1] / "src" / "amsforge" / "frontend"
METADATA_NAME = "parser-tables.json"
REGENERATE = "python -m scripts.parser_tables"


def blob_name(start: str) -> str:
    return f"parser-tables-{start}.bin"


def build_blob(start: str, grammar: str) -> bytes:
    """Build the parser exactly as ``amsforge.frontend.parser`` does and return ``Lark.save()`` bytes."""
    stream = io.BytesIO()
    Lark(grammar, parser="lalr", propagate_positions=True, start=start).save(stream)
    return stream.getvalue()


def _resolve(value, memo, seen=()):
    if isinstance(value, dict):
        if set(value) == {"@"}:
            index = value["@"]
            if index in seen:
                return {"cycle": True}
            return _resolve(memo[index], memo, seen + (index,))
        return {key: _resolve(item, memo, seen) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_resolve(item, memo, seen) for item in value]
    return value


def canonical_sha256(blob: bytes) -> str:
    """Hash the numbering-independent content of a ``Lark.save()`` blob."""
    saved = pickle.loads(blob)
    memo, data = saved["memo"], saved["data"]
    inner = data["parser"]["parser"]
    names, states = inner["tokens"], inner["states"]
    rules: dict = {}

    def rule_key(reference):
        if reference not in rules:
            rules[reference] = json.dumps(_resolve({"@": reference}, memo), sort_keys=True, default=str)
        return rules[reference]

    order, queue = {}, deque()
    for name in sorted(inner["start_states"]):
        state = inner["start_states"][name]
        order[state] = len(order)
        queue.append(state)
    rows = []
    while queue:
        state = queue.popleft()
        row = []
        for token in sorted(states[state], key=lambda item: names[item]):
            action, argument = states[state][token]
            if action == 0:
                if argument not in order:
                    order[argument] = len(order)
                    queue.append(argument)
                row.append((names[token], "shift", order[argument]))
            else:
                reference = argument["@"] if isinstance(argument, dict) else argument
                row.append((names[token], "reduce", rule_key(reference)))
        rows.append(row)
    if len(order) != len(states):
        raise ValueError("parser tables contain states unreachable from the start states")
    form = {
        "tokens": sorted(names.values()), "rows": rows, "start": sorted(inner["start_states"]),
        "end": {name: order[state] for name, state in sorted(inner["end_states"].items())},
        "rules": _resolve(data["rules"], memo), "options": _resolve(data["options"], memo),
        "lexer_conf": _resolve(data["parser"]["lexer_conf"], memo),
        "parser_conf": _resolve(data["parser"]["parser_conf"], memo),
    }
    return hashlib.sha256(json.dumps(form, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def generate(directory: Path = FRONTEND, grammar_path: Path | None = None) -> dict:
    directory = Path(directory)
    grammar_text = (grammar_path or FRONTEND / "grammar.lark").read_text(encoding="utf-8")
    tables = {}
    for start in STARTS:
        blob = build_blob(start, grammar_text)
        (directory / blob_name(start)).write_bytes(blob)
        tables[start] = {"file": blob_name(start), "sha256": _sha256(blob), "canonical_sha256": canonical_sha256(blob)}
    metadata = {"format": FORMAT, "lark_version": lark.__version__,
                "grammar_sha256": _sha256(grammar_text.encode("utf-8")), "tables": tables}
    (directory / METADATA_NAME).write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metadata


def check(directory: Path = FRONTEND, grammar_path: Path | None = None) -> list[str]:
    """Return the problems that make the shipped tables stale or damaged; empty means fresh."""
    directory = Path(directory)
    grammar_text = (grammar_path or FRONTEND / "grammar.lark").read_text(encoding="utf-8")
    try:
        metadata = json.loads((directory / METADATA_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"{METADATA_NAME} is missing or unreadable: {exc}"]
    problems = []
    if metadata.get("format") != FORMAT:
        problems.append(f"{METADATA_NAME} has unsupported format {metadata.get('format')!r}")
    if metadata.get("lark_version") != lark.__version__:
        problems.append(f"tables were generated with Lark {metadata.get('lark_version')}, installed is {lark.__version__}")
    if metadata.get("grammar_sha256") != _sha256(grammar_text.encode("utf-8")):
        problems.append("grammar.lark changed since the tables were generated")
    tables = metadata.get("tables", {})
    if set(tables) != set(STARTS):
        problems.append(f"{METADATA_NAME} must describe exactly {sorted(STARTS)}")
    for start in STARTS:
        entry = tables.get(start)
        if entry is None:
            continue
        try:
            blob = (directory / entry["file"]).read_bytes()
        except (OSError, KeyError) as exc:
            problems.append(f"{blob_name(start)} is missing or unreadable: {exc}")
            continue
        if _sha256(blob) != entry.get("sha256"):
            problems.append(f"{entry['file']} does not match its recorded SHA-256")
            continue
        if canonical_sha256(blob) != entry.get("canonical_sha256"):
            problems.append(f"{entry['file']} does not match its recorded canonical hash")
        if canonical_sha256(build_blob(start, grammar_text)) != entry.get("canonical_sha256"):
            problems.append(f"{entry['file']} is stale: a fresh build of grammar.lark is not equivalent")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or verify the shipped Lark parser tables.")
    parser.add_argument("--check", action="store_true", help="report stale tables and write nothing")
    parser.add_argument("directory", nargs="?", type=Path, default=FRONTEND)
    arguments = parser.parse_args(argv)
    if arguments.check:
        problems = check(arguments.directory)
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            print(f"Regenerate with: {REGENERATE}", file=sys.stderr)
        return 1 if problems else 0
    metadata = generate(arguments.directory)
    print(f"wrote {len(metadata['tables'])} tables for Lark {metadata['lark_version']} to {arguments.directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
