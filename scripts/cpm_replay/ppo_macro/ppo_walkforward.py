import sys, time, argparse, os
from pathlib import Path
import numpy as np, pandas as pd, torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L
torch.set_num_threads(1)
RUN_DIR = HERE / 'runs'
ap=argparse.ArgumentParser()
ap.add_argument('--variant', default='macro')
ap.add_argument('--seed', type=int, default=0)
ap.add_argument('--iters', type=int, default=100)
args=ap.parse_args()
W,fd,ret,dates=L.load_data(); Xp,Xf,_,_=L.build_features(W,fd)
X = Xf if args.variant=='macro' else Xp
trans=L.make_transitions(fd)
years=[2022,2023,2024,2025,2026]
all_rets=[]; all_w=[]; all_turns=[]; all_dates=[]; year_marks={}
fold_models=[]
prev_w=np.array([0.6,0.3,0.1])
t0=time.time()
for Y in years:
    # train: transitions whose outcome date <= Dec31(Y-1)
    cutoff=pd.Timestamp(f'{Y-1}-12-31')
    tr=trans[fd[trans+1] <= cutoff]
    # eval: transitions whose outcome date in year Y
    ev=trans[pd.DatetimeIndex(fd[trans+1]).year == Y]
    mu,sd=L.scale_features(X,tr); Xs=(X-mu)/sd
    ac=L.train_ppo(Xs,W,tr,seed=args.seed+Y*101,iters=args.iters,verbose=False)
    env=L.Env(Xs,W,L.FEE); ac.eval()
    year_marks[Y]=len(all_rets)
    with torch.no_grad():
        for t in ev:
            obs=torch.from_numpy(env.observe(t,prev_w)).unsqueeze(0)
            w=ac.mean_action(obs).squeeze(0).numpy(); w=w/w.sum()
            net,cost,turn,post_w=env.step_reward(t,w,prev_w)
            all_rets.append(net); all_w.append(w.copy()); all_turns.append(turn); all_dates.append(fd[t+1]); prev_w=post_w
    fold_models.append({'year':Y,'state':{k:v.numpy() for k,v in ac.state_dict().items()},'mu':mu,'sd':sd})
    rr=np.array(all_rets[year_marks[Y]:]); ww=np.array(all_w[year_marks[Y]:])
    print(f'  {args.variant} s{args.seed} {Y}: n={len(ev)} ret={np.prod(1+rr)-1:.3f} stat={L.perf_stats(rr)} meanw={np.round(ww.mean(0),2)}', flush=True)
dt=time.time()-t0
all_rets=np.array(all_rets); all_w=np.array(all_w)
print(f'WF {args.variant} s{args.seed}: dt {dt:.1f}s OOS {L.perf_stats(all_rets)} turn {np.mean(all_turns):.3f} meanw {np.round(all_w.mean(0),3)}', flush=True)
RUN_DIR.mkdir(parents=True, exist_ok=True)
out=str(RUN_DIR / f'wf_{args.variant}_s{args.seed}.pt')
torch.save({'rets':all_rets,'weights':all_w,'turns':np.array(all_turns),'dates':all_dates,'models':fold_models,'variant':args.variant,'seed':args.seed,'iters':args.iters}, out)
