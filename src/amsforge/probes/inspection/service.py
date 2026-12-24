# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Prepare a complete verified timeline before any output can be delivered."""
from contextlib import contextmanager
import amsforge
from amsforge.probes.recording.reader import RecordingReader
from .inputs import InspectionInputs
from .store import InspectionStore
from .alignment import AlignmentContext, index_evidence
from .query import resolve_query, coordinate
from .model import InspectionSummary, InspectionRow, InspectionError


class PreparedInspection:
    def __init__(self, inputs, store, alignment, summary):
        self.inputs, self.store, self.alignment, self.summary = inputs, store, alignment, summary

    def iter_rows(self):
        previous, count = None, 0
        for observation in self.store.iter_observations(self.summary.resolved_query):
            time = coordinate(observation, self.summary.resolved_query)
            if time.value != previous:
                count = self.store.coordinate_count(time.value)
                previous = time.value
            yield InspectionRow(observation, time, self.alignment.assignment(observation),
                                self.alignment.bridge(observation), count,
                                'recorded_capture_order_causality_unspecified' if count > 1 else 'exact_coordinate')

    def iter_candidates(self, match):
        return self.alignment.iter_candidates(match)

    def evidence_row(self, reference):
        kind = 'assignment' if reference.artifact == 'assignments.ndjson' else 'sync'
        return self.store.evidence_at(kind, reference.record_index)[1]

    def recheck(self):
        self.inputs.recheck()


@contextmanager
def prepare_inspection(run, query):
    with InspectionInputs(run) as inputs, InspectionStore(inputs.root) as store:
        resolved = resolve_query(inputs.metadata, query)
        index_evidence(inputs, store)
        alignment = AlignmentContext(inputs, store)
        for observation in RecordingReader(inputs.root).iter_observations():
            if observation.operation != 'voltage' and ((observation.tick is not None) == (inputs.metadata.tick_period is not None)):
                raise InspectionError('INSPECTION_EVIDENCE', 'Observation time mode differs from recording metadata.',
                    artifact='probe-observations.ndjson.gz', record_index=observation.sequence)
            alignment.assignment(observation)
            alignment.bridge(observation)
            store.add_observation(observation, coordinate(observation, resolved))
        matched = store.count_matching(resolved)
        displayed = min(matched, resolved.limit) if resolved.limit is not None else matched
        summary = InspectionSummary('1.0', amsforge.__version__, query, resolved,
                                    inputs.metadata, inputs.digests, inputs.availability,
                                    inputs.bindings, matched, displayed, displayed < matched)
        inputs.recheck()
        yield PreparedInspection(inputs, store, alignment, summary)
