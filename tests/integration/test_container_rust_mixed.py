# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Required two-launcher acceptance cannot succeed through optional skips."""
import os
from pathlib import Path
import pytest

def test_required_rust_mixed_image_cannot_be_satisfied_by_skip(monkeypatch):
    from tests.integration.rust_mixed_containers import selected_image
    monkeypatch.setenv('AMSFORGE_REQUIRE_RUST_MIXED','1')
    monkeypatch.delenv('AMSFORGE_RUST_MIXED_IMAGE',raising=False)
    with pytest.raises(pytest.fail.Exception,match='image'):selected_image('docker')

@pytest.mark.parametrize('launcher',['docker','podman'])
def test_repeated_rust_mixed_acceptance(launcher,tmp_path):
    from tests.integration.rust_mixed_containers import selected_image,run_acceptance
    image=selected_image(launcher)
    root=Path(os.environ.get('AMSFORGE_RUST_MIXED_ARTIFACTS',str(tmp_path)))/launcher
    result=run_acceptance(launcher,image,root)
    assert result['status']=='accepted' and result['repeats']==2
    assert all(run['identity']['engine']['protocol_version']==4 for run in result['runs'])
