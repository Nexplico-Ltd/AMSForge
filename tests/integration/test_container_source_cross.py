# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Required, repeated Docker and Podman source-cross acceptance."""
import json
from pathlib import Path
import pytest


def test_required_source_image_cannot_be_satisfied_by_skip(monkeypatch):
    from tests.integration.source_cross_containers import selected_image
    monkeypatch.setenv('AMSFORGE_REQUIRE_SOURCE_CROSS','1')
    monkeypatch.delenv('AMSFORGE_SOURCE_CROSS_IMAGE',raising=False)
    with pytest.raises(pytest.fail.Exception,match='image'):selected_image('docker')


@pytest.mark.parametrize('launcher',['docker','podman'])
def test_repeated_source_cross_physical_and_cli_acceptance(launcher,tmp_path):
    from tests.integration.source_cross_containers import run_acceptance,selected_image
    image=selected_image(launcher)
    result=run_acceptance(launcher,image,tmp_path)
    assert result['repeats']==2 and result['status']=='accepted'
