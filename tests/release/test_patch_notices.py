# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Every downstream patch must have its terms stated in a tracked notice."""
import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
NOTICES = {"docker/toolchain": "docker/openvaf/NOTICE.md", "docker/ngspice": "docker/ngspice/NOTICE.md"}


@pytest.mark.parametrize("patches, notice", NOTICES.items())
def test_every_patch_is_named_in_its_notice(patches, notice):
    names = sorted(path.name for path in (ROOT / patches).glob("*.patch"))
    text = (ROOT / notice).read_text(encoding="utf-8")
    assert names
    assert [name for name in names if f"`{name}`" not in text] == []


def test_openvaf_patches_carry_the_upstream_license():
    # The hash of the LICENSE file in the pinned OpenVAF source.
    copying = (ROOT / "docker/openvaf/COPYING").read_bytes()
    assert hashlib.sha256(copying).hexdigest() == "0a6210390a8ad42c031d42c911faf9495873b1dead64fe0edd350d99587850ce"
    assert "GPL-3.0" in (ROOT / "docker/openvaf/NOTICE.md").read_text(encoding="utf-8")
    assert "docker/openvaf/NOTICE.md" in (ROOT / "README.md").read_text(encoding="utf-8")
