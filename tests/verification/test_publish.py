# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import os
from pathlib import Path

import pytest


def publish(path,value):
    from amsforge.verification.publish import publish_verification
    publish_verification(path,value)


@pytest.mark.parametrize('existing',['directory','file','link'])
def test_verification_publication_preserves_existing_destination(tmp_path,verification_value,existing):
    target=tmp_path/'out'
    if existing=='directory':target.mkdir();(target/'sentinel').write_text('keep')
    elif existing=='file':target.write_text('keep')
    else:target.symlink_to(tmp_path/'missing')
    with pytest.raises(OSError):publish(target,verification_value)
    assert not list(tmp_path.glob('.out.amsforge-*'))
    if existing=='directory':assert (target/'sentinel').read_text()=='keep'
    elif existing=='file':assert target.read_text()=='keep'
    else:assert target.is_symlink()


def test_verification_race_preserves_concurrent_destination(tmp_path,verification_value,monkeypatch):
    import amsforge.verification.publish as module
    original=module._publish_new_directory
    def race(stage,target):
        target.mkdir();(target/'sentinel').write_text('keep');original(stage,target)
    monkeypatch.setattr(module,'_publish_new_directory',race)
    with pytest.raises(OSError):publish(tmp_path/'out',verification_value)
    assert (tmp_path/'out/sentinel').read_text()=='keep'
    assert not list(tmp_path.glob('.out.amsforge-*'))


def test_failed_verification_write_cleans_stage(tmp_path,verification_value,monkeypatch):
    original=Path.write_bytes
    def failing(path,content):
        if path.name=='verification.json':raise OSError('injected disk failure')
        return original(path,content)
    monkeypatch.setattr(Path,'write_bytes',failing)
    with pytest.raises(OSError):publish(tmp_path/'out',verification_value)
    assert not (tmp_path/'out').exists() and not list(tmp_path.glob('.out.amsforge-*'))


def test_report_link_race_and_failure_preserve_destination(tmp_path,monkeypatch):
    from amsforge.verification.publish import publish_report
    original=os.link
    def race(source,target):
        Path(target).write_text('keep');original(source,target)
    monkeypatch.setattr(os,'link',race)
    with pytest.raises(OSError):publish_report(tmp_path/'report.md','new report')
    assert (tmp_path/'report.md').read_text()=='keep'
    assert not list(tmp_path.glob('.report.md.amsforge-*'))


def test_publication_missing_parent_has_no_side_effect(tmp_path,verification_value):
    with pytest.raises(OSError):publish(tmp_path/'missing/out',verification_value)
    assert not (tmp_path/'missing').exists()
