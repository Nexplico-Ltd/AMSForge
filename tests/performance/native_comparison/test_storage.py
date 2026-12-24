# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Evidence publication preserves owned files and immutable verification views."""
import importlib
import os
import pytest


def api():
    try:
        return importlib.import_module('scripts.performance.native_comparison.storage')
    except ModuleNotFoundError:
        pytest.fail('new comparison storage is missing')


@pytest.mark.parametrize('raw', ['{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', '{"a":1e999}'])
def test_strict_json(tmp_path, raw):
    p=tmp_path/'record'; p.write_text(raw)
    with pytest.raises(ValueError): api().read_json(p)


def test_publication_refuses_overwrite_and_syncs_parent(tmp_path, monkeypatch):
    s=api(); seen=[]; original=os.fsync
    def sync(fd):
        seen.append(os.fstat(fd).st_mode); original(fd)
    monkeypatch.setattr(os, 'fsync', sync)
    p=tmp_path/'record'
    s.write_new(p, {'valid':1})
    with pytest.raises(FileExistsError): s.write_new(p, {'invalid':2})
    assert s.read_json(p)=={'valid':1}
    import stat
    assert any(stat.S_ISDIR(v) for v in seen)
    assert any(stat.S_ISREG(v) for v in seen)


def test_inventory_and_copies_detect_additions_and_aliases(tmp_path):
    s=api(); root=tmp_path/'result'; root.mkdir(); (root/'data').write_bytes(b'original')
    inv=s.inventory(root); view=tmp_path/'view'; s.copy_view(root, view)
    assert (root/'data').stat().st_ino != (view/'data').stat().st_ino
    (view/'data').write_bytes(b'changed')
    s.verify_inventory(root, inv)
    (root/'extra').write_bytes(b'added')
    with pytest.raises(ValueError): s.verify_inventory(root, inv)
    (root/'link').symlink_to(root/'data')
    with pytest.raises(ValueError): s.inventory(root)
    with pytest.raises(ValueError): s.verify_inventory(view, {'../data':'a'*64})
