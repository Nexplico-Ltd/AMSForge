# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Linux process-group supervision and concurrent resource accounting."""

from dataclasses import dataclass
import os
from pathlib import Path
import selectors
import signal
import subprocess
import threading
import time


@dataclass(frozen=True, slots=True)
class WorkerOutcome:
    exit_code: int | None
    deadline_expired: bool
    descendants_reaped: bool
    descendant_failure: bool
    cancelled: bool
    deadline_monotonic: float
    wall_seconds: float
    parent_peak_rss_bytes: int
    worker_peak_rss_bytes: int
    descendants_peak_rss_bytes: int
    combined_peak_rss_bytes: int
    parent_peak_cpu_seconds: float
    worker_peak_cpu_seconds: float
    combined_peak_cpu_seconds: float


def _process_stats(pid: int) -> tuple[int, str, int, int, float, int] | None:
    try:
        text = Path(f'/proc/{pid}/stat').read_text()
        fields = text.rsplit(')', 1)[1].split()
        state, pgrp = fields[0], int(fields[2])
        cpu = (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')
        rss = int(fields[21]) * os.sysconf('SC_PAGE_SIZE')
        return pid, state, pgrp, rss, cpu, int(fields[19])
    except (OSError, IndexError, ValueError):
        return None


def _group_stats(pgid: int) -> list[tuple[int, str, int, int, float, int]]:
    rows = []
    for entry in os.scandir('/proc'):
        if entry.name.isdecimal():
            pid = int(entry.name)
            try:
                # One cheap syscall per process; parsing /proc/<pid>/stat for every process on the
                # machine on each poll cost about 12 ms and dominated the supervision loop.
                if os.getpgid(pid) != pgid:
                    continue
            except OSError:
                continue
            row = _process_stats(pid)
            if row is not None and row[2] == pgid and row[1] != 'Z':
                rows.append(row)
    return rows


class WorkerCleanupError(RuntimeError):
    """The parent cannot confirm that its worker group has stopped."""


def _reap_process_group(child: subprocess.Popen) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        child.wait(timeout=1)
        until = time.monotonic() + 1
        while _group_stats(child.pid):
            if time.monotonic() >= until:
                raise WorkerCleanupError('worker group resisted cleanup; private artifacts retained')
            time.sleep(.01)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkerCleanupError('worker group cleanup could not be verified; private artifacts retained') from exc


def supervise_job(command: tuple[str, ...], private_dir: Path,
                  deadline_monotonic: float, cleanup_reserve_seconds: float) -> WorkerOutcome:
    """Own one worker session until every live group member has stopped."""
    if not Path('/proc/self/stat').is_file() or not hasattr(os, 'killpg'):
        raise RuntimeError('supervised mixed projects require Linux /proc and process groups')
    if (not isinstance(command, tuple) or not command or
            command.count('{supervisor_fd}') != 1 or
            not all(isinstance(part, str) for part in command)):
        raise ValueError('worker command requires one supervisor fd placeholder')
    if cleanup_reserve_seconds < 0 or deadline_monotonic <= time.monotonic():
        raise ValueError('worker deadline must be in the future')
    stage = Path(private_dir)
    if not stage.is_dir():
        raise ValueError('private worker directory must exist')
    began = time.monotonic()
    initial_parent = _process_stats(os.getpid())
    initial_parent_cpu = initial_parent[4] if initial_parent else 0.
    read_fd, write_fd = os.pipe()
    try:
        argv = [str(read_fd) if part == '{supervisor_fd}' else part for part in command]
        child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, pass_fds=(read_fd,),
                                 start_new_session=True, close_fds=True)
    except BaseException:
        os.close(write_fd)
        raise
    finally:
        os.close(read_fd)
    selector = None
    log_bytes = 0
    cancelled = False
    original_handlers = {}

    def cancel(signum, frame):
        nonlocal cancelled
        cancelled = True

    parent_rss = worker_rss = descendants_rss = combined_rss = 0
    parent_cpu = worker_cpu = combined_cpu = 0.0
    process_cpu = {}
    timed_out = descendant_failure = False
    stopping = False
    term_at = None
    empty_since = None
    try:
        selector = selectors.DefaultSelector()
        selector.register(child.stdout, selectors.EVENT_READ)
        if threading.current_thread() is threading.main_thread():
            for name in (signal.SIGINT, signal.SIGTERM):
                original_handlers[name] = signal.signal(name, cancel)
        with (stage / 'worker.log').open('wb') as log:
            while True:
                now = time.monotonic()
                parent = _process_stats(os.getpid())
                # Resource snapshots must not become stale process-liveness evidence.
                worker_snapshot = _process_stats(child.pid)
                group = _group_stats(child.pid)
                empty_since = now if not group and empty_since is None else (None if group else empty_since)
                worker = next((row for row in group if row[0] == child.pid), None)
                descendants = [row for row in group if row[0] != child.pid]
                p_rss, p_cpu = (parent[3], max(0., parent[4] - initial_parent_cpu)) if parent else (0, 0.0)
                w_rss = worker[3] if worker else 0
                if worker_snapshot is not None and worker_snapshot[2] == child.pid:
                    w_rss = max(w_rss, worker_snapshot[3])
                d_rss = sum(row[3] for row in descendants)
                for row in group:
                    identity = (row[0], row[5])
                    process_cpu[identity] = max(process_cpu.get(identity, 0.), row[4])
                group_cpu = sum(process_cpu.values())
                parent_rss = max(parent_rss, p_rss)
                worker_rss = max(worker_rss, w_rss)
                descendants_rss = max(descendants_rss, d_rss)
                combined_rss = max(combined_rss, p_rss + w_rss + d_rss)
                parent_cpu = max(parent_cpu, p_cpu)
                worker_cpu = max(worker_cpu, group_cpu)
                combined_cpu = max(combined_cpu, p_cpu + group_cpu)
                code = child.poll()
                if code is not None and descendants:
                    descendant_failure = True
                if now >= deadline_monotonic or (code is None and
                                                  now >= deadline_monotonic - cleanup_reserve_seconds):
                    timed_out = True
                should_stop = (cancelled or timed_out or descendant_failure or
                               (code is not None and code != 0))
                if should_stop and not stopping:
                    stopping = True
                    term_at = now
                    try:
                        os.killpg(child.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                if stopping and group and (now - term_at >= .1 or
                                          deadline_monotonic - now < .02):
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                for key, _ in selector.select(timeout=.01 if group else 0):
                    chunk = os.read(key.fd, 65536)
                    if chunk:
                        retained = chunk[:max(0, 1024 * 1024 - log_bytes)]
                        log.write(retained)
                        log_bytes += len(retained)
                    else:
                        selector.unregister(key.fileobj)
                if code is not None and not group and empty_since is not None and now - empty_since >= .02:
                    break
                if now > deadline_monotonic + 1 and group:
                    raise RuntimeError('worker process group resisted SIGKILL')
        child.wait(timeout=max(.1, deadline_monotonic - time.monotonic() + .1))
        return WorkerOutcome(child.returncode, timed_out or time.monotonic() >= deadline_monotonic,
                             True, descendant_failure, cancelled, deadline_monotonic,
                             time.monotonic() - began, parent_rss, worker_rss,
                             descendants_rss, combined_rss, parent_cpu, worker_cpu, combined_cpu)
    finally:
        try:
            _reap_process_group(child)
        finally:
            for name, handler in original_handlers.items():
                signal.signal(name, handler)
            if selector is not None:
                selector.close()
            child.stdout.close()
            os.close(write_fd)
