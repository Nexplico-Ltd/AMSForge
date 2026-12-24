# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Prepared metadata is strict even when a producer supplies valid digests."""
import copy
import json
from fractions import Fraction
import pytest


REFERENCES=('module_ir','event_ir','physical_program','source_spans',
    'resolved_bridges','backend','runtime','recording','manifest_seed','artifacts','observations')


def descriptor_data():
    refs={name:'prepared/'+name+'.json' for name in REFERENCES}
    assets={path:dict(sha256='a'*64,size=1,role='prepared',logical_path=None,resolved_path=None)
            for path in refs.values()}
    for role,path,logical in [('source','inputs/source.vams','./λ.vams'),
            ('project','inputs/project.json','project.json'),
            ('bridges','inputs/bridges.json','bridges.json'),
            ('deck','inputs/deck.cir','deck.cir'),
            ('probe-plan','inputs/plan.json','plan.json'),
            ('recording-policy','inputs/recording-policy.json','policy.json')]:
        assets[path]=dict(sha256='b'*64,size=1,role=role,logical_path=logical,
                         resolved_path='/original/'+logical.removeprefix('./'))
    return dict(schema_version='1.0',kind='amsforge-prepared-mixed',nonce='paired-1',
                assets=dict(sorted(assets.items())),prepared=refs)


def test_prepared_roundtrip_preserves_logical_paths():
    from amsforge.prepared_mixed.codec import parse_descriptor,descriptor_bytes
    data=descriptor_data()
    parsed=parse_descriptor(json.dumps(data,ensure_ascii=False).encode())
    assert json.loads(descriptor_bytes(parsed))==data
    assert parsed.nonce=='paired-1'
    assets=dict(parsed.assets)
    assert assets['inputs/source.vams'].logical_path=='./λ.vams'
    assert assets['inputs/source.vams'].resolved_path=='/original/λ.vams'
    assert set(json.loads(descriptor_bytes(parsed))['prepared'])==set(REFERENCES)


@pytest.mark.parametrize('mutation', [
    'unknown-root','unknown-reference','unknown-asset','missing-reference','bad-role',
    'bool-size','negative-size','nonstring-hash','bad-hash','missing-file-reference',
    'wrong-reference-role','generated-logical-path','relative-resolved-path',
    'missing-project','unpaired-probes','zero-nonce','wrong-version','wrong-kind',
])
def test_rehashed_invalid_metadata_is_refused(mutation):
    from amsforge.prepared_mixed.codec import parse_descriptor
    data=descriptor_data()
    asset=data['assets']['inputs/source.vams']
    if mutation=='unknown-root':data['helper']=True
    elif mutation=='unknown-reference':data['prepared']['extra']='prepared/module_ir.json'
    elif mutation=='unknown-asset':asset['extra']=False
    elif mutation=='missing-reference':del data['prepared']['runtime']
    elif mutation=='bad-role':asset['role']='arbitrary'
    elif mutation=='bool-size':asset['size']=True
    elif mutation=='negative-size':asset['size']=-1
    elif mutation=='nonstring-hash':asset['sha256']=True
    elif mutation=='bad-hash':asset['sha256']='g'*64
    elif mutation=='missing-file-reference':data['prepared']['runtime']='prepared/missing.json'
    elif mutation=='wrong-reference-role':data['prepared']['runtime']='inputs/source.vams'
    elif mutation=='generated-logical-path':data['assets']['prepared/runtime.json']['logical_path']='runtime'
    elif mutation=='relative-resolved-path':asset['resolved_path']='relative.vams'
    elif mutation=='missing-project':del data['assets']['inputs/project.json']
    elif mutation=='unpaired-probes':
        del data['assets']['inputs/recording-policy.json']
    elif mutation=='zero-nonce':data['nonce']=''
    elif mutation=='wrong-version':data['schema_version']='1.3'
    elif mutation=='wrong-kind':data['kind']='captured-source-job'
    with pytest.raises(ValueError):parse_descriptor(json.dumps(data).encode())


@pytest.mark.parametrize('name',['../escape','/absolute','a/../b','a//b','./a','a\\b','a/','a/./b','a\x00b'])
def test_asset_paths_are_safe_without_normalizing(name):
    from amsforge.prepared_mixed.codec import parse_descriptor
    data=descriptor_data()
    data['assets'][name]=copy.deepcopy(data['assets']['inputs/source.vams'])
    with pytest.raises(ValueError):parse_descriptor(json.dumps(data).encode())


@pytest.mark.parametrize('raw',[
    b'{"schema_version":"1.0","schema_version":"1.0"}',
    b'{"assets":{"a":{"size":1,"size":2}}}',
    b'{"x":NaN}',b'{"x":Infinity}',b'{"x":1e9999}',b'{} trailing',b'\xff',
])
def test_duplicate_or_unknown_descriptor_keys_rejected(raw):
    from amsforge.prepared_mixed.codec import parse_descriptor
    with pytest.raises(ValueError):parse_descriptor(raw)


def test_descriptor_size_limit_is_checked_before_parsing():
    from amsforge.prepared_mixed.codec import parse_descriptor
    with pytest.raises(ValueError,match='16 MiB'):
        parse_descriptor(b' '*(16*1024*1024+1))


def test_null_recording_reference_is_valid():
    from amsforge.prepared_mixed.codec import parse_descriptor
    data=descriptor_data();data['prepared']['recording']=None
    del data['assets']['inputs/plan.json'];del data['assets']['inputs/recording-policy.json']
    assert parse_descriptor(json.dumps(data).encode()).prepared.recording is None


def test_unsupported_capability_rejected():
    from amsforge.prepared_mixed.codec import require_capabilities
    assert require_capabilities(['mixed-v1'],supported={'mixed-v1'})==('mixed-v1',)
    for required in (['mixed-v1','source-cross-v1'],['mixed-v1','mixed-v1'],[True],'mixed-v1'):
        with pytest.raises(ValueError):require_capabilities(required,supported={'mixed-v1'})


def test_exact_wire_values_remain_exact():
    from amsforge.prepared_mixed.codec import encode_prepared_time,decode_prepared_time
    time=Fraction(2**4096+1,2**4095+3)
    assert decode_prepared_time(encode_prepared_time(time))==time
    for raw in ([True,'1'],['01','1'],['2','2'],['1','0'],[1,2],['A','1']):
        with pytest.raises(ValueError):decode_prepared_time(raw)


@pytest.mark.parametrize('damage',['missing-inputs','missing-prepared-recording'])
def test_recording_metadata_and_original_inputs_must_agree(damage):
    from amsforge.prepared_mixed.codec import parse_descriptor
    data=descriptor_data()
    if damage=='missing-inputs':
        del data['assets']['inputs/plan.json'];del data['assets']['inputs/recording-policy.json']
    else:data['prepared']['recording']=None
    with pytest.raises(ValueError):parse_descriptor(json.dumps(data).encode())


def test_captured_in_memory_auxiliary_inputs_have_no_invented_paths():
    from amsforge.prepared_mixed.codec import parse_descriptor
    data=descriptor_data()
    for name in ('inputs/bridges.json','inputs/deck.cir'):
        data['assets'][name]['logical_path']=None
        data['assets'][name]['resolved_path']=None
    result=parse_descriptor(json.dumps(data).encode())
    assert dict(result.assets)['inputs/deck.cir'].resolved_path is None
