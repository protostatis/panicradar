"""Verify ppo_replay_data.json against the replay frame calendar and contract.

Run from repo root:
  python scripts/cpm_replay/ppo/verify.py
(no third-party deps required beyond pandas/pyarrow for parquet check; pass
 --skip-parquet to check only JSON/main JSON calendar).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPLAY_DIR = HERE.parent
OUT_DIR = REPLAY_DIR / "out"
DATASETS_DIR = REPLAY_DIR / "datasets"

REQUIRED_META = [
    "key",
    "label",
    "color",
    "desc",
    "model",
    "feature_set",
    "cost_bps",
    "range",
    "weeks",
    "seed_ids",
    "latest_weights",
    "note",
    "split",
]


def verify(
    ppo_json: Path = OUT_DIR / "ppo_replay_data.json",
    main_json: Path = OUT_DIR / "cpm_replay_data.json",
    ratio_pqt: Path = DATASETS_DIR / "replay_today_ratio.pqt",
    skip_parquet: bool = False,
    verbose: bool = True,
) -> bool:
    checks = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))
        if verbose:
            print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    data = json.load(open(ppo_json))
    meta = data.get("meta", {})
    frames = data.get("frames", [])
    seeds = data.get("seeds", {})

    check("top-level keys meta/frames/seeds", set(data.keys()) >= {"meta", "frames", "seeds"})
    check("meta required keys present", all(k in meta for k in REQUIRED_META), str([k for k in REQUIRED_META if k not in meta]))
    check("meta.key == ppo", meta.get("key") == "ppo")
    check("meta.model/feature_set", meta.get("model") == "ppo_v0" and meta.get("feature_set") == "price-only-v0")
    check("meta.cost_bps == 10", meta.get("cost_bps") == 10)
    check("meta.color", meta.get("color") == "#f472b6")

    # Calendar from dataset/main JSON
    if skip_parquet:
        cal = None
    else:
        import pandas as pd

        cal = [d.strftime("%Y-%m-%d") for d in pd.read_parquet(ratio_pqt).index]
    main_dates = None
    if main_json.exists():
        md = json.load(open(main_json))
        main_dates = [f["d"] for f in md.get("frames", [])]
    dates = [f.get("d") for f in frames]
    n = len(frames)
    check("frames non-empty", n > 0, f"{n} frames")
    check("meta.weeks == len(frames)", meta.get("weeks") == n)
    check("meta.range matches first/last frame", meta.get("range") == [dates[0], dates[-1]] if n else False,
          f"{meta.get('range')} vs {[dates[0], dates[-1]] if n else None}")
    check("dates sorted unique", dates == sorted(set(dates)))
    if cal is not None:
        check("all dates exist in replay_today_ratio index", all(d in set(cal) for d in dates))
    if main_dates is not None:
        check("all dates exist in main replay JSON frames", all(d in set(main_dates) for d in dates))
    # weekly contiguous
    from datetime import date as _date

    ok_weekly = True
    for a, b in zip(dates[:-1], dates[1:]):
        ya, ma, da = map(int, a.split("-"))
        yb, mb, db = map(int, b.split("-"))
        if (_date(yb, mb, db) - _date(ya, ma, da)).days != 7:
            ok_weekly = False
            break
    check("dates contiguous weekly (7d steps)", ok_weekly)
    expected_split = {
        "train": ["2016-05-26", "2021-12-31"],
        "val": ["2022-01-01", "2023-12-31"],
        "test": ["2024-01-01", "2026-12-17"],
    }
    check("meta.split matches contract", meta.get("split") == expected_split, str(meta.get("split")))

    # frames fields
    ok_schema = all(set(f.keys()) >= {"d", "eq", "wr", "w"} for f in frames)
    check("frame fields d/eq/wr/w", ok_schema)
    ok_num = True
    ok_wsum = True
    ok_wcap = True
    ok_wr = True
    ok_wr0 = True
    max_wsum_err = 0.0
    max_wr_err = 0.0
    caps = [0.75, 0.55, 1.0]
    for k, f in enumerate(frames):
        eq = f["eq"]
        wr = f["wr"]
        w = f["w"]
        vals = [eq, wr] + list(w)
        if any((isinstance(x, float) and (x != x or abs(x) == float("inf"))) for x in vals):
            ok_num = False
        if eq <= 0:
            ok_num = False
        if len(w) != 3 or any(x < -1e-9 for x in w):
            ok_wsum = False
        s = sum(w)
        max_wsum_err = max(max_wsum_err, abs(s - 1.0))
        if abs(s - 1.0) > 1e-6:
            ok_wsum = False
        if any(w[j] > caps[j] + 2e-4 for j in range(3)):
            ok_wcap = False
        if k == 0:
            if abs(eq - 1000.0) > 1e-9 or wr != 0.0:
                ok_wr0 = False
        else:
            prev = frames[k - 1]["eq"]
            implied = eq / prev - 1.0
            err = abs(implied - wr)
            max_wr_err = max(max_wr_err, err)
            if err > 2e-5:
                ok_wr = False
    check("no NaN/Inf and positive eq in frames", ok_num)
    check("frame weights sum to 1", ok_wsum, f"max |sum-1|={max_wsum_err:.2e}")
    check("frame weights within caps (BTC<=0.75, ETH<=0.55, USD<=1)", ok_wcap)
    check("frame 0 eq=1000 and wr=0", ok_wr0)
    check("eq[e]/eq[e-1]-1 ~= wr[e]", ok_wr, f"max |err|={max_wr_err:.2e}")

    # seeds
    seed_ids = [str(x) for x in meta.get("seed_ids", [])]
    check("seed_ids match seeds keys", sorted(seed_ids) == sorted(seeds.keys()), f"{seed_ids} vs {list(seeds.keys())}")
    check("seed count >= 2", len(seed_ids) >= 2, f"{len(seed_ids)} seeds")
    ok_seed_len = True
    ok_seed_finite = True
    ok_seed_eq0 = True
    ok_seed_wsum = True
    max_seed_wsum_err = 0.0
    seed_eqs = []
    seed_ws = []
    for sid in seed_ids:
        s = seeds[sid]
        eqs = s["eq"]
        ws = s["w"]
        if len(eqs) != n or len(ws) != n:
            ok_seed_len = False
            continue
        seed_eqs.append(eqs)
        seed_ws.append(ws)
        for v in eqs:
            if v != v or abs(v) == float("inf") or v <= 0:
                ok_seed_finite = False
        if abs(eqs[0] - 1000.0) > 1e-6:
            ok_seed_eq0 = False
        for row in ws:
            if len(row) != 3 or any(x != x or abs(x) == float("inf") or x < -1e-9 for x in row):
                ok_seed_finite = False
                continue
            err = abs(sum(row) - 1.0)
            max_seed_wsum_err = max(max_seed_wsum_err, err)
            if err > 1e-6:
                ok_seed_wsum = False
    check("seed arrays align with frames length", ok_seed_len)
    check("seed arrays finite and positive", ok_seed_finite)
    check("seed eq rebased $1000 at first frame", ok_seed_eq0)
    check("seed weights sum to 1", ok_seed_wsum, f"max |sum-1|={max_seed_wsum_err:.2e}")

    if seed_eqs and len(seed_eqs) == len(seed_ids):
        mean_eq = [sum(seed_eqs[i][k] for i in range(len(seed_eqs))) / len(seed_eqs) for k in range(n)]
        max_eq_diff = max(abs(mean_eq[k] - frames[k]["eq"]) for k in range(n))
        check("frames.eq ~= seed-mean eq", max_eq_diff <= 0.02, f"max diff=${max_eq_diff:.4f}")
        if seed_ws:
            mean_w = [
                [sum(seed_ws[i][k][j] for i in range(len(seed_ws))) / len(seed_ws) for j in range(3)]
                for k in range(n)
            ]
            max_w_diff = max(abs(mean_w[k][j] - frames[k]["w"][j]) for k in range(n) for j in range(3))
            check("frames.w ~= seed-mean weights", max_w_diff <= 2e-4, f"max diff={max_w_diff:.2e}")
    check("meta.latest_weights == last frame w", n > 0 and meta.get("latest_weights") == frames[-1]["w"])
    check("note non-empty", isinstance(meta.get("note"), str) and len(meta.get("note", "")) > 20)
    check("range starts in val split and ends at test end",
          n > 0 and "2022-01-01" <= dates[0] <= "2023-12-31" and dates[-1] == "2026-12-17",
          f"{dates[0]}..{dates[-1]}")

    n_fail = sum(1 for _, ok, _ in checks if not ok)
    if verbose:
        print(f"\n{len(checks) - n_fail}/{len(checks)} checks passed")
    return n_fail == 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT_DIR / "ppo_replay_data.json")
    ap.add_argument("--main-json", type=Path, default=OUT_DIR / "cpm_replay_data.json")
    ap.add_argument("--ratio-pqt", type=Path, default=DATASETS_DIR / "replay_today_ratio.pqt")
    ap.add_argument("--skip-parquet", action="store_true")
    args = ap.parse_args()
    ok = verify(args.json, args.main_json, args.ratio_pqt, args.skip_parquet)
    sys.exit(0 if ok else 1)
