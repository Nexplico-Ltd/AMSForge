# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""The freeze records inputs and refuses any change to the product tree."""
import hashlib
import subprocess
from pathlib import Path
import zipfile

import pytest

from scripts.performance.freeze_adr031 import build_freeze
from scripts.performance.loaded_code import identity


def git(repo, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-C', str(repo), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def write(repo, name, text):
    path = repo/name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path/'repo'
    root.mkdir()
    git(root, 'init', '-q')
    write(root, 'src/amsforge/a.py', 'a = 1\n')
    write(root, 'native/event.rs', 'fn main() {}\n')
    write(root, 'scripts/performance/tool.py', 'x = 1\n')
    git(root, 'add', '-A'); git(root, 'commit', '-q', '-m', 'base')
    return root


def wheel(path, text='a = 1\n'):
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('amsforge/a.py', text)
        archive.writestr('amsforge-0.4.0.dist-info/METADATA', 'Name: amsforge\n')
    return path


def descend(repo, name='scripts/performance/tool.py', text='x = 2\n'):
    write(repo, name, text)
    git(repo, 'add', '-A'); git(repo, 'commit', '-q', '-m', 'tooling')


def test_equal_product_tree_is_accepted(repo, tmp_path):
    base = git(repo, 'rev-parse', 'HEAD')
    descend(repo)
    freeze = build_freeze(repo, base, {'before': wheel(tmp_path/'b.whl', 'a = 0\n'), 'after': wheel(tmp_path/'a.whl')},
                          [repo/'scripts/performance/tool.py'])
    assert freeze['revision'] == git(repo, 'rev-parse', 'HEAD') and freeze['candidate_base'] == base
    assert freeze['product_tree_equal'] is True
    assert freeze['files'] == {'scripts/performance/tool.py': hashlib.sha256(b'x = 2\n').hexdigest()}
    assert freeze['wheels']['after']['sha256'] == hashlib.sha256((tmp_path/'a.whl').read_bytes()).hexdigest()
    assert freeze['wheels']['before']['loaded_code_sha256'] != freeze['wheels']['after']['loaded_code_sha256']


@pytest.mark.parametrize('name', ['src/amsforge/a.py', 'native/event.rs'])
def test_changed_product_tree_is_refused(repo, tmp_path, name):
    base = git(repo, 'rev-parse', 'HEAD')
    descend(repo, name, 'changed\n')
    with pytest.raises(ValueError):
        build_freeze(repo, base, {'before': wheel(tmp_path/'b.whl'), 'after': wheel(tmp_path/'a.whl')}, [])


def test_dirty_tree_is_refused(repo, tmp_path):
    base = git(repo, 'rev-parse', 'HEAD')
    write(repo, 'scripts/performance/tool.py', 'dirty\n')
    with pytest.raises(ValueError):
        build_freeze(repo, base, {'before': wheel(tmp_path/'b.whl'), 'after': wheel(tmp_path/'a.whl')}, [])


def test_base_must_be_an_ancestor(repo, tmp_path):
    descend(repo)
    other = git(repo, 'commit-tree', 'HEAD^{tree}', '-m', 'unrelated')
    with pytest.raises(ValueError):
        build_freeze(repo, other, {'before': wheel(tmp_path/'b.whl'), 'after': wheel(tmp_path/'a.whl')}, [])


def test_wheel_digest_matches_directory_identity(repo, tmp_path):
    base = git(repo, 'rev-parse', 'HEAD')
    descend(repo)
    freeze = build_freeze(repo, base, {'before': wheel(tmp_path/'b.whl'), 'after': wheel(tmp_path/'a.whl')}, [])
    extracted = tmp_path/'x'
    with zipfile.ZipFile(tmp_path/'a.whl') as archive:
        archive.extractall(extracted)
    assert freeze['wheels']['after']['loaded_code_sha256'] == identity(extracted/'amsforge')['sha256']
