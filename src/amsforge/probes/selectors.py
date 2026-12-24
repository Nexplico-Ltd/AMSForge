# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Whole-segment hierarchy selection with literal escaped identifiers."""
from dataclasses import dataclass
import re

_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_$]*\Z')


@dataclass(frozen=True, slots=True)
class Identifier:
    value: str

    def __post_init__(self):
        if not isinstance(self.value,str) or not _IDENTIFIER.fullmatch(self.value):
            raise ValueError('invalid identifier segment')


@dataclass(frozen=True, slots=True)
class EscapedIdentifier:
    value: str

    def __post_init__(self):
        if not isinstance(self.value,str) or not self.value or any(c.isspace() or ord(c)<33 or ord(c)>126 for c in self.value):
            raise ValueError('invalid escaped identifier segment')


@dataclass(frozen=True, slots=True)
class WildcardSingle:
    pass


@dataclass(frozen=True, slots=True)
class WildcardRecursive:
    pass


@dataclass(frozen=True, slots=True)
class HierarchicalSelector:
    segments: tuple[Identifier | EscapedIdentifier | WildcardSingle | WildcardRecursive, ...]

    def __post_init__(self):
        if type(self.segments) is not tuple or not self.segments:
            raise ValueError('selector requires immutable nonempty segments')
        normalized=[]
        for segment in self.segments:
            if type(segment) not in (Identifier,EscapedIdentifier,WildcardSingle,WildcardRecursive):
                raise ValueError('unknown selector segment')
            if isinstance(segment,EscapedIdentifier) and _IDENTIFIER.fullmatch(segment.value):
                segment=Identifier(segment.value)
            normalized.append(segment)
        object.__setattr__(self,'segments',tuple(normalized))

    @property
    def is_glob(self):
        return any(isinstance(s,(WildcardSingle,WildcardRecursive)) for s in self.segments)


def parse_selector(text: str) -> HierarchicalSelector:
    if not isinstance(text,str) or not text:
        raise ValueError('selector must be a nonempty string')
    segments=[]
    offset=0
    while offset<len(text):
        if text[offset]=='\\':
            end=offset+1
            while end<len(text) and not text[end].isspace():
                end+=1
            if end==len(text):
                raise ValueError('escaped identifier needs terminating whitespace')
            segments.append(EscapedIdentifier(text[offset+1:end]))
            offset=end
            while offset<len(text) and text[offset].isspace(): offset+=1
        else:
            end=text.find('.',offset)
            if end<0: end=len(text)
            token=text[offset:end]
            segments.append(WildcardSingle() if token=='*' else WildcardRecursive() if token=='**' else Identifier(token))
            offset=end
        if offset==len(text): break
        if text[offset]!='.' or offset+1==len(text):
            raise ValueError('expected identifier after hierarchy separator')
        offset+=1
    return HierarchicalSelector(tuple(segments))


def render_selector(selector: HierarchicalSelector) -> str:
    return '.'.join(s.value if isinstance(s,Identifier) else '\\'+s.value+' ' if isinstance(s,EscapedIdentifier)
                    else '*' if isinstance(s,WildcardSingle) else '**' for s in selector.segments)


def literal_path(path: tuple[str, ...]) -> HierarchicalSelector:
    return HierarchicalSelector(tuple(Identifier(v) if _IDENTIFIER.fullmatch(v) else EscapedIdentifier(v) for v in path))


def selector_matches(selector: HierarchicalSelector, path: tuple[str, ...]) -> bool:
    # Iterative state expansion avoids recursive stack growth for deep hierarchies.
    reachable={0}
    for segment in selector.segments:
        if isinstance(segment,WildcardRecursive):
            reachable=set(range(min(reachable),len(path)+1)) if reachable else set()
        else:
            reachable={i+1 for i in reachable if i<len(path) and
                       (isinstance(segment,WildcardSingle) or segment.value==path[i])}
    return len(path) in reachable
