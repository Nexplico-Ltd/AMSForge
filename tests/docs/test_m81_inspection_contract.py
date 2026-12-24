# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def test_m81_usage_and_separate_qualification_are_documented():
    readme=(ROOT/'README.md').read_text()
    install=(ROOT/'docs/INSTALLATION.md').read_text()
    acceptance=(ROOT/'docs/acceptance/m81-capability-management.md').read_text()
    roadmap=(ROOT/'docs/ROADMAP.md').read_text().split('## v0.8 — ngspice/XSPICE Integration')[1].split('## v0.9')[0]
    assert 'amsforge backend inspect ngspice' in readme and 'amsforge backend inspect ngspice' in install
    assert 'M8.2 closed as a\nmeasured no-go (ADR-041)' in roadmap and 'M8.3 has no qualified candidate' in roadmap
    for text in (install,acceptance): assert 'does not qualify native source mappings' in text
    assert '--probe-timeout' in install and 'Exit 1' in install and 'Exit 2' in install
