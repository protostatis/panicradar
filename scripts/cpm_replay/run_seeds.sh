#!/bin/bash
# Run the 8-seed GA/LSTM walk-forward replay ensemble in parallel.
# Usage: bash scripts/cpm_replay/run_seeds.sh
set -u
cd "$(dirname "$0")"
mkdir -p datasets/seed_runs

UV_ARGS=(
  run --quiet --python 3.11
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18"
  --with "torch" --with "pygad==2.12.0"
)

for s in 0 1 2 3 4 5 6 7; do
  (uv "${UV_ARGS[@]}" python fast_replay.py --seeds "$s" > "datasets/seed_runs/log_$s.txt" 2>&1) &
done

# Duplicate seed 0 with tag _rep to check determinism
(uv "${UV_ARGS[@]}" python fast_replay.py --seeds 0 --tag _rep > "datasets/seed_runs/log_0_rep.txt" 2>&1) &

wait
echo ALL_DONE
for f in datasets/seed_runs/log_*.txt; do
  echo "== $f"
  tail -2 "$f"
done
