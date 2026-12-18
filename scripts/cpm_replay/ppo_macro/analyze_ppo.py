import os, sys, numpy as np, pandas as pd, torch
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L
torch.set_num_threads(1)
DATA_DIR = HERE.parent / 'datasets'
ROOT = str(DATA_DIR) + os.sep
RUN = str(HERE / 'runs') + os.sep
W,fd,ret,dates=L.load_data(); Xp,Xf,np_,nf=L.build_features(W,fd)
trans=L.make_transitions(fd); tr,val,test=L.split_indices(fd,trans); trans_all=np.concatenate([val,test])
years=pd.DatetimeIndex(fd[trans_all+1]).year
print('OOS transitions',len(trans_all), fd[trans_all[0]+1].date(), fd[trans_all[-1]+1].date())

def st(r): return L.perf_stats(r)
def line(name,r,to=None,extra=''):
    s=st(r)
    print(f'{name:28s} final {s["final"]:7.0f} CAGR {s["CAGR"]:6.1f}% Sharpe {s["Sharpe"]:5.2f} vol {s["vol"]:5.1f}% MaxDD {s["MaxDD"]:6.1f}%'+(f' turn {to.mean():.3f}' if to is not None else '')+(' '+extra if extra else ''))
    return s

print('\n=== BASELINES (OOS 2022-01..2026-12, net 10bps per L1 turnover) ===')
def target_baselines():
    out={}
    for name,fn in [('static 60/30/10',lambda t: np.array([.6,.3,.1])),('equal weight',lambda t: np.array([1/3,1/3,1/3])),('1wk momentum',lambda t: np.array([1,0,0]) if W[t,0]>=W[t,1] else np.array([0,1,0])),('100% BTC',lambda t: np.array([1,0,0])),('100% ETH',lambda t: np.array([0,1,0]))]:
        first=np.asarray(fn(trans_all[0]),float); first/=first.sum()
        r,w,to=L.simulate_target(fn,W,trans_all,L.FEE,prev_w_init=first)
        out[name]=(r,w,to)
    R=np.mean([np.load(ROOT+f'seed_runs{os.sep}seed_{s}.npz')['R'] for s in range(8)],axis=0)
    r,w,to=L.simulate_target(lambda t:R[t],W,trans_all,L.FEE,prev_w_init=R[trans_all[0]])
    out['CPM 8-seed mean']=(r,w,to)
    def vt(t):
        lo=max(0,t-11); seg=W[lo:t+1,0]*2/3+W[lo:t+1,1]/3
        v=np.std(seg)*np.sqrt(52) if len(seg)>2 else 1.0
        c=min(1.0,0.40/max(v,1e-6))
        return np.array([2/3*c,1/3*c,1-c])
    first=vt(trans_all[0]); r,w,to=L.simulate_target(vt,W,trans_all,L.FEE,prev_w_init=first)
    out['vol-target 40% 2:1']=(r,w,to)
    return out
bl=target_baselines()
for k,(r,w,to) in bl.items(): line(k,r,to)

print('\n=== PPO FROZEN (trained <=2021) per-seed ===')
def load_frozen(variant, nseeds=8, iters=100):
    out=[]; models=[]
    for s in range(nseeds):
        d=np.load(RUN+f'{variant}_s{s}_it{iters}.npz', allow_pickle=True)
        d=dict(d)
        if isinstance(d.get('state'), np.ndarray): d['state']=d['state'].item()
        out.append(d)
    return out
def build_model(obs_dim, state):
    ac=L.ActorCritic(obs_dim,64)
    if isinstance(state, np.ndarray): state=state.item()
    ac.load_state_dict({k:torch.tensor(v) for k,v in state.items()})
    ac.eval(); return ac
for variant in ['price','macro']:
    ds=load_frozen(variant)
    rs=[d['rets'] for d in ds]; finals=[1000*np.prod(1+r) for r in rs]
    sharpes=[st(r)['Sharpe'] for r in rs]; dds=[st(r)['MaxDD'] for r in rs]; turns=[d['turns'].mean() for d in ds]
    print(f'{variant}: finals mean {np.mean(finals):.0f} min {np.min(finals):.0f} max {np.max(finals):.0f} | Sharpe mean {np.mean(sharpes):.2f} range {np.min(sharpes):.2f}-{np.max(sharpes):.2f} | MaxDD mean {np.mean(dds):.1f} range {np.min(dds):.1f}-{np.max(dds):.1f} | turn {np.mean(turns):.3f}')
    print('  per-seed finals:', [int(round(x)) for x in finals])
    # ensemble across seeds
    X = Xf if variant=='macro' else Xp
    mu,sd=ds[0]['mu'],ds[0]['sd']; Xs=(X-mu)/sd
    obs_dim=Xs.shape[1]+3
    models=[build_model(obs_dim,d['state']) for d in ds]
    r,w,to=L.evaluate_ensemble(models,Xs,W,trans_all,[0.6,0.3,0.1],L.FEE)
    line(f'PPO frozen {variant} ENSEMBLE',r,to, extra='meanw '+str(np.round(w.mean(0),3)))
    # also store for later
    if variant=='macro': macro_frozen_ens=(r,w,to)
    else: price_frozen_ens=(r,w,to)

print('\n=== PPO WALK-FORWARD YEARLY (5 seeds, retrain each year) ===')
for variant in ['price','macro']:
    ds=[torch.load(RUN+f'wf_{variant}_s{s}.pt', map_location='cpu', weights_only=False) for s in range(5)]
    print(f'\n{variant} per-seed:')
    for s,d in enumerate(ds):
        line(f'  wf {variant} seed {s}', d['rets'], d['turns'], extra='meanw '+str(np.round(d['weights'].mean(0),3)))
    # WF ensemble: average 5 seeds' weights per year fold
    prev_w=np.array([0.6,0.3,0.1]); all_r=[]; all_w=[]; all_t=[]
    for yi,Y in enumerate([2022,2023,2024,2025,2026]):
        # build 5 models for this fold
        mods=[]; mets=[]
        for s in range(5):
            fold=ds[s]['models'][yi]; assert fold['year']==Y
            X = Xf if variant=='macro' else Xp
            mu,sd=fold['mu'],fold['sd']; Xs=((X-mu)/sd)
            obs_dim=Xs.shape[1]+3
            mods.append(build_model(obs_dim,fold['state'])); mets.append(Xs)
        ev=trans[pd.DatetimeIndex(fd[trans+1]).year==Y]
        envs=[L.Env(mets[k],W,L.FEE) for k in range(5)]
        with torch.no_grad():
            for t in ev:
                ws=[]
                for k in range(5):
                    obs=torch.from_numpy(envs[k].observe(t,prev_w)).unsqueeze(0)
                    w=mods[k].mean_action(obs).squeeze(0).numpy(); ws.append(w/w.sum())
                w=np.mean(ws,axis=0); w=w/w.sum()
                net,cost,turn,post_w=envs[0].step_reward(t,w,prev_w)
                all_r.append(net); all_w.append(w.copy()); all_t.append(turn); prev_w=post_w
    all_r=np.array(all_r); all_w=np.array(all_w); all_t=np.array(all_t)
    line(f'WF {variant} ENSEMBLE',all_r,all_t,extra='meanw '+str(np.round(all_w.mean(0),3)))
    if variant=='macro': macro_wf_ens=(all_r,all_w,all_t)
    else: price_wf_ens=(all_r,all_w,all_t)

print('\n=== YEARLY RETURNS (%) net: baselines vs PPO macro ===')
macro_frozen_ens_r=macro_frozen_ens[0]
# macro wf seed mean? use ensemble macro wf; also per-seed average path not meaningful; report ensemble
cols=['static','equal','CPM','volTarget40','PPO_macro_frozen_ens','PPO_macro_wf_ens']
series={'static':bl['static 60/30/10'][0],'equal':bl['equal weight'][0],'CPM':bl['CPM 8-seed mean'][0],'volTarget40':bl['vol-target 40% 2:1'][0],'PPO_macro_frozen_ens':macro_frozen_ens_r,'PPO_macro_wf_ens':macro_wf_ens[0]}
rows=[]
for Y in [2022,2023,2024,2025,2026]:
    m=years==Y; row={'year':Y,'n':int(m.sum())}
    for c in cols:
        row[c]=round((np.prod(1+series[c][m])-1)*100,1)
    rows.append(row)
print(pd.DataFrame(rows).to_string(index=False))

print('\n=== PPO macro weights / regime behavior (frozen ensemble) ===')
r2,w2,to2=macro_frozen_ens
print('mean weights by year (BTC/ETH/USD), USD mean, turnover:')
for Y in [2022,2023,2024,2025,2026]:
    m=years==Y
    print(Y, np.round(w2[m].mean(0),3), 'turn', round(to2[m].mean(),3), 'ret%', round((np.prod(1+r2[m])-1)*100,1))
print('overall mean weights', np.round(w2.mean(0),3), 'corr USD weight vs next week BTC ret', round(float(np.corrcoef(w2[:,2], W[trans_all+1,0])[0,1]),3))

print('\n=== feature ablation contrast (frozen ensemble & WF ensemble) ===')
line('frozen price ENSEMBLE',price_frozen_ens[0],price_frozen_ens[2])
line('frozen macro ENSEMBLE',macro_frozen_ens[0],macro_frozen_ens[2])
line('WF price ENSEMBLE',price_wf_ens[0],price_wf_ens[2])
line('WF macro ENSEMBLE',macro_wf_ens[0],macro_wf_ens[2])
