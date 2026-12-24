# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Same-process compiled state, precision and storage isolation acceptance."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from amsforge.backends.ngspice.discontinuity import verify_discontinuity_capability
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
from tests.backend.ngspice_discontinuity_probe import compile_discontinuity_probe, run_case
from tests.backend.run_ngspice_storage_probe import _sequence


def run(output, library):
    output.mkdir()
    capability = verify_discontinuity_capability(library)
    binary = library.resolve().read_bytes()
    assert b'AMSFORGE_DISCONTINUITY_OBSERVER' not in binary
    compile_discontinuity_probe(output/'compiled')
    baseline = _sequence(library, ('history',))[-1]
    cases = []
    for index, values in enumerate(((1e-6,1e-12,1e-9), (5e-7,5e-13,5e-10),
                                    (1e-6,1e-12,1e-9), (5e-7,5e-13,5e-10))):
        precision = NgspiceSolverPrecision(*values)
        case = output/f'case-{index}'
        # Upstream retains dlopen handles across quit and suppresses reloading
        # that same object. Each new compiled circuit has its own model file.
        model_path = output/f'model-{index}.osdi'
        shutil.copyfile(output/'compiled/model.osdi', model_path)
        run_case(case, library, precision, 'a2d', 1e-7 if index%2 else 0., None, False, model_path=model_path)
        summary = json.loads((case/'summary.json').read_text())
        assert summary['observed_options'] == precision.options()
        assert summary['max_rc_error_volts'] <= 1e-6
        assert summary['max_phase_error_cycles'] <= 1e-6
        assert summary['cached_state_unchanged']
        assert abs(summary['first_post_update']['actual']-summary['first_post_update']['first_order']) <= 1e-12
        history = _sequence(library, ('history','save-none','history'))
        assert all(row['native_vector_length'] == 1 for row in history if row['analysis']=='save-none')
        for name in ('native_time_values','native_out_values'):
            assert history[-1][name] == baseline[name], name
        cases.append(summary)
    result = dict(status='passed', capability=capability, library_sha256=hashlib.sha256(binary).hexdigest(),
                  cases=cases, history_restored=True)
    (output/'acceptance.json').write_text(json.dumps(result, sort_keys=True, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--library', required=True, type=Path)
    args = parser.parse_args()
    run(args.output, args.library)
