"""Fail-closed Torch adapter for an approved PPO macro checkpoint."""

from __future__ import annotations

import math
from typing import Any

try:
    from .m2_adapters import verify_checkpoint_manifest
    from .weekly_inference import ASSETS, Inputs, ModelUnavailableError
except ImportError:  # direct script/test import from scripts/cpm_replay
    from m2_adapters import verify_checkpoint_manifest
    from weekly_inference import ASSETS, Inputs, ModelUnavailableError

CHECKPOINT_SCHEMA = "panicradar.macro_policy_checkpoint.v1"


class MacroPolicyAdapter:
    costs = {"cost_bps": 10.0, "cost_rule": "10bps-per-unit-L1"}

    def __init__(self, manifest_path: str):
        self.manifest = verify_checkpoint_manifest(manifest_path)
        self.version = self.manifest.version

    def infer(self, inputs: Inputs) -> dict[str, float]:
        try:
            import torch

            try:
                from .ppo_macro.ppo_lib import ActorCritic
            except ImportError:
                from ppo_macro.ppo_lib import ActorCritic
        except (ImportError, ModuleNotFoundError) as exc:
            raise ModelUnavailableError("Torch is unavailable for macro inference") from exc
        payload = inputs.payload
        if not isinstance(payload, dict) or payload.get("feature_set") != "price+macro":
            raise ValueError("payload feature_set must be price+macro")
        if payload.get("obs_dim") != 41:
            raise ValueError("payload obs_dim must be 41")
        features = _vector(payload.get("features"), 38, "features")
        prev = _vector(payload.get("prev_weights"), 3, "prev_weights")
        if any(x < 0 for x in prev) or abs(sum(prev) - 1) > 1e-8:
            raise ValueError("prev_weights must be nonnegative and sum to one")
        try:
            # Explicitly disable pickle globals; only tensor/state payloads are allowed.
            checkpoint = torch.load(self.manifest.path, map_location="cpu", weights_only=True)
            if not isinstance(checkpoint, dict) or checkpoint.get("schema") != CHECKPOINT_SCHEMA:
                raise ValueError("unsupported macro checkpoint schema")
            if checkpoint.get("feature_set") != "price+macro" or checkpoint.get("obs_dim") != 41:
                raise ValueError("checkpoint feature schema mismatch")
            members = checkpoint.get("ensemble")
            if not isinstance(members, list) or not members:
                raise ValueError("checkpoint ensemble is required")
            actions = []
            for item in members:
                if not isinstance(item, dict):
                    raise ValueError("invalid ensemble member")
                mu = _vector(item.get("mu"), 38, "mu")
                sd = _vector(item.get("sd"), 38, "sd")
                if any(x <= 0 for x in sd):
                    raise ValueError("sd must be positive")
                model = ActorCritic(41, 64)
                state = item.get("state")
                if not isinstance(state, dict):
                    raise ValueError("model state is required")
                model.load_state_dict(state, strict=True)
                model.eval()
                obs = torch.tensor(
                    [[(x - m) / s for x, m, s in zip(features, mu, sd)] + prev], dtype=torch.float32
                )
                with torch.no_grad():
                    action = model.mean_action(obs).squeeze(0)
                if action.shape != (3,) or not torch.isfinite(action).all():
                    raise ValueError("model produced invalid action")
                actions.append(action)
            mean = torch.stack(actions).mean(0)
            mean = mean / mean.sum()
            if not torch.isfinite(mean).all() or (mean < 0).any():
                raise ValueError("ensemble produced invalid weights")
            values = [float(x) for x in mean.tolist()]
            total = sum(values)
            return dict(zip(ASSETS, [x / total for x in values]))
        except ValueError:
            raise
        except Exception as exc:
            raise ModelUnavailableError("approved macro checkpoint is invalid") from exc


def _vector(value: Any, length: int, label: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise ValueError(f"{label} must contain {length} values")
    if any(
        isinstance(x, bool) or not isinstance(x, (float, int)) or not math.isfinite(x)
        for x in value
    ):
        raise ValueError(f"{label} must contain finite numbers")
    return [float(x) for x in value]
