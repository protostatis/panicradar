import os
from pathlib import Path
import pandas as pd, numpy as np
HERE = Path(__file__).resolve().parent
base = str(HERE.parent / 'datasets') + os.sep
import yfinance as yf
tickers={'^VIX':'vix','DX-Y.NYB':'dxy','^TNX':'tnx','^GSPC':'spx'}
out={}
for t,name in tickers.items():
    d=yf.download(t, start='2016-04-01', end='2026-12-18', progress=False, auto_adjust=True, group_by='column')
    if isinstance(d.columns, pd.MultiIndex):
        # take Close column
        close=d['Close'][t] if t in d['Close'].columns else d['Close'].iloc[:,0]
    else:
        close=d['Close']
    close=close.dropna()
    out[name]=close
    print(t,name,len(close),close.index.min(),close.index.max())
macro=pd.DataFrame(out).sort_index()
macro.index=pd.to_datetime(macro.index).tz_localize(None)
macro=macro.ffill()
macro.to_parquet(base+'macro_daily.pqt')
print(macro.shape, macro.index.min(), macro.index.max())
print(macro.tail(3))
