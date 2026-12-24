# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Byte identity uses the current reference encoders, never edited golden data."""
import json
import os
from pathlib import Path
import subprocess
import struct
from tests.backend.test_native_cosim_abi import pinned_native_environment


def test_native_canonical_output_matches_reference(pinned_native_environment,tmp_path):
    root=Path(__file__).resolve().parents[2]
    run=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','output','canonical_rows_match_python_bytes','--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_OUTPUT_CAPTURE=str(tmp_path)),capture_output=True,text=True,timeout=90)
    assert run.returncode==0,run.stdout+run.stderr
    render=lambda row,ascii=False:(json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=ascii,allow_nan=False)+'\n').encode()
    messages=['café😀','\n"\\\0\x7f','line\r\tend']
    assert (tmp_path/'messages.ndjson').read_bytes()==b''.join(render({'message':s}) for s in messages)
    assignment=dict(bridge_id='drive',delta=2,effective_time=dict(numerator=1,denominator=3),nominal_time=dict(numerator=1,denominator=4),process_id='p0',statement_id='s0',target='café',time=dict(numerator=1,denominator=3),value=-0.0)
    assert (tmp_path/'assignments.ndjson').read_bytes()==render(assignment)
    t=dict(numerator=1,denominator=(1<<4096)+1)
    values=[0.,-0.,struct.unpack('>d',bytes.fromhex('0000000000000001'))[0],1e-5,1e16,1.2345678901234567]
    assert (tmp_path/'voltages.ndjson').read_bytes()==b''.join(render(dict(time=t,voltages={'v(Ω)':v,'v(a)':float(i)})) for i,v in enumerate(values))
    state=dict(schema_version='1.0',module='café',final_time=t,declarations=[dict(name='Ω😀',initialized=False,value=None),dict(name='negative_zero',initialized=True,value=-0.0)])
    assert (tmp_path/'state.json').read_bytes()==render(state,True)


def test_native_shared_observers_match_reference(pinned_native_environment,tmp_path):
    root=Path(__file__).resolve().parents[2]
    run=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','output','shared_observers_emit_reference_streams','--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_OUTPUT_CAPTURE=str(tmp_path)),capture_output=True,text=True,timeout=90)
    assert run.returncode==0,run.stdout+run.stderr
    from amsforge.runtime.trace_sink import TraceSink
    t=dict(numerator=1,denominator=3);nominal=dict(numerator=1,denominator=4)
    rows={
        'events.ndjson':[dict(delta=2,effective_time=t,event_id='p0',insertion_sequence=7,nominal_time=nominal,phase='nonblocking-update')],
        'assignments.ndjson':[dict(bridge_id='drive',delta=2,effective_time=t,nominal_time=nominal,process_id='p0',statement_id='s0',target='café',time=t,value=-0.0)],
        'synchronization.ndjson':[dict(bridge_id='sense',iteration=2,operation='a2d-commit',time=t,value=1),dict(body_id='pc',direction=-1,iteration=2,monitor_id='c0',observation_id=17,operation='cross-activate',time=t)],
        'sampled-voltages.ndjson':[dict(bridge_id='held',target='Ω',time=t,value=-0.0)],
        'voltages.ndjson':[dict(time=t,voltages={'v(ctl)':-0.0})],
        'ngspice-messages.ndjson':[dict(message='owned callback')],
        'source-cross-notifications.ndjson':[dict(direction=-1,monitor_id='c0',observation_id=17,time=t)],
        'cdr-grid-raw.ndjson':[dict(time=t,voltage=-0.0)]}
    for filename,records in rows.items():
        sink=TraceSink(tmp_path)
        for row in records:sink.append(row)
        assert (tmp_path/filename).read_bytes()==sink.finish().read_bytes()
        sink.abort()
    state=dict(schema_version='1.0',module='café',final_time=t,declarations=[dict(initialized=True,name='Ω',value=-0.0)])
    assert (tmp_path/'state.json').read_bytes()==(json.dumps(state,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
