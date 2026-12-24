# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent scripted capture of the public physical-session contract."""
from dataclasses import asdict
from amsforge.runtime.physical_session import create_physical_session

def capture_physical(module,config,operations,*,engine,external_symbols=(),limits=None):
    from contextlib import ExitStack
    from unittest.mock import patch
    commits=[]
    with ExitStack() as stack:
        if limits and engine=='rust':
            for name,value in limits.items():
                stack.enter_context(patch('amsforge.runtime.rust_core.physical_adapter._'+name.upper(),value))
        session=create_physical_session(module,config,external_symbols,event_engine=engine,on_commit=lambda c:commits.append(asdict(c)))
        error=None
        for method,kwargs in operations:
            try:getattr(session,method)(**kwargs)
            except Exception as e:error=(type(e).__name__,str(e),getattr(e,'span',None));break
        return dict(state=dict(session.state),traces=session.physical_trace_bytes(),commits=commits,error=error,terminal=session.terminal)
