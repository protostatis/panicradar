import sys, time, argparse, os
from pathlib import Path
import numpy as np, torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L
torch.set_num_threads(1)
RUN_DIR = str(HERE / 'runs') + os.sep
ap=argparse.ArgumentParser()
ap.add_argument('--variant', default='macro')
ap.add_argument('--seed', type=int, default=0)
ap.add_argument('--iters', type=int, default=100)
ap.add_argument('--tag', default='')
ap.add_argument('--outdir', default=RUN_DIR)
args=ap.parse_args()
W,fd,ret,dates=L.load_data(); Xp,Xf,_,_=L.build_features(W,fd)
X = Xf if args.variant=='macro' else Xp
trans=L.make_transitions(fd); tr,val,test=L.split_indices(fd,trans)
trans_all=np.concatenate([val,test])
mu,sd=L.scale_features(X,tr); Xs=(X-mu)/sd
t0=time.time()
ac=L.train_ppo(Xs,W,tr,seed=args.seed,iters=args.iters,verbose=False)
dt=time.time()-t0
r,w,to=L.evaluate_policy(ac,Xs,W,trans_all,[0.6,0.3,0.1],L.FEE)
rv,wv,tov=L.evaluate_policy(ac,Xs,W,val,[0.6,0.3,0.1],L.FEE)
rt,wt,tot=L.evaluate_policy(ac,Xs,W,test,[0.6,0.3,0.1],L.FEE)
name=f'{args.variant}_s{args.seed}_it{args.iters}{args.tag}'
np.savez(args.outdir+name+'.npz', rets=r, weights=w, turns=to, rv=rv, wv=wv, rt=rt, wt=wt,
         state={k:v.numpy() for k,v in ac.state_dict().items()}, mu=mu, sd=sd, seed=args.seed, variant=args.variant, iters=args.iters)
print(f'{name}: dt {dt:.1f}s | OOS {L.perf_stats(r)} | val {L.perf_stats(rv)} | test {L.perf_stats(rt)} | turn {to.mean():.3f} meanw {np.round(w.mean(0),3)}', flush=True)
