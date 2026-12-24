# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import os

import pytest

from amsforge.spec_check.errors import CheckError
from amsforge.spec_check.files import read_regular_file
from amsforge.spec_check.trace import parse_reference_csv, parse_trace


def code_of(call, *args, **kwargs):
    with pytest.raises(CheckError) as info:
        call(*args, **kwargs)
    return info.value


def test_parse_trace_reads_names_times_and_columns():
    trace = parse_trace(b"time v(in) v(out)\n0 0 0\n1e-9 1 2\n")
    assert trace.names == ("v(in)", "v(out)")
    assert trace.times == (0.0, 1e-9)
    assert trace.signal("v(out)") == (0.0, 2.0)


@pytest.mark.parametrize("content", [
    b"v(in) v(out)\n1 2\n3 4\n",
    b"short\n",
    b"time v(in) v(out)\n0 0 0\n1 1\n",
    b"time v(in)\n0 nan\n1 1\n",
    b"time v(in)\n0 inf\n1 1\n",
    b"time v(in)\n1 0\n0 1\n",
    b"time v(in)\n0 0\n",
    b"time v(in)\n\xff\xfe 0\n1 1\n",
])
def test_parse_trace_rejects_non_transient_or_damaged_traces(content):
    assert code_of(parse_trace, content).code == "CHK-TRACE-INVALID"


def test_duplicate_time_column_message_names_the_deck_settings():
    error = code_of(parse_trace, b"time v(in) time v(out)\n0 0 0 0\n1 1 1 1\n")
    assert error.code == "CHK-TRACE-INVALID"
    assert "wr_singlescale" in str(error) and "wr_vecnames" in str(error)


def test_equal_consecutive_times_are_accepted():
    trace = parse_trace(b"time v(a)\n0 0\n1 0\n1 1\n2 1\n")
    assert trace.times == (0.0, 1.0, 1.0, 2.0)


def test_signal_lookup_is_exact_and_lists_available_names():
    trace = parse_trace(b"time v(out)\n0 0\n1 1\n")
    error = code_of(trace.signal, "V(out)")
    assert error.code == "CHK-SIGNAL-UNKNOWN" and "v(out)" in str(error)


def test_duplicate_signal_name_is_ambiguous():
    trace = parse_trace(b"time v(a) v(a)\n0 0 0\n1 1 1\n")
    assert code_of(trace.signal, "v(a)").code == "CHK-SIGNAL-AMBIGUOUS"


def test_reference_csv_accepts_bom_crlf_header_scientific_and_blank_tail():
    content = b"\xef\xbb\xbftime,value\r\n0,0\r\n1e-9,2.5E0\r\n\r\n"
    assert parse_reference_csv(content) == ((0.0, 1e-9), (0.0, 2.5))


def test_reference_csv_accepts_headerless_files():
    assert parse_reference_csv(b"0,1\n2,3\n") == ((0.0, 2.0), (1.0, 3.0))


@pytest.mark.parametrize("content", [
    b"0,0\n2,1\n1,2\n",
    b"0,0\n0,1\n",
    b"0\n1\n",
    b"0,0,0\n1,1,1\n",
    b"0,nan\n1,1\n",
    b"0,0\n",
    b"time,value\n",
    b"a,b\nc,d\n0,1\n1,2\n",
])
def test_reference_csv_rejects_invalid_files(content):
    assert code_of(parse_reference_csv, content).code == "CHK-REF-INVALID"


def test_read_regular_file_reads_a_plain_file(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"abc")
    assert read_regular_file(tmp_path, "a.txt") == b"abc"


def test_read_regular_file_refuses_unsafe_paths(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "f.txt").write_bytes(b"x")
    os.symlink(tmp_path / "real", tmp_path / "link")
    os.symlink(tmp_path / "real" / "f.txt", tmp_path / "flink.txt")
    for relative in ("link/f.txt", "flink.txt", "../x", "/etc/passwd", "real", "missing"):
        assert code_of(read_regular_file, tmp_path, relative).code == "CHK-IO"


def test_read_regular_file_enforces_the_size_limit(tmp_path):
    (tmp_path / "big").write_bytes(b"12345")
    assert code_of(read_regular_file, tmp_path, "big", limit=4).code == "CHK-IO"
