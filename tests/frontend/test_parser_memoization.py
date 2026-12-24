# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The LALR parser is built once per start rule per process; results are unchanged."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from amsforge.frontend import parser as frontend_parser

SOURCE = "module m; parameter integer gain=1; analog begin I(out)<+ gain; end endmodule"
BROKEN = "module m; analog begin I(out)<+ ; end endmodule"


@pytest.fixture
def builds(monkeypatch):
    """Count Lark constructions with an empty memo, restoring the real memo afterwards."""
    calls = []
    real = frontend_parser.Lark

    def counting(*args, **kwargs):
        calls.append(kwargs.get("start"))
        return real(*args, **kwargs)

    monkeypatch.setattr(frontend_parser, "Lark", counting)
    # These tests cover memoizing a constructed parser, so force the build path; loading the
    # shipped tables is covered in test_parser_tables.py.
    monkeypatch.setattr(frontend_parser, "_load_tables", lambda start, grammar: None)
    monkeypatch.setattr(frontend_parser, "_PARSERS", {})
    return calls


def test_parser_is_built_once_per_start_rule(builds):
    frontend_parser._parse_syntax(SOURCE, "a.vams", "start")
    frontend_parser._parse_syntax(SOURCE, "b.vams", "start")
    assert builds == ["start"]
    frontend_parser._parse_syntax(SOURCE, "c.vams", "compilation_unit")
    frontend_parser._parse_syntax(SOURCE, "d.vams", "compilation_unit")
    assert builds == ["start", "compilation_unit"]


def test_concurrent_first_use_builds_once(builds):
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda i: frontend_parser._parse_syntax(SOURCE, f"t{i}.vams", "start"), range(16)))
    assert builds == ["start"]
    assert all(r.module is not None and not r.diagnostics for r in results)


def test_cached_parser_gives_identical_results_after_a_syntax_error(builds):
    first = frontend_parser._parse_syntax(SOURCE, "ok.vams", "start")
    bad_one = frontend_parser._parse_syntax(BROKEN, "bad.vams", "start")
    bad_two = frontend_parser._parse_syntax(BROKEN, "bad.vams", "start")
    again = frontend_parser._parse_syntax(SOURCE, "ok.vams", "start")
    assert bad_one.module is None and bad_one.diagnostics
    assert bad_one == bad_two
    assert first == again
    assert builds == ["start"]


def test_memoized_results_equal_freshly_built_parser_results(monkeypatch):
    corpus = sorted((Path(__file__).parent / "corpus").glob("*.vams"))
    assert corpus, "frontend corpus is missing"
    monkeypatch.setattr(frontend_parser, "_load_tables", lambda start, grammar: None)
    monkeypatch.setattr(frontend_parser, "_PARSERS", {})
    shared = [frontend_parser._parse_syntax(p.read_text(), str(p), "start") for p in corpus]
    fresh = []
    for p in corpus:
        monkeypatch.setattr(frontend_parser, "_PARSERS", {})
        fresh.append(frontend_parser._parse_syntax(p.read_text(), str(p), "start"))
    assert shared == fresh
