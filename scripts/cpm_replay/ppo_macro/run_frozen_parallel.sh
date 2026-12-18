#!/bin/bash
# Re-run frozen PPO seeds (macro + price-only), 8 seeds each.
set -u
cd "$(dirname "$0")"
mkdir -p runs
run_one(){ uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with torch python ppo_frozen.py --variant "$1" --seed "$2" --iters 100; }
export -f run_one
for v in macro price; do for s in 0 1 2 3 4 5 6 7; do echo "$v $s"; done; done | xargs -P 8 -n 2 bash -c 'run_one "$0" "$1"' > runs/frozen_log.txt 2>&1
wait
echo DONE; cat runs/frozen_log.txt | grep -E "^(macro|price)_s"
