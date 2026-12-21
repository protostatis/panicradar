import os
from pathlib import Path
import numpy as np, pandas as pd, torch, torch.nn as nn
from torch.distributions import Dirichlet

HERE = Path(__file__).resolve().parent
BASE = str(HERE.parent / 'datasets') + os.sep
FEE=0.001  # 10 bps per unit L1 turnover

def load_data(base=None):
    base = BASE if base is None else base
    td=pd.read_parquet(base+'ticker_daily_extended.pqt')
    eth=td[td.ticker=='ETH-USD'].copy(); btc=td[td.ticker=='BTC-USD'].copy().reindex(eth.index)
    ret=np.column_stack([btc['close'].values/btc['open'].values, eth['close'].values/eth['open'].values, np.ones(len(eth))])
    dates=eth.index
    # slice week returns (rows 0..n-1 each 7 days)
    n=len(dates)//7
    W=np.array([np.cumprod(ret[e*7:(e+1)*7],axis=0)[-1]-1 for e in range(n)])
    frame_dates=pd.DatetimeIndex([dates[min((e+1)*7,len(dates))-1] for e in range(n)])
    return W, frame_dates, ret, dates

def _roll_mom(W,j,w,t):
    lo=max(0,t-w+1)
    return float(np.prod(1+W[lo:t+1,j])-1)

def build_features(W, frame_dates, macro_lag_days=0, base=None):
    base = BASE if base is None else base
    n=len(W)
    dates=frame_dates
    macro=pd.read_parquet(base+'macro_daily.pqt')
    align_dates = dates - pd.Timedelta(days=macro_lag_days) if macro_lag_days else dates
    m=macro.reindex(align_dates, method='ffill')
    pb=np.cumprod(1+W[:,0]); pe=np.cumprod(1+W[:,1])
    # precompute vol4 series per asset
    vol4s=np.zeros((n,2)); vol12s=np.zeros((n,2))
    for j in range(2):
        for t in range(n):
            seg4=W[max(0,t-3):t+1,j]
            seg12=W[max(0,t-11):t+1,j]
            vol4s[t,j]=np.std(seg4) if len(seg4)>1 else 0.0
            vol12s[t,j]=np.std(seg12) if len(seg12)>1 else 0.0
    # macro derived
    vix=m['vix'].values; dxy=m['dxy'].values; tnx=m['tnx'].values; spx=m['spx'].values
    vix_chg4=np.zeros(n); dxy_r4=np.zeros(n); dxy_r12=np.zeros(n); tnx_chg4=np.zeros(n); tnx_chg12=np.zeros(n); spx_r4=np.zeros(n); spx_r12=np.zeros(n); vix_z=np.zeros(n); macro_risk=np.zeros(n)
    for t in range(n):
        lag4=max(0,t-4); lag12=max(0,t-12)
        vix_chg4[t]=np.log(max(vix[t],1e-6)/max(vix[lag4],1e-6))
        dxy_r4[t]=dxy[t]/dxy[lag4]-1; dxy_r12[t]=dxy[t]/dxy[lag12]-1
        tnx_chg4[t]=tnx[t]-tnx[lag4]; tnx_chg12[t]=tnx[t]-tnx[lag12]
        spx_r4[t]=spx[t]/spx[lag4]-1; spx_r12[t]=spx[t]/spx[lag12]-1
        lo=max(0,t-51)
        vix_seg=vix[lo:t+1]
        vix_z[t]=(vix[t]-vix_seg.mean())/(vix_seg.std()+1e-6)
    macro_risk = vix_z - 20*spx_r4 + 20*dxy_r4  # rough risk-off score

    price_cols=[]; rel_cols=[]; macro_cols=[]
    rows_price=[]; rows_rel=[]; rows_macro=[]
    asset_names=['BTC','ETH']
    for t in range(n):
        rp=[]
        r1={}; r4={}; r12={}; v4={}; v12={}; dd={}; trend={}
        for j,name in enumerate(asset_names):
            r1[j]=float(W[t,j]); r4[j]=_roll_mom(W,j,4,t); r12[j]=_roll_mom(W,j,12,t); r26=_roll_mom(W,j,26,t)
            v4[j]=float(vol4s[t,j]); v12[j]=float(vol12s[t,j])
            p=pb if j==0 else pe
            lo52=max(0,t-51)
            dd[j]=p[t]/p[lo52:t+1].max()-1
            trend[j]=p[t]/p[max(0,t-11):t+1].mean()-1
            # vol z-score vs trailing 52w
            lv=np.log(np.maximum(vol4s[max(0,t-51):t+1,j],1e-8))
            lvz=(np.log(max(v4[j],1e-8))-lv.mean())/(lv.std()+1e-6) if len(lv)>4 else 0.0
            rp += [r1[j], r4[j], r12[j], r26, v4[j], v12[j], np.log((v4[j]+1e-8)/(v12[j]+1e-8)), dd[j], trend[j], lvz, r4[j]/(v12[j]+1e-4)]
            if t==0:
                pass
        rows_price.append(rp)
        # relative
        ebtc4=(1+r4[1])/(1+r4[0])-1; ebtc12=(1+r12[1])/(1+r12[0])-1
        lo=max(0,t-11)
        seg=np.column_stack([W[lo:t+1,0],W[lo:t+1,1]])
        corr=np.corrcoef(seg.T)[0,1] if len(seg)>2 and seg.std(0).min()>0 else 0.0
        rows_rel.append([ebtc4, ebtc12, float(corr), 0.5*(v12[0]+v12[1]), r1[1]-r1[0], 0.5*(r4[0]+r4[1])])
        rows_macro.append([vix_z[t], np.log(max(vix[t],1e-6)), vix_chg4[t], dxy_r4[t], dxy_r12[t], tnx_chg4[t], tnx_chg12[t], spx_r4[t], spx_r12[t], macro_risk[t]])
    # names
    for prefix in ['BTC','ETH']:
        price_cols += [f'{prefix}_r1',f'{prefix}_mom4',f'{prefix}_mom12',f'{prefix}_mom26',f'{prefix}_vol4',f'{prefix}_vol12',f'{prefix}_logvolratio',f'{prefix}_dd52',f'{prefix}_trend12',f'{prefix}_volz52',f'{prefix}_riskadjmom']
    rel_cols=['ethbtc_mom4','ethbtc_mom12','corr12','avg_vol12','disp_r1','avg_r4']
    macro_cols=['vix_z52','log_vix','vix_chg4','dxy_r4','dxy_r12','tnx_chg4','tnx_chg12','spx_r4','spx_r12','macro_risk']
    X_price=np.array(rows_price); X_rel=np.array(rows_rel); X_macro=np.array(rows_macro)
    X_priceonly=np.column_stack([X_price, X_rel])
    X_full=np.column_stack([X_price, X_rel, X_macro])
    names_priceonly=price_cols+rel_cols
    names_full=price_cols+rel_cols+macro_cols
    return X_priceonly, X_full, names_priceonly, names_full

def make_transitions(frame_dates, start_t=12):
    # transition t: decision at frame t -> outcome at frame t+1
    return np.arange(start_t, len(frame_dates)-1)

def split_indices(frame_dates, trans):
    out_years = frame_dates[trans+1]
    tr_frozen = trans[out_years <= pd.Timestamp('2021-12-31')]
    val = trans[(out_years >= pd.Timestamp('2022-01-01')) & (out_years <= pd.Timestamp('2023-12-31'))]
    test = trans[out_years >= pd.Timestamp('2024-01-01')]
    return tr_frozen, val, test

class ActorCritic(nn.Module):
    def __init__(self, obs_dim, hidden=64):
        super().__init__()
        self.actor=nn.Sequential(nn.Linear(obs_dim,hidden), nn.Tanh(), nn.Linear(hidden,hidden), nn.Tanh(), nn.Linear(hidden,3))
        self.critic=nn.Sequential(nn.Linear(obs_dim,hidden), nn.Tanh(), nn.Linear(hidden,hidden), nn.Tanh(), nn.Linear(hidden,1))
        # small init at last layer
        nn.init.orthogonal_(self.actor[-1].weight, gain=0.01); nn.init.zeros_(self.actor[-1].bias)
        nn.init.orthogonal_(self.critic[-1].weight, gain=1.0); nn.init.zeros_(self.critic[-1].bias)
    def dist(self, obs):
        logits=self.actor(obs)
        alpha=torch.nn.functional.softplus(logits)+0.1
        return Dirichlet(alpha)
    def value(self, obs):
        return self.critic(obs).squeeze(-1)
    def mean_action(self, obs):
        return self.dist(obs).mean

def scale_features(X, train_idx):
    Xt=X[train_idx]
    mu=Xt.mean(0); sd=Xt.std(0)+1e-6
    return mu, sd

class Env:
    def __init__(self, X_scaled, W, fee=FEE):
        self.X=X_scaled; self.W=W; self.fee=fee
    def observe(self, t, prev_w):
        return np.concatenate([self.X[t], prev_w]).astype(np.float32)
    def step_reward(self, t, w, prev_w):
        # action w applied to outcome week t+1; returns net, cost, turnover, post-week drifted weights
        turn=float(np.abs(w-prev_w).sum())
        cost=self.fee*turn
        factors=1.0+self.W[t+1]
        gross=float((w*factors).sum())
        net=(1.0-cost)*gross-1.0
        post_w=w*factors/gross
        return net, cost, turn, post_w

def evaluate_policy(model, X_scaled, W, trans, prev_w_init, fee=FEE):
    """Run deterministic policy sequentially over contiguous transitions."""
    env=Env(X_scaled,W,fee)
    prev_w=np.array(prev_w_init,dtype=float)
    rets=[]; weights=[]; turns=[]
    model.eval()
    with torch.no_grad():
        for t in trans:
            obs=torch.from_numpy(env.observe(t,prev_w)).unsqueeze(0)
            w=model.mean_action(obs).squeeze(0).numpy()
            w=w/w.sum()
            net,cost,turn,post_w=env.step_reward(t,w,prev_w)
            rets.append(net); weights.append(w.copy()); turns.append(turn)
            prev_w=post_w
    return np.array(rets), np.array(weights), np.array(turns)

def evaluate_ensemble(models, X_scaled, W, trans, prev_w_init, fee=FEE):
    env=Env(X_scaled,W,fee)
    prev_w=np.array(prev_w_init,dtype=float)
    rets=[]; weights=[]; turns=[]
    for m in models: m.eval()
    with torch.no_grad():
        for t in trans:
            obs=torch.from_numpy(env.observe(t,prev_w)).unsqueeze(0)
            ws=np.stack([m.mean_action(obs).squeeze(0).numpy() for m in models])
            w=ws.mean(0); w=w/w.sum()
            net,cost,turn,post_w=env.step_reward(t,w,prev_w)
            rets.append(net); weights.append(w.copy()); turns.append(turn)
            prev_w=post_w
    return np.array(rets), np.array(weights), np.array(turns)

def train_ppo(X_scaled, W, train_trans, seed=0, iters=150, gamma=0.99, lam=0.95, clip=0.2,
              lr=1e-3, epochs=10, minibatch=64, ent_coef=0.01, vf_coef=0.5, fee=FEE,
              hidden=64, verbose=False):
    torch.manual_seed(seed); np.random.seed(seed)
    obs_dim=X_scaled.shape[1]+3
    ac=ActorCritic(obs_dim, hidden)
    opt=torch.optim.Adam(ac.parameters(), lr=lr, weight_decay=1e-4)
    env=Env(X_scaled,W,fee)
    prev_w=np.array([0.6,0.3,0.1])
    T=len(train_trans)
    # ensure contiguous transitions starting at train start
    for it in range(iters):
        obs_l=[]; act_l=[]; logp_l=[]; rew_l=[]; val_l=[]
        prev_w=np.array([0.6,0.3,0.1])
        with torch.no_grad():
            for t in train_trans:
                obs=torch.from_numpy(env.observe(t,prev_w)).unsqueeze(0)
                dist=ac.dist(obs)
                a=dist.sample()  # shape (1,3)
                logp=dist.log_prob(a)
                v=ac.value(obs)
                w=a.squeeze(0).numpy(); w=w/w.sum()
                net,cost,turn,post_w=env.step_reward(t,w,prev_w)
                rew=np.log(max(1+net,1e-8))*100.0
                obs_l.append(obs.squeeze(0)); act_l.append(a.squeeze(0)); logp_l.append(logp.squeeze(0)); rew_l.append(rew); val_l.append(v.squeeze(0))
                prev_w=post_w
        obs_t=torch.stack(obs_l); act_t=torch.stack(act_l); logp_old=torch.stack(logp_l)
        rew_t=torch.tensor(rew_l,dtype=torch.float32); val_t=torch.stack(val_l).detach()
        # GAE
        adv=torch.zeros(T); lastgaelam=0
        for tt in reversed(range(T)):
            if tt==T-1:
                nextnonterminal=0.0; nextvalue=0.0
            else:
                nextnonterminal=1.0; nextvalue=val_t[tt+1]
            delta=rew_t[tt]+gamma*nextvalue*nextnonterminal-val_t[tt]
            lastgaelam=delta+gamma*lam*nextnonterminal*lastgaelam
            adv[tt]=lastgaelam
        ret=adv+val_t
        # normalize adv
        advn=(adv-adv.mean())/(adv.std()+1e-8)
        idxs=np.arange(T)
        for ep in range(epochs):
            np.random.shuffle(idxs)
            for start in range(0,T,minibatch):
                mb=torch.tensor(idxs[start:start+minibatch],dtype=torch.long)
                dist=ac.dist(obs_t[mb])
                logp=dist.log_prob(act_t[mb])
                ratio=torch.exp(logp-logp_old[mb])
                a_adv=advn[mb]
                surr1=ratio*a_adv; surr2=torch.clamp(ratio,1-clip,1+clip)*a_adv
                actor_loss=-torch.min(surr1,surr2).mean()
                v=ac.value(obs_t[mb]); value_loss=((v-ret[mb])**2).mean()
                ent=dist.entropy().mean()
                loss=actor_loss+vf_coef*value_loss-ent_coef*ent
                opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(ac.parameters(),0.5); opt.step()
        if verbose and (it==0 or (it+1)%25==0):
            # quick deterministic train return
            r,_,_=evaluate_policy(ac,X_scaled,W,train_trans,[0.6,0.3,0.1],fee)
            print(f'  it {it+1:3d} loss {loss.item():.3f} train_net_ret {np.prod(1+r)-1:.3f} mean_w {np.mean([1]):.2f}')
    return ac

def perf_stats(rets, freq=52):
    r=np.asarray(rets); N=len(r)
    eq=np.concatenate([[1.0],np.cumprod(1+r)])
    cagr=(eq[-1]**(freq/N)-1)*100 if N>0 else 0
    sh=(r.mean()/(r.std()+1e-12)*np.sqrt(freq)) if N>1 else 0
    vol=r.std()*np.sqrt(freq)*100 if N>1 else 0
    mdd=(eq/np.maximum.accumulate(eq)-1).min()*100
    return dict(final=round(1000*eq[-1],0), CAGR=round(cagr,1), Sharpe=round(float(sh),2), vol=round(float(vol),1), MaxDD=round(float(mdd),1))

def simulate_target(target_fn, W, trans, fee=FEE, prev_w_init=(0.6,0.3,0.1)):
    prev_w=np.array(prev_w_init,dtype=float)
    rets=[]; weights=[]; turns=[]
    for t in trans:
        w=np.asarray(target_fn(t),dtype=float); w=w/w.sum()
        turn=float(np.abs(w-prev_w).sum()); cost=fee*turn
        factors=1.0+W[t+1]
        gross=float((w*factors).sum())
        net=(1-cost)*gross-1.0
        rets.append(net); weights.append(w.copy()); turns.append(turn); prev_w=w*factors/gross
    return np.array(rets), np.array(weights), np.array(turns)
