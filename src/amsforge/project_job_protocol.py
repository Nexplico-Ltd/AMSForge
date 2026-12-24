# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Versioned immutable input bundle for supervised project execution."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from amsforge.project import CapturedSource, ProjectInput
from amsforge.performance.model import MeasurementRequest
from amsforge.performance.codec import loads, dumps, parse_request, request_bytes


_DIGEST = re.compile(r"[0-9a-f]{64}")
_INPUT_ROLES = frozenset(("project", "config", "deck", "policy", "solver"))


@dataclass(frozen=True, slots=True)
class CapturedProjectJob:
    project: ProjectInput
    config_bytes: bytes
    deck_bytes: bytes
    policy_bytes: bytes | None
    solver_profile_bytes: bytes | None
    until_tick: int
    output: Path
    nonce: str
    config_path: Path | None = None
    deck_path: Path | None = None
    policy_path: Path | None = None
    solver_profile_path: Path | None = None
    probe_plan_bytes: bytes | None = None
    recording_policy_bytes: bytes | None = None
    probe_plan_path: Path | None = None
    recording_policy_path: Path | None = None
    measurement_request: MeasurementRequest | None = None
    event_engine: str = "python"


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(f"invalid project job bundle: {message}")


def capture_job(input: ProjectInput, config_bytes: bytes, deck_bytes: bytes,
                policy_bytes: bytes | None, solver_profile_bytes: bytes | None,
                until_tick: int, output: Path, nonce: str, *,
                config_path: Path | None = None, deck_path: Path | None = None,
                policy_path: Path | None = None,
                solver_profile_path: Path | None = None,
                probe_plan_bytes: bytes | None = None, recording_policy_bytes: bytes | None = None,
                probe_plan_path: Path | None = None, recording_policy_path: Path | None = None,
                measurement_request: MeasurementRequest | None = None, event_engine: str = "python") -> CapturedProjectJob:
    _require(isinstance(input, ProjectInput), "project input")
    _require(type(event_engine) is str and event_engine in ("python","rust"), "event engine")
    if measurement_request is not None:
        parse_request(request_bytes(measurement_request))
    _require(type(until_tick) is int and until_tick >= 0, "horizon")
    _require(isinstance(nonce, str) and bool(nonce) and "\x00" not in nonce, "nonce")
    _require(isinstance(output, Path) and output.is_absolute(), "output path")
    _require(type(config_bytes) is bytes and type(deck_bytes) is bytes, "required bytes")
    _require(type(policy_bytes) in (bytes, type(None)), "policy bytes")
    _require(type(solver_profile_bytes) in (bytes, type(None)), "solver bytes")
    _require(type(probe_plan_bytes) in (bytes, type(None)) and type(recording_policy_bytes) in (bytes, type(None))
             and (probe_plan_bytes is None) == (recording_policy_bytes is None), 'recording input pair')
    for label, path in (("config", config_path), ("deck", deck_path),
                        ("policy", policy_path), ("solver", solver_profile_path),
                        ('probe-plan', probe_plan_path), ('recording-policy', recording_policy_path)):
        _require(path is None or (isinstance(path, Path) and path.is_absolute() and
                                   ".." not in path.parts), f"{label} path")
    _require(input.manifest_path.is_absolute() and
             _sha(input.manifest_content) == input.manifest_sha256,
             "project manifest identity")
    paths: set[Path] = set()
    for source in input.sources:
        _require(source.path.is_absolute() and source.path not in paths and
                 _sha(source.content) == source.sha256, "source identity")
        paths.add(source.path)
    return CapturedProjectJob(input, config_bytes, deck_bytes, policy_bytes,
                              solver_profile_bytes, until_tick, output, nonce,
                              config_path, deck_path, policy_path, solver_profile_path,
                              probe_plan_bytes, recording_policy_bytes, probe_plan_path, recording_policy_path,
                              measurement_request, event_engine)


def write_job_bundle(stage: Path, job: CapturedProjectJob) -> Path:
    _require(type(job.event_engine) is str and job.event_engine in ("python","rust"), "event engine")
    stage = Path(stage)
    stage.mkdir()
    (stage / "inputs").mkdir()

    def store(content: bytes | None) -> dict[str, str] | None:
        if content is None:
            return None
        digest = _sha(content)
        relative = f"inputs/{digest}"
        path = stage / relative
        if not path.exists():
            path.write_bytes(content)
        return {"file": relative, "sha256": digest}

    inputs = {
        "project": store(job.project.manifest_content),
        "config": store(job.config_bytes),
        "deck": store(job.deck_bytes),
        "policy": store(job.policy_bytes),
        "solver": store(job.solver_profile_bytes),
    }
    recording = job.probe_plan_bytes is not None
    _require(recording == (job.recording_policy_bytes is not None), 'recording input pair')
    if recording:
        inputs.update({'probe-plan': store(job.probe_plan_bytes), 'recording-policy': store(job.recording_policy_bytes)})
    sources = [dict(path=str(source.path), **store(source.content))
               for source in job.project.sources]
    descriptor = {
        "schema_version": "1.3", "event_engine": job.event_engine, "nonce": job.nonce,
        "top": job.project.top, "manifest_path": str(job.project.manifest_path),
        "until_tick": job.until_tick, "output": str(job.output),
        "inputs": inputs, "sources": sources,
        "original_paths": {"config": str(job.config_path) if job.config_path else None,
                           "deck": str(job.deck_path) if job.deck_path else None,
                           "policy": str(job.policy_path) if job.policy_path else None,
                           "solver": str(job.solver_profile_path) if job.solver_profile_path else None},
    }
    if recording:
        descriptor['original_paths'].update({
            'probe-plan': str(job.probe_plan_path) if job.probe_plan_path is not None else None,
            'recording-policy': str(job.recording_policy_path) if job.recording_policy_path is not None else None})
    if job.measurement_request is not None:
        content = request_bytes(job.measurement_request)
        descriptor['schema_version'] = '1.3'
        descriptor['measurement'] = {'request': loads(content), 'sha256': _sha(content)}
    path = stage / "job.json"
    path.write_text(json.dumps(descriptor, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    return path


def read_job_bundle(descriptor: Path) -> CapturedProjectJob:
    descriptor = Path(descriptor)

    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, f"duplicate JSON key {key}")
            result[key] = value
        return result

    try:
        data = json.loads(descriptor.read_text(encoding="utf-8"),
                          object_pairs_hook=pairs,
                          parse_constant=lambda value: _require(False, f"non-finite {value}"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid project job bundle: descriptor: {exc}") from exc
    _require(type(data) is dict, 'descriptor object')
    version = data.get('schema_version')
    selected = version == '1.3'
    measured = version == '1.2' or selected and 'measurement' in data
    expected_fields = {
        "schema_version", "nonce", "top", "manifest_path", "until_tick",
        "output", "inputs", "sources", "original_paths"}
    _require(set(data) == expected_fields | ({'event_engine'} if selected else set()) | ({'measurement'} if measured else set()), 'descriptor fields')
    _require(data["schema_version"] in ('1.0', '1.1', '1.2', '1.3'), "schema version")
    event_engine = data['event_engine'] if selected else 'python'
    _require(type(event_engine) is str and event_engine in ('python','rust'), 'event engine')
    _require(type(data['inputs']) is dict, 'input fields')
    recording = version == '1.1' or (measured or selected) and 'probe-plan' in data['inputs']
    measurement_request = None
    if measured:
        block = data['measurement']
        _require(type(block) is dict and set(block) == {'request', 'sha256'}, 'measurement fields')
        content = dumps(block['request'])
        _require(_sha(content) == block['sha256'], 'measurement digest')
        measurement_request = parse_request(content)
    roles = _INPUT_ROLES | {'probe-plan', 'recording-policy'} if recording else _INPUT_ROLES
    _require(type(data["nonce"]) is str and bool(data["nonce"]) and
             "\x00" not in data["nonce"], "nonce")
    _require(type(data["top"]) is str and
             re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", data["top"]) is not None,
             "top")
    _require(type(data["until_tick"]) is int and data["until_tick"] >= 0,
             "horizon")

    def original_path(value, label):
        _require(type(value) is str and "\x00" not in value, label)
        path = Path(value)
        _require(path.is_absolute() and ".." not in path.parts, label)
        return path

    manifest_path = original_path(data["manifest_path"], "manifest path")
    output = original_path(data["output"], "output path")
    _require(type(data["original_paths"]) is dict and
             set(data["original_paths"]) == (roles - {'project'}),
             "original path fields")
    original_paths = {name: original_path(value, f"{name} path") if value is not None else None
                      for name, value in data["original_paths"].items()}
    _require(not (descriptor.parent / "inputs").is_symlink(), "inputs symlink")
    _require(type(data["inputs"]) is dict and set(data["inputs"]) == roles,
             "input roles")

    def take(entry, label):
        _require(type(entry) is dict and set(entry) == {"file", "sha256"},
                 f"{label} fields")
        relative, digest = entry["file"], entry["sha256"]
        _require(type(relative) is str and type(digest) is str and
                 _DIGEST.fullmatch(digest) is not None and
                 relative == f"inputs/{digest}", f"{label} path/digest")
        path = descriptor.parent / relative
        _require(not path.is_symlink() and path.is_file(), f"{label} missing or symlink")
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise ValueError(f"invalid project job bundle: {label}: {exc}") from exc
        _require(_sha(content) == digest, f"{label} digest")
        return content

    inputs = data["inputs"]
    if recording:
        _require(inputs['probe-plan'] is not None and inputs['recording-policy'] is not None, 'recording input pair')
    _require(inputs["project"] is not None and inputs["config"] is not None and
             inputs["deck"] is not None, "required inputs")
    content = {role: take(inputs[role], role) if inputs[role] is not None else None
               for role in roles}
    _require(type(data["sources"]) is list and bool(data["sources"]), "sources")
    sources = []
    seen = set()
    for index, row in enumerate(data["sources"]):
        _require(type(row) is dict and set(row) == {"path", "file", "sha256"},
                 f"source {index} fields")
        path = original_path(row["path"], f"source {index} path")
        _require(path.is_relative_to(manifest_path.parent), f"source {index} path escape")
        _require(path not in seen, "duplicate source")
        seen.add(path)
        source_bytes = take({"file": row["file"], "sha256": row["sha256"]},
                            f"source {index}")
        try:
            source_bytes.decode("utf-8")
        except UnicodeError as exc:
            raise ValueError(f"invalid project job bundle: source {index} UTF-8") from exc
        sources.append(CapturedSource(path, source_bytes, row["sha256"]))
    project_bytes = content["project"]
    try:
        project_data = json.loads(project_bytes.decode("utf-8"), object_pairs_hook=pairs)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid project job bundle: project JSON: {exc}") from exc
    _require(type(project_data) is dict and project_data.get("top") == data["top"] and
             type(project_data.get("sources")) is list and
             len(project_data["sources"]) == len(sources), "project identity")
    project = ProjectInput(data["top"], tuple(sources), manifest_path,
                           _sha(project_bytes), project_bytes)
    return CapturedProjectJob(project, content["config"], content["deck"],
                              content["policy"], content["solver"],
                              data["until_tick"], output, data["nonce"],
                              original_paths["config"], original_paths["deck"],
                              original_paths["policy"], original_paths["solver"],
                              content.get('probe-plan'), content.get('recording-policy'),
                              original_paths.get('probe-plan'), original_paths.get('recording-policy'),
                              measurement_request, event_engine)
