# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

import pytest

from amsforge.backends.ngspice import compile as backend_compile
from amsforge.backends.ngspice.compile import (
    render_backend_source,
    render_backend_source_text,
)
from amsforge.backends.ngspice.lower import BackendLoweringError
from amsforge.cli import main


def test_render_backend_source_matches_cli_compile(tmp_path):
    source = tmp_path / "gain.vams"
    source.write_text(
        "module gain(a,b); input a; output b; electrical a,b; "
        "analog begin V(b)<+2*V(a); end endmodule",
        encoding="utf-8",
    )

    va, cir = render_backend_source(source)
    output = tmp_path / "out"
    assert main(
        ["compile", str(source), "--backend", "ngspice", "--output-dir", str(output)]
    ) == 0
    assert (output / "model.va").read_text(encoding="utf-8") == va
    assert (output / "model.cir").read_text(encoding="utf-8") == cir


def test_render_backend_source_text_preserves_original_path_in_spans(monkeypatch):
    source_path = Path("/workspace/input/model.vams")

    def reject_backend(module):
        raise BackendLoweringError("expected test failure", module.span)

    monkeypatch.setattr(backend_compile, "lower_ngspice", reject_backend)

    with pytest.raises(BackendLoweringError) as error:
        render_backend_source_text(
            "module m; electrical a; endmodule", source_path
        )

    assert error.value.span.path == str(source_path)
    assert error.value.span.start.line == 1
