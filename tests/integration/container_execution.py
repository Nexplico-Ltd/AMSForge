# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Shared launcher execution helpers for container integration tests."""

import os
from pathlib import Path
import stat
import subprocess


ROOT = Path(__file__).parents[2]


def docker_user_args() -> list[str]:
    """Use the non-root UID declared by the Docker image."""
    return []


def artifact_mount_path(command: list[str]) -> Path | None:
    """Return the host directory mounted at /artifacts for docker run."""
    if len(command) < 2 or command[0] != "docker" or command[1] != "run":
        return None
    for index, argument in enumerate(command[:-1]):
        if argument not in ("--volume", "-v"):
            continue
        mount = command[index + 1]
        suffix = ":/artifacts"
        if mount.endswith(suffix):
            return Path(mount[:-len(suffix)])
    return None


def _docker_image(command: list[str]) -> str | None:
    """Return the image operand from the supported Docker run command."""
    value_options = {
        "--cap-add", "--device", "--entrypoint", "--env", "--env-file",
        "--label", "--mount", "--name", "--network", "--platform",
        "--pull", "--runtime", "--tmpfs", "--user", "-u", "--volume", "-v",
        "--workdir", "-w",
    }
    index = 2
    while index < len(command):
        argument = command[index]
        if argument == "--":
            return command[index + 1] if index + 1 < len(command) else None
        if argument in value_options:
            index += 2
            continue
        if argument.startswith("-"):
            index += 1
            continue
        return argument
    return None


def artifact_access_command(command: list[str], path: Path) -> list[str] | None:
    """Build a Docker invocation that shares artifacts as their owner UID."""
    image = _docker_image(command)
    if image is None:
        return None
    script = "\n".join((
        "import os,stat,sys",
        "root=sys.argv[1]",
        "uid=os.getuid()",
        "for current,dirs,files in os.walk(root,topdown=True,followlinks=False):",
        "    dirs[:]=[name for name in dirs if not os.path.islink(os.path.join(current,name))]",
        "    for name in dirs:",
        "        item=os.path.join(current,name)",
        "        info=os.stat(item,follow_symlinks=False)",
        "        if info.st_uid==uid: os.chmod(item,stat.S_IMODE(info.st_mode)|0o777)",
        "    for name in files:",
        "        item=os.path.join(current,name)",
        "        if os.path.islink(item): continue",
        "        info=os.stat(item,follow_symlinks=False)",
        "        if info.st_uid==uid: os.chmod(item,stat.S_IMODE(info.st_mode)|0o666)",
    ))
    return [
        "docker", "run", "--rm", "--read-only", "--volume", f"{path}:/artifacts",
        "--entrypoint", "/opt/amsforge/venv/bin/python", image, "-c", script,
        "/artifacts",
    ]


def _prepare_artifact_access(path: Path) -> None:
    """Make host-owned entries writable by the image user without following links."""
    uid = os.getuid()
    for current, directories, files in os.walk(path, topdown=True, followlinks=False):
        current_path = Path(current)
        if current_path.stat().st_uid == uid:
            current_path.chmod(0o777)
        directories[:] = [
            name for name in directories if not (current_path / name).is_symlink()
        ]
        for name in directories:
            item = current_path / name
            if item.stat().st_uid == uid:
                item.chmod(0o777)
        for name in files:
            item = current_path / name
            if item.is_symlink():
                continue
            if item.stat().st_uid == uid:
                item.chmod(stat.S_IMODE(item.stat().st_mode) | 0o666)


def run_container(
    command: list[str],
    *,
    timeout: int = 3600,
    check: bool = False,
    cwd: Path = ROOT,
) -> subprocess.CompletedProcess[str]:
    """Run a command and share Docker outputs from inside their owning image."""
    artifact_path = artifact_mount_path(command)
    if artifact_path is not None and artifact_path.is_dir():
        _prepare_artifact_access(artifact_path)
    result: subprocess.CompletedProcess[str] | None = None
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    finally:
        if artifact_path is not None and artifact_path.is_dir():
            share_command = artifact_access_command(command, artifact_path)
            if share_command is not None:
                share_result = subprocess.run(
                    share_command,
                    cwd=cwd,
                    text=True,
                    capture_output=True,
                    timeout=timeout,
                    check=False,
                )
                if (
                    share_result.returncode
                    and result is not None
                    and result.returncode == 0
                ):
                    result = subprocess.CompletedProcess(
                        command,
                        share_result.returncode,
                        result.stdout,
                        result.stderr + share_result.stderr,
                    )
    if result is None:
        raise RuntimeError("container subprocess did not produce a result")
    if check:
        result.check_returncode()
    return result
