# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Shipped LALR parser tables: canonical form, generator, loader and staleness guards."""
import hashlib
import json
import os
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

import lark
import pytest

from scripts import parser_tables

GRAMMAR_PATH = Path(__file__).parents[2] / "src/amsforge/frontend/grammar.lark"
REPO = Path(__file__).parents[2]


def grammar_text() -> str:
    return GRAMMAR_PATH.read_text(encoding="utf-8")


def test_canonical_hash_is_identical_across_builds_and_processes():
    first = parser_tables.canonical_sha256(parser_tables.build_blob("compilation_unit", grammar_text()))
    second = parser_tables.canonical_sha256(parser_tables.build_blob("compilation_unit", grammar_text()))
    assert first == second
    code = ("from scripts import parser_tables as t; from pathlib import Path; "
            f"g=Path({str(GRAMMAR_PATH)!r}).read_text(encoding='utf-8'); "
            "print(t.canonical_sha256(t.build_blob('compilation_unit', g)))")
    for seed in ("0", "7"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": f"{REPO}:{REPO / 'src'}"}
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
        assert result.stdout.strip().splitlines()[-1] == first


def test_canonical_hash_changes_when_the_grammar_changes():
    base = parser_tables.canonical_sha256(parser_tables.build_blob("compilation_unit", grammar_text()))
    # Lark drops unreachable rules, so the change must alter the language a start rule accepts.
    changed = grammar_text().replace("compilation_unit: module+", 'compilation_unit: module+ | "probe_token"', 1)
    assert changed != grammar_text()
    assert parser_tables.canonical_sha256(parser_tables.build_blob("compilation_unit", changed)) != base


def test_generate_then_check_is_clean(tmp_path):
    metadata = parser_tables.generate(tmp_path)
    assert metadata["format"] == 1 and metadata["lark_version"] == lark.__version__
    assert metadata["grammar_sha256"] == hashlib.sha256(grammar_text().encode("utf-8")).hexdigest()
    assert set(metadata["tables"]) == {"compilation_unit", "start"}
    assert parser_tables.check(tmp_path) == []
    assert json.loads((tmp_path / "parser-tables.json").read_text(encoding="utf-8")) == metadata


def test_check_reports_a_corrupt_blob_and_a_stale_grammar_hash(tmp_path):
    parser_tables.generate(tmp_path)
    blob = tmp_path / "parser-tables-start.bin"
    data = bytearray(blob.read_bytes())
    data[len(data) // 2] ^= 0xFF
    blob.write_bytes(bytes(data))
    assert any("parser-tables-start.bin" in problem for problem in parser_tables.check(tmp_path))
    parser_tables.generate(tmp_path)
    metadata_path = tmp_path / "parser-tables.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["grammar_sha256"] = "0" * 64
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    assert any("grammar" in problem for problem in parser_tables.check(tmp_path))


# ---- shipped tables: staleness, loader, fallback -------------------------------------

import shutil
import threading
from concurrent.futures import ThreadPoolExecutor

from lark import Lark

import amsforge.frontend.parser as frontend_parser

FRONTEND_DIR = REPO / "src/amsforge/frontend"
SOURCE = (REPO / "tests/frontend/corpus/deferred_initial.vams").read_text(encoding="utf-8")


def test_staleness_the_shipped_tables_match_the_grammar():
    problems = parser_tables.check(FRONTEND_DIR)
    assert problems == [], ("shipped parser tables are stale or damaged: " + "; ".join(problems)
                            + f". Regenerate with: {parser_tables.REGENERATE}")


@pytest.fixture
def loads(monkeypatch):
    """Empty parser memo; record every Lark.load call and every Lark construction."""
    loaded, built = [], []
    real_load, real_init = Lark.load.__func__, Lark.__init__

    def counting_load(cls, f, *args, **kwargs):
        loaded.append(len(f.getvalue()) if hasattr(f, "getvalue") else None)
        return real_load(cls, f, *args, **kwargs)

    def counting_init(self, *args, **kwargs):
        built.append(kwargs.get("start"))
        return real_init(self, *args, **kwargs)

    monkeypatch.setattr(Lark, "load", classmethod(counting_load))
    monkeypatch.setattr(Lark, "__init__", counting_init)
    monkeypatch.setattr(frontend_parser, "_PARSERS", {})
    return loaded, built


def test_loaded_parser_is_used_when_the_metadata_matches(loads):
    loaded, built = loads
    parser = frontend_parser._parser("compilation_unit")
    assert len(loaded) == 1 and built == []
    assert frontend_parser._parser("compilation_unit") is parser
    assert len(loaded) == 1


def test_concurrent_first_calls_load_once(loads):
    loaded, built = loads
    with ThreadPoolExecutor(max_workers=8) as pool:
        parsers = list(pool.map(lambda _: frontend_parser._parser("start"), range(16)))
    assert len(loaded) == 1 and built == []
    assert all(parser is parsers[0] for parser in parsers)


def _sources():
    patterns = ("*.va", "*.vams", "*.v")
    paths = sorted({path for pattern in patterns for path in (REPO / "tests").rglob(pattern)})
    return [path for path in paths if ".nix-state" not in path.parts]


def test_loaded_and_built_parsers_agree_on_real_sources():
    grammar = grammar_text()
    built = Lark(grammar, parser="lalr", propagate_positions=True, start="compilation_unit")
    loaded = frontend_parser._load_tables("compilation_unit", grammar)
    assert loaded is not None
    paths = _sources()
    assert len(paths) >= 15

    def verdict(parser, text):
        # Lark's error *text* lists expected tokens in set order, which differs between any two
        # processes; AMSForge diagnostics never use it. Compare everything they do use, plus the
        # expected-token sets themselves.
        try:
            return ("tree", parser.parse(text))
        except Exception as exc:
            token = getattr(exc, "token", None)
            sets = tuple(frozenset(getattr(exc, name, None) or ()) for name in ("expected", "accepts", "allowed"))
            return ("error", type(exc).__name__, getattr(exc, "line", None), getattr(exc, "column", None),
                    getattr(exc, "pos_in_stream", None), (token.type, str(token)) if token is not None else None, sets)

    checked = 0
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        cuts = {len(text) * fraction // 8 for fraction in range(1, 8)}  # truncations exercise error paths
        for candidate in [text, *(text[:cut] for cut in sorted(cuts))]:
            assert verdict(loaded, candidate) == verdict(built, candidate), path
            checked += 1
    assert checked >= 100


@pytest.fixture
def package_copy(tmp_path, monkeypatch):
    """A copy of the frontend data files that tests may damage, served through ``files``."""
    for name in ("grammar.lark", "parser-tables.json", *(parser_tables.blob_name(s) for s in parser_tables.STARTS)):
        shutil.copy(FRONTEND_DIR / name, tmp_path / name)
    monkeypatch.setattr(frontend_parser, "files", lambda package: tmp_path)
    return tmp_path


def _edit_metadata(directory, **changes):
    path = directory / "parser-tables.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    metadata.update(changes)
    path.write_text(json.dumps(metadata), encoding="utf-8")


def _damage_blob(directory):
    blob = directory / parser_tables.blob_name("start")
    data = bytearray(blob.read_bytes())
    data[len(data) // 2] ^= 0xFF
    blob.write_bytes(bytes(data))


def _truncate_blob(directory):
    blob = directory / parser_tables.blob_name("start")
    blob.write_bytes(blob.read_bytes()[:1000])


def _remove_blob(directory):
    (directory / parser_tables.blob_name("start")).unlink()


def _break_json(directory):
    (directory / "parser-tables.json").write_text("{not json", encoding="utf-8")


def _remove_metadata(directory):
    (directory / "parser-tables.json").unlink()


@pytest.mark.parametrize("damage", (
    lambda d: _edit_metadata(d, grammar_sha256="0" * 64),
    lambda d: _edit_metadata(d, lark_version="0.0.0"),
    lambda d: _edit_metadata(d, format=2),
    _damage_blob, _truncate_blob, _remove_blob, _break_json, _remove_metadata,
), ids=("grammar-hash", "lark-version", "format", "altered-blob", "truncated-blob", "missing-blob",
        "malformed-json", "missing-metadata"))
def test_fallback_builds_a_working_parser_and_never_loads_a_bad_blob(package_copy, loads, damage):
    loaded, built = loads
    damage(package_copy)
    parser = frontend_parser._parser("start")
    assert loaded == [] and built == ["start"]
    assert frontend_parser._parse_syntax(SOURCE, "a.vams", "start").module is not None
    assert parser is frontend_parser._parser("start")


def test_an_unmodified_package_copy_still_loads(package_copy, loads):
    loaded, built = loads
    frontend_parser._parser("start")
    assert len(loaded) == 1 and built == []
