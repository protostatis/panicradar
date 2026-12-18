import os
from pathlib import Path
import numpy as np, pandas as pd
base = str(Path(__file__).resolve().parent / 'datasets') + os.sep
td=pd.read_parquet(base+'ticker_daily_extended.pqt')
eth=td[td.ticker=='ETH-USD'].copy(); btc=td[td.ticker=='BTC-USD'].copy().reindex(eth.index)
ret=np.column_stack([btc['close'].values/btc['open'].values, eth['close'].values/eth['open'].values, np.ones(len(eth))])
Rref=pd.read_parquet(base+'replay_today_ratio.pqt'); n=len(Rref); P=7
W=np.array([np.cumprod(ret[e*P:(e+1)*P],axis=0)[-1]-1 for e in range(n)])
r631=(W*np.array([.6,.3,.1])).sum(1); req=W.mean(1); rbtc=W[:,0]; reth=W[:,1]
rmom=np.array([W[e, 0 if W[e-1,0]>=W[e-1,1] else 1] if e>0 else 0.0 for e in range(n)])
dates=Rref.index

seeds=[0,1,2,3,4,5,6,7]
rows=[]; all_R={}; all_V={}; wr_by={}
for s in seeds:
    d=np.load(base+f'seed_runs/seed_{s}.npz')
    R=d['R']; V=d['V']; all_R[s]=R; all_V[s]=V
    Vtot=V.sum(1); ai=Vtot/Vtot[0]*1000
    wr=np.concatenate([[0.], Vtot[1:]/Vtot[:-1]-1]); # index 1.. matches W[1:]
    wr_by[s]=wr
    def stats(rr):
        rr=np.asarray(rr); N=len(rr)
        cagr=(np.prod(1+rr)**(52/N)-1)*100
        sh=rr.mean()/rr.std()*np.sqrt(52)
        vol=rr.std()*np.sqrt(52)*100
        eq=np.concatenate([[1.],np.cumprod(1+rr)])
        mdd=(eq/np.maximum.accumulate(eq)-1).min()*100
        return cagr, sh, vol, mdd
    export=wr[1:]  # weeks 1..551
    cagr,sh,vol,mdd=stats(export)
    # gap vs static at end
    st=(W[1:]*np.array([.6,.3,.1])).sum(1)
    eqw=req[1:]
    final=1000*np.prod(1+export)
    # mean-weight passive twin (using same period forecasts for weights)
    mm=R[:-1].mean(0); mm=mm/mm.sum()
    passive=(W[1:]*mm).sum(1)
    act=export-passive
    t=act.mean()/(act.std()/np.sqrt(len(act)))
    # recent 2022-08+
    mask=dates[1:]>=pd.Timestamp('2022-08-01')
    rec_final=1000*np.prod(1+export[mask])
    # mean weights / turnover
    rows.append(dict(seed=s, final=round(final), CAGR=round(cagr,1), Sharpe=round(sh,2), vol=round(vol,1), MaxDD=round(mdd,1),
                     vsStatic=round((final/ (1000*np.prod(1+st)) -1)*100,1),
                     vsEqual=round((final/ (1000*np.prod(1+eqw)) -1)*100,1),
                     vsBTC=round((final/ (1000*np.prod(1+W[1:,0])) -1)*100,1),
                     vsETH=round((final/ (1000*np.prod(1+W[1:,1])) -1)*100,1),
                     recent_final=round(rec_final), recent_CAGR=round((rec_final/1000)**(52/mask.sum())*100-100,1) if False else round(((rec_final/1000)**(52/mask.sum())-1)*100,1),
                     active_ann=round(act.mean()*52*100,1), active_t=round(t,2),
                     meanBTC=round(R[:,0].mean(),3), meanETH=round(R[:,1].mean(),3), meanUSD=round(R[:,2].mean(),3),
                     turn=round((np.diff(R,axis=0).__abs__().sum(1)/2).mean(),3),
                     usd_gt50=round((R[:,2]>0.5).mean(),3),
                     lastBTC=round(R[-1,0],3), lastETH=round(R[-1,1],3), lastUSD=round(R[-1,2],3),
                     maxratio=round(np.abs(R).max(),3)))
df=pd.DataFrame(rows)
pd.set_option('display.width',220)
print('=== Per-seed full-period metrics (2016-05..2026-12, 551 weekly transitions) ===')
print(df[['seed','final','CAGR','Sharpe','vol','MaxDD','vsStatic','vsEqual','vsBTC','vsETH','recent_final','recent_CAGR','active_ann','active_t']].to_string(index=False))
print('\n=== Allocations / signal stability ===')
print(df[['seed','meanBTC','meanETH','meanUSD','turn','usd_gt50','lastBTC','lastETH','lastUSD']].to_string(index=False))
print('\n=== Distribution across seeds ===')
for col in ['final','CAGR','Sharpe','vol','MaxDD','vsStatic','vsEqual','vsBTC','vsETH','recent_final','recent_CAGR','active_ann','active_t']:
    v=df[col].values
    print(f'{col:12s} mean {v.mean():9.2f}  std {v.std(ddof=0):9.2f}  min {v.min():9.2f}  max {v.max():9.2f}  range {v.max()-v.min():9.2f}')
print('\nfinal quantiles:', np.percentile(df.final,[0,25,50,75,100]).round(0))
print('last weights ranges: BTC %.3f-%.3f  ETH %.3f-%.3f  USD %.3f-%.3f' % (df.lastBTC.min(),df.lastBTC.max(),df.lastETH.min(),df.lastETH.max(),df.lastUSD.min(),df.lastUSD.max()))

# introduce benchmark stats
def bstats(rr):
    rr=np.asarray(rr); N=len(rr); eq=np.concatenate([[1.],np.cumprod(1+rr)])
    return dict(final=round(1000*eq[-1]), CAGR=round((np.prod(1+rr)**(52/N)-1)*100,1), Sharpe=round(rr.mean()/rr.std()*np.sqrt(52),2),
                vol=round(rr.std()*np.sqrt(52)*100,1), MaxDD=round((eq/np.maximum.accumulate(eq)-1).min()*100,1))
print('\n=== Benchmarks over same window ===')
for nm,rr in [('static 60/30/10',r631[1:]),('equal weight',req[1:]),('BTC',rbtc[1:]),('ETH',reth[1:]),('1wk momentum',rmom[1:])]:
    print(nm, bstats(rr))

# seed0 environment comparison
print('\n=== Same nominal seed 0 under different implementations/libs ===')
def load_committed(path='portfolio_seed0_committed.pqt'):
    V=pd.read_parquet(base+path); v=V.sum(1).values
    return v[-1]/v[0]*1000
for label, final in [('committed notebook (torch1.8/py3.7)', load_committed()),
                     ('rerun_full (same script as committed env? modern)', round(pd.read_parquet(base+'rerun_full_values.pqt').sum(1).values[-1]/pd.read_parquet(base+'rerun_full_values.pqt').sum(1).values[0]*1000)),
                     ('replay_today (original-ish pandas pipeline)', round(pd.read_parquet(base+'replay_today_values.pqt').sum(1).values[-1]/pd.read_parquet(base+'replay_today_values.pqt').sum(1).values[0]*1000)),
                     ('fast_replay threads=1', df.loc[df.seed==0,'final'].iloc[0])]:
    print(f'{label:52s} final ${final:,.0f}')

# pairwise ratio correlations and ensemble average curve
print('\n=== Pairwise correlation of weekly ratio paths (BTC weight) between seeds ===')
M=np.array([all_R[s][:,0] for s in seeds])
C=np.corrcoef(M)
print(np.round(C,2))
print('\nPairwise first divergence week (max abs diff > 1e-6):')
for i in range(len(seeds)):
    for j in range(i+1,len(seeds)):
        d=np.abs(all_R[seeds[i]]-all_R[seeds[j]]).max(1)
        w=int(np.argmax(d>1e-6)) if (d>1e-6).any() else -1
        if j==i+1 or (i==0 and j in (2,7)): print(seeds[i], seeds[j], 'week', w)

# ensemble average equity path (normalized)
E=np.array([all_V[s].sum(1)/all_V[s].sum(1)[0]*1000 for s in seeds])
print('\nEnsemble mean equity final: %.0f, median: %.0f, min-seed %.0f, max-seed %.0f' % (E[:,-1].mean(), np.median(E[:,-1]), E[:,-1].min(), E[:,-1].max()))
# distribution of return difference AI vs equal/static per seed at final
print('\nBeat static count:', (df.final > 1000*np.prod(1+r631[1:])).sum(), '/8   Beat equal count:', (df.final > 1000*np.prod(1+req[1:])).sum(), '/8   Beat BTC count:', (df.final > 1000*np.prod(1+rbtc[1:])).sum(), '/8')
print('Sharpe > static count:', (df.Sharpe > bstats(r631[1:])['Sharpe']).sum(),'/8   MaxDD better than static:', (df.MaxDD > bstats(r631[1:])['MaxDD']).sum(),'/8')
