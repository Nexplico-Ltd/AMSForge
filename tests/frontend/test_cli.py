# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.cli import main
import json
from pathlib import Path


CORPUS = Path(__file__).parent / "corpus"


def test_help_returns_zero(capsys):
    assert main(["--help"]) == 0
    assert "analyze" in capsys.readouterr().out


def test_analyze_requires_a_source_path(capsys):
    assert main(["analyze"]) != 0
    assert "source" in capsys.readouterr().err.lower()


def test_cli_supported_json_returns_zero(capsys):
    code = main(["analyze", str(CORPUS / "supported_basic.vams"), "--format", "json"])
    captured = capsys.readouterr()

    assert code == 0
    payload = json.loads(captured.out)
    assert payload["status"] == "supported"
    assert captured.err == ""


def test_cli_initial_event_json_returns_zero(capsys):
    code = main(["analyze", str(CORPUS / "deferred_initial.vams"), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["status"] == "supported"


def test_cli_unsupported_returns_nonzero(capsys):
    code = main(["analyze", str(CORPUS / "unsupported_laplace.vams"), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)

    assert code != 0
    assert payload["status"] == "error"


def test_cli_missing_source_uses_stderr_and_nonzero(capsys, tmp_path):
    code = main(["analyze", str(tmp_path / "missing.vams"), "--format", "json"])
    captured = capsys.readouterr()

    assert code != 0
    assert captured.out == ""
    assert captured.err


def test_cli_text_format_is_the_default(capsys):
    code = main(["analyze", str(CORPUS / "supported_basic.vams")])
    captured = capsys.readouterr()

    assert code == 0
    assert captured.out.startswith("Status: supported\n")
    assert captured.err == ""


def test_cli_invalid_source_returns_error_report(capsys):
    code = main(["analyze", str(CORPUS / "invalid_syntax.vams"), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)

    assert code != 0
    assert payload["status"] == "error"
    assert payload["diagnostics"]


def test_cli_unary_identifier_reports_unsupported_noise_without_crashing(tmp_path, capsys):
    source = tmp_path / "cp.vams"
    source.write_text(
        'module cp; electrical out; parameter real icp=1; '
        'analog begin I(out)<+ -icp + white_noise(1, "cp_th"); end endmodule',
        encoding="utf-8",
    )

    code = main(["analyze", str(source), "--format", "json"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert code != 0
    assert captured.err == ""
    assert payload["status"] == "error"
    assert any(item["code"] == "AF3003" for item in payload["diagnostics"])
