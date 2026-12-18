import sys, time, argparse, os, numpy as np, torch
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L
torch.set_num_threads(1)
RUN_DIR = HERE / 'runs'
ap=argparse.ArgumentParser(); ap.add_argument('--seed',type=int,default=0); ap.add_argument('--iters',type=int,default=100); ap.add_argument('--lag',type=int,default=1)
a=ap.parse_args()
W,fd,ret,dates=L.load_data(); Xp,Xf,_,_=L.build_features(W,fd,macro_lag_days=a.lag)
trans=L.make_transitions(fd); tr,val,test=L.split_indices(fd,trans); trans_all=np.concatenate([val,test])
mu,sd=L.scale_features(Xf,tr); Xs=(Xf-mu)/sd
ac=L.train_ppo(Xs,W,tr,seed=a.seed,iters=a.iters,verbose=False)
r,w,to=L.evaluate_policy(ac,Xs,W,trans_all,[0.6,0.3,0.1],L.FEE)
print(f'macro_lag{a.lag}_s{a.seed}_it{a.iters}: {L.perf_stats(r)} turn {to.mean():.3f} meanw {np.round(w.mean(0),3)}', flush=True)
RUN_DIR.mkdir(parents=True, exist_ok=True)
np.savez(RUN_DIR / f'macrolag{a.lag}_s{a.seed}_it{a.iters}.npz', rets=r, weights=w, turns=to, seed=a.seed, lag=a.lag)
