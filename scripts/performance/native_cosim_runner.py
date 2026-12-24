# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Execute frozen RC experiments; full-matrix qualification remains separate."""

import argparse
import json
import os
from pathlib import Path

from .native_cosim_audit import audit


def run(frozen: Path, artifacts: Path) -> int:
    """Run an identity-bound RC experiment or retain the legacy preflight refusal."""
    from .native_cosim_audit import _load_json
    record = _load_json(Path(frozen).read_bytes())
    artifacts = Path(artifacts)
    artifacts.mkdir(parents=True, exist_ok=True)
    report = audit(Path(frozen), artifacts)
    if report['qualification_state'] == 'invalid-protocol':
        return 2
    if report['matrix_scope'] != 'partial-rc-only':
        raise ValueError('unsupported comparison freeze scope')
    if 'execution' in record['config']:
        return _execute_rc(record, artifacts)
    decision = {
        'schema_version': '1.0',
        'status': 'blocked',
        'reason': 'full workload matrix, physical gates and independent worker/CLI runners are not implemented',
        'scheduled_trials': report['scheduled_trials'],
        'observed_trials': report['observed_trials'],
        'missing_trials': report['missing_trials'],
        'performance_accepted': False,
        'frozen': str(Path(frozen).resolve()),
    }
    path = artifacts / 'runner-preflight.json'
    with path.open('x', encoding='utf-8') as stream:
        json.dump(decision, stream, sort_keys=True, indent=2)
        stream.write('\n')
    return 2



def _execute_rc(record, artifacts):
    from .native_cosim_execution import run_rc_trial, verify_inventory, verify_environment

    config = record['config']
    execution = config['execution']
    verify_inventory(execution['files'])
    if 'openvaf' in execution:
        verify_environment(execution)
    if config.get('boundaries') != ['worker', 'cli']:
        raise ValueError('executable comparison requires independent worker and CLI boundaries')
    if config['launchers'] != [execution['launcher']]:
        raise ValueError('execute one launcher environment at a time')
    from .native_cosim_config import validate_execution_cases
    validate_execution_cases(execution)
    # The exclusive journal is also the no-resume/no-retry guard.
    with (artifacts / 'trials.jsonl').open('x') as journal:
        for index, trial in enumerate(record['schedule']):
            directory = artifacts / f'trial-{index:04d}'
            directory.mkdir()
            verify_inventory(execution['files'])
            if 'openvaf' in execution:
                verify_environment(execution)
            row = run_rc_trial(trial, execution, directory)
            row.update(codec_sha256=config['codec_sha256'], source_sha256=config['source_sha256'],
                       trial_directory=directory.name)
            # Seal the final identity-bearing record before appending the journal.
            (directory / 'trial.json').write_text(json.dumps(row, sort_keys=True, indent=2) + '\n')
            journal.write(json.dumps(row, sort_keys=True) + '\n')
            journal.flush()
            os.fsync(journal.fileno())
            if row['status'] in ('cancelled', 'supervision_failure'):
                break
    # RC measurements cannot qualify the missing source-cross/CDR/CP-PLL matrix.
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen', required=True, type=Path)
    parser.add_argument('--artifacts', required=True, type=Path)
    args = parser.parse_args(argv)
    return run(args.frozen, args.artifacts)


if __name__ == '__main__':
    raise SystemExit(main())
