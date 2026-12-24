# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Disk-backed timeline and evidence indexes with exact ordering."""
from contextlib import closing
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
from amsforge.probes.recording.codec import encode_observation, decode_observation
from .model import ArtifactRef


def rational_compare(a, b):
    an, ad = map(int, a.split('/'))
    bn, bd = map(int, b.split('/'))
    difference = an*bd-bn*ad
    return (difference > 0)-(difference < 0)


def integer_compare(a, b):
    return ((len(a), a) > (len(b), b))-((len(a), a) < (len(b), b))


def rational_key(value):
    return f'{value.numerator}/{value.denominator}'


class InspectionStore:
    def __init__(self, directory):
        self.path = Path(directory) / 'inspection.sqlite'
        self.db = None
        self._pending = 0

    def __enter__(self):
        self.db = sqlite3.connect(self.path)
        try:
            self.db.create_collation('RATIONAL', rational_compare)
            self.db.create_collation('INTEGER_TEXT', integer_compare)
            self.db.executescript('''
                PRAGMA cache_size=-2048;
                PRAGMA temp_store=FILE;
                PRAGMA mmap_size=0;
                CREATE TABLE observations(seq TEXT COLLATE INTEGER_TEXT PRIMARY KEY,
                    time TEXT COLLATE RATIONAL, signal TEXT, payload BLOB);
                CREATE INDEX observation_time ON observations(time, seq);
                CREATE TABLE evidence(kind TEXT, idx TEXT COLLATE INTEGER_TEXT, artifact TEXT,
                    digest TEXT, payload TEXT, bridge_key TEXT, PRIMARY KEY(kind, idx));
                CREATE INDEX bridge_lookup ON evidence(bridge_key, idx);
                CREATE TEMP TABLE selected(signal TEXT PRIMARY KEY);
            ''')
            return self
        except BaseException:
            self.db.close()
            raise

    def __exit__(self, *exc):
        self.db.close()

    def _write(self, sql, parameters):
        self.db.execute(sql, parameters)
        self._pending += 1
        if self._pending >= 256:
            self.db.commit()
            self._pending = 0

    def add_observation(self, row, coordinate):
        self._write('INSERT INTO observations VALUES(?,?,?,?)',
                    (str(row.sequence), rational_key(coordinate.value), row.signal_id, encode_observation(row)))

    def add_evidence(self, kind, reference, row, *, bridge_key=None):
        self._write('INSERT INTO evidence VALUES(?,?,?,?,?,?)',
                    (kind, str(reference.record_index), reference.artifact, reference.sha256,
                     json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False), bridge_key))

    @staticmethod
    def _evidence(row):
        index, artifact, digest, payload = row
        return ArtifactRef(artifact, digest, int(index), int(index)+1), json.loads(payload)

    def evidence_at(self, kind, index):
        with closing(self.db.execute('SELECT idx,artifact,digest,payload FROM evidence WHERE kind=? AND idx=?', (kind, str(index)))) as cursor:
            row = cursor.fetchone()
        return None if row is None else self._evidence(row)

    def bridge_candidates(self, key):
        with closing(self.db.execute('SELECT idx,artifact,digest,payload FROM evidence WHERE bridge_key=? ORDER BY idx', (key,))) as cursor:
            for row in cursor:yield self._evidence(row)

    def bridge_candidate_count(self, key):
        with closing(self.db.execute('SELECT count(*) FROM evidence WHERE bridge_key=?', (key,))) as cursor:
            return cursor.fetchone()[0]

    def coordinate_count(self, value):
        with closing(self.db.execute('SELECT count(*) FROM observations WHERE time=? COLLATE RATIONAL', (rational_key(value),))) as cursor:
            return cursor.fetchone()[0]

    def _filter(self, query):
        self.db.execute('DELETE FROM selected')
        self.db.executemany('INSERT INTO selected VALUES(?)', ((s.signal_id,) for s in query.signals))
        where = 'EXISTS (SELECT 1 FROM selected WHERE selected.signal=observations.signal)'
        parameters = []
        for operator, bound in (('>=', query.start), ('<=', query.stop)):
            if bound is not None:
                where += f' AND time {operator} ? COLLATE RATIONAL'
                parameters.append(rational_key(bound))
        return where, parameters

    def count_matching(self, query):
        where, parameters = self._filter(query)
        with closing(self.db.execute('SELECT count(*) FROM observations WHERE '+where, parameters)) as cursor:
            return cursor.fetchone()[0]

    def iter_observations(self, query, *, displayed_only=True):
        where, parameters = self._filter(query)
        sql = 'SELECT payload FROM observations WHERE '+where+' ORDER BY time,seq'
        if displayed_only and query.limit is not None:
            sql += ' LIMIT ?'
            parameters.append(min(query.limit, self.count_matching(query)))
        with closing(self.db.execute(sql, parameters)) as cursor:
            for (payload,) in cursor:yield decode_observation(payload)
