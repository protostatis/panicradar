import os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pandas as pd, numpy as np
for _n,_v in [('int',int),('float',float),('bool',bool),('object',object)]:
    if not hasattr(np,_n): setattr(np,_n,_v)
import torch, pygad
from pygad import torchga
from portfolio_model import LSTMModel

base = str(HERE / 'datasets') + os.sep
daily_history_df = pd.read_parquet(base+'ticker_daily_extended.pqt')
asset_ls=['BTC-USD','ETH-USD']; adjustment_period=7
daily_df = daily_history_df[daily_history_df['ticker'] == asset_ls[-1]].copy()
print('daily_df', daily_df.shape, daily_df.index.min().date(), daily_df.index.max().date(), flush=True)

def get_daily_return(ticker, time, df=daily_history_df):
    if ticker == 'USD': return 1.0
    df = df.loc[time]
    asset_df = df[df['ticker'].apply(lambda x: ticker in x)]
    return (asset_df['close']/asset_df['open']).values[0]

def calc_asset_daily_returns(row):
    asset_ls = row.index; time = row.name
    return np.array([get_daily_return(asset, time) for asset in asset_ls])

initial_allocation_ratio = np.array([[.6],[.2],[.1]])
portfolio_df = pd.DataFrame(np.repeat(initial_allocation_ratio, daily_df.shape[0], axis=1).T,columns=['BTC','ETH','USD'],index=daily_df.index)
t0=time.time()
asset_daily_returns_df = portfolio_df.apply(lambda x: pd.Series(calc_asset_daily_returns(x),index=portfolio_df.columns), axis=1)
print('returns built in %.1fs'%(time.time()-t0), flush=True)

def get_accumulated_return(initial_allocation_total_value=1000.00, initial_allocation_ratio=np.array([[.6],[.3],[.1]]), asset_daily_returns_df=asset_daily_returns_df):
    ratio_total = round(initial_allocation_ratio.sum(),6)
    assert ratio_total == 1, f"ratio total is {ratio_total}"
    initial_allocation = initial_allocation_ratio * initial_allocation_total_value
    shape = asset_daily_returns_df.shape[0]
    cummulated_returns = (np.cumprod(asset_daily_returns_df.values, axis=0)-1)*np.tile(initial_allocation,[shape,1]).reshape(shape,3) + np.tile(initial_allocation,[shape,1]).reshape(shape,3)
    return pd.DataFrame(cummulated_returns, index=asset_daily_returns_df.index)

# date labels for each 7-row slice (includes the final full slice)
n_rows = asset_daily_returns_df.shape[0]
NUM_SLICES = n_rows // adjustment_period
slice_end_dates = pd.DatetimeIndex([asset_daily_returns_df.index[min((e+1)*adjustment_period, n_rows)-1] for e in range(NUM_SLICES)])
print('slices', NUM_SLICES, 'first', slice_end_dates[0].date(), 'last', slice_end_dates[-1].date(), flush=True)

def generate_row_data(index=0, period=adjustment_period, portfolio=[600,300,100], allocation_ratio=np.array([[.6],[.3],[.1]])):
    output_portfolio = get_accumulated_return(initial_allocation_total_value=sum(portfolio), initial_allocation_ratio=allocation_ratio, asset_daily_returns_df=asset_daily_returns_df.iloc[index:index+period])
    return output_portfolio.iloc[-1].values.astype(float)

sol_pred={}; sol_portfolio={}
prev_pred = np.array([[.6],[.3],[.1]]); prev_portfolio = np.array([600,300,100])
epoch = 0; period = adjustment_period
optimized_portfolio = pd.DataFrame(); portfolio_values = pd.DataFrame()
NUM_GEN = NUM_SLICES

def fitness_func(solution, sol_idx):
    global torch_ga, model, sol_pred, sol_portfolio
    model_weights_dict = torchga.model_weights_as_dict(model=model, weights_vector=solution)
    model.load_state_dict(model_weights_dict)
    data_inputs = generate_row_data(index=epoch*period, period=period, portfolio=prev_portfolio, allocation_ratio=prev_pred)
    sol_portfolio[sol_idx] = data_inputs
    pred = torch.nn.functional.normalize(torch.abs(model(torch.from_numpy(data_inputs).float())),p=1,dim=0).reshape(3,1).detach().numpy()
    sol_pred[sol_idx] = pred
    updated_pred = generate_row_data(index=epoch*period, period=period, portfolio=prev_portfolio, allocation_ratio=pred)
    reg_fact1 = 1e-1; reg_fact2 = 1e-3
    solution_fitness = (updated_pred).sum() - reg_fact1*(updated_pred).sum()*(np.abs(prev_pred - pred)).sum() - reg_fact2/np.cumprod(pred,axis=0)[-1]*(updated_pred).sum()
    return solution_fitness[0]

def callback_generation(ga_instance):
    global prev_pred, prev_portfolio, epoch, optimized_portfolio, portfolio_values
    sol_idx = ga_instance.best_solution()[2]
    if ga_instance.generations_completed % 50 == 0 or ga_instance.generations_completed == NUM_GEN:
        print(f'gen {ga_instance.generations_completed}/{NUM_GEN} date {slice_end_dates[epoch].date()} fitness {ga_instance.best_solution()[1]:.2f}', flush=True)
    prev_pred = sol_pred[sol_idx]
    prev_portfolio = sol_portfolio[sol_idx]
    optimized_portfolio = pd.concat([optimized_portfolio, pd.DataFrame([sol_pred[sol_idx].flatten()], columns=['BTC','ETH','USD'], index=[slice_end_dates[epoch]])])
    portfolio_values = pd.concat([portfolio_values, pd.DataFrame([sol_portfolio[sol_idx].flatten()], columns=['BTC','ETH','USD'], index=[slice_end_dates[epoch]])])
    epoch += 1
    if ga_instance.generations_completed % 50 == 0 or ga_instance.generations_completed == NUM_GEN:
        optimized_portfolio.to_parquet(base+'replay_today_ratio.pqt')
        portfolio_values.to_parquet(base+'replay_today_values.pqt')

np.random.seed(0); torch.manual_seed(0)
model = LSTMModel(3,32,4,3,.2)
torch_ga = torchga.TorchGA(model=model, num_solutions=120)
ga_instance = pygad.GA(num_generations=NUM_GEN, num_parents_mating=12, initial_population=torch_ga.population_weights, fitness_func=fitness_func, crossover_type='uniform', mutation_type=None, on_generation=callback_generation)
print('num_generations', NUM_GEN, flush=True)
t0=time.time()
ga_instance.run()
print('done %d gens in %.1fs'%(NUM_GEN, time.time()-t0), flush=True)
optimized_portfolio.to_parquet(base+'replay_today_ratio.pqt')
portfolio_values.to_parquet(base+'replay_today_values.pqt')
print('saved: ratio', optimized_portfolio.shape, 'values', portfolio_values.shape)
print(portfolio_values.tail(3).to_string())
