# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Replay the complete coordinator contract from captured accepted voltages."""
from fractions import Fraction

from amsforge.backends.ngspice.cosim_config import A2DSchmittState,NgspiceA2DConfig
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import AnalogArrival,A2DNotification
from amsforge.runtime.cross_events import CrossBinding,CrossNotification
from amsforge.runtime.physical_time import CosimConfig,time_record
from amsforge.runtime.sampled_voltage import SampledRealValue
from .jsonio import require,exact_time,finite,strict_json,canonical_json


class AcceptedVoltageReplay:
    """Use recorded analog inputs; derive arrivals and bridge values independently."""
    def __init__(self,parts,config,deck,voltages,notifications):
        self.parts=parts
        self.points=[]
        for row in voltages:
            time=exact_time(row['time'],'accepted voltage time')
            if not self.points or time!=self.points[-1][0]:
                self.points.append((time,row['voltages']))
        self.index=1
        self.time,self.values=self.points[0]
        self.cross={}
        for row in notifications:
            time=exact_time(row['time'],'source notification time')
            self.cross.setdefault(time,[]).append(CrossNotification(row['monitor_id'],row['direction'],row['observation_id']))
        specs={s.channel:s for s in config.bridges if s.direction=='a2d'}
        self.a2d=[]
        for endpoint in config.a2d_endpoints:
            spec=specs[endpoint.channel]
            setting=NgspiceA2DConfig(spec.id,endpoint.node,spec.threshold,spec.hysteresis,spec.edge_direction,endpoint.observation)
            self.a2d.append((setting,A2DSchmittState(setting)))
        self.samples={e.channel:e.node for e in config.sampled_real_endpoints}
        self.external={}
        self.ideal_nodes={}
        lines=[line.split() for line in deck.decode().splitlines() if line.split()]
        for endpoint in config.d2a_endpoints:
            rows=[line for line in lines if line[0].casefold()==endpoint.source_name.casefold()]
            require(len(rows)==1 and len(rows[0])>=4,'source cross: missing captured external source')
            tokens=rows[0];folded=[s.casefold() for s in tokens]
            require('external' in folded,'source cross: D2A source is not external')
            initial=float(tokens[folded.index('dc',3)+1]) if 'dc' in folded[3:] else 0.0
            self.external[endpoint.channel]=finite(initial,'external DC baseline')
            if endpoint.source_kind=='voltage' and tokens[2]=='0':
                self.ideal_nodes[tokens[1].casefold()]=endpoint.channel

    def _voltage(self,node):
        return finite(self.values.get(f'v({node})'.casefold()),'captured bridge voltage')

    def configure_cross_events(self,bindings):pass

    def configure_samples(self,bindings):pass

    def initialize(self,a2d,d2a):
        return AnalogArrival(Fraction(0),tuple(A2DNotification(setting.bridge_id,state.initialize(self._voltage(setting.node))) for setting,state in self.a2d))

    def advance(self,limit):
        while self.index<len(self.points) and self.points[self.index][0]<=limit:
            self.time,self.values=self.points[self.index];self.index+=1
            a2d=[]
            for setting,state in self.a2d:
                value=state.observe(self._voltage(setting.node))
                if value is not None:a2d.append(A2DNotification(setting.bridge_id,value))
            cross=tuple(self.cross.get(self.time,()))
            if a2d or cross:return AnalogArrival(self.time,tuple(a2d),cross)
        require(self.time==limit,'source cross: missing accepted requested endpoint')
        return AnalogArrival(limit,())

    def sample_at(self,time):
        require(time==self.time,'source cross: incoherent sampled arrival')
        return tuple(SampledRealValue(b.id,float(self._voltage(self.samples[b.channel]))) for b in self.parts.sampled_real)

    def apply_updates(self,time,updates):
        require(time==self.time,'source cross: D2A outside accepted arrival')
        for update in updates:
            require(update.channel in self.external,'source cross: unknown external channel')
            self.external[update.channel]=float(update.value)

    def reevaluate(self,time):
        require(time==self.time,'source cross: reevaluation outside accepted arrival')
        notifications=[]
        for setting,state in self.a2d:
            channel=self.ideal_nodes.get(setting.node.casefold()) if setting.observation=='ideal_source' else None
            voltage=self.external[channel] if channel is not None else self._voltage(setting.node)
            value=state.observe(voltage)
            if value is not None:notifications.append(A2DNotification(setting.bridge_id,value))
        return AnalogArrival(time,tuple(notifications))


def replay_source_cross(parts,config,manifest,notifications,voltages,deck,artifacts):
    runtime=CosimConfig(config.tick_period_seconds,config.tick_period_seconds*manifest['until_tick'],
                        config.event_time_tolerance_seconds,config.max_same_time_iterations,config.max_events_per_time)
    adapter=AcceptedVoltageReplay(parts,config,deck,voltages,notifications)
    samples=[]
    coordinator=CosimCoordinator(parts.event,adapter,runtime,event_engine='python',a2d=parts.a2d,d2a=parts.d2a,
        sampled_real=parts.sampled_real,cross=tuple(CrossBinding(c.id,c.body_id,c.direction,c.span) for c in parts.cross_events),
        sample_sink=samples)
    run=coordinator.run()
    require(adapter.index==len(adapter.points),'source cross: unconsumed accepted observations')
    require(run.synchronization_ndjson==artifacts['synchronization.ndjson'].content,'source cross: synchronization differs from coordinator replay')
    require(run.events_ndjson==artifacts['events.ndjson'].content,'source cross: event trace differs from runtime replay')
    require(run.assignments_ndjson==artifacts['assignments.ndjson'].content,'source cross: assignment trace differs from runtime replay')
    expected=dict(schema_version='1.0',module=parts.event.name,final_time=time_record(run.final_time),
                  declarations=[dict(name=name,value=value,initialized=value is not None) for name,value in run.state])
    require(canonical_json(strict_json(artifacts['state.json'].content,'state'))==canonical_json(expected),'source cross: final state differs from runtime replay')
    from .jsonio import records
    saved=artifacts.get('sampled-voltages.ndjson')
    require(saved is not None,'source cross: missing sampled observation trace')
    rows=list(records(saved.content,'sampled observations')) if saved.content.strip() else []
    require(canonical_json(rows)==canonical_json(samples),'source cross: sampled observations differ from accepted voltages')
