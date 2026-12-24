# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compare native complete gzip bytes and metadata with the current reference."""
from fractions import Fraction as F
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tests.backend.test_native_cosim_abi import pinned_native_environment


def test_native_gzip_and_metadata_match_reference(pinned_native_environment,make_context,tmp_path):
    from amsforge.probes import ProbeConfig,ProbeRequest,build_probe_environment,standard_operations,validate_probes
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.recording.model import RecordingPolicy,Observation,RecordingMetadata
    from amsforge.probes.recording.codec import encode_observation,render_recording_metadata
    from amsforge.probes.recording.sink import RecordingSink
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.prepared_mixed.payload import pack
    context=make_context('module top; integer x; initial x=1; endmodule')
    environment=build_probe_environment(context,deck_bytes=None)
    plan=validate_probes(context,ProbeConfig((ProbeRequest('top.x','event_value'),)),registry=standard_operations(),environment=environment).probe_plan
    prepared=prepare_recording(context,plan,RecordingPolicy(False),environment=environment,horizon=F(10000))
    (tmp_path/'prepared.json').write_text(json.dumps(pack(prepared),sort_keys=True,separators=(',',':')))
    sid=prepared.signals[0].signal_id
    rows=[Observation(0,sid,'event_value','initial','integer',False,None,physical_time=F(0))]
    rows += [Observation(i,sid,'event_value','event_commit','integer',True,i,physical_time=F(i,3),delta=i%3,phase='active' if i%2 else 'nonblocking-update',source_sequence=i,references=(('process_id','p0'),('statement_id','s'+str(i)),('nominal_time',str(F(i,3))))) for i in range(1,4001)]
    from dataclasses import replace
    boundary=replace(rows[17],references=(*rows[17].references,('payload','')))
    padding=1048576-len(encode_observation(boundary))
    rows[17]=replace(boundary,references=(*boundary.references[:-1],('payload','x'*padding)))
    assert len(encode_observation(rows[17]))==1048576
    (tmp_path/'rows.ndjson').write_bytes(b''.join(encode_observation(row) for row in rows))
    native=tmp_path/'native';native.mkdir()
    root=Path(__file__).resolve().parents[2]
    run=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','recording','native_gzip_matches_python_bytes','--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_RECORDING_CASE=str(tmp_path)),text=True,capture_output=True,timeout=120)
    assert run.returncode==0,run.stdout+run.stderr
    sink=RecordingSink(tmp_path)
    for row in rows:sink.append(row)
    path=sink.finish();expected=path.read_bytes();actual=(native/'probe-observations.ndjson.gz').read_bytes()
    import zlib
    identity=json.loads((tmp_path/'zlib.json').read_bytes())
    libraries={Path(line.split()[-1]).resolve() for line in Path('/proc/self/maps').read_text().splitlines() if '/libz.so.' in line}
    assert len(libraries)==1
    assert identity['version']==zlib.ZLIB_RUNTIME_VERSION
    assert identity['library_sha256']==hashlib.sha256(next(iter(libraries)).read_bytes()).hexdigest()
    assert actual==expected
    assert actual[4:8]==b'\0'*4 and actual[3]==0 and actual[8:10]==b'\x00\xff'
    metadata=RecordingMetadata(prepared.signals,plan,prepared.policy,(),'probe-observations.ndjson.gz',hashlib.sha256(expected).hexdigest(),sink.total_count,sink.counts,capture_evidence=(('event_commit_contract','passive-commit-v1'),('bridge_transfer_contract','passive-transfer-v1')))
    assert (native/'probe-recording.json').read_bytes()==render_recording_metadata(metadata)
    assert len(list(RecordingReader(native,require_manifest=False).iter_observations()))==len(rows)
    _check_corrupt_recordings(tmp_path,rows)
    _run_native(tmp_path,'invalid_append_is_terminal_and_unsealed_outputs_are_removed')
    sink.abort()


def test_native_passive_observers_match_reference(pinned_native_environment,mixed_context,tmp_path):
    from dataclasses import replace
    from types import SimpleNamespace as NS
    from amsforge.probes import ProbeConfig,ProbeRequest,build_probe_environment,standard_operations,validate_probes
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.recording.model import RecordingPolicy
    from amsforge.backends.ngspice.probe_recording import resolve_recording_voltages
    from amsforge.probes.recording.recorder import ProbeRecorder
    from amsforge.probes.recording.sink import RecordingSink
    from amsforge.prepared_mixed.payload import pack
    deck=b'N1 out af_instance\n'
    environment=build_probe_environment(mixed_context,deck_bytes=deck)
    # Use the inventory's public canonical bridge path rather than guessing syntax.
    from amsforge.probes.inventory import get_signal_inventory
    bridge=next(s for s in get_signal_inventory(mixed_context).signals if s.kind=='bridge_signal')
    requests=(ProbeRequest('top.control_sample','event_value'),ProbeRequest('top.p','voltage'),ProbeRequest('.'.join(bridge.canonical_path),'bridge_value'))
    result=validate_probes(mixed_context,ProbeConfig(requests),registry=standard_operations(),environment=environment)
    assert result.status=='valid',result.diagnostics
    prepared=prepare_recording(mixed_context,result.probe_plan,RecordingPolicy(True,(F(0),F(1))),environment=environment,horizon=F(10000))
    prepared=replace(prepared,analog_bindings=resolve_recording_voltages(mixed_context,prepared,deck_bytes=deck))
    (tmp_path/'prepared.json').write_text(json.dumps(pack(prepared),sort_keys=True,separators=(',',':')))
    (tmp_path/'native').mkdir()
    run=subprocess.run(['cargo','test','--manifest-path',str(Path(__file__).resolve().parents[2]/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','recording','passive_observers_match_python_recording','--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_RECORDING_CASE=str(tmp_path)),text=True,capture_output=True,timeout=120)
    assert run.returncode==0,run.stdout+run.stderr
    sink=RecordingSink(tmp_path);recorder=ProbeRecorder(prepared,sink)
    recorder.record_initial({b.target:None for b in prepared.event_bindings},time=F(0))
    def analog(n,requested=False):
        for b in prepared.analog_bindings:
            recorder.on_analog(NS(key=b.key,value=-0.,native_time_hex=float(n).hex(),acquisition='requested_analog' if requested else 'accepted_analog',requested_time=F(n) if requested else None,evidence=(('native_contract','raw-CKTdump-after-accept-v1'),('endpoint_policy','existing-native-roundoff-normalization')) if requested else (('native_observation',n),('native_contract','raw-CKTdump-after-accept-v1'))))
    analog(0);analog(0,True)
    for i,nominal in enumerate((None,F(1,4))):
        for b in prepared.event_bindings:
            recorder.on_commit(NS(target=b.target,value=-0.,time=F(1,3),nominal_time=nominal,sequence=i+1,delta=2 if nominal else None,phase='nonblocking-update' if nominal else None,process_id='p0' if nominal else 'bridge:sample',statement_id='s0' if nominal else 'sampled-real',bridge_id='sample',insertion_sequence=7 if nominal else None))
    for i,b in enumerate(prepared.bridge_bindings):recorder.on_bridge_transfer(NS(bridge_id=b.bridge_id,direction='sampled_real',value=1,time=F(1,3),iteration=2,sequence=i))
    analog(1);analog(1,True)
    assert (tmp_path/'native/probe-observations.ndjson.gz').read_bytes()==sink.finish().read_bytes()
    from amsforge.probes.recording.reader import RecordingReader
    assert len(list(RecordingReader(tmp_path/'native',require_manifest=False).iter_observations()))==sink.total_count
    _check_corrupt_analog_recordings(tmp_path)
    _run_native(tmp_path,'invalid_recording_observer_order_is_terminal')
    sink.abort()


def _run_native(root,name):
    run=subprocess.run(['cargo','test','--manifest-path',str(Path(__file__).resolve().parents[2]/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','recording',name,'--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_RECORDING_CASE=str(root)),text=True,capture_output=True,timeout=120)
    assert run.returncode==0,run.stdout+run.stderr


def test_native_rejects_rehashed_wrong_types(pinned_native_environment,make_context,tmp_path):
    from dataclasses import replace
    from amsforge.probes import ProbeConfig,ProbeRequest,build_probe_environment,standard_operations,validate_probes
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.recording.model import RecordingPolicy
    from amsforge.probes.fingerprints import plan_fingerprint
    from amsforge.probes.canonical import semantic_digest
    from amsforge.prepared_mixed.payload import pack
    context=make_context();environment=build_probe_environment(context,deck_bytes=None)
    plan=validate_probes(context,ProbeConfig((ProbeRequest('top.x','event_value'),)),registry=standard_operations(),environment=environment).probe_plan
    prepared=prepare_recording(context,plan,RecordingPolicy(False),environment=environment,horizon=F(10000))
    bad=tmp_path/'bad-prepared';bad.mkdir()
    candidates=[replace(plan,requests=(replace(plan.requests[0],source_location=False),)),replace(plan,probes=(replace(plan.probes[0],entity_key=(False,{'_type':'WildcardSingle'})),)),replace(plan,bindings=tuple(replace(b,role=False) for b in plan.bindings)),replace(plan,capabilities=tuple(replace(c,constraints=(False,)) for c in plan.capabilities)),replace(plan,probes=(replace(plan.probes[0],selection_sources=(replace(plan.probes[0].selection_sources[0],original_selector=False),)),))]
    for i,p in enumerate(candidates):
        try:
            p=replace(p,fingerprint=plan_fingerprint(p))
            changed=replace(prepared,plan=p,fingerprint=semantic_digest('recording-preparation-v1',(p.fingerprint,(False,(),None))))
            data=pack(changed)
        except (TypeError,ValueError):continue
        (bad/f'{i}.json').write_text(json.dumps(data))
    assert len(list(bad.iterdir()))>=4
    _run_native(tmp_path,'rejects_rehashed_malformed_preparation')


def _check_corrupt_recordings(root,rows):
    import copy
    import gzip
    native=root/'native';bad=root/'bad-output';bad.mkdir()
    original=json.loads((native/'probe-recording.json').read_bytes())
    raw=gzip.decompress((native/'probe-observations.ndjson.gz').read_bytes())
    lines=raw.splitlines(keepends=True)
    def save(name,stream=None,metadata=None):
        path=bad/name;path.mkdir()
        data=(native/'probe-observations.ndjson.gz').read_bytes() if stream is None else stream
        meta=copy.deepcopy(original) if metadata is None else metadata
        if stream is not None:meta['stream_sha256']=hashlib.sha256(data).hexdigest()
        (path/'probe-observations.ndjson.gz').write_bytes(data)
        (path/'probe-recording.json').write_text(json.dumps(meta))
        return path
    stream=(native/'probe-observations.ndjson.gz').read_bytes()
    save('truncated',stream[:-6]);save('bad-trailer',stream[:-5]+bytes([stream[-5]^1])+stream[-4:]);save('trailing-garbage',stream+b'garbage')
    for name,change in [('unknown-signal',{'signal_id':'sig_'+'f'*64}),('gap',{'sequence':7}),('duplicate-sequence',{'sequence':0}),('wrong-scalar',{'value':1.0}),('unknown-field',{'extra':True}),('duplicate-refs',{'references':[['x',1],['x',2]]})]:
        row=json.loads(lines[1]);row.update(change)
        changed=lines.copy();changed[1]=(json.dumps(row)+'\n').encode()
        save(name,gzip.compress(b''.join(changed),mtime=0))
    save('missing-newline',gzip.compress(raw[:-1],mtime=0))
    save('oversized-row',gzip.compress(lines[0]+b' '*1048577+b'\n',mtime=0))
    row=json.loads(lines[0]);row['physical_time']['numerator']=1
    save('nonzero-initial',gzip.compress((json.dumps(row)+'\n').encode()+b''.join(lines[1:]),mtime=0))
    for name,change in [('bad-count',{'total_count':4002}),('unknown-metadata',{'extra':True})]:
        meta=copy.deepcopy(original);meta.update(change);save(name,metadata=meta)
    meta=copy.deepcopy(original);meta['plan']['requests'][0]['source_location']=False;save('rehashed-wrong-plan-type',metadata=meta)
    meta=copy.deepcopy(original);meta['stream_sha256']='f'*64;save('wrong-digest',metadata=meta)
    path=save('symlink-stream');(path/'probe-observations.ndjson.gz').unlink();(path/'probe-observations.ndjson.gz').symlink_to(native/'probe-observations.ndjson.gz')
    path=save('symlink-metadata');(path/'probe-recording.json').unlink();(path/'probe-recording.json').symlink_to(native/'probe-recording.json')
    path=save('oversized-metadata');(path/'probe-recording.json').write_bytes(b' '* (16*1048576+1))
    _run_native(root,'rejects_corrupted_recordings')


def test_native_codec_extremes_match_reference(pinned_native_environment,tmp_path):
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.codec import encode_observation
    sid='sig_'+'a'*64
    rows=[Observation(0,sid,'event_value','initial','integer',False,None,physical_time=F(0))]
    for i,v in enumerate((0.,-0.,5e-324,1e-5,1e16,1.2345678901234567,1.7976931348623157e308),1):
        rows.append(Observation(i,sid,'event_value','event_commit','real',True,v,physical_time=F(1,2**4096+1),delta=2**256,phase='nonblocking-update',source_sequence=2**300+i,references=(('process_id','caféΩ😀'),('insertion_sequence',2**200))))
    rows.append(Observation(8,sid,'bridge_value','bridge_transfer','integer',True,-2**1024,physical_time=F(1,3),references=(('bridge_id','b'),)))
    (tmp_path/'codec.ndjson').write_bytes(b''.join(map(encode_observation,rows)))
    _run_native(tmp_path,'codec_rows_match_python')


def _check_corrupt_analog_recordings(root):
    import gzip
    native=root/'native';bad=root/'bad-output';bad.mkdir()
    original=json.loads((native/'probe-recording.json').read_bytes())
    rows=[json.loads(line) for line in gzip.decompress((native/'probe-observations.ndjson.gz').read_bytes()).splitlines()]
    import copy
    for name,change in [('wrong-request',{'requested_time':{'numerator':1,'denominator':2}}),('stale-native',{'native_time_hex':float(2).hex()}),('missing-evidence',{'references':[]}),('wrong-endpoint-policy',{'references':[['native_contract','raw-CKTdump-after-accept-v1'],['endpoint_policy','invented']]})]:
        changed=copy.deepcopy(rows)
        row=next(r for r in changed if r['acquisition']=='requested_analog');row.update(change)
        path=bad/name;path.mkdir();data=gzip.compress(b''.join((json.dumps(r)+'\n').encode() for r in changed),mtime=0)
        meta=copy.deepcopy(original);meta['stream_sha256']=hashlib.sha256(data).hexdigest()
        (path/'probe-observations.ndjson.gz').write_bytes(data);(path/'probe-recording.json').write_text(json.dumps(meta))
    _run_native(root,'rejects_corrupted_recordings')
