# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Shipping controls must execute the captured revision, including package data."""
import importlib
from pathlib import Path
import subprocess
import pytest


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.controls')
    except ModuleNotFoundError: pytest.fail('shipping capture is missing')


@pytest.fixture
def repo(tmp_path):
    root=tmp_path/'repo'; root.mkdir()
    subprocess.run(['git','init','-q',str(root)],check=True)
    p=root/'src/amsforge'; p.mkdir(parents=True)
    (p/'__init__.py').write_text('version=1\n'); (p/'grammar.lark').write_text('start: "ok"\n')
    subprocess.run(['git','-C',str(root),'add','.'],check=True)
    subprocess.run(['git','-C',str(root),'-c','user.name=Test','-c','user.email=test@example.com','commit','-qm','Initial'],check=True)
    sha=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    return root,sha


def test_controls_capture_grammar_data_and_exact_commit(repo, tmp_path):
    root,sha=repo; c=api(); captured=c.capture(root,sha,sha,tmp_path/'controls')
    before=captured['shipping-before']
    assert before['revision']==sha
    assert 'grammar.lark' in before['inventory']
    assert (Path(before['package'])/'grammar.lark').read_text()=='start: "ok"\n'
    c.verify(before)
    (Path(before['package'])/'extra').write_text('ambient')
    with pytest.raises(ValueError): c.verify(before)


def test_controls_reject_symlink_or_ambient_package(repo, tmp_path):
    root,sha=repo; c=api()
    with pytest.raises(ValueError): c.capture(root,'HEAD',sha,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()
    captured=c.capture(root,sha,sha,tmp_path/'controls')
    before=captured['shipping-before']; p=Path(before['package'])/'grammar.lark'
    p.unlink(); p.symlink_to(Path(before['package'])/'__init__.py')
    with pytest.raises(ValueError): c.verify(before)
