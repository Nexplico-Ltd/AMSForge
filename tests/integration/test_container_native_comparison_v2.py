# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Required v2 physical coverage cannot succeed by skipping prerequisites."""
import importlib
import os
import pytest


@pytest.mark.parametrize('launcher',['docker','podman'])
def test_full_comparison_routes_in_pinned_container(launcher,tmp_path):
    try: helper=importlib.import_module('tests.integration.native_comparison_v2_containers')
    except ModuleNotFoundError: pytest.fail('v2 physical integration helper is missing')
    try: report=helper.run_smoke(launcher,tmp_path/launcher)
    except helper.MissingPrerequisites as exc:
        if os.environ.get('AMSFORGE_REQUIRE_NATIVE_COMPARISON_V2')=='1': pytest.fail(str(exc))
        pytest.skip(str(exc))
    assert report['mode']=='development' and report['performance_accepted'] is False
    assert report['attempts']==160 and report['failures']==0
