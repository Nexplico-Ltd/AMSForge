# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Instrument an explicitly temporary patched source tree for state checks."""
from pathlib import Path
import sys


def instrument(source: Path):
    observer = Path(__file__).with_name('native_discontinuity_observer.c').resolve()
    shared = source/'src/sharedspice.c'
    value = shared.read_text()
    value = value.replace('/* Mark a changed external excitation',
        f'#include "{observer}"\n\n/* Mark a changed external excitation', 1)
    value = value.replace('    ckt->CKTexternalPending = 1;',
        '    af_discontinuity_observe(ckt, "notify", 1);\n'
        '    ckt->CKTexternalPending = 1;\n'
        '    af_discontinuity_observe(ckt, "notify", 0);', 1)
    shared.write_text(value)
    tran = source/'src/spicelib/analysis/dctran.c'
    value = tran.read_text()
    value = value.replace('\nint\nDCtran(', f'\n#include "{observer}"\n\nint\nDCtran(', 1)
    value = value.replace('        ckt->CKTexternalPending = 0;\n        if (!at_break)',
        '        af_discontinuity_observe(ckt, "consume", 1);\n'
        '        if (getenv("AMSFORGE_TEST_INVALID_DELTA")) ckt->CKTdelta = NAN;\n'
        '        ckt->CKTexternalPending = 0;\n        if (!at_break)', 1)
    value = value.replace('\n    }\n\n  /* are we at a breakpoint',
        '\n        af_discontinuity_observe(ckt, "consume", 0);\n'
        '        ++af_consumptions;\n'
        '        printf("AMSFORGE_DISCONTINUITY_CONSUMPTION boundary=%d time=%.17g\\n", af_consumptions, ckt->CKTtime);\n'
        '        af_force_retry = 1;\n'
        '    }\n\n  /* are we at a breakpoint', 1)
    value = value.replace('        converged = NIiter(ckt,ckt->CKTtranMaxIter);',
        '        if (af_retry_waiting) {\n'
        '            printf("AMSFORGE_DISCONTINUITY_RETRY boundary=%d order=%d\\n", af_consumptions, ckt->CKTorder);\n'
        '            af_retry_waiting = 0;\n'
        '        }\n'
        '        converged = NIiter(ckt,ckt->CKTtranMaxIter);\n'
        '        if (af_force_retry) {\n'
        '            af_force_retry = 0;\n'
        '            af_retry_waiting = 1;\n'
        '            converged = E_ITERLIM;\n'
        '        }', 1)
    tran.write_text(value)


if __name__ == '__main__':
    instrument(Path(sys.argv[1]))
