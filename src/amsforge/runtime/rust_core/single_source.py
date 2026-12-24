# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Bounded native execution with historical single-source JSON field order."""
import json
import os
from pathlib import Path
from .adapter import RustEventSession
from .loader import RustEngineError
from .provenance import runtime_identity
from amsforge.runtime.event_values import EventExecutionError


class _LegacySink:
    def __init__(self,path,*,event):
        self.stream=Path(path).open('w',encoding='utf-8',newline='\n')
        self.event=event
    def render(self,row):
        if self.event:
            row={k:row[k] for k in ('tick','delta','phase','insertion_sequence','event_id')}
        return json.dumps(row,sort_keys=not self.event,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    def append(self,row):
        self.stream.write(self.render(row)+'\n')
    def write_lines(self,blob,count):
        self.stream.flush();self.stream.buffer.write(blob)
    def finish(self):
        self.stream.flush();os.fsync(self.stream.fileno())
    def close(self):self.stream.close()


def run_rust_source(module,stage:Path,*,until_tick:int|None)->dict:
    if until_tick is None and any(p.kind=='always' for p in module.event_processes):
        raise EventExecutionError('always processes require until_tick',module.span)
    events=_LegacySink(stage/'events.ndjson',event=True)
    assignments=None;session=None
    try:
        assignments=_LegacySink(stage/'assignments.ndjson',event=False)
        session=RustEventSession(module,event_sink=events,assignment_sink=assignments)
        identity=runtime_identity()
        if until_tick is None:
            while session.next_time() is not None:session.run_through(session.next_time())
        else:session.run_through(until_tick)
        (stage/'state.json').write_text(session.state_json(),encoding='utf-8')
        events.finish();assignments.finish()
        if runtime_identity()!=identity:raise RustEngineError('Rust extension identity changed during execution.')
        return identity
    finally:
        if session is not None:session.close()
        if assignments is not None:assignments.close()
        events.close()
