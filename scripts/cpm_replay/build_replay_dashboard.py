import argparse
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from build_portfolio_models import build_catalog, build_catalog_from_path

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE / "datasets"
REPO_ROOT = HERE.parent.parent
DEFAULT_HTML_OUT = REPO_ROOT / "dashboard-frontend" / "public" / "replay" / "index.html"
DEFAULT_JSON_OUT = HERE / "out" / "cpm_replay_data.json"
DEFAULT_CHALLENGER_JSON = HERE / "out" / "ppo_replay_data.json"

parser = argparse.ArgumentParser(description="Build the self-contained CPM research replay HTML.")
parser.add_argument("--html-out", type=Path, default=DEFAULT_HTML_OUT)
parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
parser.add_argument(
    "--challenger-json",
    type=Path,
    default=None,
    help="Optional challenger policy JSON (default: out/ppo_replay_data.json when that file exists).",
)
parser.add_argument(
    "--no-challenger",
    action="store_true",
    help="Ignore any challenger JSON and build the CPM-only dashboard.",
)
args = parser.parse_args()


def _num(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{where} must be a number")
    f = float(v)
    if not math.isfinite(f):
        raise ValueError(f"{where} must be finite")
    return f


def _weights(w, where):
    if not isinstance(w, list) or len(w) != 3:
        raise ValueError(f"{where} must be a list of 3 numbers [btc, eth, usd]")
    vals = [_num(x, f"{where}[{j}]") for j, x in enumerate(w)]
    if any(x < -1e-4 or x > 1 + 1e-4 for x in vals):
        raise ValueError(f"{where} weights must each be between 0 and 1, got {vals}")
    if abs(sum(vals) - 1.0) > 0.01:
        raise ValueError(f"{where} weights must sum to ~1, got sum={sum(vals):.4f}")
    return vals


def load_challenger(path, main_dates):
    try:
        raw = json.loads(path.read_text())
    except Exception as exc:
        raise ValueError(f"cannot parse JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("top level must be a JSON object")
    meta = raw.get("meta")
    if not isinstance(meta, dict):
        raise ValueError("missing/invalid 'meta' object")
    for field in ("key", "label", "color", "desc"):
        val = meta.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"meta.{field} must be a non-empty string")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", meta["color"]):
        raise ValueError(f"meta.color must be a 6-digit hex color like '#f472b6', got {meta['color']!r}")
    frames_raw = raw.get("frames")
    if not isinstance(frames_raw, list) or not frames_raw:
        raise ValueError("'frames' must be a non-empty list")
    date_to_idx = {d: i for i, d in enumerate(main_dates)}
    clean_frames = []
    prev_idx = None
    for fi, fr in enumerate(frames_raw):
        if not isinstance(fr, dict):
            raise ValueError(f"frames[{fi}] must be an object")
        d = fr.get("d")
        if not isinstance(d, str) or d not in date_to_idx:
            raise ValueError(f"frames[{fi}].d={d!r} is not a date in the main CPM replay")
        gi = date_to_idx[d]
        if prev_idx is not None and gi != prev_idx + 1:
            raise ValueError(
                f"challenger frame dates must be a contiguous subset of main replay dates in order "
                f"(frame {fi}={d} follows {frames_raw[fi - 1].get('d')!r})"
            )
        prev_idx = gi
        clean_frames.append({
            "d": d,
            "eq": _num(fr.get("eq"), f"frames[{fi}].eq"),
            "wr": _num(fr.get("wr"), f"frames[{fi}].wr"),
            "w": _weights(fr.get("w"), f"frames[{fi}].w"),
        })
    start_idx = date_to_idx[clean_frames[0]["d"]]
    end_idx = date_to_idx[clean_frames[-1]["d"]]
    if abs(clean_frames[0]["eq"] - 1000.0) > 2.0:
        raise ValueError(f"challenger frames[0].eq must be rebased to ~$1,000, got {clean_frames[0]['eq']}")
    if "range" in meta:
        expected = [clean_frames[0]["d"], clean_frames[-1]["d"]]
        if meta["range"] != expected:
            raise ValueError(f"meta.range must match the challenger frame range {expected}, got {meta['range']!r}")
    if "weeks" in meta and meta["weeks"] != len(clean_frames):
        raise ValueError(f"meta.weeks={meta['weeks']!r} does not match {len(clean_frames)} frames")
    seeds_raw = raw.get("seeds")
    if not isinstance(seeds_raw, dict):
        raise ValueError("missing/invalid 'seeds' object")
    seed_ids_from_meta = None
    if "seed_ids" in meta:
        if not isinstance(meta["seed_ids"], list):
            raise ValueError("meta.seed_ids must be a list")
        seed_ids_from_meta = [str(x) for x in meta["seed_ids"]]
        if len(set(seed_ids_from_meta)) != len(seed_ids_from_meta):
            raise ValueError("meta.seed_ids contains duplicates")
    seed_keys = [str(k) for k in seeds_raw.keys()]
    if seed_ids_from_meta is not None and set(seed_ids_from_meta) != set(seed_keys):
        raise ValueError(f"meta.seed_ids {seed_ids_from_meta} does not match seeds keys {seed_keys}")
    seed_order = seed_ids_from_meta if seed_ids_from_meta is not None else seed_keys
    clean_seeds = {}
    for sid in seed_order:
        sd = seeds_raw.get(sid)
        if not isinstance(sd, dict):
            raise ValueError(f"seeds[{sid!r}] must be an object")
        eq_list = sd.get("eq")
        if not isinstance(eq_list, list) or len(eq_list) != len(clean_frames):
            raise ValueError(f"seeds[{sid!r}].eq must have {len(clean_frames)} entries (one per challenger frame)")
        clean_eq = [_num(v, f"seeds[{sid!r}].eq[{j}]") for j, v in enumerate(eq_list)]
        if abs(clean_eq[0] - 1000.0) > 2.0:
            raise ValueError(f"seeds[{sid!r}].eq[0] must be rebased to ~$1,000, got {clean_eq[0]}")
        w_list = sd.get("w")
        if not isinstance(w_list, list) or len(w_list) != len(clean_frames):
            raise ValueError(f"seeds[{sid!r}].w must have {len(clean_frames)} rows")
        clean_w = [_weights(row, f"seeds[{sid!r}].w[{j}]") for j, row in enumerate(w_list)]
        clean_seeds[sid] = {"eq": clean_eq, "w": clean_w}
    if "latest_weights" in meta:
        _weights(meta["latest_weights"], "meta.latest_weights")
    return {
        "key": meta["key"],
        "label": meta["label"],
        "color": meta["color"],
        "desc": meta["desc"],
        "start_idx": start_idx,
        "end_idx": end_idx,
        "start_date": clean_frames[0]["d"],
        "end_date": clean_frames[-1]["d"],
        "meta": meta,
        "frames": clean_frames,
        "seeds": clean_seeds,
    }

td = pd.read_parquet(DATASETS_DIR / "ticker_daily_extended.pqt")
R = pd.read_parquet(DATASETS_DIR / "replay_today_ratio.pqt")
V = pd.read_parquet(DATASETS_DIR / "replay_today_values.pqt")

eth = td[td.ticker == 'ETH-USD'].copy()
btc = td[td.ticker == 'BTC-USD'].copy().reindex(eth.index)
ret = np.column_stack([btc['close'] / btc['open'], eth['close'] / eth['open'], np.ones(len(eth))])
P = 7
n = len(R)
W = np.array([np.cumprod(ret[e * P:(e + 1) * P], axis=0)[-1] - 1 for e in range(n)])

Vtot = V.sum(axis=1).values
ai_eq_single = Vtot / Vtot[0] * 1000.0
# ---- seed ensemble (seeds 0..7 from seed_runs/) ----
seed_ids = [0, 1, 2, 3, 4, 5, 6, 7]
seed_eq = {}
seed_w = {}
for sid in seed_ids:
    d = np.load(DATASETS_DIR / "seed_runs" / f"seed_{sid}.npz")
    Vs = d['V'].sum(axis=1)
    assert len(Vs) == n, (sid, len(Vs), n)
    seed_eq[sid] = Vs / Vs[0] * 1000.0
    seed_w[sid] = d['R'].astype(float)
ai_eq = np.mean([seed_eq[s] for s in seed_ids], axis=0)
w_mean = np.mean([seed_w[s] for s in seed_ids], axis=0)
bench = {
    'static': (W * np.array([.6, .3, .1])).sum(1),
    'equal': W.mean(1),
    'btc': W[:, 0],
    'eth': W[:, 1],
    'mom': np.array([W[e, 0 if W[e - 1, 0] >= W[e - 1, 1] else 1] if e > 0 else 0.0 for e in range(n)]),
}


def to_eq(wr):
    a = np.ones(n) * 1000.0
    for e in range(1, n):
        a[e] = a[e - 1] * (1 + wr[e])
    return a


eq = {
    'ai': ai_eq,
    'static': to_eq(bench['static']),
    'equal': to_eq(bench['equal']),
    'btc': to_eq(bench['btc']),
    'eth': to_eq(bench['eth']),
    'mom': to_eq(bench['mom']),
}
wr = {
    'ai': np.concatenate([[0.0], ai_eq[1:] / ai_eq[:-1] - 1]),
    'static': bench['static'], 'equal': bench['equal'], 'btc': bench['btc'], 'eth': bench['eth'], 'mom': bench['mom'],
}
keys = ['ai', 'static', 'equal', 'btc', 'eth', 'mom']
frames = []
for e in range(n):
    frames.append({
        'd': R.index[e].strftime('%Y-%m-%d'),
        'eq': {k: round(float(eq[k][e]), 2) for k in keys},
        'wr': {k: round(float(wr[k][e]), 6) for k in keys},
        'w': [round(float(w_mean[e, 0]), 4), round(float(w_mean[e, 1]), 4), round(float(w_mean[e, 2]), 4)],
    })

seeds_blob = {}
for sid in seed_ids:
    seeds_blob[str(sid)] = {
        'eq': [round(float(x), 2) for x in seed_eq[sid]],
        'w': [[round(float(x), 4) for x in row] for row in seed_w[sid]],
    }
seed_finals = {str(sid): round(float(seed_eq[sid][-1])) for sid in seed_ids}
latest_w_by_seed = {str(sid): [round(float(x), 4) for x in seed_w[sid][-1]] for sid in seed_ids}
asset_names = ['BTC', 'ETH', 'USD']
latest_ranges = [[round(float(min(seed_w[s][-1][j] for s in seed_ids)), 4), round(float(max(seed_w[s][-1][j] for s in seed_ids)), 4)] for j in range(3)]

DATA = {
    'meta': {
        'title': 'Crypto Portfolio Replay',
        'range': [frames[0]['d'], frames[-1]['d']],
        'weeks': n,
        'note': 'Each frame is the end of a 7-day window · weights chosen at that frame apply to the following week · equity rebased to $1,000 at first frame.',
        'latest_weights': frames[-1]['w'],
        'source': 'Coinbase Exchange daily candles + committed ticker_daily.pqt (2016-05-18..2022-07-30), GA replay seed 0',
        'seed_ids': [str(s) for s in seed_ids],
        'seed_count': len(seed_ids),
        'seed_finals': seed_finals,
        'seed_final_min': min(seed_finals.values()),
        'seed_final_max': max(seed_finals.values()),
        'seed_final_mean': round(float(np.mean(list(seed_finals.values())))),
        'latest_weights_by_seed': latest_w_by_seed,
        'latest_ranges': latest_ranges,
        'asset_names': asset_names,
    },
    'frames': frames,
    'seeds': seeds_blob,
}

challenger_path = args.challenger_json if args.challenger_json is not None else DEFAULT_CHALLENGER_JSON
if args.no_challenger:
    if args.challenger_json is not None:
        parser.error("--no-challenger cannot be combined with --challenger-json")
    print("challenger: skipped (--no-challenger)")
elif challenger_path.exists():
    try:
        challenger = load_challenger(challenger_path, [fr['d'] for fr in frames])
    except ValueError as exc:
        raise SystemExit(f"Challenger JSON validation failed ({challenger_path}): {exc}")
    DATA['challenger'] = challenger
    print(
        "challenger: embedded", repr(challenger['label']), "from", challenger['start_date'],
        "to", challenger['end_date'], "| frames", len(challenger['frames']), "| seeds",
        len(challenger['seeds']), "|", challenger_path,
    )
else:
    if args.challenger_json is not None:
        parser.error(f"--challenger-json file not found: {challenger_path}")
    print("challenger: none found at", challenger_path, "(building CPM-only dashboard)")

args.json_out.parent.mkdir(parents=True, exist_ok=True)
args.html_out.parent.mkdir(parents=True, exist_ok=True)
payload = json.dumps(DATA, separators=(",", ":"))
with open(args.json_out, "w") as f:
    json.dump(DATA, f, separators=(",", ":"))

tpl = (HERE / "replay_template.html").read_text()
html = tpl.replace("__DATA__", payload)
with open(args.html_out, "w") as f:
    f.write(html)

# The dashboard catalog intentionally accepts only the early walk-forward macro
# challenger. Other supported replay builds (price-only/frozen challengers)
# must still complete; skip the catalog update instead of failing their build.
catalog_path = args.html_out.parent / "portfolio_models.json"
try:
    catalog = build_catalog_from_path(args.json_out)
except ValueError as exc:
    print("portfolio model catalog has unsupported challenger; building adaptive-only catalog:", exc)
    reduced = {key: value for key, value in DATA.items() if key != "challenger"}
    try:
        relative_source = str(args.json_out.resolve().relative_to(REPO_ROOT))
    except ValueError:
        relative_source = str(args.json_out)
    catalog = build_catalog(
        reduced,
        source_path=relative_source,
        source_bytes=args.json_out.read_bytes(),
    )
    catalog_path.write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    print("wrote adaptive-only portfolio model catalog ->", catalog_path)
else:
    catalog_path.write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    print("wrote portfolio model catalog ->", catalog_path)

# Ship the self-contained Algorithm Explorer next to the replay HTML.
algo_src = HERE / "algorithms_template.html"
if algo_src.exists():
    algo_out = args.html_out.parent / "algorithms.html"
    algo_html = algo_src.read_text()
    with open(algo_out, "w") as f:
        f.write(algo_html)
    print("wrote Algorithm Explorer", len(algo_html), "bytes ->", algo_out)
    algo_js_src = HERE / "algorithms.js"
    if algo_js_src.exists():
        algo_js_out = args.html_out.parent / "algorithms.js"
        algo_js_out.write_text(algo_js_src.read_text())
        print("wrote Algorithm Explorer JS ->", algo_js_out)

print("wrote JSON", len(payload), "bytes ->", args.json_out)
print("wrote HTML", len(html), "bytes ->", args.html_out, "; frames", len(frames))
print('first', frames[0])
print('last', frames[-1])
print('latest weights', DATA['meta']['latest_weights'])
