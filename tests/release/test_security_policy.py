# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_security_policy_names_an_active_private_route():
    text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "https://github.com/Nexplico-Ltd/AMSForge/security/advisories/new" in text
    assert "## Supported versions" in text
    for stale in ("not yet been enabled", "placeholder", "is blocked"):
        assert stale not in text
