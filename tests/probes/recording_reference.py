# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent encoding/buffering oracle frozen from control 10c2ede."""
from dataclasses import fields
from fractions import Fraction
import gzip
import io
import json

from amsforge.probes.recording.codec import validate_observation
from amsforge.probes.recording.model import RecordingError


def reference_encode(row):
    validate_observation(row)
    data = {}
    for field in fields(row):
        value = getattr(row, field.name)
        if value is None and field.name != 'value':
            continue
        data[field.name] = {'numerator':value.numerator,'denominator':value.denominator} if type(value) is Fraction else list(map(list,value)) if field.name=='references' else value
    content=(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8')
    if len(content)>1024*1024:
        raise RecordingError('RECORDING_ARTIFACT','Observation exceeds the 1 MiB record limit.')
    return content


def reference_gzip(rows,limit):
    raw=io.BytesIO();buffer=bytearray()
    with gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0,compresslevel=6) as stream:
        for row in rows:
            line=reference_encode(row)
            if len(buffer)+len(line)>limit:
                stream.write(buffer);buffer.clear()
            if len(line)>limit:stream.write(line)
            else:buffer.extend(line)
        stream.write(buffer)
    return raw.getvalue()
