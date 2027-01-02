# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Clean pinned container preparation shared by CP-PLL acceptance tests."""
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import pytest
from tests.cp_pll_workspace import container_source_mounts,container_worker_arguments
from tests.integration.test_container_mixed_cli import run,user_args
from tests.integration.container_build import BASE_DIGEST, BASE_IMAGE, build_command

ROOT=Path(__file__).parents[2]
_BUILT={}
_RETAINED_RUN_OUTPUTS=frozenset({'model.ir.json','model.va','model.cir','origin-map.json'})


@dataclass(frozen=True)
class Container:
    launcher: str
    image: str
    revision: str
    artifacts: Path
    prefix: tuple[str,...]
    identity: str

    def command(self,args,*,timeout=1800,entrypoint=None):
        prefix=list(self.prefix)
        if entrypoint is not None:prefix.extend(('--entrypoint',entrypoint))
        return run([*prefix,self.image,*args],timeout=timeout)


def prepare(launcher,tmp_path,*,source_dir=None,native_worker=None):
    required=(os.environ.get('AMSFORGE_REQUIRE_CP_PLL_CONTAINERS')=='1'
              or os.environ.get('AMSFORGE_REQUIRE_CONTAINER')=='1')
    if not shutil.which(launcher) or run([launcher,'info'],timeout=30).returncode:
        if required:pytest.fail(f'required CP-PLL launcher {launcher} unavailable')
        pytest.skip(f'{launcher} unavailable')
    revision=run(['git','rev-parse','HEAD']).stdout.strip()
    assert not run(['git','status','--porcelain']).stdout,'CP-PLL acceptance requires a clean committed checkout'
    image=f'localhost/amsforge-cp-pll-ci:{launcher}-{revision[:12]}'
    if (launcher,revision) not in _BUILT:
        prepared=run(['sh','docker/prepare-context.sh'])
        assert prepared.returncode==0,prepared.stderr
        context=Path(prepared.stdout.strip())
        try:
            built=run(build_command(launcher, context, 'docker/Dockerfile.ci', image, revision),timeout=3600)
            assert built.returncode==0,built.stdout+built.stderr
        finally:shutil.rmtree(context)
        _BUILT[(launcher,revision)]=image
    artifacts=tmp_path/f'{launcher}-artifacts'; artifacts.mkdir()
    prefix=(launcher,'run','--rm','--network','none','--read-only','--tmpfs','/tmp:rw,nosuid,size=256m',
            *user_args(launcher),'--volume',f'{ROOT}:/workspace:ro',
            *(container_source_mounts(source_dir) if source_dir is not None else []),
            *(container_worker_arguments(native_worker) if native_worker is not None else []),
            '--volume',f'{artifacts}:/artifacts')
    environment=run([*prefix,image,'env'])
    assert environment.returncode==0,environment.stderr
    for text in (f'project_revision: "{revision}"',f'base_image: "{BASE_IMAGE}"',f'image_digest: "{BASE_DIGEST}"'):
        assert text in environment.stdout
    (artifacts/'environment.yaml').write_text(environment.stdout)
    if native_worker is not None:
        # Fail here, not in the simulator, when the host build cannot run in the image.
        probe=run([*prefix,'--entrypoint','env',image,'sh','-c','"$AMSFORGE_NATIVE_COSIM_WORKER" --identity'],timeout=60)
        assert probe.returncode==0,probe.stdout+probe.stderr
        (artifacts/'native-worker.json').write_text(probe.stdout)
    identity=run([launcher,'image','inspect','--format','{{.Id}}',image]).stdout.strip()
    return Container(launcher,image,revision,artifacts,prefix,identity)


def prune_run_output(output):
    """Keep inspectable model artifacts and discard large run-specific data."""
    for path in output.iterdir():
        if path.name in _RETAINED_RUN_OUTPUTS and path.is_file():
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()


def discard_redundant_run_output(output):
    shutil.rmtree(output)
