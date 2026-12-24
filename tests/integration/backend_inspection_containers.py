# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit immutable environment selection for installed M8.1 gates."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import pytest


def selected_image(launcher):
    required=os.environ.get('AMSFORGE_REQUIRE_INSPECTION')=='1'
    image=os.environ.get(f'AMSFORGE_INSPECTION_{launcher.upper()}_IMAGE')
    if not image:
        if required: pytest.fail('required M8.1 inspection image is missing')
        pytest.skip('M8.1 inspection requires explicitly selected images')
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',image): pytest.fail('M8.1 image must be an immutable local image ID')
    if shutil.which(launcher) is None:
        if required: pytest.fail('required M8.1 container launcher unavailable')
        pytest.skip('M8.1 container launcher unavailable')
    result=subprocess.run([launcher,'image','inspect','--format','{{.Id}}',image],capture_output=True,text=True,timeout=30)
    actual=result.stdout.strip()
    if re.fullmatch('[0-9a-f]{64}',actual): actual='sha256:'+actual
    if result.returncode or actual!=image: pytest.fail('selected M8.1 image identity is unavailable')
    return image


def validate_installed_package(package):
    if (type(package) is not dict or set(package)!={'path','sha256','policy','fixture'}
        or not str(package['path']).startswith('/tmp/m81-installed/amsforge/')
        or re.fullmatch('[0-9a-f]{64}',str(package['sha256'])) is None
        or package['policy'] is not True or package['fixture'] is not True):
        raise ValueError('installed package provenance or packaged data mismatch')
