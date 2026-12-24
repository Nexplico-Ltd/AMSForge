# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Lazy, explicit loading of the separately installed native distribution."""
import importlib
import importlib.metadata
import importlib.machinery
from pathlib import Path
import amsforge


class RustEngineError(RuntimeError):
    """The explicitly selected optional engine is unavailable or invalid."""


def load_runtime():
    try:
        version=importlib.metadata.version('amsforge-rust-runtime')
    except importlib.metadata.PackageNotFoundError as e:
        raise RustEngineError('Rust event engine unavailable; install matching amsforge-rust-runtime.') from e
    try: runtime=importlib.import_module('amsforge_rust_runtime')
    except (ImportError,OSError) as e:
        raise RustEngineError('Rust event engine binary could not be loaded: '+str(e)) from e
    if version!=amsforge.__version__ or getattr(runtime,'__version__',None)!=version:
        raise RustEngineError('Rust event engine distribution version does not match AMSForge.')
    if type(getattr(runtime,'PROTOCOL_VERSION',None)) is not int or runtime.PROTOCOL_VERSION!=4:
        raise RustEngineError('Rust event engine protocol is incompatible.')
    wrapper=Path(getattr(runtime,'__file__',''))
    if wrapper.is_symlink() or not wrapper.is_file():
        raise RustEngineError('Rust event engine package is unavailable or invalid.')
    if hasattr(runtime,'__path__'):
        try: binary=importlib.import_module('amsforge_rust_runtime.amsforge_rust_runtime')
        except (ImportError,OSError) as e:
            raise RustEngineError('Rust event engine native module could not be loaded.') from e
    else: binary=runtime
    if getattr(binary,'__version__',None)!=version or type(getattr(binary,'PROTOCOL_VERSION',None)) is not int or binary.PROTOCOL_VERSION!=4:
        raise RustEngineError('Rust native binary version/protocol is incompatible.')
    path=Path(getattr(binary,'__file__',''))
    if path.is_symlink() or not path.is_file() or not any(str(path).endswith(s) for s in importlib.machinery.EXTENSION_SUFFIXES):
        raise RustEngineError('Rust event engine must be a regular extension binary.')
    return binary
