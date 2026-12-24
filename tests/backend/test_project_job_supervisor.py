# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Supervision owns foreground worker lifetime, descendants and deadline."""

import os
from pathlib import Path
import signal
import sys
import time

import pytest

from amsforge.project_job_supervisor import supervise_job


FIXTURE = Path(__file__).parent / 'fixtures/fake_project_worker.py'


def run(tmp_path, mode, seconds=1, reserve=.05):
    stage = tmp_path / 'private'
    stage.mkdir()
    marker = stage / 'marker'
    command = (sys.executable, str(FIXTURE), mode, '{supervisor_fd}', str(marker))
    result = supervise_job(command, stage, time.monotonic() + seconds, reserve)
    return result, marker, stage


def alive(pid):
    try:
        status = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0]
        return status != 'Z'
    except OSError:
        return False


def test_normal_child_exits_and_records_resource_peaks(tmp_path):
    outcome, marker, stage = run(tmp_path, 'normal')
    assert outcome.exit_code == 0
    assert not outcome.deadline_expired
    assert outcome.descendants_reaped
    assert outcome.parent_peak_rss_bytes > 0
    assert outcome.worker_peak_rss_bytes > 0
    assert outcome.combined_peak_rss_bytes >= outcome.parent_peak_rss_bytes
    assert (stage / 'worker.log').read_text() == 'finished\n'
    assert not alive(int(marker.read_text()))


def test_worker_peak_survives_group_scan_missing_short_lived_worker(tmp_path,monkeypatch):
    import amsforge.project_job_supervisor as supervisor
    monkeypatch.setattr(supervisor,'_group_stats',lambda pgid:[])
    outcome,_,_=run(tmp_path,'normal')
    assert outcome.exit_code==0 and not outcome.deadline_expired
    assert outcome.worker_peak_rss_bytes>0


@pytest.mark.parametrize('mode', ['sleep', 'descendant', 'resistant-descendant'])
def test_supervisor_stops_unfinished_worker_and_all_descendants(tmp_path, mode):
    outcome, marker, _ = run(tmp_path, mode, seconds=.25, reserve=.05)
    assert outcome.deadline_expired or mode == 'descendant'
    assert outcome.descendants_reaped
    assert not alive(int(marker.read_text()))
    descendant = marker.with_suffix('.descendant')
    if descendant.exists():
        assert not alive(int(descendant.read_text()))


def test_zero_exit_at_exact_deadline_is_not_publishable(tmp_path):
    outcome, _, _ = run(tmp_path, 'exit-at-deadline', seconds=.06, reserve=0)
    assert outcome.deadline_expired


def test_launch_failure_is_explicit(tmp_path):
    stage = tmp_path / 'private'
    stage.mkdir()
    with pytest.raises(OSError):
        supervise_job(('/does/not/exist', '{supervisor_fd}'), stage,
                      time.monotonic() + 1, .1)


@pytest.mark.parametrize('signum', [signal.SIGINT, signal.SIGTERM])
def test_parent_signal_cancels_and_reaps_worker(tmp_path, signum, monkeypatch):
    import amsforge.project_job_supervisor as supervisor
    original = supervisor._group_stats
    marker = tmp_path / 'private/marker'
    sent = False

    def observe(pgid):
        nonlocal sent
        rows = original(pgid)
        if not sent:
            try:
                ready = int(marker.read_text()) == pgid
            except (OSError, ValueError):
                ready = False
            if ready:
                sent = True
                os.kill(os.getpid(), signum)
        return rows

    monkeypatch.setattr(supervisor, '_group_stats', observe)
    outcome, marker, _ = run(tmp_path, 'sleep', seconds=1)
    assert sent and outcome.cancelled
    assert outcome.descendants_reaped
    assert not alive(int(marker.read_text()))


def test_observation_exception_after_worker_exit_stops_descendant(tmp_path, monkeypatch):
    import amsforge.project_job_supervisor as supervisor
    original = supervisor._group_stats
    failed = False
    def observe(pgid):
        nonlocal failed
        rows = original(pgid)
        if any(row[0] == pgid for row in rows) and marker.with_suffix('.descendant').exists():
            marker.with_suffix('.release').touch()
            until = time.monotonic() + 1
            while supervisor._process_stats(pgid) is not None and time.monotonic() < until:
                time.sleep(.001)
            rows = original(pgid)
        if rows and all(row[0] != pgid for row in rows) and not failed:
            failed = True
            raise OSError('observation failed after worker exit')
        return rows
    monkeypatch.setattr(supervisor, '_group_stats', observe)
    marker = tmp_path / 'private/marker.descendant'
    try:
        with pytest.raises(OSError, match='observation failed'):
            run(tmp_path, 'descendant')
        assert failed
        assert not alive(int(marker.read_text()))
    finally:
        if marker.exists() and alive(int(marker.read_text())):
            os.kill(int(marker.read_text()), signal.SIGKILL)


def test_setup_exception_after_launch_stops_worker(tmp_path, monkeypatch):
    import amsforge.project_job_supervisor as supervisor
    original = supervisor.subprocess.Popen
    launched = []
    def launch(*args, **kwargs):
        child = original(*args, **kwargs)
        launched.append(child)
        return child
    def broken_selector():
        raise OSError('selector setup failed')
    monkeypatch.setattr(supervisor.subprocess, 'Popen', launch)
    monkeypatch.setattr(supervisor.selectors, 'DefaultSelector', broken_selector)
    try:
        with pytest.raises(OSError, match='selector setup failed'):
            run(tmp_path, 'sleep')
        assert launched and not alive(launched[0].pid)
    finally:
        for child in launched:
            if alive(child.pid):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait()


@pytest.mark.parametrize("observation_delay", [0., .1])
def test_cpu_accounting_retains_work_of_finished_descendant(tmp_path, monkeypatch, observation_delay):
    import amsforge.project_job_supervisor as supervisor
    original = supervisor._group_stats
    observations = 0
    def observe(pgid):
        nonlocal observations
        rows = original(pgid)
        if rows:
            observations += 1
            rows = [(row[0], row[1], row[2], row[3],
                     3. if observations == 1 else 4., 123) for row in rows]
            if observations == 1:
                rows.append((-1, 'S', pgid, 0, 8., 456))
            else:
                (tmp_path / 'private/marker.release').touch()
            time.sleep(observation_delay)
        return rows
    monkeypatch.setattr(supervisor, '_group_stats', observe)
    outcome, _, _ = run(tmp_path, 'accounting')
    assert outcome.exit_code == 0 and not outcome.deadline_expired
    assert observations >= 2
    assert outcome.worker_peak_cpu_seconds == 12.
