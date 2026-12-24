# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Headless project probe commands and atomic no-replace JSON publication."""
from pathlib import Path
import json
import os
import sys
import tempfile
from amsforge.project import load_project,ProjectError
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir
from amsforge.bridges.config import parse_bridge_config
from .inventory import ProbeContext,get_signal_inventory
from .config import parse_probe_config
from .model import ProbeDiagnostic,ValidationResult,ValidatedProbePlan,PendingProbePlan
from .operations import standard_operations
from .capability import build_probe_environment
from .codec import render_probe_artifact,read_probe_artifact,ProbeArtifactError
from .validate import validate_probes
from .revalidate import revalidate_probe_plan
from .approval import accept_probe_change,apply_probe_approval,check_probe_plan
from .selectors import literal_path,render_selector


def register_probe_commands(commands) -> None:
    probe=commands.add_parser('probe',help='inspect and validate passive observation selections')
    subcommands=probe.add_subparsers(dest='probe_command',required=True)
    from .recording.commands import register_export_command
    register_export_command(subcommands)
    from .inspection.commands import register_inspect_command
    register_inspect_command(subcommands)
    listing=subcommands.add_parser('list',help='list source-mapped signal inventory')
    validation=subcommands.add_parser('validate',help='validate explicit probe requests')
    approval=subcommands.add_parser('approve',help='accept a specific whole-plan change')
    for parser in (listing,validation):
        parser.add_argument('--project',required=True,metavar='JSON')
        parser.add_argument('--bridges',metavar='JSON')
        parser.add_argument('--testbench',metavar='DECK')
        parser.add_argument('--output',metavar='FILE')
    for parser in (listing,validation,approval):
        parser.add_argument('--format',choices=('text','json'),default='text')
    validation.add_argument('--config',required=True,metavar='FILE')
    validation.add_argument('--previous-plan',metavar='FILE')
    validation.add_argument('--approval',action='append',default=[],metavar='FILE')
    approval.add_argument('--plan',required=True,metavar='FILE')
    approval.add_argument('--token',required=True)
    approval.add_argument('--output',required=True,metavar='FILE')


def publish_probe_artifact(path: Path, content: str) -> None:
    path=Path(path)
    if not path.parent.is_dir():raise OSError('probe output parent must exist')
    if path.exists() or path.is_symlink():raise FileExistsError('probe output destination must be new')
    descriptor,temporary=tempfile.mkstemp(prefix=f'.{path.name}.amsforge-probe-',dir=path.parent)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as stream:
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.link(temporary,path,follow_symlinks=False)
    finally:
        os.unlink(temporary)


def _read_saved(path,expected):
    content=Path(path).read_bytes()
    # Dispatch only known root records; the strict reader still checks duplicate
    # keys, every field, versions, hashes, and complete nested record types.
    try:root=json.loads(content)
    except (ValueError,UnicodeError,RecursionError):raise ProbeArtifactError('invalid saved probe JSON')
    if not isinstance(root,dict):raise ProbeArtifactError('saved probe artifact must be an object')
    record_types={'ValidatedProbePlan':'validated-plan','PendingProbePlan':'pending-plan','ValidationResult':'result'}
    discriminator=root.get('_type')
    if not isinstance(discriminator,str):raise ProbeArtifactError('saved probe record type must be a string')
    kind=record_types.get(discriminator)
    if kind is None:raise ProbeArtifactError('expected saved probe plan or validation result')
    artifact=read_probe_artifact(content,artifact_kind=kind)
    if isinstance(artifact,ValidationResult):
        artifact=artifact.probe_plan if expected=='valid' else artifact.pending_plan
    required=ValidatedProbePlan if expected=='valid' else PendingProbePlan
    if not isinstance(artifact,required):raise ProbeArtifactError('saved artifact has the wrong plan state')
    return artifact


def _emit(artifact,format):
    if format=='json':sys.stdout.write(render_probe_artifact(artifact));return
    if hasattr(artifact,'signals'):
        for signal in artifact.signals:
            print(f'{render_selector(literal_path(signal.canonical_path))}: {signal.kind} ({signal.id})')
    elif isinstance(artifact,ValidationResult):
        print(artifact.status)
        for diagnostic in artifact.diagnostics:print(f'{diagnostic.code}: {diagnostic.message}')
        if artifact.pending_plan:
            for change in artifact.pending_plan.changes:print(f'{change.change_type}: {change.reason_code}')
            print(f'approval token: {artifact.pending_plan.approval_token}')
    else:print('approved')


def run_probe_command(args) -> int:
    if args.probe_command == 'inspect':
        from .inspection.commands import run_inspect_command
        return run_inspect_command(args)
    if args.probe_command == 'export':
        from .recording.commands import run_export_command
        return run_export_command(args)
    try:
        if args.probe_command=='approve':
            pending=_read_saved(args.plan,'pending')
            artifact=accept_probe_change(pending,token=args.token)
            code=0
        else:
            project=load_project(Path(args.project))
            design=elaborate_project(project)
            bridge_content=Path(args.bridges).read_bytes() if args.bridges else None
            bridges=parse_bridge_config(bridge_content.decode('utf-8'),args.bridges) if bridge_content is not None else None
            module=build_project_ir(design,bridges,_analysis_only=bridges is None)
            context=ProbeContext(design,module,bridges)
            if args.probe_command=='list':
                artifact=get_signal_inventory(context);code=0
            else:
                if args.approval and not args.previous_plan:raise ValueError('--approval requires --previous-plan')
                config_path=Path(args.config)
                format='yaml' if config_path.suffix.lower() in ('.yaml','.yml') else 'json'
                parsed=parse_probe_config(config_path.read_bytes(),format=format,source_path=str(config_path))
                if parsed.diagnostics:artifact=ValidationResult('invalid',parsed.diagnostics)
                else:
                    deck=Path(args.testbench).read_bytes() if args.testbench else None
                    environment=build_probe_environment(context,deck_bytes=deck)
                    registry=standard_operations()
                    if args.previous_plan:
                        previous=_read_saved(args.previous_plan,'valid')
                        checked=check_probe_plan(context,previous,registry=registry,environment=environment)
                        if checked.status=='invalid' and any(d.code=='PROBE_PLAN_CONTENT' for d in checked.diagnostics):artifact=checked
                        else:
                            artifact=revalidate_probe_plan(context,previous,config=parsed.config,registry=registry,environment=environment)
                            if artifact.status=='approval_required' and args.approval:
                                records=tuple(read_probe_artifact(Path(p).read_bytes(),artifact_kind='approval-record') for p in args.approval)
                                matching=next((r for r in records if r.token==artifact.pending_plan.approval_token),None)
                                artifact=apply_probe_approval(artifact.pending_plan,matching) if matching else ValidationResult('invalid',(ProbeDiagnostic('PROBE_APPROVAL','No matching current approval record.'),))
                    else:artifact=validate_probes(context,parsed.config,registry=registry,environment=environment)
                code={'valid':0,'invalid':2,'approval_required':3}[artifact.status]
        if args.output:publish_probe_artifact(Path(args.output),render_probe_artifact(artifact))
        _emit(artifact,args.format)
        return code
    except OSError as exc:
        artifact=ValidationResult('invalid',(ProbeDiagnostic('PROBE_EXECUTION',str(exc)),))
        _emit(artifact,args.format);return 1
    except (ValueError,UnicodeError) as exc:
        span=getattr(getattr(exc,'diagnostic',None),'span',None)
        code=1 if isinstance(exc,ProjectError) and 'unable to read' in str(exc) else 2
        artifact=ValidationResult('invalid',(ProbeDiagnostic('PROBE_INPUT',str(exc),source_location=span),))
        _emit(artifact,args.format);return code
    except Exception as exc:
        artifact=ValidationResult('invalid',(ProbeDiagnostic('PROBE_INTERNAL',str(exc)),))
        _emit(artifact,args.format);return 1
