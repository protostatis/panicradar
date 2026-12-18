"""Weekly portfolio environment, action mapping, costs, and causal risk gate.

Action at frame e is a long-only simplex weight vector over BTC/ETH/USD with
per-asset caps.  Weight w[e] earns W[e+1].  Reward is scaled log growth of the
net portfolio return after L1 transaction costs (plus optional drawdown
penalty).  Transaction cost: cost_bps / 10000 * ||w - w_prev||_1, i.e. 10 bps
per dollar traded (a 50% switch costs ~10 bps of NAV).
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np

from data import INIT_WEIGHTS, N_ASSETS, ReplayData, WARMUP_IDX

DEFAULT_CAPS = np.array([0.75, 0.55, 1.0], dtype=np.float64)  # BTC, ETH, USD
DEFAULT_COST_BPS = 10.0
REWARD_SCALE = 10.0


def softmax_capped(logits: np.ndarray, caps: np.ndarray = DEFAULT_CAPS) -> np.ndarray:
    """Map arbitrary logits to a capped simplex (long-only, sum 1).

    Supports single (3,) or batch (B, 3) inputs.  Softmax first, then any
    weight above its cap is clipped and the excess is redistributed
    proportionally among uncapped assets (iteratively).
    """
    x = np.asarray(logits, dtype=np.float64)
    single = x.ndim == 1
    if single:
        x = x[None, :]
    caps = np.asarray(caps, dtype=np.float64)
    if caps.shape != (N_ASSETS,):
        raise ValueError("caps must have 3 entries")
    if caps.sum() < 1.0:
        raise ValueError("caps must sum to >= 1 for a feasible simplex")
    z = x - np.max(x, axis=-1, keepdims=True)
    y = np.exp(z)
    y /= y.sum(axis=-1, keepdims=True)
    w = y.copy()
    for _ in range(20):
        over = w > caps + 1e-12
        if not over.any():
            break
        w = np.minimum(w, caps)
        deficit = 1.0 - w.sum(axis=-1, keepdims=True)
        free = (~over) & (w < caps - 1e-12)
        free_sum = np.where(free, w, 0.0).sum(axis=-1, keepdims=True)
        # if no free weight mass, distribute equally among free slots
        equal_share = free.astype(np.float64)
        equal_share /= np.maximum(equal_share.sum(axis=-1, keepdims=True), 1.0)
        add_prop = np.where(free, w / np.maximum(free_sum, 1e-12), 0.0) * deficit
        add_eq = equal_share * deficit
        add = np.where(free_sum > 1e-12, add_prop, add_eq)
        w = w + add
    # final cleanup: numerical sum to 1 and clamp
    w = np.clip(w, 0.0, caps)
    w /= w.sum(axis=-1, keepdims=True)
    if single:
        return w[0]
    return w


def apply_risk_gate_weights(w: np.ndarray, gate: float) -> np.ndarray:
    """Scale the crypto sleeve (BTC+ETH) by gate in [0, 1], remainder to USD."""
    g = float(np.clip(gate, 0.0, 1.0))
    crypto = np.asarray(w[:2], dtype=np.float64) * g
    out = np.empty(3, dtype=np.float64)
    out[:2] = crypto
    out[2] = 1.0 - crypto.sum()
    return out


def gate_value(data: ReplayData, e: int, params: Optional[Dict]) -> float:
    """Causal vol/trend risk gate evaluated on frame e raw features.

    Returns multiplier in [g_min, 1] for total crypto exposure.  Params:
      mode: "none" | "vol" | "trend" | "vol_trend"
      g_min: minimum crypto multiplier when fully risk-off
      vol mode: vol_start (ann. vol where fade begins), vol_full (ann. vol at g_min)
      trend mode: risk-off when both avg mom26 < mom_thresh and avg ma_dist52 < ma_thresh
    """
    if not params or params.get("mode", "none") == "none":
        return 1.0
    mode = params.get("mode", "none")
    g_min = float(params.get("g_min", 0.2))
    rf = data.raw_features[e]
    vol13 = float(rf[data.feature_index("avg_vol13")])
    mom26 = 0.5 * (
        float(rf[data.feature_index("mom26_BTC")]) + float(rf[data.feature_index("mom26_ETH")])
    )
    ma52 = 0.5 * (
        float(rf[data.feature_index("ma_dist52_BTC")]) + float(rf[data.feature_index("ma_dist52_ETH")])
    )
    g = 1.0
    if mode in ("vol", "vol_trend"):
        start = float(params.get("vol_start", 0.6))
        full = float(params.get("vol_full", 1.1))
        if np.isfinite(vol13):
            frac = np.clip((vol13 - start) / max(full - start, 1e-9), 0.0, 1.0)
            g = min(g, 1.0 - (1.0 - g_min) * float(frac))
    if mode in ("trend", "vol_trend"):
        mom_th = float(params.get("mom_thresh", 0.0))
        ma_th = float(params.get("ma_thresh", 0.0))
        if np.isfinite(mom26) and np.isfinite(ma52):
            if mom26 < mom_th and ma52 < ma_th:
                g = min(g, g_min)
    return float(np.clip(g, g_min, 1.0))


class VecWeeklyEnv:
    """Vectorized training episodes inside the train frame range.

    Episode decisions are at frames e = s .. s+L-1, earning W[e+1]; episode
    starts satisfy e >= warmup and the final realized week ends at or before
    the last train frame (inclusive), so no validation/test return is touched.
    """

    def __init__(
        self,
        data: ReplayData,
        n_envs: int = 16,
        seed: int = 0,
        cost_bps: float = DEFAULT_COST_BPS,
        caps: np.ndarray = DEFAULT_CAPS,
        min_len: int = 52,
        max_len: int = 156,
        reward_scale: float = REWARD_SCALE,
        dd_penalty: float = 0.0,
        dd_threshold: float = 0.15,
        risk_aversion: float = 0.0,
        init_w: np.ndarray = INIT_WEIGHTS,
        obs_dim: Optional[int] = None,
    ):
        self.data = data
        self.n_envs = int(n_envs)
        self.seed = int(seed)
        self.rng = np.random.default_rng(self.seed)
        self.cost_bps = float(cost_bps)
        self.caps = np.asarray(caps, dtype=np.float64)
        self.min_len = int(min_len)
        self.max_len = int(max_len)
        self.reward_scale = float(reward_scale)
        self.dd_penalty = float(dd_penalty)
        self.dd_threshold = float(dd_threshold)
        self.risk_aversion = float(risk_aversion)
        self._vol_b = np.nan_to_num(data.col("vol13_BTC"), nan=0.8)
        self._vol_e = np.nan_to_num(data.col("vol13_ETH"), nan=1.0)
        self._corr = np.nan_to_num(data.col("corr13"), nan=0.7)
        self.init_w = np.asarray(init_w, dtype=np.float64).copy()
        self.obs_dim = int(obs_dim if obs_dim is not None else data.X.shape[1] + N_ASSETS)

        tr0, tr1 = data.splits["train"]
        self.start_lo = max(data.warmup_idx, tr0)
        self.train_last = tr1
        self.last_decision = tr1 - 1  # decision e earns W[e+1], e+1 <= tr1
        self.start_hi = self.last_decision - self.min_len + 1  # inclusive
        if self.start_hi < self.start_lo:
            raise ValueError("train split too short for episode min_len")

        self.e = np.zeros(self.n_envs, dtype=np.int64)
        self.steps = np.zeros(self.n_envs, dtype=np.int64)
        self.lengths = np.zeros(self.n_envs, dtype=np.int64)
        self.prev_w = np.tile(self.init_w, (self.n_envs, 1))
        self.eq = np.ones(self.n_envs, dtype=np.float64)
        self.peak = np.ones(self.n_envs, dtype=np.float64)
        self.done = np.zeros(self.n_envs, dtype=bool)
        for i in range(self.n_envs):
            self._reset_one(i)

    def _reset_one(self, i: int) -> None:
        s = int(self.rng.integers(self.start_lo, self.start_hi + 1))
        max_l = min(self.max_len, self.train_last - s)
        if max_l < self.min_len:
            max_l = self.min_len
            s = self.train_last - self.min_len
        L = int(self.rng.integers(self.min_len, max_l + 1))
        self.e[i] = s
        self.steps[i] = 0
        self.lengths[i] = L
        self.prev_w[i] = self.init_w
        self.eq[i] = 1.0
        self.peak[i] = 1.0
        self.done[i] = False

    def obs(self) -> np.ndarray:
        base = self.data.X[self.e].astype(np.float64)
        return np.concatenate([base, self.prev_w], axis=1).astype(np.float32)

    def step(self, raw_logits: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Dict[str, np.ndarray]]:
        raw_logits = np.asarray(raw_logits, dtype=np.float64)
        w = softmax_capped(raw_logits, self.caps)
        cost = (self.cost_bps / 1e4) * np.abs(w - self.prev_w).sum(axis=1)
        cur = self.e  # decision frame e (features known at e)
        nxt = cur + 1
        gross = np.sum(w * self.data.W[nxt], axis=1)
        net = gross - cost
        log_ret = np.log(np.clip(1.0 + net, 1e-6, None))
        reward = self.reward_scale * log_ret
        if self.risk_aversion > 0.0:
            # Mean-variance weekly utility penalty using causal annualized
            # vol13/corr13 forecasts at decision frame e, expressed in scaled
            # weekly reward units: reward_scale * 0.5*lambda*var_ann/52.
            vb = self._vol_b[cur]
            ve = self._vol_e[cur]
            rho = self._corr[cur]
            port_var = (
                (w[:, 0] * vb) ** 2
                + (w[:, 1] * ve) ** 2
                + 2.0 * w[:, 0] * w[:, 1] * rho * vb * ve
            )
            reward = reward - self.reward_scale * 0.5 * self.risk_aversion * port_var / 52.0

        new_eq = self.eq * (1.0 + net)
        new_peak = np.maximum(self.peak, new_eq)
        if self.dd_penalty > 0.0:
            dd = new_eq / new_peak - 1.0
            reward = reward - self.dd_penalty * np.maximum(0.0, -dd - self.dd_threshold)

        self.prev_w = w
        self.e = nxt
        self.steps += 1
        self.eq = new_eq
        self.peak = new_peak
        done = self.steps >= self.lengths
        self.done = done
        for i in range(self.n_envs):
            if done[i]:
                self._reset_one(i)
        info = {
            "w": w,
            "net": net,
            "gross": gross,
            "cost": cost,
            "log_ret": log_ret,
        }
        return self.obs(), reward.astype(np.float32), done.copy(), info


def evaluate_rollout(
    data: ReplayData,
    logits_fn,
    start_idx: int,
    end_idx: int,
    cost_bps: float = DEFAULT_COST_BPS,
    caps: np.ndarray = DEFAULT_CAPS,
    init_w: np.ndarray = INIT_WEIGHTS,
    gate_params: Optional[Dict] = None,
) -> Dict[str, np.ndarray]:
    """Deterministic causal rollout on frames start_idx..end_idx inclusive.

    Frames align with the replay/frame contract:
      eq[0] = 1000, wr[0] = 0
      action w[k] at frame start+k earns W[start+k+1] -> wr[k+1]
      eq[k+1] = eq[k] * (1 + wr[k+1])
    Returns arrays of length n_frames: eq, w, wr, gross, cost, gate, time_idx.
    """
    n_frames = end_idx - start_idx + 1
    eq = np.empty(n_frames, dtype=np.float64)
    wr = np.zeros(n_frames, dtype=np.float64)
    gross = np.zeros(n_frames, dtype=np.float64)
    cost = np.zeros(n_frames, dtype=np.float64)
    w_arr = np.empty((n_frames, N_ASSETS), dtype=np.float64)
    gate_arr = np.ones(n_frames, dtype=np.float64)
    prev_w = np.asarray(init_w, dtype=np.float64).copy()
    cur_eq = 1000.0
    for k in range(n_frames):
        e = start_idx + k
        obs = np.concatenate([data.X[e], prev_w])[None, :].astype(np.float32)
        logits = np.asarray(logits_fn(obs))[0]
        w = softmax_capped(logits, caps)
        if gate_params is not None:
            g = gate_value(data, e, gate_params)
            gate_arr[k] = g
            w = apply_risk_gate_weights(w, g)
        w_arr[k] = w
        if k < n_frames - 1:
            c = (cost_bps / 1e4) * np.abs(w - prev_w).sum()
            gr = float(np.dot(w, data.W[e + 1]))
            net = gr - c
            cur_eq = cur_eq * (1.0 + net)
            eq[k + 1] = cur_eq
            wr[k + 1] = net
            gross[k + 1] = gr
            cost[k + 1] = c
        else:
            eq[k] = cur_eq
        prev_w = w
    eq[0] = 1000.0
    return {
        "eq": eq,
        "wr": wr,
        "w": w_arr,
        "gross": gross,
        "cost": cost,
        "gate": gate_arr,
        "dates": [data.date_strs[i] for i in range(start_idx, end_idx + 1)],
    }
