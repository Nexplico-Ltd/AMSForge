# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Shared current-profile build inputs; historical records keep their own identities."""
import json
from pathlib import Path

ROOT = Path(__file__).parents[2]
LOCK = json.loads((ROOT / 'docker/toolchain.lock.json').read_text())
BASE_IMAGE = LOCK['base_image']
BASE_DIGEST = LOCK['base_digest']


def build_command(launcher, context, dockerfile, image, revision):
    return ['sh', str(context / 'docker/build-profile.sh'), launcher, dockerfile,
            image, str(context), revision]
