# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Drain bounded native execution into passive reference-format consumers."""
import json
import math
import re
import struct
from contextlib import nullcontext
from amsforge.performance.collect import current_collector,measured
from amsforge.ir.model import IRModule
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.observation import EventCommit
from .lower import lower_eligible
from .loader import load_runtime,RustEngineError
from .templates import derive_templates
from .wire import decode_wire

_HEADER_KEYS={'protocol','status','completed_dispatches','event_lines','event_bytes','assignment_lines','assignment_bytes',
  'commit_count','sequence_start','first_event','last_event','commits','error'}
_PHASES={'active':0,'nonblocking-update':1}
_MAX_RECORDS=1024
_MAX_BYTES=1048576
_MAX_DISPATCHES=4096
_ENCODER=json.JSONEncoder(sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def _natural(value):return type(value) is int and value>=0


def _shape(row,keys):
    if type(row) is not dict or set(row)!=set(keys):raise RustEngineError('Malformed Rust output record.')


class RustEventSession:
    def __init__(self,module:IRModule,*,max_events_per_tick:int=10000,event_sink,assignment_sink,on_commit=None,commit_targets=None):
        self.module=module
        self._program=lower_eligible(module)
        if type(max_events_per_tick) is not int or max_events_per_tick<=0:
            raise EventExecutionError('max_events_per_tick must be a positive integer',module.span)
        if on_commit is not None and not callable(on_commit):raise ValueError('on_commit must be callable')
        self._events,self._assignments,self._on_commit=event_sink,assignment_sink,on_commit
        self._terminal=False;self._draining=False;self._horizon=-1;self._sequence=0
        self._last_order=None
        self._declarations={d.name:d for d in module.declarations}
        data=json.loads(self._program.payload)
        self._statements={s['id'] for b in data['blocks'] for s in b}
        self._processes={p.id for p in module.event_processes}
        if on_commit is None:watched=[]
        elif commit_targets is None:watched=None
        else:
            watched=sorted(commit_targets)
            if any(name not in self._declarations for name in watched):raise ValueError('commit_targets must name declared variables')
        self._watched=None if watched is None else frozenset(watched)
        render_event=getattr(event_sink,'render',_ENCODER.encode);render_assignment=getattr(assignment_sink,'render',_ENCODER.encode)
        templates=derive_templates(data,render_event,render_assignment,data['declarations'])
        try:self._core=load_runtime().Core(self._program.payload,templates=templates,watched=watched,max_events_per_tick=max_events_per_tick)
        except ValueError as e:
            if len(e.args)==3 and e.args[0]=='execution' and _natural(e.args[2]) and e.args[2]<len(self._program.spans):
                raise EventExecutionError(e.args[1],self._program.spans[e.args[2]]) from e
            if len(e.args)==3 and e.args[0]=='program' and _natural(e.args[2]) and e.args[2]<len(self._program.spans):
                where=self._program.spans[e.args[2]]
                raise RustEngineError(f'Rust event engine rejected its instruction program: {e.args[1]} at {where.path}:{where.start.line}:{where.start.column}') from e
            raise RustEngineError('Rust event engine rejected its instruction program: '+str(e)) from e

    def _check(self):
        if self._terminal:raise EventExecutionError('event session is terminal',self.module.span)
        if self._draining:raise RustEngineError('Rust output batch has not been drained.')

    def initial_state(self)->dict:
        self._check()
        return self._validated_state(decode_wire(self._core.initial_state()))

    def next_time(self)->int|None:
        self._check()
        value=self._core.next_time()
        if value is not None and not _natural(value):raise RustEngineError('Invalid Rust next time.')
        return value

    def _value(self,target,value,*,initialized=True):
        d=self._declarations.get(target)
        if d is None:raise RustEngineError('Unknown Rust output target.')
        if value is None and not initialized:return
        if d.value_type=='integer':
            if type(value) is not int or not -(1<<31)<=value<(1<<31):raise RustEngineError('Invalid Rust integer value.')
        elif type(value) is not float or not math.isfinite(value):raise RustEngineError('Invalid Rust real value.')

    def _validated_state(self,state):
        if type(state) is not dict or set(state)!=set(self._declarations):raise RustEngineError('Invalid Rust state inventory.')
        for name,value in state.items():self._value(name,value,initialized=value is not None)
        return state

    @staticmethod
    def _canonical(text,*,what):
        if type(text) is not str or not re.fullmatch(r'0|[1-9][0-9]*',text):raise RustEngineError('Invalid Rust '+what+'.')
        return int(text)

    def _coordinate(self,raw):
        if type(raw) is not list or len(raw)!=4 or raw[2] not in (0,1) or type(raw[2]) is not int:raise RustEngineError('Invalid Rust event coordinates.')
        return (self._canonical(raw[0],what='tick'),self._canonical(raw[1],what='delta'),raw[2],self._canonical(raw[3],what='insertion sequence'))

    def _parse_frame(self,payload,max_records):
        view=memoryview(payload)
        if len(view)<4:raise RustEngineError('Truncated Rust batch frame.')
        header_length=int.from_bytes(view[:4],'little')
        if 4+header_length>len(view):raise RustEngineError('Invalid Rust batch header length.')
        def reject(_):raise ValueError('Rust batch headers carry only integers and strings.')
        try:header=json.loads(bytes(view[4:4+header_length]),parse_float=reject,parse_constant=reject)
        except (ValueError,UnicodeError,RecursionError) as e:raise RustEngineError('Invalid Rust batch header.') from e
        if type(header) is not dict or set(header)!=_HEADER_KEYS or header['protocol']!=4 or type(header['protocol']) is not int:raise RustEngineError('Malformed Rust batch header.')
        counts={k:header[k] for k in ('completed_dispatches','event_lines','event_bytes','assignment_lines','assignment_bytes','commit_count')}
        if not all(_natural(v) for v in counts.values()):raise RustEngineError('Invalid Rust batch counts.')
        if header['status'] not in ('batch','horizon','empty','error') or counts['completed_dispatches']>_MAX_DISPATCHES:raise RustEngineError('Invalid Rust batch status.')
        if 4+header_length+counts['event_bytes']+counts['assignment_bytes']!=len(view):raise RustEngineError('Rust batch frame length mismatch.')
        events=view[4+header_length:4+header_length+counts['event_bytes']];assignments=view[4+header_length+counts['event_bytes']:]
        for blob,lines in ((events,counts['event_lines']),(assignments,counts['assignment_lines'])):
            if len(blob)!=0 and blob[-1]!=10 or bytes(blob).count(b'\n')!=lines or (lines==0)!=(len(blob)==0):raise RustEngineError('Rust trace line count mismatch.')
        if counts['assignment_lines']!=counts['commit_count']:raise RustEngineError('Rust assignment and commit counts differ.')
        records=counts['event_lines']+counts['assignment_lines']+counts['commit_count']
        if records>max(max_records,2) or (len(view)>_MAX_BYTES and records>2):raise RustEngineError('Invalid Rust batch bounds.')
        return header,counts,events,assignments

    def _check_ordering(self,header,counts):
        first,last=header['first_event'],header['last_event']
        if counts['event_lines']==0:
            if first is not None or last is not None:raise RustEngineError('Invalid Rust event coordinates.')
            return
        first,last=self._coordinate(first),self._coordinate(last)
        if last<first or (counts['event_lines']==1)!=(first==last) or (self._last_order is not None and first<=self._last_order):raise RustEngineError('Rust event order regressed.')
        self._last_order=last

    def _deliver_commits(self,header,counts):
        start=self._canonical(header['sequence_start'],what='commit sequence')
        if start!=self._sequence:raise RustEngineError('Rust commit sequence is not continuous.')
        tuples=header['commits']
        if type(tuples) is not list or len(tuples)>counts['commit_count'] or (self._watched is None and len(tuples)!=counts['commit_count']):raise RustEngineError('Invalid Rust commit delivery.')
        previous=start-1
        for item in tuples:
            if type(item) is not list or len(item)!=10:raise RustEngineError('Malformed Rust commit tuple.')
            target,kind,text,tick,sequence,delta,phase,process_id,statement_id,insertion=item
            if target not in self._declarations or (self._watched is not None and target not in self._watched):raise RustEngineError('Unexpected Rust commit target.')
            sequence=self._canonical(sequence,what='commit sequence')
            if not previous<sequence<start+counts['commit_count']:raise RustEngineError('Rust commit sequence is not continuous.')
            previous=sequence
            if phase not in _PHASES or process_id not in self._processes or statement_id not in self._statements:raise RustEngineError('Invalid Rust commit identity.')
            if kind=='i':
                if type(text) is not str or not re.fullmatch(r'-?(0|[1-9][0-9]*)',text):raise RustEngineError('Invalid Rust integer value.')
                value=int(text)
            elif kind=='r' and type(text) is str and re.fullmatch(r'[0-9a-f]{16}',text):value=struct.unpack('>d',bytes.fromhex(text))[0]
            else:raise RustEngineError('Invalid Rust commit value.')
            self._value(target,value)
            self._on_commit(EventCommit(target,value,self._canonical(tick,what='tick'),sequence,self._canonical(delta,what='delta'),phase,
                process_id,statement_id,None,self._canonical(insertion,what='insertion sequence'),None))
        self._sequence=start+counts['commit_count']

    @staticmethod
    def _write(sink,blob,count):
        if hasattr(sink,'write_lines'):sink.write_lines(blob,count);return
        try:
            for line in bytes(blob).split(b'\n')[:-1]:sink.append(json.loads(line))
        except (ValueError,UnicodeError,RecursionError) as e:raise RustEngineError('Invalid Rust trace line.') from e

    def _apply_frame(self,header,counts,events,assignments):
        self._check_ordering(header,counts)
        if counts['event_lines']:self._write(self._events,events,counts['event_lines'])
        if counts['assignment_lines']:self._write(self._assignments,assignments,counts['assignment_lines'])
        self._deliver_commits(header,counts)
        error=header['error']
        if (error is None)!=(header['status']!='error'):raise RustEngineError('Rust error status and record disagree.')
        if error is not None:
            if type(error) is not dict or set(error)!={'category','message','span_index'}:raise RustEngineError('Malformed Rust error record.')
            if error['category'] not in ('execution','engine') or type(error['message']) is not str or not _natural(error['span_index']) or error['span_index']>=len(self._program.spans):
                raise RustEngineError('Invalid Rust error record.')
            if error['category']=='execution':raise EventExecutionError(error['message'],self._program.spans[error['span_index']])
            raise RustEngineError(error['message'])

    @measured('execution')
    def run_through(self,until_tick:int)->None:
        self._check()
        if type(until_tick) is not int or until_tick<0:raise EventExecutionError('until_tick must be a nonnegative integer',self.module.span)
        if until_tick<self._horizon:raise EventExecutionError('event session horizon cannot move backwards',self.module.span)
        self._horizon=until_tick;self._draining=True
        collector=current_collector()
        try:
            while True:
                try:
                    with collector.scope("rust.advance") if collector is not None else nullcontext():
                        batch=self._core.advance(until_tick)
                except (KeyboardInterrupt,SystemExit):raise
                except BaseException as e:raise RustEngineError('Rust event engine advancement failed: '+str(e)) from e
                if batch.status not in ('batch','horizon','empty','error') or not _natural(batch.completed_dispatches) or batch.completed_dispatches>_MAX_DISPATCHES:
                    raise RustEngineError('Invalid Rust batch status.')
                if collector is not None:
                    collector.count("rust.batch");collector.count("des.dispatch",batch.completed_dispatches)
                    collector.count("rust.transfer_bytes",len(batch.payload))
                header,counts,events,assignments=self._parse_frame(batch.payload,_MAX_RECORDS)
                if header['status']!=batch.status or counts['completed_dispatches']!=batch.completed_dispatches:raise RustEngineError('Rust batch status disagrees with its header.')
                if batch.status=='batch' and not (counts['event_lines'] or counts['assignment_lines']) and batch.completed_dispatches==0:raise RustEngineError('Rust batch made no progress.')
                with collector.scope("rust.replay") if collector is not None else nullcontext():
                    self._apply_frame(header,counts,events,assignments)
                if batch.status!='batch':break
        except BaseException:
            self.close();raise
        finally:self._draining=False

    def state_json(self)->str:
        self._check()
        snapshot=decode_wire(self._core.snapshot())
        state=self._validated_state(snapshot['state'])
        out=dict(schema_version='1.0',module=self.module.name,tick=snapshot['tick'],declarations=[
            dict(name=d.name,kind=d.kind,value_type=d.value_type.value,initialized=state[d.name] is not None,value=state[d.name]) for d in self.module.declarations])
        return json.dumps(out,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n'

    def close(self)->None:
        self._terminal=True
        try:self._core.close()
        except BaseException:pass
