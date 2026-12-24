# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Mutable generated fixture utilities, never golden-data editors."""
import gzip
import hashlib
import json


def replace_observations(run, rows):
    stream = run / 'probe-observations.ndjson.gz'
    stream.write_bytes(gzip.compress(b''.join(json.dumps(r).encode()+b'\n' for r in rows), mtime=0))
    path = run / 'probe-recording.json'
    metadata = json.loads(path.read_bytes())
    metadata['stream_sha256'] = hashlib.sha256(stream.read_bytes()).hexdigest()
    path.write_text(json.dumps(metadata))
