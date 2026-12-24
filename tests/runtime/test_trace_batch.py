# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Canonical bounded trace batches and staged I/O failure behavior."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest
from amsforge.runtime.trace_sink import TraceSink


class StreamProbe:
    def __init__(self,stream):
        self.stream=stream
        self.writes=[]
    def __getattr__(self,name):return getattr(self.stream,name)
    def write(self,content):
        self.writes.append(content)
        return self.stream.write(content)
    def writelines(self,content):return self.stream.writelines(content)


@pytest.mark.parametrize('count',[1023,1024,1025])
def test_trace_flush_writes_one_canonical_bounded_batch(tmp_path,count):
    mapped=[]
    def mapper(row):
        mapped.append(row['sequence'])
        return {'sequence':row['sequence'],'nested':{'z':None,'a':'caf\u00e9\n"\\'}}
    sink=TraceSink(tmp_path,mapper=mapper);stream=StreamProbe(sink._stream);sink._stream=stream
    expected=[]
    for i in range(count):
        row={'sequence':i,'nested':{'z':None,'a':'caf\u00e9\n"\\'}}
        expected.append(json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n')
        sink.append({'sequence':i});assert sink.buffered_records<=1024
    content=sink.finish().read_text()
    assert content==''.join(expected)
    assert stream.writes==[''.join(expected[i:i+1024]) for i in range(0,count,1024)]
    assert mapped==list(range(count))
    assert sink.finish().read_text()==content
    with pytest.raises(ValueError):sink.append({'sequence':count})
    sink.abort()


@pytest.mark.parametrize('operation',['write','flush','fsync'])
def test_trace_batch_failure_cleanup(tmp_path,monkeypatch,operation):
    sink=TraceSink(tmp_path);stream=StreamProbe(sink._stream);sink._stream=stream
    sink.append({'sequence':0})
    def fail(*args):raise OSError('injected trace failure')
    with monkeypatch.context() as patch:
        if operation=='fsync':patch.setattr('os.fsync',fail)
        else:patch.setattr(stream,operation,fail)
        with pytest.raises(OSError,match='injected trace failure'):sink.finish()
        if operation=='write':assert sink.buffered_records==1
    sink.abort();assert not sink.path.exists()


def test_trace_independent_sinks_and_large_batch(tmp_path):
    def run(number):
        sink=TraceSink(tmp_path)
        records=[{'sequence':i,'owner':number,'value':'x'*(50000 if i==0 else 1)} for i in range(1100)]
        for row in records:sink.append(row)
        content=sink.finish().read_bytes();sink.abort()
        expected=''.join(json.dumps(r,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n' for r in records).encode()
        return content,expected
    with ThreadPoolExecutor(max_workers=4) as pool:
        for actual,expected in pool.map(run,range(4)):assert actual==expected
