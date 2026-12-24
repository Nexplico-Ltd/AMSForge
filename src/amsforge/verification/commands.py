# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Public saved-run verification and standalone reporting services."""
from pathlib import Path
import sys

from .compare import compare_cdr
from .identity import verifier_identity
from .inputs import load_cdr_run
from .jsonio import capture, strict_json
from .measure import measure_cdr_run
from .publish import publish_report, publish_verification
from .reference import load_reference
from .report import render_verification
from .result import build_verification

ERRORS=(OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RuntimeError,OverflowError,ZeroDivisionError,RecursionError)


def run_verify(run_dir: Path, reference_dir: Path, output_dir: Path) -> int:
    try:
        reference=load_reference(reference_dir)
        run=load_cdr_run(run_dir,reference)
        identity=verifier_identity()
        measurements=measure_cdr_run(run,reference)
        result=build_verification(run,reference,measurements,compare_cdr(measurements,reference),identity)
        publish_verification(output_dir,result)
        print('amsforge verify: '+result['status'])
        return 0 if result['status']=='passed' else 1
    except ERRORS as exc:
        print(f'amsforge verify: {exc}',file=sys.stderr)
        return 2


def run_report(verification_dir: Path, *, format: str, output: Path | None) -> int:
    try:
        artifact=capture(verification_dir,'verification.json')
        result=strict_json(artifact.content,'verification.json')
        rendered=render_verification(result,format=format)
        if output is None:sys.stdout.write(rendered)
        else:publish_report(output,rendered)
        return 0
    except ERRORS as exc:
        print(f'amsforge report: {exc}',file=sys.stderr)
        return 2


def run_source_cross_verify(run_dir: Path, output_dir: Path) -> int:
    """Audit deterministic source execution evidence, independent of correlation."""
    try:
        from .source_cross import validate_saved_source_cross
        from .publish import _new_destination,_publish_new_directory
        from .jsonio import canonical_json
        import tempfile,shutil
        _new_destination(output_dir)
        result=validate_saved_source_cross(run_dir)
        result['verifier']=verifier_identity()
        result['verifier']['algorithm']='source-cross-evidence-v1'
        stage=Path(tempfile.mkdtemp(prefix=f'.{output_dir.name}.amsforge-',dir=output_dir.parent))
        try:
            (stage/'verification.json').write_bytes(canonical_json(result))
            _publish_new_directory(stage,output_dir)
        finally:
            if stage.exists():shutil.rmtree(stage)
        print('amsforge verify: verified source-cross evidence')
        return 0
    except ERRORS as exc:
        print(f'amsforge verify: {exc}',file=sys.stderr)
        return 2
