# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.cli import main
from tests.probes.test_recording_reader import make_recording


def test_export_cli_reads_saved_run_without_simulation(tmp_path,make_context):
    directory,_=make_recording(tmp_path,make_context)
    output=tmp_path/'exported'
    assert main(['probe','export','--run',str(directory),'--format','csv','--output-dir',str(output)]) == 0
    assert (output/'observations.csv').read_text().startswith('sequence,signal_id,path,')
    assert main(['probe','export','--run',str(directory),'--format','csv','--output-dir',str(output)]) == 1
    assert main(['probe','export','--run',str(directory),'--format','csv','--signal','missing','--output-dir',str(tmp_path/'bad')]) == 2


def test_native_execution_failure_uses_execution_exit_code(tmp_path,monkeypatch):
    import amsforge.probes.recording.commands as commands
    from amsforge.probes.recording.model import RecordingError
    def fail(*args,**kwargs):raise RecordingError('FST_EXECUTION','native failure')
    monkeypatch.setattr(commands,'export_recording',fail)
    assert main(['probe','export','--run',str(tmp_path),'--format','fst','--tick-period','1','--output-dir',str(tmp_path/'out')])==1
