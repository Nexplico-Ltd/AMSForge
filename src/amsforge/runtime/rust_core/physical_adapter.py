# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Bounded native physical execution with strict passive output consumers."""
from fractions import Fraction
import json
import math
from types import MappingProxyType
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.observation import EventCommit
from amsforge.runtime.physical_time import time_record
from .loader import load_runtime, RustEngineError
from .physical_lower import lower_physical
from .physical_wire import encode_time, decode_time
from .wire import encode_wire, decode_wire, decode_numeric

_MAX_RECORDS=1024
_MAX_DISPATCHES=4096
_MAX_BYTES=1048576
_HEADER={'protocol','status','completed_dispatches','event_lines','event_bytes','assignment_lines','assignment_bytes',
    'commit_count','sequence_start','first_event','last_event','commits','error'}
_COMMIT={'target','value','time','nominal_time','sequence','delta','phase','process_id','statement_id','bridge_id','insertion_sequence'}
_PHASES={'active':0,'nonblocking-update':1}

def _natural(value):return type(value) is int and value>=0
def _integer(raw):
    if type(raw) is not str or not raw or (len(raw)>1 and raw.startswith('0')) or any(c not in '0123456789abcdef' for c in raw):
        raise RustEngineError('Invalid Rust physical integer.')
    return int(raw,16)
def _json_pairs(items):
    result={}
    for key,value in items:
        if key in result:raise ValueError('duplicate JSON key')
        result[key]=value
    return result

def _reject_json_constant(value):raise ValueError('nonfinite JSON value')

def _json(content):
    return json.loads(content,object_pairs_hook=_json_pairs,parse_constant=_reject_json_constant)

class _FrameJSON:
    """Reuse strict decoder setup only within one physical frame."""
    def __init__(self):
        self._decode=json.JSONDecoder(object_pairs_hook=_json_pairs,parse_constant=_reject_json_constant).decode

    def read(self,content):
        # Match json.loads byte decoding, including BOMs and surrogate handling.
        return self._decode(content.decode(json.detect_encoding(content),'surrogatepass'))

def _time_record_key(raw):
    if type(raw) is not dict or set(raw)!={'numerator','denominator'} or not _natural(raw['numerator']) or type(raw['denominator']) is not int or raw['denominator']<=0:
        raise RustEngineError('Invalid Rust physical time record.')
    return raw['numerator'],raw['denominator']

def _time_record(raw):
    value=Fraction(*_time_record_key(raw))
    if time_record(value)!=raw:raise RustEngineError('Noncanonical Rust physical time record.')
    return value


class _FrameTimes:
    """Reuse canonical immutable times only for the lifetime of one frame."""
    def __init__(self):
        self._wire={}
        self._records={}

    def wire(self,raw):
        if type(raw) is not list or len(raw)!=2 or type(raw[0]) is not str or type(raw[1]) is not str:
            raise ValueError('invalid physical time encoding')
        key=raw[0],raw[1]
        value=self._wire.get(key)
        if value is None:
            value=decode_time(raw)
            self._wire[key]=value
        return value

    def record(self,raw):
        key=_time_record_key(raw)
        value=self._records.get(key)
        if value is None:
            value=_time_record(raw)
            self._records[key]=value
        return value

class RustPhysicalSession:
    def __init__(self,module,config,external_symbols,*,event_sink=None,assignment_sink=None,on_commit=None,prepared_program=None):
        self.module,self.config=module,config
        self._program=lower_physical(module,config,external_symbols) if prepared_program is None else prepared_program
        if prepared_program is not None:
            from .lower import LoweredProgram
            if not isinstance(prepared_program,LoweredProgram):raise ValueError('invalid prepared physical program')
            data=_json(prepared_program.payload)
            physical=data.get('physical',{})
            expected={'period':encode_time(config.tick_period_seconds),'horizon':encode_time(config.until_seconds),
                      'tolerance':encode_time(config.event_time_tolerance_seconds),'limit':format(config.max_events_per_time,'x'),
                      'external_symbols':list(external_symbols)}
            if (data.get('name')!=module.name or data.get('schema')!=module.schema_version
                    or data.get('spans')!=len(prepared_program.spans)
                    or any(physical.get(key)!=value for key,value in expected.items())):
                raise ValueError('prepared physical program does not match runtime')
        if on_commit is not None and not callable(on_commit):raise ValueError('on_commit must be callable')
        self._on_commit=on_commit
        self._events,self._assignments=event_sink,assignment_sink
        self._event_bytes,self._assignment_bytes=bytearray(),bytearray()
        self._terminal=False;self._busy=False;self._sequence=0;self._last_order=None
        self.current_time=Fraction(0)
        self._externals=frozenset(external_symbols)
        self._declarations={d.name:d for d in module.declarations}
        self._processes={p.id for p in module.event_processes}
        data=json.loads(self._program.payload)
        self._statements={s['id'] for b in data['blocks'] for s in b}
        try:self._core=load_runtime().PhysicalCore(self._program.payload)
        except ValueError as e:raise self._mapped(e) from e
        self._state=self._snapshot()
    @property
    def state(self):return MappingProxyType(self._state.copy())
    @property
    def terminal(self):return self._terminal
    def close(self):
        self._terminal=True
        self._core.close()
    def _check(self):
        if self._terminal:raise EventExecutionError('event session is terminal',self.module.span)
        if self._busy:raise RustEngineError('Rust output batch has not been drained.')
    def _mapped(self,error):
        if len(error.args)==3 and error.args[0]=='execution' and _natural(error.args[2]) and error.args[2]<len(self._program.spans):
            return EventExecutionError(error.args[1],self._program.spans[error.args[2]])
        return RustEngineError('Rust physical session rejected input: '+str(error))
    def _value(self,target,value,*,allow_uninitialized=False):
        declaration=self._declarations.get(target)
        if declaration is None:raise RustEngineError('Unknown Rust output target.')
        if value is None and allow_uninitialized:return
        if declaration.value_type.value=='integer':
            if type(value) is not int or not -(1<<31)<=value<(1<<31):raise RustEngineError('Invalid Rust integer value.')
        elif type(value) is not float or not math.isfinite(value):raise RustEngineError('Invalid Rust real value.')
    def _snapshot(self):
        try:raw=decode_wire(self._core.snapshot())
        except (ValueError,TypeError) as e:raise RustEngineError('Invalid Rust snapshot.') from e
        state=raw.get('state') if type(raw) is dict else None
        if type(state) is not dict or set(state)!=set(self._declarations):raise RustEngineError('Invalid Rust state inventory.')
        for target,value in state.items():self._value(target,value,allow_uninitialized=True)
        return state
    def next_time(self):
        self._check()
        try:
            raw=self._core.next_time()
            return None if raw is None else decode_time(raw)
        except (ValueError,TypeError) as e:
            self.close();raise RustEngineError('Invalid Rust next physical time.') from e
    def _boundary(self,time):
        if not isinstance(time,Fraction) or time<self.current_time or time>self.config.until_seconds:
            raise EventExecutionError('physical boundary is invalid or outside horizon',self.module.span)
    def _updates(self,updates,*,real):
        result=[]
        for symbol,value,bridge_id,span in updates:
            where=span or self.module.span
            if symbol not in self._externals:raise EventExecutionError(f'unregistered external input {symbol}',where)
            if real:
                if self._declarations[symbol].value_type.value!='real' or type(value) is not float or not math.isfinite(value):
                    raise EventExecutionError('unregistered or invalid real sample',where)
            elif type(value) is not int or value not in (0,1):raise EventExecutionError(f'external input {symbol} must be binary 0 or 1',where)
            index=self._program.spans.index(where) if where in self._program.spans else 0
            result.append(dict(symbol=symbol,value=_json(encode_wire(value)),bridge_id=bridge_id,span=index))
        return result
    def _external(self,operation,*args):
        try:getattr(self._core,operation)(*args)
        except ValueError as e:raise self._mapped(e) from e
        self._consume(external=True)
    def initialize_external(self,symbol,value,*,bridge_id,time=Fraction(0),span=None):
        self._check()
        if time!=0:raise EventExecutionError('external baseline has invalid time or symbol',span or self.module.span)
        update=self._updates(((symbol,value,bridge_id,span),),real=False)[0]
        self._external('initialize_external',json.dumps(update,separators=(',',':')).encode())
    def commit_external_batch(self,updates,*,time):
        self._check();self._boundary(time)
        payload=json.dumps(self._updates(updates,real=False),separators=(',',':')).encode()
        self.current_time=time
        self._external('commit_external_batch',payload,encode_time(time))
    def commit_sampled_real(self,updates,*,time):
        self._check();self._boundary(time)
        payload=json.dumps(self._updates(updates,real=True),separators=(',',':')).encode()
        self._external('commit_sampled_real',payload,encode_time(time));self.current_time=time
    def activate_cross(self,body_id,*,time,monitor_id,observation_id):
        self._check()
        descriptor=next((c for c in self.module.cross_events if c.id==monitor_id),None)
        if (not isinstance(time,Fraction) or time<=0 or time<self.current_time or time>self.config.until_seconds
                or descriptor is None or descriptor.body_id!=body_id or type(observation_id) is not int or observation_id<=0):
            raise EventExecutionError('invalid source cross activation',descriptor.span if descriptor is not None else self.module.span)
        try:self._core.activate_cross(body_id,time=encode_time(time),monitor_id=monitor_id,observation_id=observation_id)
        except ValueError as e:raise self._mapped(e) from e
    def drain_at(self,time):
        self._check();self._boundary(time);self.current_time=time
        self._consume(external=False)
    def _coordinate(self,raw,times):
        if type(raw) is not list or len(raw)!=5 or raw[3] not in _PHASES:raise RustEngineError('Invalid Rust physical coordinates.')
        return (times.wire(raw[0]),times.wire(raw[1]),_integer(raw[2]),_PHASES[raw[3]],_integer(raw[4]))
    def _valid_process(self,pid):
        if type(pid) is not str:return False
        if pid in self._processes:return True
        for monitor in self.module.cross_events:
            prefix=f'cross:{len(monitor.id)}:{monitor.id}:'
            if pid.startswith(prefix):
                suffix=pid[len(prefix):]
                return bool(suffix) and suffix[0] in '123456789' and all(c in '0123456789' for c in suffix)
        return False
    def _parse(self,batch):
        raw=bytes(batch.payload)
        if len(raw)<4:raise RustEngineError('Truncated Rust batch frame.')
        n=int.from_bytes(raw[:4],'little')
        if n>len(raw)-4:raise RustEngineError('Invalid Rust batch header length.')
        frame_json=_FrameJSON()
        h=frame_json.read(raw[4:4+n])
        if type(h) is not dict or set(h)!=_HEADER or type(h['protocol']) is not int or h['protocol']!=4:raise RustEngineError('Malformed Rust batch header.')
        counts=('completed_dispatches','event_lines','event_bytes','assignment_lines','assignment_bytes','commit_count')
        if any(not _natural(h[k]) for k in counts):raise RustEngineError('Invalid Rust batch counts.')
        if h['status'] not in ('batch','empty','horizon','error') or h['status']!=batch.status or h['completed_dispatches']!=batch.completed_dispatches or h['completed_dispatches']>_MAX_DISPATCHES:
            raise RustEngineError('Invalid Rust batch status.')
        if (h['status']=='error') != (h['error'] is not None):raise RustEngineError('Rust error status/payload mismatch.')
        if 4+n+h['event_bytes']+h['assignment_bytes']!=len(raw):raise RustEngineError('Rust batch frame length mismatch.')
        events=raw[4+n:4+n+h['event_bytes']];assignments=raw[4+n+h['event_bytes']:]
        records=h['event_lines']+h['assignment_lines']+h['commit_count']
        if records>max(_MAX_RECORDS,2) or len(raw)>_MAX_BYTES and records>2:raise RustEngineError('Invalid Rust batch bounds.')
        times=_FrameTimes()
        record_time,wire_time=times.record,times.wire
        def rows(blob,count):
            if blob and not blob.endswith(b'\n') or blob.count(b'\n')!=count:raise RustEngineError('Rust trace line count mismatch.')
            return [frame_json.read(line) for line in blob.splitlines()]
        erows,arows=rows(events,h['event_lines']),rows(assignments,h['assignment_lines'])
        if h['assignment_lines']!=h['commit_count'] or type(h['commits']) is not list or len(h['commits'])!=h['commit_count']:
            raise RustEngineError('Rust assignment and commit counts differ.')
        if _integer(h['sequence_start'])!=self._sequence:raise RustEngineError('Rust commit sequence regressed.')
        coordinates=[]
        for row in erows:
            if type(row) is not dict or set(row)!={'nominal_time','effective_time','delta','phase','insertion_sequence','event_id'}:raise RustEngineError('Invalid Rust event record.')
            if not _natural(row['delta']) or not _natural(row['insertion_sequence']) or row['phase'] not in _PHASES or type(row['event_id']) is not str or not row['event_id']:
                raise RustEngineError('Invalid Rust event coordinates.')
            nominal,effective=record_time(row['nominal_time']),record_time(row['effective_time'])
            if effective!=self.current_time:raise RustEngineError('Rust effective boundary mismatch.')
            coordinates.append((nominal,effective,row['delta'],_PHASES[row['phase']],row['insertion_sequence']))
        if coordinates:
            if self._coordinate(h['first_event'],times)!=coordinates[0] or self._coordinate(h['last_event'],times)!=coordinates[-1]:raise RustEngineError('Rust event coordinate mismatch.')
            if not self.config.event_time_tolerance_seconds:
                previous=self._last_order
                for nominal,effective,delta,phase,sequence in coordinates:
                    order=(effective,nominal,delta,phase,sequence)
                    if previous is not None and order<=previous:raise RustEngineError('Rust physical event order regressed.')
                    previous=order
                self._last_order=previous
        elif h['first_event'] is not None or h['last_event'] is not None:raise RustEngineError('Unexpected Rust event coordinates.')
        commits=[]
        for index,(row,c) in enumerate(zip(arows,h['commits'])):
            if type(c) is not dict or set(c)!=_COMMIT or _integer(c['sequence'])!=self._sequence+index:raise RustEngineError('Invalid Rust physical commit.')
            value=decode_numeric(c['value']);self._value(c['target'],value)
            time=wire_time(c['time']);nominal=None if c['nominal_time'] is None else wire_time(c['nominal_time'])
            delta=None if c['delta'] is None else _integer(c['delta'])
            insertion=None if c['insertion_sequence'] is None else _integer(c['insertion_sequence'])
            if c['phase'] is not None and c['phase'] not in _PHASES:raise RustEngineError('Invalid Rust commit phase.')
            if time>self.config.until_seconds or (self._events is not None and time<0):raise RustEngineError('Invalid Rust commit time.')
            if type(row) is not dict or row.get('target')!=c['target'] or row.get('value')!=value or record_time(row.get('time'))!=time or row.get('process_id')!=c['process_id'] or row.get('statement_id')!=c['statement_id']:
                raise RustEngineError('Rust assignment/commit mismatch.')
            expected_keys={'process_id','statement_id','target','value','time'}
            if c['bridge_id'] is not None:
                if type(c['bridge_id']) is not str or not c['bridge_id'] or row.get('bridge_id')!=c['bridge_id'] or c['process_id']!='bridge:'+c['bridge_id']:
                    raise RustEngineError('Invalid Rust bridge identity.')
                expected_keys.add('bridge_id')
            elif 'bridge_id' in row:raise RustEngineError('Unexpected Rust bridge identity.')
            if nominal is not None:
                expected_keys.update(('delta','nominal_time','effective_time'))
                if (not _natural(row.get('delta')) or row['delta']!=delta or c['phase'] not in _PHASES or insertion is None
                        or record_time(row.get('nominal_time'))!=nominal or record_time(row.get('effective_time'))!=time):
                    raise RustEngineError('Rust assignment coordinates differ from commit.')
            elif delta is not None or c['phase'] is not None or insertion is not None or c['bridge_id'] is None:
                raise RustEngineError('Invalid Rust baseline or sample coordinates.')
            if set(row)!=expected_keys:raise RustEngineError('Invalid Rust assignment fields.')
            if c['bridge_id'] is None and (not self._valid_process(c['process_id']) or c['statement_id'] not in self._statements):raise RustEngineError('Invalid Rust source identity.')
            commits.append(EventCommit(c['target'],value,time,self._sequence+index,delta,c['phase'],c['process_id'],c['statement_id'],c['bridge_id'],insertion,nominal))
        return h,events,assignments,erows,arows,commits
    def _consume(self,*,external):
        self._busy=True
        try:
            while True:
                if external:batch=self._core.read_output(max_records=_MAX_RECORDS,max_payload_bytes=_MAX_BYTES)
                else:batch=self._core.drain_at(encode_time(self.current_time),max_records=_MAX_RECORDS,max_dispatches=_MAX_DISPATCHES,max_payload_bytes=_MAX_BYTES)
                try:h,events,assignments,erows,arows,commits=self._parse(batch)
                except (ValueError,TypeError,KeyError,OverflowError,AttributeError) as e:raise RustEngineError('Malformed Rust physical output: '+str(e)) from e
                self._write(self._events,self._event_bytes,events,erows,False)
                self._write(self._assignments,self._assignment_bytes,assignments,arows,True)
                for commit in commits:
                    self._state[commit.target]=commit.value
                    if self._on_commit is not None:self._on_commit(commit)
                self._sequence+=h['commit_count']
                if h['error'] is not None:
                    e=h['error']
                    if type(e) is not dict or set(e)!={'category','message','span_index'} or not _natural(e['span_index']) or e['span_index']>=len(self._program.spans):raise RustEngineError('Invalid Rust execution error.')
                    raise EventExecutionError(e['message'],self._program.spans[e['span_index']])
                if h['status']!='batch':break
            snapshot=self._snapshot()
            if snapshot!=self._state:raise RustEngineError('Rust snapshot and commits disagree.')
        except Exception:
            self.close();raise
        finally:self._busy=False
    @staticmethod
    def _write(sink,storage,blob,rows,physical_assignment):
        if sink is None:storage.extend(blob)
        elif hasattr(sink,'write_lines'):sink.write_lines(blob,len(rows))
        else:
            for row in rows:
                if physical_assignment:
                    row=dict(row);row['tick']=_time_record(row.pop('time'))
                    for key in ('nominal_time','effective_time'):
                        if key in row:row[key]=_time_record(row[key])
                sink.append(row)
    def physical_trace_bytes(self):return bytes(self._event_bytes),bytes(self._assignment_bytes)
