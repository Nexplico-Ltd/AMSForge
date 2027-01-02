# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Control preparation must preserve old execution and reject double ownership."""
import importlib
from fractions import Fraction
import pytest

DECK = b'* comment\nVdrive in 0 dc 0 external\nR1 in out 1k\nC1 out 0 1u\n.tran 0.01 1\n.end\n'


def api():
    return importlib.import_module('amsforge.backends.ngspice.runtime_deck')


def precision():
    from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
    return NgspiceSolverPrecision(1e-6, 1e-12, 1e-9)


@pytest.mark.parametrize('tran', ['.tran 0.01 1', '.tran 0.01 1 0', '.tran 0.01 1 0 0.5'])
@pytest.mark.parametrize('save_none', [False, True])
def test_runtime_deck_matches_legacy_without_profile(tran, save_none):
    raw = DECK.replace(b'.tran 0.01 1', tran.encode())
    expected = 'Vdrive in 0 dc 0 external\nR1 in out 1k\nC1 out 0 1u\n'+('.save none\n' if save_none else '')+'.control\nstop when time = 0\ntran 0.01 1 0 0.01\n.endc\n.end\n'
    assert api().prepare_runtime_deck(raw, max_step_seconds=Fraction(1,100), save_none=save_none, precision=None) == expected.encode()


@pytest.mark.parametrize('card', ['.options reltol=1e-6', '.OpTiOn ABSTOL = 1e-12', '.options method=trap\n+ vntol=1e-9', '.options rel=1e-6', '.option vntol=1e-9 $ ignored', '.options (reltol=1e-6)', '.opt reltol=1e-6', '.OpT method=trap\n+ ABSTOL=1e-12', '.options method=trap\n# comment\n+ reltol=1e-6'])
def test_managed_options_have_one_owner(card):
    raw = DECK.replace(b'.end',card.encode()+b'\n.end')
    with pytest.raises(ValueError): api().validate_solver_deck(raw, precision())


@pytest.mark.parametrize('delimiter', ['$', ';', '//'])
def test_unrelated_options_and_comments_remain_allowed(delimiter):
    raw = DECK.replace(b'.end', f'* reltol=1e-3\n.options method=trap {delimiter} reltol=1e-3\n.end'.encode())
    api().validate_solver_deck(raw, precision())
    assert b'.options method=trap' in api().prepare_runtime_deck(raw, max_step_seconds=Fraction(1,100), save_none=False, precision=precision())


@pytest.mark.parametrize('comment', ['# managed reltol=1e-3', '* ignored', '$ ignored', '// ignored', '; ignored', ''])
def test_comments_preserve_option_continuation_ownership(comment):
    raw = DECK.replace(b'.end', f'.opt method=trap\n{comment}\n+ vntol=1e-9\n.end'.encode())
    with pytest.raises(ValueError, match='managed deck option'):
        api().validate_solver_deck(raw, precision())


def test_hash_comments_do_not_claim_precision_ownership():
    raw = DECK.replace(b'.end', b'# .options reltol=1e-3\n.opt method=trap\n# ignored\n+ maxord=2\n.end')
    api().validate_solver_deck(raw, precision())


def test_dollar_without_separator_does_not_hide_a_managed_definition():
    raw = DECK.replace(b'.end', b'.options method=trap$ reltol=1e-6\n.end')
    with pytest.raises(ValueError, match='managed deck option'):
        api().validate_solver_deck(raw, precision())


def test_profile_runtime_deck_is_round_trip():
    output = api().prepare_runtime_deck(DECK, max_step_seconds=Fraction(1,10**12), save_none=True, precision=precision()).decode()
    option = next(line for line in output.splitlines() if line.startswith('.options '))
    values = dict((k, float(v)) for k,v in (token.split('=') for token in option.split()[1:]))
    assert values == {'reltol':1e-6,'abstol':1e-12,'vntol':1e-9}
    assert list(values) == ['reltol','abstol','vntol']
    assert output.count('stop when time = 0') == 1
    assert 'tran 9.9999999999999998e-13 1 0 9.9999999999999998e-13' in output
    assert output.index('.options ') < output.index('.control')


@pytest.mark.parametrize('card,expected', [
    # ngspice adds the card's dc to the callback value, so only the callback may own it.
    ('Vdrive in 0 dc 0.25 external', 'Vdrive in 0 dc 0 external'),
    ('idrive in 0 DC -1e-3 EXTERNAL', 'idrive in 0 DC 0 EXTERNAL'),
    ('Vdrive dc 0 dc 0.25 external', 'Vdrive dc 0 dc 0 external'),
    # Already zero, or not driven by the callback: keep the card unchanged.
    ('Vdrive in  0 dc 0.0 external', 'Vdrive in  0 dc 0.0 external'),
    ('Vsupply in 0 dc 0.25', 'Vsupply in 0 dc 0.25'),
])
def test_external_source_dc_is_owned_by_the_callback(card, expected):
    raw = DECK.replace(b'Vdrive in 0 dc 0 external', card.encode())
    output = api().prepare_runtime_deck(raw, max_step_seconds=Fraction(1,100), save_none=False, precision=None)
    assert output.decode().splitlines()[0] == expected
