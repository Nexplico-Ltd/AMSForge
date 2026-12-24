# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import os
import subprocess
import sys


def sample(pid, parent, *, start=1, rss=0, user=0, system=0):
    from amsforge.performance.resources import ProcessIdentity, ProcessSample
    return ProcessSample(ProcessIdentity(pid, start), parent, user, system, rss, 2, 3)


def tracker():
    from amsforge.performance.resources import ProcessIdentity, ResourceTracker
    return ResourceTracker(ProcessIdentity(100, 1))


def test_separate_session_descendant_is_included():
    t = tracker()
    t.observe((sample(102, 101, rss=7), sample(101, 100, rss=3), sample(100, 1, rss=2)))
    assert t.finish()['sampled_tree_rss_bytes'].value == 12
    assert {i.pid for i in t.live_identities} == {100, 101, 102}


def test_pid_reuse_is_separate():
    t = tracker()
    t.observe((sample(100, 1), sample(101, 100, user=10)))
    t.observe((sample(100, 1), sample(101, 100, start=2, user=4)))
    assert t.cpu_ticks == (14, 0)


def test_concurrent_rss_peak():
    t = tracker()
    t.observe((sample(100, 1, rss=10), sample(101, 100, rss=30)))
    t.observe((sample(100, 1, rss=20),))
    assert t.finish()['sampled_tree_rss_bytes'].value == 40


def test_cpu_not_double_counted():
    t = tracker()
    t.observe((sample(100, 1, user=5), sample(101, 100, user=10, system=2)))
    t.observe((sample(100, 1, user=6),))
    assert t.cpu_ticks == (16, 2)


def test_disappearing_child_marks_partial():
    t = tracker()
    t.observe((sample(100, 1), sample(101, 100, user=10)))
    t.observe((sample(100, 1),))
    assert t.finish()['tree_user_cpu_seconds'].availability == 'partial'


def test_unreadable_proc_is_missing():
    t = tracker()
    t.observe(())
    assert t.finish()['tree_user_cpu_seconds'].value is None


def test_reparenting_remains_observed():
    t = tracker()
    t.observe((sample(100, 1), sample(101, 100)))
    t.observe((sample(101, 1, rss=5),))
    assert t.finish()['sampled_tree_rss_bytes'].value == 5


def test_real_short_lived_child():
    from amsforge.performance.resources import sample_procfs, ResourceTracker
    with subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'], stdin=subprocess.PIPE) as child:
        rows = sample_procfs()
        root = next(r.identity for r in rows if r.identity.pid == os.getpid())
        t = ResourceTracker(root)
        t.observe(rows)
        assert child.pid in {i.pid for i in t.live_identities}
        child.communicate(b'', timeout=5)
