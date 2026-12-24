# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Sample process ancestry without assuming a shared process group."""
from dataclasses import dataclass
import os
from pathlib import Path

from .model import Metric


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    start_ticks: int


@dataclass(frozen=True)
class ProcessSample:
    identity: ProcessIdentity
    ppid: int
    user_ticks: int
    system_ticks: int
    rss_bytes: int
    voluntary_switches: int | None
    involuntary_switches: int | None


def process_state(identity: ProcessIdentity) -> str:
    """Independently establish disappearance; absence from a scan is insufficient."""
    try:
        fields = Path(f'/proc/{identity.pid}/stat').read_text().rsplit(')', 1)[1].split()
        if int(fields[19]) != identity.start_ticks or fields[0] in ('Z', 'X'):
            return 'gone'
        return 'alive'
    except FileNotFoundError:
        try:
            Path('/proc/self/stat').read_text()
        except (OSError, UnicodeError):
            return 'unknown'
        return 'gone'
    except (OSError, UnicodeError, ValueError, IndexError):
        return 'unknown'


def sample_procfs() -> tuple[ProcessSample, ...]:
    rows = []
    try:
        entries = list(Path('/proc').iterdir())
    except OSError:
        return ()
    for path in entries:
        if not path.name.isdecimal():
            continue
        try:
            fields = (path/'stat').read_text().rsplit(')', 1)[1].split()
            if fields[0] == 'Z':
                continue
            switches = {}
            try:
                for line in (path/'status').read_text().splitlines():
                    key, _, value = line.partition(':')
                    if key in ('voluntary_ctxt_switches', 'nonvoluntary_ctxt_switches'):
                        switches[key] = int(value)
            except OSError:
                pass
            rows.append(ProcessSample(ProcessIdentity(int(path.name), int(fields[19])),
                int(fields[1]), int(fields[11]), int(fields[12]),
                max(0, int(fields[21]))*os.sysconf('SC_PAGE_SIZE'),
                switches.get('voluntary_ctxt_switches'), switches.get('nonvoluntary_ctxt_switches')))
        except (OSError, ValueError, IndexError):
            continue
    return tuple(rows)


class ResourceTracker:
    """Retain per-observed-process maxima, never a full sample history."""

    def __init__(self, root: ProcessIdentity):
        self.root = root
        self.known = {root}
        self.live_identities = set()
        self._maxima = {}
        self._rss = 0
        self.samples = 0

    def observe(self, samples: tuple[ProcessSample, ...]) -> None:
        by_pid = {row.identity.pid: row for row in samples}
        selected = {row.identity for row in samples if row.identity in self.known}
        # Iteration reaches grandchildren even when procfs enumeration is unordered.
        while True:
            added = {row.identity for row in samples if row.ppid in by_pid
                     and by_pid[row.ppid].identity in selected}
            if added <= selected:
                break
            selected.update(added)
        self.known.update(selected)
        self.live_identities = selected
        self.samples += 1
        total_rss = 0
        for row in samples:
            if row.identity not in selected:
                continue
            total_rss += row.rss_bytes
            values = (row.user_ticks, row.system_ticks, row.voluntary_switches, row.involuntary_switches)
            old = self._maxima.get(row.identity, (0, 0, None, None))
            self._maxima[row.identity] = tuple(max(a or 0, b) if b is not None else a for a, b in zip(old, values))
        self._rss = max(self._rss, total_rss)

    @property
    def cpu_ticks(self):
        return tuple(sum(row[i] for row in self._maxima.values()) for i in (0, 1))

    def finish(self) -> dict[str, Metric]:
        observed = bool(self._maxima)
        reason = 'Sampling can miss short-lived descendants and terminal increments; own CPU only, no child-total double counting.'
        def metric(value, unit, detail):
            return Metric(value if observed else None, unit, 'linux-procfs-sampling', 'CLI process tree',
                          'partial' if observed else 'unavailable', detail if observed else 'No owned process was observed.')
        user, system = self.cpu_ticks
        result = {
            'tree_user_cpu_seconds': metric(user/os.sysconf('SC_CLK_TCK'), 'seconds', reason),
            'tree_system_cpu_seconds': metric(system/os.sysconf('SC_CLK_TCK'), 'seconds', reason),
            'sampled_tree_rss_bytes': metric(self._rss, 'bytes', 'Concurrent RSS sum; shared pages may repeat and peaks between samples may be missed.'),
        }
        for index, label in ((2, 'voluntary'), (3, 'involuntary')):
            values = [row[index] for row in self._maxima.values()]
            result[f'os_{label}_context_switches'] = metric(sum(v for v in values if v is not None), 'switches', reason)
            if not values or all(v is None for v in values):
                result[f'os_{label}_context_switches'] = Metric(None, 'switches', 'linux-procfs-sampling', 'CLI process tree', 'unavailable', 'Context-switch records unavailable.')
        return result
