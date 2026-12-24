# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict safe configuration parsing with original token locations."""
import json
import math
import yaml
from amsforge.frontend.source import SourcePosition,SourceSpan
from .model import ConfigResult,ProbeConfig,ProbeRequest,ProbeDiagnostic


def parse_probe_config(content: bytes, *, format: str, source_path: str) -> ConfigResult:
    positions={}
    default=SourceSpan(source_path,SourcePosition(0,1,1),SourcePosition(0,1,1))
    text=''
    def span(node):
        return SourceSpan(source_path,SourcePosition(node.start_mark.index,node.start_mark.line+1,node.start_mark.column+1),
                          SourcePosition(node.end_mark.index,node.end_mark.line+1,node.end_mark.column+1))
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('duplicate JSON key '+key)
            result[key]=value
        return result
    try:
        text=content.decode('utf-8')
        if format not in ('json','yaml'):raise ValueError('expected JSON or YAML configuration')
        if format=='json':
            json.loads(text,object_pairs_hook=pairs,parse_constant=lambda v: (_ for _ in ()).throw(ValueError('nonfinite JSON value')))
        loader=yaml.SafeLoader(text)
        try:
            root=loader.get_single_node()
            active=set();count=0
            def unpack(node,path=(),depth=0):
                nonlocal count
                if node is None:raise ValueError('configuration is empty')
                positions[path]=span(node)
                if depth>128 or id(node) in active:raise ValueError('configuration nesting limit or cyclic alias')
                count+=1
                if count>100000:raise ValueError('configuration expansion limit')
                active.add(id(node))
                try:
                    if isinstance(node,yaml.MappingNode):
                        if node.tag!='tag:yaml.org,2002:map':raise ValueError('unsupported YAML mapping tag')
                        result={}
                        for key,value in node.value:
                            if not isinstance(key,yaml.ScalarNode):raise ValueError('configuration keys must be strings')
                            name=json.loads(text[key.start_mark.index:key.end_mark.index]) if format=='json' else loader.construct_object(key)
                            if type(name) is not str:raise ValueError('configuration keys must be strings')
                            if name in result:raise ValueError('duplicate mapping key '+name)
                            result[name]=unpack(value,(*path,name),depth+1)
                        return result
                    if isinstance(node,yaml.SequenceNode):
                        if node.tag!='tag:yaml.org,2002:seq':raise ValueError('unsupported YAML sequence tag')
                        return [unpack(child,(*path,index),depth+1) for index,child in enumerate(node.value)]
                    if node.tag not in {'tag:yaml.org,2002:'+t for t in ('str','null','bool','int','float')}:
                        raise ValueError('unsupported YAML scalar tag')
                    value=json.loads(text[node.start_mark.index:node.end_mark.index]) if format=='json' else loader.construct_object(node)
                    if type(value) is float and not math.isfinite(value):raise ValueError('nonfinite configuration number')
                    return value
                finally: active.remove(id(node))
            data=unpack(root)
        finally:loader.dispose()
    except (UnicodeError,ValueError,yaml.YAMLError,RecursionError) as exc:
        mark=getattr(exc,'problem_mark',None)
        if mark is not None:
            default=SourceSpan(source_path,SourcePosition(mark.index,mark.line+1,mark.column+1),SourcePosition(mark.index,mark.line+1,mark.column+1))
        return ConfigResult(None,(ProbeDiagnostic('PROBE_CONFIG',str(exc),source_location=default,hint='Use a strict schema 1.0 probe configuration.'),))
    errors=[]
    def fail(message,path=()):
        errors.append(ProbeDiagnostic('PROBE_CONFIG',message,source_location=positions.get(path,default)))
    if type(data) is not dict or set(data)!={'schema_version','probes'}:
        fail('expected exactly schema_version and probes')
    elif data['schema_version']!='1.0':fail('unsupported configuration version',('schema_version',))
    elif type(data['probes']) is not list or not data['probes']:fail('probes must be a nonempty array',('probes',))
    else:
        requests=[]
        for index,probe in enumerate(data['probes']):
            path=('probes',index)
            if type(probe) is not dict or set(probe)!={'select','operation'}:
                fail('expected exactly select and operation',path);continue
            if any(type(probe[k]) is not str or not probe[k] for k in ('select','operation')):
                fail('select and operation must be nonempty strings',path);continue
            requests.append(ProbeRequest(probe['select'],probe['operation'],positions[(*path,'select')]))
        if not errors:return ConfigResult(ProbeConfig(tuple(requests)))
    return ConfigResult(None,tuple(errors))
