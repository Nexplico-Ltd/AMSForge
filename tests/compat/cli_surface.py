# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Black-box capture of the stable CLI surface from `--help` output."""
import contextlib
import io
import re

from amsforge.cli import main

STABLE_COMMANDS = ("analyze", "compile", "simulate", "check", "skill list", "skill install")
# Options of the pure-analog loop. Mixed-signal, project and cosim options of the same commands
# (--project, --bridges, --event-engine, ...) are provisional and deliberately not frozen.
STABLE_OPTIONS = {
    "analyze": {"--format"},
    "compile": {"--emit-ir", "--backend", "--output-dir", "--format"},
    "simulate": {"--testbench", "--output-dir", "--format"},
    "check": {"--run", "--spec", "--expect-spec-sha256", "--output", "--format"},
    "skill list": set(),
    "skill install": {"--dest", "--name"},
}
_OPTION = re.compile(r"(--[a-z0-9-]+)(?:\s+(\{[^}]*\}))?")


def capture_surface() -> dict:
    surface = {}
    for command in STABLE_COMMANDS:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main([*command.split(), "--help"]) == 0
        usage = re.split(r"\n\s*\n", out.getvalue().strip(), maxsplit=1)[0]
        usage = " ".join(usage.split())
        options = {}
        for name, choices in _OPTION.findall(usage):
            if name in STABLE_OPTIONS[command]:
                options[name] = sorted(choices.strip("{}").split(",")) if choices else []
        surface[command] = dict(sorted(options.items()))
    return surface


def diff_surface(snapshot: dict, current: dict) -> list:
    problems = []
    for command, options in snapshot.items():
        if command not in current:
            problems.append(f"{command}: command removed")
            continue
        for name, choices in options.items():
            if name not in current[command]:
                problems.append(f"{command}: removed option {name}")
                continue
            for choice in choices:
                if choice not in current[command][name]:
                    problems.append(f"{command}: {name} lost choice {choice}")
    for command, options in current.items():
        for name, choices in options.items():
            known = snapshot.get(command, {}).get(name)
            if known is None:
                problems.append(f"{command}: added option {name} (update the snapshot and document a minor change)")
            else:
                for choice in choices:
                    if choice not in known:
                        problems.append(f"{command}: {name} gained choice {choice} (update the snapshot)")
    return problems
