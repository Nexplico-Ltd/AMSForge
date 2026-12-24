# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest


@pytest.mark.parametrize('selector,path,want', [
    ('top.**.lock',('top','lock'),True),
    ('top.**.lock',('top','u','v','lock'),True),
    ('top.*',('top','u','x'),False),
    ('top.*',('top','u'),True),
    ('top.x',('top','y'),False),
    ('top.\\v.* ',('top','v.*'),True),
])
def test_typed_glob_matching(selector,path,want):
    from amsforge.probes.selectors import parse_selector, selector_matches, render_selector
    parsed = parse_selector(selector)
    assert selector_matches(parsed,path) is want
    assert parse_selector(render_selector(parsed)) == parsed


@pytest.mark.parametrize('text',['','top.','top..x','top.x*','top.[x]','top.\\x','top.\\x y'])
def test_invalid_selector_is_rejected(text):
    from amsforge.probes.selectors import parse_selector
    with pytest.raises(ValueError):
        parse_selector(text)


def test_string_and_structured_selectors_normalize_equally():
    from amsforge.probes.selectors import Identifier, EscapedIdentifier, HierarchicalSelector, parse_selector
    assert parse_selector('top.\\normal ') == HierarchicalSelector((Identifier('top'),Identifier('normal')))
    assert HierarchicalSelector((Identifier('top'),EscapedIdentifier('normal'))) == parse_selector('top.normal')
