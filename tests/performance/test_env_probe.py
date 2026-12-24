# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Record-only host environment probe."""
import json

from scripts.performance import env_probe

PRESSURE = 'some avg10=1.50 avg60=0.75 avg300=0.25 total=12345\nfull avg10=0.50 avg60=0.25 avg300=0.10 total=678\n'
DISKSTATS = ('   8  32 sdc 100 1 2000 30 50 2 4000 60 0 90 100 4 0 80 0 7 11\n'
             '   8  35 sdc3 90 1 1800 27 45 2 3600 54 0 81 90 4 0 72 0 6 10\n')


def test_parse_pressure_reads_some_and_full():
    parsed = env_probe.parse_pressure(PRESSURE)
    assert parsed['some'] == dict(avg10=1.5, avg60=0.75, avg300=0.25, total=12345)
    assert parsed['full']['total'] == 678


def test_parse_diskstats_returns_named_fields_or_none():
    row = env_probe.parse_diskstats(DISKSTATS, 'sdc3')
    assert (row['reads_completed'], row['writes_completed'], row['io_in_progress']) == (90, 45, 0)
    assert (row['flush_requests_completed'], row['flush_ms']) == (6, 10)
    assert env_probe.parse_diskstats(DISKSTATS, 'sdd') is None


def fake_proc(root, *, pressure=True):
    (root/'pressure').mkdir(parents=True)
    if pressure:
        for name in ('io', 'cpu'):
            (root/'pressure'/name).write_text(PRESSURE)
    (root/'diskstats').write_text(DISKSTATS)
    (root/'loadavg').write_text('0.50 0.40 0.30 1/200 999\n')
    return root


def test_snapshot_samples_fsync_and_cleans_up(tmp_path):
    mount = tmp_path/'mount'; mount.mkdir()
    data = env_probe.snapshot(mount, device='sdc3', proc=fake_proc(tmp_path/'proc'), fsync_samples=3)
    assert len(data['fsync_ms']) == 3 and all(v >= 0 for v in data['fsync_ms'])
    assert list(mount.iterdir()) == []
    assert data['pressure']['io']['some']['avg10'] == 1.5 and data['loadavg'] == [0.5, 0.4, 0.3]
    assert data['diskstats']['writes_completed'] == 45


def test_snapshot_marks_missing_pressure_unavailable(tmp_path):
    mount = tmp_path/'mount'; mount.mkdir()
    data = env_probe.snapshot(mount, device='sdc3', proc=fake_proc(tmp_path/'proc', pressure=False), fsync_samples=1)
    assert data['pressure']['io']['available'] is False and data['pressure']['io']['reason']


def test_snapshot_marks_missing_device_unavailable(tmp_path):
    mount = tmp_path/'mount'; mount.mkdir()
    data = env_probe.snapshot(mount, device='nvme9', proc=fake_proc(tmp_path/'proc'), fsync_samples=1)
    assert data['diskstats']['available'] is False


def test_cli_writes_exclusively(tmp_path):
    mount = tmp_path/'mount'; mount.mkdir()
    output = tmp_path/'probe.json'
    argv = ['--mount', str(mount), '--device', 'sdc3', '--output', str(output), '--proc', str(fake_proc(tmp_path/'proc')), '--fsync-samples', '1']
    assert env_probe.main(argv) == 0 and json.loads(output.read_text())['loadavg'] == [0.5, 0.4, 0.3]
    assert env_probe.main(argv) == 2
