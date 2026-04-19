from SmartApi import SmartConnect
import pyotp
import pandas as pd
import numpy as np
import os
import login as l
from data import combine_data

# ================= LOGIN =================
def angel_login(api_key, username, pwd, totp_key):
    obj = SmartConnect(api_key)
    obj.generateSession(
        username,
        pwd,
        pyotp.TOTP(totp_key).now()
    )
    return obj


# ================= FETCH DATA =================
def get_data(obj, token, fromdate, todate, interval="ONE_MINUTE"):
    params = {
        "exchange": "NSE",
        "symboltoken": token,
        "interval": interval,
        "fromdate": fromdate,
        "todate": todate
    }
# //this is the rtria based on continuse
    data = obj.getCandleData(params)["data"]

    df = pd.DataFrame(
        data,
        columns=['date', 'open', 'high', 'low', 'close', 'volume']
    )

    df['date'] = pd.to_datetime(df['date'])
    df['day'] = df['date'].dt.date
    df['time'] = df['date'].dt.time

    return df

def resample_timeframe(df, timeframe):

    df = df.copy()
    df = df.set_index('date')

    ohlc = {
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'volume': 'sum'
    }

    df = df.resample(timeframe).agg(ohlc).dropna()

    df = df.reset_index()

    df['day'] = df['date'].dt.date
    df['time'] = df['date'].dt.time

    return df


# ================= STRATEGY =================
def strategy_ema_pullback(df, initial_capital=100000):

    trades = []

    for day, day_df in df.groupby('day'):

        day_df = day_df.reset_index(drop=True)
        day_df['ema20'] = day_df['close'].ewm(span=20).mean()

        position = None

        for i in range(20, len(day_df)):

            row = day_df.iloc[i]

            # ENTRY
            if position is None:

                if (
                    row['high'] > row['ema20']
                    and row['close'] < row['ema20']
                    and row['time'].strftime("%H:%M") > "09:30"
                ):

                    entry = row['close']
                    sl = row['high']
                    target = entry - (sl-entry)*2

                    position = {
                        "entry": entry,
                        "sl": sl,
                        "target": target,
                        "entry_time": row['date']
                    }

            # EXIT
            else:

                if row['low'] <= position['target']:
                    exit_price = position['target']
                    exit_type = "TARGET"

                elif row['high'] >= position['sl']:
                    exit_price = position['sl']
                    exit_type = "SL"

                elif row['time'].strftime("%H:%M") == "15:15":
                    exit_price = row['close']
                    exit_type = "TIME"
                else:
                    continue

                pnl = (position['entry'] - exit_price) * 100

                trades.append({
                    "date": row['day'],
                    "entry_time": position['entry_time'],
                    "exit_time": row['date'],
                    "entry": position['entry'],
                    "exit": exit_price,
                    "quantity": 100,
                    "pnl": pnl,
                    "type": exit_type
                })

                position = None

    return pd.DataFrame(trades)

def strategy_orb(df, initial_capital=100000):

    trades = []

    for day, day_df in df.groupby('day'):

        day_df = day_df.reset_index(drop=True)

        orb_high = day_df.iloc[:15]['high'].max()
        orb_low = day_df.iloc[:15]['low'].min()

        position = None

        for i in range(15, len(day_df)):

            row = day_df.iloc[i]

            # ENTRY
            if position is None:

                if row['high'] > orb_high:
                    entry = orb_high
                    sl = orb_low
                    target = entry + (entry-sl)*2
                    direction = "LONG"

                elif row['low'] < orb_low:
                    entry = orb_low
                    sl = orb_high
                    target = entry - (sl-entry)*2
                    direction = "SHORT"
                else:
                    continue

                position = {
                    "entry": entry,
                    "sl": sl,
                    "target": target,
                    "dir": direction,
                    "entry_time": row['date']
                }

            # EXIT
            else:

                if position['dir'] == "LONG":

                    if row['high'] >= position['target']:
                        exit_price = position['target']
                    elif row['low'] <= position['sl']:
                        exit_price = position['sl']
                    else:
                        continue

                    pnl = (exit_price-position['entry'])*100

                else:

                    if row['low'] <= position['target']:
                        exit_price = position['target']
                    elif row['high'] >= position['sl']:
                        exit_price = position['sl']
                    else:
                        continue

                    pnl = (position['entry']-exit_price)*100

                trades.append({
                    "date": row['day'],
                    "entry_time": position['entry_time'],
                    "exit_time": row['date'],
                    "entry": position['entry'],
                    "exit": exit_price,
                    "quantity": 100,
                    "pnl": pnl,
                    "type": "ORB"
                })

                position = None

    return pd.DataFrame(trades)

def strategy_vwap_reversal(df, initial_capital=100000):

    trades = []

    for day, day_df in df.groupby('day'):

        day_df = day_df.reset_index(drop=True)

        day_df['vwap'] = (day_df['close']*day_df['volume']).cumsum() / day_df['volume'].cumsum()

        position = None

        for i in range(20, len(day_df)):

            row = day_df.iloc[i]

            if position is None:

                # SHORT
                if row['high'] > row['vwap'] and row['close'] < row['vwap']:

                    entry = row['close']
                    sl = row['high']
                    target = entry - (sl-entry)*2

                    position = {
                        "entry": entry,
                        "sl": sl,
                        "target": target,
                        "entry_time": row['date']
                    }

            else:

                if row['low'] <= position['target']:
                    exit_price = position['target']

                elif row['high'] >= position['sl']:
                    exit_price = position['sl']
                else:
                    continue

                pnl = (position['entry']-exit_price)*100

                trades.append({
                    "date": row['day'],
                    "entry_time": position['entry_time'],
                    "exit_time": row['date'],
                    "entry": position['entry'],
                    "exit": exit_price,
                    "quantity": 100,
                    "pnl": pnl,
                    "type": "VWAP"
                })

                position = None

    return pd.DataFrame(trades)

def strategy_momentum(df, initial_capital=100000):

    trades = []

    for day, day_df in df.groupby('day'):

        day_df = day_df.reset_index(drop=True)

        position = None

        for i in range(20, len(day_df)):

            row = day_df.iloc[i]

            high20 = day_df['high'].iloc[i-20:i].max()
            low20 = day_df['low'].iloc[i-20:i].min()

            if position is None:

                if row['high'] > high20:

                    entry = high20
                    sl = low20
                    target = entry + (entry-sl)*2
                    direction = "LONG"

                elif row['low'] < low20:

                    entry = low20
                    sl = high20
                    target = entry - (sl-entry)*2
                    direction = "SHORT"

                else:
                    continue

                position = {
                    "entry": entry,
                    "sl": sl,
                    "target": target,
                    "dir": direction,
                    "entry_time": row['date']
                }

            else:

                if position['dir'] == "LONG":

                    if row['high'] >= position['target']:
                        exit_price = position['target']
                    elif row['low'] <= position['sl']:
                        exit_price = position['sl']
                    else:
                        continue

                    pnl = (exit_price-position['entry'])*100

                else:

                    if row['low'] <= position['target']:
                        exit_price = position['target']
                    elif row['high'] >= position['sl']:
                        exit_price = position['sl']
                    else:
                        continue

                    pnl = (position['entry']-exit_price)*100

                trades.append({
                    "date": row['day'],
                    "entry_time": position['entry_time'],
                    "exit_time": row['date'],
                    "entry": position['entry'],
                    "exit": exit_price,
                    "quantity": 100,
                    "pnl": pnl,
                    "type": "MOMENTUM"
                })

                position = None

    return pd.DataFrame(trades)

# ================= METRICS =================
def calculate_metrics(trades, initial_capital=100000):

    if trades.empty:
        return {}, trades

    total_trades = len(trades)
    wins   = trades[trades['pnl'] > 0]
    losses = trades[trades['pnl'] < 0]

    win_rate      = len(wins) / total_trades if total_trades else 0
    total_profit  = wins['pnl'].sum()
    total_loss    = abs(losses['pnl'].sum())
    profit_factor = round(total_profit / total_loss, 2) if total_loss != 0 else float('inf')

    avg_win  = wins['pnl'].mean()   if len(wins)   else 0
    avg_loss = losses['pnl'].mean() if len(losses) else 0
    rrr      = abs(avg_win / avg_loss) if avg_loss != 0 else 0

    trades = trades.copy()
    trades['equity'] = initial_capital + trades['pnl'].cumsum()
    trades['peak']   = trades['equity'].cummax()
    trades['drawdown'] = trades['equity'] - trades['peak']

    max_drawdown = trades['drawdown'].min()

    # Sharpe Ratio (annualized, assuming 252 trading days)
    daily_returns = trades.groupby('date')['pnl'].sum()
    sharpe = (daily_returns.mean() / daily_returns.std() * np.sqrt(252)
              if daily_returns.std() != 0 else 0)

    # Consecutive wins/losses
    trades['result'] = (trades['pnl'] > 0).astype(int)
    max_consec_wins   = max((sum(1 for _ in g) for k, g in
                             __import__('itertools').groupby(trades['result']) if k == 1), default=0)
    max_consec_losses = max((sum(1 for _ in g) for k, g in
                             __import__('itertools').groupby(trades['result']) if k == 0), default=0)

    final_capital = trades['equity'].iloc[-1]
    roi = round((final_capital - initial_capital) / initial_capital * 100, 2)

    metrics = {
        "Total Trades":          total_trades,
        "Win Rate (%)":          round(win_rate * 100, 2),
        "Profit Factor":         profit_factor,
        "Avg Win (₹)":           round(avg_win, 2),
        "Avg Loss (₹)":          round(avg_loss, 2),
        "Reward:Risk Ratio":     round(rrr, 2),
        "Sharpe Ratio":          round(sharpe, 2),
        "Max Drawdown (₹)":      round(max_drawdown, 2),
        "Max Consec. Wins":      max_consec_wins,
        "Max Consec. Losses":    max_consec_losses,
        "Total Profit (₹)":      round(total_profit, 2),
        "Total Loss (₹)":        round(total_loss, 2),
        "Net P&L (₹)":           round(total_profit - total_loss, 2),
        "ROI (%)":               roi,
        "Final Capital (₹)":     round(final_capital, 2)
    }

    return metrics, trades


# ================= BACKTEST =================
def backtest_multi_strategy_mt(
    obj,
    script_list,
    fromdate,
    todate,
    initial_capital=100000,
    # year=2026
):

    strategies = {
        
        "EMA_PULLBACK": strategy_ema_pullback,
        "ORB": strategy_orb,
        "VWAP": strategy_vwap_reversal,
        "MOMENTUM": strategy_momentum
    }

    timeframes = {
        "1min": None,
        "3min": "3min",
        "5min": "5min",
        "15min": "15min"
    }

    results = {}

    for tf_name, tf in timeframes.items():

        print("\n" + "="*60)
        print(f"TIMEFRAME : {tf_name}")
        print("="*60)

        for strat_name, strat_func in strategies.items():

            print(f"\nRunning {strat_name}")

            all_trades = []

            for symbol, token in script_list.items():

                df = get_data(obj, token, fromdate, todate)
                # df=combine_data(year,symbol,token)

                if df.empty:
                    continue

                # resample timeframe
                if tf is not None:
                    df_tf = resample_timeframe(df, tf)
                else:
                    df_tf = df

                trades = strat_func(df_tf, initial_capital)

                if trades.empty:
                    continue

                trades['symbol'] = symbol
                trades['strategy'] = strat_name
                trades['timeframe'] = tf_name

                all_trades.append(trades)

            if not all_trades:
                continue

            trades_df = pd.concat(all_trades, ignore_index=True)

            metrics, trades_df = calculate_metrics(
                trades_df,
                initial_capital
            )

            key = f"{strat_name}_{tf_name}"

            results[key] = {
                "strategy": strat_name,
                "timeframe": tf_name,
                "metrics": metrics,
                "trades": trades_df
            }

    return results


# ================= STOCK RANKING =================
def find_best_stocks(trades_df):

    grouped = trades_df.groupby('symbol')

    summary = grouped['pnl'].agg(
        total_pnl='sum',
        trades='count',
        avg_pnl='mean'
    )

    wins = trades_df[trades_df['pnl'] > 0].groupby('symbol')['pnl'].count()
    losses = trades_df[trades_df['pnl'] < 0].groupby('symbol')['pnl'].count()

    gross_profit = trades_df[trades_df['pnl'] > 0].groupby('symbol')['pnl'].sum()
    gross_loss   = trades_df[trades_df['pnl'] < 0].groupby('symbol')['pnl'].sum().abs()

    summary['wins'] = wins
    summary['losses'] = losses
    summary['gross_profit'] = gross_profit
    summary['gross_loss'] = gross_loss

    summary = summary.fillna(0)

    # metrics
    summary['win_rate'] = (summary['wins'] / summary['trades'] * 100).round(2)
    summary['profit_factor'] = (
        summary['gross_profit'] /
        summary['gross_loss'].replace(0, np.nan)
    ).round(2)

    # drawdown per stock
    dd = []

    for symbol, df in trades_df.groupby('symbol'):
        eq = df['pnl'].cumsum()
        peak = eq.cummax()
        drawdown = (eq - peak).min()
        dd.append(drawdown)

    summary['drawdown'] = dd

    # scoring formula
    summary['score'] = (
        summary['total_pnl'] *
        summary['win_rate'] *
        summary['profit_factor']
    ) / 10000

    return summary.sort_values('score', ascending=False)


# ================= PRINT REPORT =================
def print_report(metrics, trades_df, stock_summary):

    print("\n" + "="*50)
    print("         📊 BACKTEST REPORT")
    print("="*50)

    for k, v in metrics.items():
        print(f"  {k:<25} {v}")

    print("\n" + "="*50)
    print("         🏆 STOCK RANKING")
    print("="*50)
    print(stock_summary.to_string())

    print("\n" + "="*50)
    print("         📋 EXIT TYPE BREAKDOWN")
    print("="*50)
    exit_summary = trades_df.groupby('type')['pnl'].agg(['count', 'sum', 'mean']).round(2)
    exit_summary.columns = ['Count', 'Total P&L', 'Avg P&L']
    print(exit_summary.to_string())

    print("\n" + "="*50)
    print("         📅 DAILY P&L SUMMARY")
    print("="*50)
    daily = trades_df.groupby('date')['pnl'].sum().round(2)
    print(daily.to_string())


# ================= MAIN =================
# ================= MAIN =================
if __name__ == "__main__":

    apikey   = l.apikey
    username = l.username
    pwd      = l.pwd
    totp     = l.totp

    INITIAL_CAPITAL = 100000

    script_list = {
        "SUNTV-EQ":      "13404",
        "DABUR-EQ":      "772",
        "LAURUSLABS-EQ": "19234",
        "TORNTPOWER-EQ": "13786",
        "TATAMOTORS-EQ": "3456",
        "GLENMARK-EQ":   "7406",
        "DLF-EQ":        "14732",
        "IGL-EQ":        "11262",
        "ICICIPRULI-EQ": "18652",
        "STAR-EQ":       "7374",
        "WIPRO-EQ":      "3787",
        "BSOFT-EQ":      "6994",
    }

    obj = angel_login(apikey, username, pwd, totp)

    results = backtest_multi_strategy_mt(
    obj,
    script_list,
    "2026-03-01 09:15",
    "2026-03-30 15:30",
    initial_capital=100000,
    # year=2016
    )


    # ================= STRATEGY COMPARISON =================
    summary_rows = []

    print("\n" + "=" * 80)
    print("MULTI STRATEGY + MULTI TIMEFRAME RESULTS")
    print("=" * 80)

    for key, data in results.items():
        strat = data['strategy']
        tf = data['timeframe']
        metrics = data['metrics']
        trades_df = data['trades']

        print("\n" + "=" * 60)
        print(f"STRATEGY : {strat} | TIMEFRAME : {tf}")
        print("=" * 60)

        for k, v in metrics.items():
            print(f"{k:<25} {v}")

        # ================= BEST STOCK =================
        stock_summary = find_best_stocks(trades_df)

        print("\nTOP PERFORMING STOCKS")
        print(
            stock_summary[
                ['total_pnl', 'win_rate', 'profit_factor', 'trades', 'drawdown', 'score']
            ].head(5)
        )

        best_stock = stock_summary.index[0]
        print(f"\nBEST STOCK : {best_stock}")

        summary_rows.append({
            "Strategy": strat,
            "Timeframe": tf,
            "BestStock": best_stock,
            "ROI": metrics["ROI (%)"],
            "WinRate": metrics["Win Rate (%)"],
            "ProfitFactor": metrics["Profit Factor"],
            "Drawdown": metrics["Max Drawdown (₹)"],
            "NetPnL": metrics["Net P&L (₹)"]
        })

    # ================= FINAL RANKING =================
    summary_df = pd.DataFrame(summary_rows)
    summary_df = summary_df.sort_values(
        ["ROI", "ProfitFactor"],
        ascending=False
    )

    all_trade_frames = [
        data["trades"].copy()
        for data in results.values()
        if not data["trades"].empty
    ]

    if all_trade_frames:
        all_trade_log_df = pd.concat(all_trade_frames, ignore_index=True)
        all_trade_log_df = all_trade_log_df.sort_values(
            ["date", "entry_time", "symbol", "strategy", "timeframe"]
        )

        os.makedirs("logs", exist_ok=True)
        all_trade_log_path = os.path.join("logs", "all_trade_log.csv")
        all_trade_log_df.to_csv(all_trade_log_path, index=False)
        print(f"\nAll trade log saved to: {all_trade_log_path}")
    else:
        print("\nNo trades found, so all_trade_log.csv was not created.")

    print("\n")
    print("=" * 80)
    print("BEST STRATEGY + TIMEFRAME + STOCK")
    print("=" * 80)
    print(summary_df.to_string(index=False))

    try:
        obj.terminateSession(username)
    except:
        pass
