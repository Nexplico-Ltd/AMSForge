# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest


def test_identity_uses_explicit_revision(monkeypatch):
    from amsforge.verification.identity import verifier_identity
    monkeypatch.setenv('AMSFORGE_REVISION','d'*40)
    identity=verifier_identity()
    assert identity['revision']=='d'*40
    assert identity['algorithm']=='cdr-correlation-v1'
    assert identity['modules']['measure.py'] if 'measure.py' in identity['modules'] else identity['modules']['identity.py']


@pytest.mark.parametrize('revision',['','unresolved: no revision','abcdef','g'*40])
def test_identity_rejects_placeholder_revision_strings(monkeypatch, revision):
    from amsforge.verification.identity import verifier_identity
    monkeypatch.setenv('AMSFORGE_REVISION',revision)
    with pytest.raises(ValueError,match='revision'):verifier_identity()


def test_identity_cwd_does_not_select_repository(monkeypatch,tmp_path):
    from amsforge.verification.identity import verifier_identity
    monkeypatch.delenv('AMSFORGE_REVISION',raising=False)
    before=verifier_identity()['revision']
    monkeypatch.chdir(tmp_path)
    assert verifier_identity()['revision']==before


def test_identity_hashes_solver_validation_dependencies():
    import hashlib
    from pathlib import Path
    from amsforge.verification.identity import verifier_identity
    import amsforge.backends.ngspice.solver_profile as profile
    root=Path(profile.__file__).parent
    for name in ('solver_profile.py','runtime_deck.py','solver_evidence.py','discontinuity.py','storage.py'):
        assert verifier_identity()['modules']['backends/ngspice/'+name]==hashlib.sha256((root/name).read_bytes()).hexdigest()
