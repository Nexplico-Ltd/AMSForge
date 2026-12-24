# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Require native prerequisites only for explicitly marked native cases."""
import importlib.util
import os
import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "rust_native: requires the optional Rust extension")


def pytest_runtest_setup(item):
    if item.get_closest_marker('rust_native') is not None:
        if importlib.util.find_spec('amsforge_rust_runtime') is None:
            if os.environ.get('AMSFORGE_REQUIRE_RUST_RUNTIME') == '1':
                pytest.fail('Required Rust runtime extension is not installed.')
            pytest.skip('Optional Rust runtime extension is not installed.')
