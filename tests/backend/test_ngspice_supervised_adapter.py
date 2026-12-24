# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Supervised ngspice execution uses verified native threading and direct resume."""

from fractions import Fraction
import hashlib
import os
from pathlib import Path
import threading

import pytest

from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
from amsforge.backends.ngspice.supervised_adapter import (
    SupervisedNgspiceAdapter, set_single_thread_policy,
)
from amsforge.runtime.cosim_contracts import CosimError


class Native:
    def __init__(self, path, *, readback=('stdout num_threads\t1',)):
        self.library_path = path
        self.readback = readback
        self.commands = []
        self.resume_thread = None
        self.clears = 0
        self.fail_resume = False

    def command(self, command):
        self.commands.append(command)
        if command == 'resume':
            self.resume_thread = threading.get_ident()
            if self.fail_resume:
                raise RuntimeError('native callback failed')

    def command_messages(self, command):
        self.commands.append(command)
        return self.readback

    def clear_command_history(self):
        self.clears += 1

    def register_external_sources(self, sources):
        self.commands.append('sources')

    def load_deck(self, deck):
        self.commands.append('load_deck')

    def close(self):
        self.commands.append('close')


def test_policy_sets_and_reads_exactly_one_native_thread(tmp_path):
    native = Native(tmp_path / 'libngspice.so')
    evidence = set_single_thread_policy(native, 'a' * 64)
    assert native.commands == ['set num_threads=1', 'set']
    assert evidence['schema_version'] == '1.0'
    assert evidence['command'] == 'set num_threads=1'
    assert evidence['requested'] == 1
    assert evidence['observed'] == 1
    assert evidence['library_sha256'] == 'a' * 64


@pytest.mark.parametrize('readback', [(), ('stdout num_threads\t8',),
                                          ('stdout num_threads\t1', 'stdout num_threads\t1'),
                                          ('stdout num_threads\t1', 'stdout num_threads\t8')])
def test_policy_rejects_missing_duplicate_or_wrong_readback(tmp_path, readback):
    native = Native(tmp_path / 'libngspice.so', readback=readback)
    with pytest.raises(CosimError):
        set_single_thread_policy(native, 'a' * 64)


def test_policy_precedes_osdi_and_circuit_load(tmp_path):
    library_path = tmp_path / 'libngspice.so'
    library_path.write_bytes(b'native fixture')
    model = tmp_path / 'model.osdi'
    model.write_bytes(b'model')
    deck = tmp_path / 'deck.cir'
    deck.write_text('.tran 1n 10n\n.end\n')
    native = Native(library_path)
    config = NgspiceCosimConfig((), (), Fraction(1, 10**9), 1.0,
                                library_path=library_path)
    read_fd, write_fd = os.pipe()
    try:
        adapter = SupervisedNgspiceAdapter(
            deck, config, library_factory=lambda path, *, callbacks: native,
            model_path=model, supervisor_fd=read_fd)
        adapter.initialize((), ())
        assert native.commands[:4] == ['set num_threads=1', 'set', native.commands[2], 'sources']
        assert native.commands[2].startswith('osdi ')
        assert native.commands[4] == 'load_deck'
        assert adapter.thread_policy_evidence['library_sha256'] == hashlib.sha256(b'native fixture').hexdigest()
    finally:
        os.close(read_fd)
        os.close(write_fd)


def test_direct_resume_uses_calling_thread_and_releases_history(tmp_path):
    native = Native(tmp_path / 'libngspice.so')
    adapter = object.__new__(SupervisedNgspiceAdapter)
    adapter._library = native
    adapter._resume_until_stopped()
    assert native.resume_thread == threading.get_ident()
    assert native.clears == 1


def test_direct_resume_failure_skips_history_release(tmp_path):
    native = Native(tmp_path / 'libngspice.so')
    native.fail_resume = True
    adapter = object.__new__(SupervisedNgspiceAdapter)
    adapter._library = native
    with pytest.raises(RuntimeError, match='callback'):
        adapter._resume_until_stopped()
    assert native.clears == 0


def test_supervised_adapter_requires_live_pipe(tmp_path):
    config = NgspiceCosimConfig((), (), Fraction(1, 10**9), 1.0)
    with pytest.raises((ValueError, OSError)):
        SupervisedNgspiceAdapter(tmp_path / 'deck.cir', config, supervisor_fd=-1)
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    os.close(write_fd)
    with pytest.raises((ValueError, OSError)):
        SupervisedNgspiceAdapter(tmp_path / 'deck.cir', config, supervisor_fd=read_fd)


def test_ordinary_adapter_keeps_threaded_resume(tmp_path):
    native = Native(tmp_path / 'libngspice.so')
    adapter = object.__new__(NgspiceAnalogAdapter)
    adapter._library = native
    adapter.config = NgspiceCosimConfig((), (), Fraction(1, 10**9), 1.0)
    adapter._resume_until_stopped()
    assert native.resume_thread != threading.get_ident()
    assert native.clears == 1
