"""Minimal, reproducible PPO implementation for the weekly allocation env.

- Gaussian policy over 3 pre-softmax allocation logits -> capped softmax action.
- Separate 2x64 tanh actor/critic MLPs (~14k params).
- GAE(lambda), clipped PPO objective, value loss, entropy bonus, grad clipping.
- Deterministic given torch/numpy seeds with torch.set_num_threads(1).
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from typing import Dict, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
from torch.distributions import Normal

from data import N_ASSETS, ReplayData
from env import DEFAULT_CAPS, DEFAULT_COST_BPS, REWARD_SCALE, VecWeeklyEnv


@dataclass
class PPOConfig:
    hidden: int = 64
    n_envs: int = 16
    rollout_steps: int = 64
    updates: int = 240
    epochs: int = 4
    minibatch_size: int = 256
    gamma: float = 0.99
    gae_lambda: float = 0.95
    clip_coef: float = 0.2
    vf_coef: float = 0.5
    ent_coef: float = 0.005
    lr: float = 3e-4
    weight_decay: float = 1e-4
    max_grad_norm: float = 0.5
    log_std_init: float = -0.7
    log_std_min: float = -2.0
    log_std_max: float = 0.5
    cost_bps: float = DEFAULT_COST_BPS
    caps: Tuple[float, float, float] = tuple(DEFAULT_CAPS.tolist())
    reward_scale: float = REWARD_SCALE
    dd_penalty: float = 0.0
    dd_threshold: float = 0.15
    risk_aversion: float = 0.0
    min_len: int = 52
    max_len: int = 156
    lr_schedule: str = "cosine"
    schedule_updates: int = 0  # if >0, cosine LR horizon; enables exact early-stop reproduction

    def to_dict(self) -> Dict:
        return asdict(self)


def _layer_init(layer: nn.Linear, gain: float) -> nn.Linear:
    nn.init.orthogonal_(layer.weight, gain=gain)
    nn.init.zeros_(layer.bias)
    return layer


class ActorCritic(nn.Module):
    def __init__(self, obs_dim: int, hidden: int = 64, log_std_init: float = -0.7):
        super().__init__()
        self.obs_dim = int(obs_dim)
        self.actor = nn.Sequential(
            _layer_init(nn.Linear(obs_dim, hidden), math.sqrt(2.0)),
            nn.Tanh(),
            _layer_init(nn.Linear(hidden, hidden), math.sqrt(2.0)),
            nn.Tanh(),
            _layer_init(nn.Linear(hidden, N_ASSETS), 0.01),
        )
        self.critic = nn.Sequential(
            _layer_init(nn.Linear(obs_dim, hidden), math.sqrt(2.0)),
            nn.Tanh(),
            _layer_init(nn.Linear(hidden, hidden), math.sqrt(2.0)),
            nn.Tanh(),
            _layer_init(nn.Linear(hidden, 1), 1.0),
        )
        self.log_std = nn.Parameter(torch.full((N_ASSETS,), float(log_std_init)))

    def forward_actor(self, obs: torch.Tensor) -> torch.Tensor:
        return self.actor(obs)

    def forward_value(self, obs: torch.Tensor) -> torch.Tensor:
        return self.critic(obs).squeeze(-1)

    def n_params(self) -> int:
        return sum(p.numel() for p in self.parameters())


def set_global_seeds(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(1)


def save_checkpoint(path: str, model: ActorCritic, cfg: PPOConfig, seed: int) -> None:
    torch.save(
        {
            "state_dict": model.state_dict(),
            "obs_dim": model.obs_dim,
            "hidden": cfg.hidden,
            "config": cfg.to_dict(),
            "seed": int(seed),
        },
        path,
    )


def load_checkpoint(path: str) -> Tuple[ActorCritic, Dict]:
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    cfg = PPOConfig(**{k: v for k, v in ckpt["config"].items() if k in PPOConfig.__dataclass_fields__})
    if "caps" in ckpt["config"]:
        cfg.caps = tuple(ckpt["config"]["caps"])
    model = ActorCritic(obs_dim=ckpt["obs_dim"], hidden=ckpt["hidden"], log_std_init=cfg.log_std_init)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    return model, ckpt


def model_logits_fn(model: ActorCritic):
    """Return a numpy batch callable giving deterministic actor-mean logits."""
    model.eval()

    def fn(obs: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            x = torch.from_numpy(np.asarray(obs, dtype=np.float32))
            return model.forward_actor(x).cpu().numpy()

    return fn


def train_ppo(
    data: ReplayData,
    seed: int,
    cfg: Optional[PPOConfig] = None,
    verbose: bool = False,
    eval_callback=None,
    eval_every: int = 0,
) -> Tuple[ActorCritic, Dict]:
    if cfg is None:
        cfg = PPOConfig()
    set_global_seeds(seed)
    obs_dim = data.X.shape[1] + N_ASSETS
    model = ActorCritic(obs_dim=obs_dim, hidden=cfg.hidden, log_std_init=cfg.log_std_init)
    env = VecWeeklyEnv(
        data=data,
        n_envs=cfg.n_envs,
        seed=seed + 1000,
        cost_bps=cfg.cost_bps,
        caps=np.asarray(cfg.caps, dtype=np.float64),
        min_len=cfg.min_len,
        max_len=cfg.max_len,
        reward_scale=cfg.reward_scale,
        dd_penalty=cfg.dd_penalty,
        dd_threshold=cfg.dd_threshold,
        risk_aversion=cfg.risk_aversion,
        obs_dim=obs_dim,
    )
    optimizer = torch.optim.Adam(model.parameters(), lr=cfg.lr, eps=1e-5, weight_decay=cfg.weight_decay)
    T = cfg.rollout_steps
    B = cfg.n_envs
    batch_size = T * B
    rng = np.random.default_rng(seed + 2000)
    history = []
    obs = env.obs()

    for upd in range(cfg.updates):
        # ---- collect rollout ----
        obs_buf = np.empty((T, B, obs_dim), dtype=np.float32)
        act_buf = np.empty((T, B, N_ASSETS), dtype=np.float32)
        logp_buf = np.empty((T, B), dtype=np.float32)
        rew_buf = np.empty((T, B), dtype=np.float32)
        done_buf = np.empty((T, B), dtype=np.float32)
        val_buf = np.empty((T, B), dtype=np.float32)
        model.eval()
        with torch.no_grad():
            for t in range(T):
                obs_buf[t] = obs
                obs_t = torch.from_numpy(obs)
                mean = model.forward_actor(obs_t)
                std = model.log_std.exp().expand_as(mean)
                dist = Normal(mean, std)
                raw = dist.sample()
                logp = dist.log_prob(raw).sum(-1)
                val = model.forward_value(obs_t)
                next_obs, reward, done, _info = env.step(raw.cpu().numpy())
                act_buf[t] = raw.cpu().numpy()
                logp_buf[t] = logp.cpu().numpy()
                rew_buf[t] = reward
                done_buf[t] = done.astype(np.float32)
                val_buf[t] = val.cpu().numpy()
                obs = next_obs
            next_val = model.forward_value(torch.from_numpy(obs)).cpu().numpy()

        # ---- GAE ----
        adv_buf = np.zeros((T, B), dtype=np.float32)
        last = np.zeros(B, dtype=np.float32)
        for t in range(T - 1, -1, -1):
            next_v = next_val if t == T - 1 else val_buf[t + 1]
            nonterm = 1.0 - done_buf[t]
            delta = rew_buf[t] + cfg.gamma * next_v * nonterm - val_buf[t]
            last = delta + cfg.gamma * cfg.gae_lambda * nonterm * last
            adv_buf[t] = last
        ret_buf = adv_buf + val_buf

        # flatten
        b_obs = torch.from_numpy(obs_buf.reshape(batch_size, obs_dim))
        b_act = torch.from_numpy(act_buf.reshape(batch_size, N_ASSETS))
        b_logp = torch.from_numpy(logp_buf.reshape(batch_size))
        b_adv = torch.from_numpy(adv_buf.reshape(batch_size))
        b_ret = torch.from_numpy(ret_buf.reshape(batch_size))
        b_adv = (b_adv - b_adv.mean()) / (b_adv.std(unbiased=False) + 1e-8)

        # ---- PPO epochs ----
        model.train()
        if cfg.lr_schedule == "cosine":
            horizon = cfg.schedule_updates if cfg.schedule_updates > 0 else cfg.updates
            frac = 1.0 - upd / max(horizon - 1, 1)
            frac = min(max(frac, 0.0), 1.0)
            lr_now = cfg.lr * (0.1 + 0.9 * 0.5 * (1.0 + math.cos(math.pi * (1.0 - frac))))
        else:
            lr_now = cfg.lr
        for pg in optimizer.param_groups:
            pg["lr"] = lr_now

        n_mb = max(batch_size // cfg.minibatch_size, 1)
        mb_size = batch_size // n_mb
        perm = rng.permutation(batch_size)
        approx_kl_vals = []
        clip_fracs = []
        for _ in range(cfg.epochs):
            for mb in range(n_mb):
                idx = perm[mb * mb_size : (mb + 1) * mb_size]
                idx_t = torch.from_numpy(idx)
                o = b_obs[idx_t]
                a = b_act[idx_t]
                old_lp = b_logp[idx_t]
                adv = b_adv[idx_t]
                ret = b_ret[idx_t]
                mean = model.forward_actor(o)
                std = model.log_std.exp().expand_as(mean)
                dist = Normal(mean, std)
                new_lp = dist.log_prob(a).sum(-1)
                entropy = dist.entropy().sum(-1).mean()
                new_val = model.forward_value(o)
                log_ratio = new_lp - old_lp
                ratio = torch.exp(log_ratio)
                surr1 = ratio * adv
                surr2 = torch.clamp(ratio, 1.0 - cfg.clip_coef, 1.0 + cfg.clip_coef) * adv
                actor_loss = -torch.min(surr1, surr2).mean()
                value_loss = 0.5 * (new_val - ret).pow(2).mean()
                loss = actor_loss + cfg.vf_coef * value_loss - cfg.ent_coef * entropy
                optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), cfg.max_grad_norm)
                optimizer.step()
                with torch.no_grad():
                    model.log_std.clamp_(cfg.log_std_min, cfg.log_std_max)
                    approx_kl_vals.append(float(((ratio - 1.0) - log_ratio).mean().item()))
                    clip_fracs.append(float(((ratio - 1.0).abs() > cfg.clip_coef).float().mean().item()))

        if verbose and (upd % 40 == 0 or upd == cfg.updates - 1):
            print(
                f"seed {seed} upd {upd:3d}/{cfg.updates} lr {lr_now:.2e} "
                f"rew_mean {rew_buf.mean():+.4f} val {val_buf.mean():+.3f} "
                f"ent {float(entropy.detach()):.3f} std {float(model.log_std.exp().detach().mean()):.3f} "
                f"kl {np.mean(approx_kl_vals):.4f} clip {np.mean(clip_fracs):.3f}",
                flush=True,
            )
        if eval_callback is not None and eval_every > 0 and ((upd + 1) % eval_every == 0 or upd == cfg.updates - 1):
            model.eval()
            eval_callback(upd + 1, model)
            model.train()
        history.append(
            {
                "upd": upd,
                "rew_mean": float(rew_buf.mean()),
                "val_mean": float(val_buf.mean()),
                "std": float(model.log_std.exp().detach().mean()),
                "kl": float(np.mean(approx_kl_vals)),
                "clip": float(np.mean(clip_fracs)),
            }
        )

    model.eval()
    info = {"seed": seed, "n_params": model.n_params(), "updates": cfg.updates, "history": history}
    return model, info
