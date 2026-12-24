# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Write a new frozen fixture: python3 -m tests.compat.generate FORMAT VERSION.

Refuses to overwrite an existing fixture. Frozen fixtures are never edited; a new version gets a
new directory, and changing or deleting one needs an ADR.
"""
import sys

from tests.compat.fixtures import FIXTURES, write_sums
from tests.compat.producers import INPUT_FORMATS, INPUTS, build_input_fixture, produce


def generate(fmt: str, version: str) -> None:
    target = FIXTURES / fmt / version
    if target.exists():
        raise SystemExit(f"{target} already exists; frozen fixtures are never overwritten")
    if (fmt, version) in INPUT_FORMATS:
        inputs, outputs = {}, build_input_fixture(fmt, version)
    else:
        inputs = INPUTS[(fmt, version)]
        outputs = produce(fmt, version, inputs)
    target.mkdir(parents=True)
    for name, content in {**inputs, **outputs}.items():
        (target / name).write_bytes(content)
    write_sums(target)


if __name__ == "__main__":
    generate(sys.argv[1], sys.argv[2])
