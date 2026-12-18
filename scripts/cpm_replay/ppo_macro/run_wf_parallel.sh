#!/bin/bash
# Re-run yearly walk-forward PPO seeds (macro + price-only), 5 seeds each.
set -u
cd "$(dirname "$0")"
mkdir -p runs
run_wf(){ uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with torch python ppo_walkforward.py --variant "$1" --seed "$2" --iters 100; }
export -f run_wf
for v in macro price; do for s in 0 1 2 3 4; do echo "$v $s"; done; done | xargs -P 8 -n 2 bash -c 'run_wf "$0" "$1"' > runs/wf_log.txt 2>&1
wait
echo DONE; grep -E "^(WF|  macro|  price)" runs/wf_log.txt | tail -40
