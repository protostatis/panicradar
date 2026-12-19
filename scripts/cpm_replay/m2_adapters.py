#!/usr/bin/env python3
"""Offline, fail-closed adapters for M2 weekly inference prerequisites."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

try:
    from .weekly_inference import (
        MODEL,
        VARIANT,
        Inputs,
        InputUnavailableError,
        _canonical,
        _parse_utc,
    )
except ImportError:  # direct script invocation
    from weekly_inference import (
        MODEL,
        VARIANT,
        Inputs,
        InputUnavailableError,
        _canonical,
        _parse_utc,
    )

INPUT_SCHEMA = "panicradar.weekly_inputs.v1"
CHECKPOINT_SCHEMA = "panicradar.checkpoint_manifest.v1"


class FileInputProvider:
    """Read-only provider for one explicitly captured input snapshot."""

    def __init__(self, input_file: str | Path):
        self.input_file = Path(input_file)

    def load_as_of(self, cutoff: datetime) -> Inputs:
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("requested cutoff must be timezone-aware")
        try:
            raw = json.loads(
                self.input_file.read_text(encoding="utf-8"), parse_constant=_reject_constant
            )
        except FileNotFoundError as exc:
            raise InputUnavailableError("captured input snapshot is unavailable") from exc
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError("captured input snapshot is malformed") from exc
        if not isinstance(raw, dict) or raw.get("schema") != INPUT_SCHEMA:
            raise ValueError("unsupported captured input snapshot schema")
        required = (
            "cutoff",
            "available_at",
            "captured_at",
            "audit_status",
            "payload",
            "fingerprint",
        )
        if any(key not in raw for key in required):
            raise ValueError("captured input snapshot is incomplete")
        if not isinstance(raw["payload"], dict):
            raise ValueError("captured input payload must be an object")
        stored_cutoff = _parse_utc(raw["cutoff"], "cutoff")
        if stored_cutoff != cutoff.astimezone(stored_cutoff.tzinfo):
            raise InputUnavailableError("captured input cutoff does not match request")
        _parse_utc(raw["available_at"], "available_at")
        _parse_utc(raw["captured_at"], "captured_at")
        if not isinstance(raw["audit_status"], str) or not raw["audit_status"].strip():
            raise ValueError("audit_status must be a nonempty string")
        actual = "sha256:" + hashlib.sha256(_canonical(raw["payload"]).encode()).hexdigest()
        if raw["fingerprint"] != actual:
            raise ValueError("captured input fingerprint mismatch")
        return Inputs(
            raw["available_at"], raw["captured_at"], actual, raw["audit_status"], raw["payload"]
        )


def _reject_constant(value: str):
    raise ValueError(f"invalid JSON constant {value}")


@dataclass(frozen=True)
class CheckpointManifest:
    model: str
    variant: str
    version: str
    path: Path
    sha256: str


def verify_checkpoint_manifest(manifest_path: str | Path) -> CheckpointManifest:
    """Validate checkpoint identity/integrity without loading model code."""
    try:
        manifest = json.loads(
            Path(manifest_path).read_text(encoding="utf-8"), parse_constant=_reject_constant
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("checkpoint manifest is unavailable or malformed") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != CHECKPOINT_SCHEMA:
        raise ValueError("unsupported checkpoint manifest schema")
    if manifest.get("model") != MODEL or manifest.get("variant") != VARIANT:
        raise ValueError("checkpoint model or variant mismatch")
    version = manifest.get("version")
    path_value = manifest.get("path")
    digest = manifest.get("sha256")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("checkpoint version is required")
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("checkpoint path is required")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("checkpoint sha256 must be lowercase hexadecimal")
    checkpoint = (Path(manifest_path).resolve().parent / path_value).resolve()
    if not checkpoint.is_file():
        raise ValueError("checkpoint file is unavailable")
    actual = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    if actual != digest:
        raise ValueError("checkpoint hash mismatch")
    return CheckpointManifest(manifest["model"], manifest["variant"], version, checkpoint, actual)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input-file")
    group.add_argument("--checkpoint-manifest")
    args = parser.parse_args()
    try:
        if args.input_file:
            p = FileInputProvider(args.input_file)
            # Validate file structure/fingerprint with its declared cutoff.
            raw = json.loads(p.input_file.read_text(encoding="utf-8"))
            result = p.load_as_of(_parse_utc(raw["cutoff"], "cutoff"))
            output = {
                "cutoff": raw["cutoff"],
                "available_at": result.available_at,
                "captured_at": result.captured_at,
                "audit_status": result.audit_status,
                "fingerprint": result.fingerprint,
                "source": raw.get("source"),
            }
        else:
            item = verify_checkpoint_manifest(args.checkpoint_manifest)
            output = {
                "model": item.model,
                "variant": item.variant,
                "version": item.version,
                "sha256": item.sha256,
            }
        print(json.dumps(output, sort_keys=True))
        return 0
    except (ValueError, InputUnavailableError, OSError, KeyError) as exc:
        print(f"verification failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
