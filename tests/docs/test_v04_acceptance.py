# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Keep final MVP claims traceable to the complete PRD acceptance contract."""
from pathlib import Path
import re

ROOT = Path(__file__).parents[2]


def test_final_mvp_record_covers_all_criteria_and_resolvable_evidence():
    record = ROOT / 'docs/acceptance/v04-mvp.md'
    text = record.read_text()
    numbers = re.findall(r'^\| (\d+) \|', text, flags=re.MULTILINE)
    assert numbers == [str(n) for n in range(1, 11)]
    for target in re.findall(r'\]\(([^)]+)\)', text):
        assert not target.startswith(('http:', 'https:'))
        assert (record.parent / target.split('#')[0]).is_file(), target
    assert '4096 UI' in text and 'M4.1' in text
    assert 'requirements.lock' in text
    assert 'PRD Section 8' in text
