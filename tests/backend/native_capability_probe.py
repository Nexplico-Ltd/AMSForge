# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Repository entry point for isolated, pinned XSPICE capability probes."""
from amsforge.backends.ngspice.native_capability import main

if __name__ == '__main__':
    raise SystemExit(main())
