# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Loaded-code identity hashes package Python files by relative path and content."""
from pathlib import Path

from scripts.performance.loaded_code import identity


def package(tmp_path, files):
    root = tmp_path/'amsforge'
    for name, text in files.items():
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_identity_changes_with_content_and_name(tmp_path):
    base = identity(package(tmp_path/'a', {'x.py': '1', 'sub/y.py': '2'}))
    assert identity(package(tmp_path/'b', {'x.py': '1', 'sub/y.py': '2'}))['sha256'] == base['sha256']
    assert identity(package(tmp_path/'c', {'x.py': '1', 'sub/y.py': '3'}))['sha256'] != base['sha256']
    assert identity(package(tmp_path/'d', {'x.py': '1', 'sub/z.py': '2'}))['sha256'] != base['sha256']


def test_identity_ignores_non_python_files_and_reports_path(tmp_path):
    root = package(tmp_path/'a', {'x.py': '1'})
    before = identity(root)
    (root/'data.json').write_text('{}')
    (root/'__pycache__').mkdir()
    (root/'__pycache__/x.pyc').write_bytes(b'0')
    after = identity(root)
    assert after == before and after['package_path'] == str(root)


def test_default_identity_describes_imported_package():
    import amsforge
    assert identity()['package_path'] == str(Path(amsforge.__file__).parent)
