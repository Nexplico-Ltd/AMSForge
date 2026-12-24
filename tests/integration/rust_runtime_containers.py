# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Clean optional-image preparation sharing the qualified native CI runtime."""
from dataclasses import replace
import os
from pathlib import Path
import re
import shutil
from tests.integration.cp_pll_containers import prepare,run,ROOT

_BUILT={}


def prepare_rust(launcher,tmp_path):
    base=prepare(launcher,tmp_path)
    image=f'localhost/amsforge-rust-ci:{launcher}-{base.revision[:12]}'
    if (launcher,base.revision) not in _BUILT:
        context_result=run(['sh','docker/prepare-context.sh'])
        assert context_result.returncode==0,context_result.stderr
        context=Path(context_result.stdout.strip())
        try:
            digest=run(['python3',str(context/'docker/toolchain.py'),'input-digest','--context',str(context)])
            assert digest.returncode==0,digest.stderr
            build_base='localhost/amsforge-toolchain:'+digest.stdout.strip()
            override=os.environ.get('AMSFORGE_RUST_BUILD_BASE_'+launcher.upper())
            if override is not None:
                if re.fullmatch(r'sha256:[0-9a-f]{64}',override) is None:
                    raise ValueError('Rust build base override requires an immutable image ID.')
                inspected=run([launcher,'image','inspect','--format','{{.Id}}',override])
                assert inspected.returncode==0,inspected.stdout+inspected.stderr
                assert inspected.stdout.strip().removeprefix('sha256:')==override.removeprefix('sha256:')
                # Docker FROM requires a repository reference for local images.
                build_base='localhost/amsforge-rust-build-input:'+override.removeprefix('sha256:')
                tagged=run([launcher,'tag',override,build_base])
                assert tagged.returncode==0,tagged.stdout+tagged.stderr
            result=run([launcher,'build','--build-arg',f'AMSFORGE_CI_IMAGE={base.image}','--build-arg',f'AMSFORGE_RUST_BUILD_BASE={build_base}',
                        '--file',str(context/'docker/Dockerfile.rust-runtime'),'--tag',image,str(context)],timeout=3600)
            assert result.returncode==0,result.stdout+result.stderr
            if override is not None:
                observed=run([launcher,'image','inspect','--format','{{.Id}}',build_base])
                assert observed.returncode==0,observed.stdout+observed.stderr
                assert observed.stdout.strip().removeprefix('sha256:')==override.removeprefix('sha256:')
        finally:shutil.rmtree(context)
        _BUILT[(launcher,base.revision)]=image
    identity=run([launcher,'image','inspect','--format','{{.Id}}',image]).stdout.strip()
    assert identity
    return replace(base,image=image,identity=identity)
