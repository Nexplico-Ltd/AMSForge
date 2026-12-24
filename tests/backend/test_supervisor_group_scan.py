# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The supervisor's process-group scan reports the same members as the original full scan."""

import os
import signal
import statistics
import subprocess
import sys
import time

import pytest

import amsforge.project_job_supervisor as supervisor


def reference_group_stats(pgid):
    """Frozen copy of the pre-optimization scan (the oracle; do not edit)."""
    rows = []
    for entry in os.scandir('/proc'):
        if entry.name.isdecimal():
            row = supervisor._process_stats(int(entry.name))
            if row is not None and row[2] == pgid and row[1] != 'Z':
                rows.append(row)
    return rows


def identity(rows):
    # CPU time and run state change between two scans; process identity does not.
    return sorted((row[0], row[2], row[5]) for row in rows)


def wait_for(predicate, seconds=5.0):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError('condition not reached in time')


@pytest.fixture
def groups():
    """A leader (own group) with three sleeping children and one unreaped zombie, and a stranger group."""
    leader_code = (
        'import os, subprocess, sys, time\n'
        'kids = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]) for _ in range(3)]\n'
        'if os.fork() == 0:\n'
        '    os._exit(0)\n'  # exits at once and is never reaped: a zombie in this group
        'time.sleep(60)\n')
    leader = subprocess.Popen([sys.executable, '-c', leader_code], start_new_session=True)
    stranger = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)
    pgid = leader.pid
    wait_for(lambda: len(reference_group_stats(pgid)) >= 4)
    wait_for(lambda: any(row[1] == 'Z' for row in _all_group_rows(pgid)))
    try:
        yield pgid, stranger.pid
    finally:
        for group in (leader.pid, stranger.pid):
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
        leader.wait()
        stranger.wait()


def _all_group_rows(pgid):
    rows = []
    for entry in os.scandir('/proc'):
        if entry.name.isdecimal():
            row = supervisor._process_stats(int(entry.name))
            if row is not None and row[2] == pgid:
                rows.append(row)
    return rows


def test_matches_the_reference_for_a_live_group(groups):
    pgid, _ = groups
    expected = identity(reference_group_stats(pgid))
    assert len(expected) >= 4
    assert identity(supervisor._group_stats(pgid)) == expected


def test_a_zombie_and_another_group_are_excluded(groups):
    pgid, stranger = groups
    zombies = [row for row in _all_group_rows(pgid) if row[1] == 'Z']
    assert zombies, 'the fixture must contain an unreaped zombie'
    members = {row[0] for row in supervisor._group_stats(pgid)}
    assert not members & {row[0] for row in zombies}
    assert stranger not in members
    assert all(row[1] != 'Z' and row[2] == pgid for row in supervisor._group_stats(pgid))


def test_a_group_without_members_is_empty():
    unused = max(int(entry.name) for entry in os.scandir('/proc') if entry.name.isdecimal()) + 100000
    assert supervisor._group_stats(unused) == [] == reference_group_stats(unused)


def test_unreadable_pids_are_skipped_individually(groups, monkeypatch):
    pgid, _ = groups
    members = [row[0] for row in supervisor._group_stats(pgid)]
    gone, denied = members[1], members[2]
    real = os.getpgid

    def flaky(pid):
        if pid == gone:
            raise ProcessLookupError(pid)
        if pid == denied:
            raise PermissionError(pid)
        return real(pid)

    monkeypatch.setattr(os, 'getpgid', flaky)
    seen = {row[0] for row in supervisor._group_stats(pgid)}
    assert gone not in seen and denied not in seen
    assert seen == set(members) - {gone, denied}


def test_a_pid_that_exits_between_the_two_reads_is_skipped(groups, monkeypatch):
    pgid, _ = groups
    members = [row[0] for row in supervisor._group_stats(pgid)]
    vanished = members[0]
    real = supervisor._process_stats
    monkeypatch.setattr(supervisor, '_process_stats',
                        lambda pid: None if pid == vanished else real(pid))
    assert {row[0] for row in supervisor._group_stats(pgid)} == set(members) - {vanished}


def test_the_scan_is_cheaper_than_the_reference(groups):
    pgid, _ = groups
    if sum(entry.name.isdecimal() for entry in os.scandir('/proc')) < 100:
        pytest.skip('too few /proc entries for a meaningful timing comparison')

    def median_seconds(function):
        samples = []
        for _ in range(20):
            started = time.perf_counter()
            function(pgid)
            samples.append(time.perf_counter() - started)
        return statistics.median(samples)

    assert median_seconds(reference_group_stats) >= 3 * median_seconds(supervisor._group_stats)
