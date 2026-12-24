# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Repeated locked-runtime probes characterize failures without accepting mappings."""
import hashlib
import json
import subprocess

import pytest

from amsforge.backends.ngspice.native_capability import digital_rows, qualified_mappings
from amsforge.backends.ngspice.native_evidence import parse_capability
from tests.integration.native_xspice_containers import LIBRARY, ROOT, image_id, invocation, selected_image


@pytest.mark.parametrize('launcher', ['docker', 'podman'])
def test_container_native_capability_reruns(launcher, tmp_path):
    image = selected_image(launcher)
    artifacts = tmp_path / launcher
    artifacts.mkdir()
    # Verify the image's minimal native toolchain independently of the mounted code.
    verify = invocation(launcher, image, artifacts, ['/opt/amsforge/toolchain.py',
        'verify-record', '--root', '/opt/amsforge', '--lock', '/opt/amsforge/toolchain.lock.json',
        '--record', '/opt/amsforge/toolchain-record.json'])
    assert verify.returncode == 0, verify.stdout + verify.stderr
    signatures = []
    for number in (1, 2):
        result = invocation(launcher, image, artifacts, ['tests/backend/native_capability_probe.py',
            '--library', LIBRARY, '--output-dir', f'/artifacts/probe-{number}'])
        assert result.returncode == 0, result.stdout + result.stderr
        bundle = artifacts / f'probe-{number}'
        saved = parse_capability((bundle / 'capability.json').read_bytes())
        probes = {probe.name: probe for probe in saved.probes}
        for probe in saved.probes:
            for name, digest in probe.artifact_hashes:
                assert (bundle / name).is_file()
                assert hashlib.sha256((bundle / name).read_bytes()).hexdigest() == digest
        assert all(probes[name].status == 'pass' for name in
                   ('adc_available', 'dac_available', 'dff_available'))
        assert probes['adc_equal'].status == 'fail'
        assert digital_rows((bundle / 'adc_equal.log').read_text()) == ((0., '0'),)
        assert probes['adc_high_history'].status == 'fail'
        assert probes['adc_unknown_window'].status == 'fail'
        assert probes['dac_negative'].status == 'pass'
        observed = json.loads((bundle / 'adc_equal.json').read_bytes())
        assert any(row['time'] == 0.0 and row['value'] == '0s' for row in observed['native_event_history'])
        assert all(set(row) == {'dcop', 'time', 'value'} for row in observed['native_event_history'])
        assert observed['event_api_symbols']['ngSpice_Init_Evt'] is True
        assert observed['event_api_symbols']['ngSpice_Raw_Evt'] is False
        assert 'native-double-node-history' in saved.observation_fields
        assert not qualified_mappings(saved)
        signatures.append((saved.identity, tuple((p.name, p.status, p.obligations, p.reasons) for p in saved.probes),
                           observed['event_api_symbols'], observed['native_event_history']))
    assert signatures[0] == signatures[1]
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip()
    source_hashes = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in sorted((ROOT / 'src/amsforge/backends/ngspice').glob('native_*.py'))}
    metadata = {'launcher': launcher, 'image': image, 'image_id': image_id(launcher, image),
        'source_revision': revision, 'source_dirty': bool(dirty), 'source_hashes': source_hashes,
        'qualification': 'no native mappings qualified'}
    (artifacts / 'acceptance.json').write_text(json.dumps(metadata, sort_keys=True, indent=2) + '\n')
