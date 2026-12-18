import urllib.request, json, datetime, time, os
from pathlib import Path
import pandas as pd, numpy as np

base = str(Path(__file__).resolve().parent / 'datasets') + os.sep
old = pd.read_parquet(base + 'ticker_daily_base.pqt')

def fetch(product, start, end):
    out={}
    s=start
    while s < end:
        e=min(s+datetime.timedelta(days=290), end)
        url=f'https://api.exchange.coinbase.com/products/{product}/candles?granularity=86400&start={s.strftime("%Y-%m-%dT%H:%M:%SZ")}&end={e.strftime("%Y-%m-%dT%H:%M:%SZ")}'
        req=urllib.request.Request(url, headers={'User-Agent':'cpm-replay/1.0'})
        for attempt in range(4):
            try:
                rows=json.load(urllib.request.urlopen(req, timeout=30)); break
            except Exception as ex:
                time.sleep(2); rows=None
        if not rows:
            print('failed', product, s, e); raise SystemExit(1)
        for r in rows:
            d=datetime.datetime.fromtimestamp(r[0], datetime.timezone.utc).replace(tzinfo=None)
            out[d]=r
        s=e
        time.sleep(0.25)
    # df
    idx=sorted(out)
    df=pd.DataFrame([[out[d][1],out[d][2],out[d][3],out[d][4],out[d][5],product] for d in idx],
                    columns=['low','high','open','close','volume','ticker'], index=pd.DatetimeIndex(idx, name='time'))
    return df

# Fetch from 2022-07-01 (overlap for validation) through last complete UTC day
now=datetime.datetime.now(datetime.timezone.utc)
last_complete=(now - datetime.timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0,tzinfo=None)
start=datetime.datetime(2022,7,1); end=last_complete+datetime.timedelta(days=1)  # end exclusive-ish (API inclusive)
print('fetching to', last_complete)
parts=[]
for prod in ['BTC-USD','ETH-USD']:
    df=fetch(prod, start, end)
    print(prod, len(df), df.index.min(), df.index.max())
    parts.append(df)
new=pd.concat(parts).sort_index()

# Validate overlap against committed old data
for prod in ['BTC-USD','ETH-USD']:
    o=old[old.ticker==prod].loc['2022-07-01':'2022-07-30'].sort_index()
    n=new[new.ticker==prod].loc['2022-07-01':'2022-07-30'].sort_index()
    common=o.index.intersection(n.index)
    print(prod, 'overlap rows', len(common), 'old rows', len(o), 'new rows', len(n))
    for col in ['open','close','low','high']:
        diff=(o.loc[common,col].values-n.loc[common,col].values)
        print(' ', col, 'max abs diff', np.abs(diff).max(), 'num diff>0.01', (np.abs(diff)>0.01).sum())
    # compare returns correlation
    ro=o.loc[common,'close']/o.loc[common,'open']; rn=n.loc[common,'close']/n.loc[common,'open']
    print('  daily ret max abs diff', np.abs(ro-rn).max())

# Build extended: keep old data through 2022-07-30, append new from 2022-07-31 through last_complete
ext_old=old[old.index<=pd.Timestamp('2022-07-30')].copy()
ext_new=new[new.index>=pd.Timestamp('2022-07-31')].copy()
print('ext_new', ext_new.groupby('ticker').size().to_dict())
print('date range per ticker', ext_new.reset_index().groupby('ticker')['time'].agg(['min','max']).to_string())
ext=pd.concat([ext_old, ext_new]).sort_index()
ext.index.name='time'
# check ETH day continuity
eth_idx=ext[ext.ticker=='ETH-USD'].index
print('ETH rows', len(eth_idx), 'gaps:', (eth_idx.to_series().diff().dt.days>1).sum())
print('missing dates in ETH range:', len(pd.date_range(eth_idx.min(), eth_idx.max(), freq='D').difference(eth_idx)))
ext.to_parquet(base+'ticker_daily_extended.pqt')
print('saved extended', ext.shape, ext.index.min(), ext.index.max())
print(ext.groupby('ticker').agg(min_date=('open','size')))
