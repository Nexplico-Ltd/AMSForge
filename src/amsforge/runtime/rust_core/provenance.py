# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Versioned optional engine evidence, valid without a live native installation."""
import hashlib
import re


def validate_engine_block(block:object)->dict:
    if type(block) is not dict:
        raise ValueError('Invalid event_engine evidence shape/version.')
    native = block.get('schema_version') == '2.0'
    keys = ({'schema_version','engine','distribution_version','implementation','worker_sha256','core_source_sha256'}
            if native else {'schema_version','engine','distribution_version','protocol_version','extension_sha256'})
    if set(block)!=keys or block['schema_version'] not in ('1.0','2.0') or block['engine']!='rust':
        raise ValueError('Invalid event_engine evidence shape/version.')
    if native:
        if block['implementation'] != 'native-worker':
            raise ValueError('Unsupported native event_engine implementation.')
    elif type(block['protocol_version']) is not int or block['protocol_version'] not in (2,3,4):
        raise ValueError('Unsupported event_engine protocol.')
    if type(block['distribution_version']) is not str or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:[a-zA-Z0-9.+-]*)',block['distribution_version']):
        raise ValueError('Invalid event_engine distribution version.')
    for key in ('worker_sha256','core_source_sha256') if native else ('extension_sha256',):
        if type(block[key]) is not str or not re.fullmatch('[0-9a-f]{64}',block[key]):
            raise ValueError('Invalid event_engine binary/source digest.')
    return block.copy()


def _file_sha256(path)->str:
    """Stream the digest so a multi-megabyte extension is never held in memory at once."""
    with open(path,'rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def runtime_identity()->dict:
    from .loader import load_runtime
    runtime=load_runtime()
    return validate_engine_block(dict(schema_version='1.0',engine='rust',distribution_version=runtime.__version__,
                                     protocol_version=runtime.PROTOCOL_VERSION,extension_sha256=_file_sha256(runtime.__file__)))
