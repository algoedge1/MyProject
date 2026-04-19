from SmartApi import SmartConnect
import pyotp
import pandas as pd
import numpy as np
import login as l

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

    data = obj.getCandleData(params)["data"]

    df = pd.DataFrame(
        data,
        columns=['date', 'open', 'high', 'low', 'close', 'volume']
    )

    df['date'] = pd.to_datetime(df['date'])
    df['day'] = df['date'].dt.date
    df['time'] = df['date'].dt.time

    return df


# ================= STRATEGY =================
def strategy_orb(df, initial_capital=100000):

    trades = []

    for day, day_df in df.groupby('day'):

        day_df = day_df.reset_index(drop=True)

        orb_high = day_df.iloc[:15]['high'].max()
        orb_low = day_df.iloc[:15]['low'].min()

        position = None
        trade_taken = False   # <-- ADD THIS

        for i in range(15, len(day_df)):

            row = day_df.iloc[i]

            # ENTRY
            if position is None and not trade_taken:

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
            elif position is not None:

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
                trade_taken = True   # <-- IMPORTANT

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
def backtest(obj, script_list, fromdate, todate, initial_capital=100000):

    all_trades = []

    for symbol, token in script_list.items():
        try:
            print(f"▶ Running: {symbol}")

            df = get_data(obj, token, fromdate, todate)

            if df.empty:
                print(f"  No data for {symbol}, skipping.")
                continue

            trades = strategy_orb(df, initial_capital)

            if trades.empty:
                print(f"  No trades generated for {symbol}.")
                continue

            trades['symbol'] = symbol
            all_trades.append(trades)

        except Exception as e:
            print(f"  ✗ Error in {symbol}: {e}")

    if not all_trades:
        print("No trades generated across all symbols.")
        return None, None

    all_trades_df = pd.concat(all_trades, ignore_index=True)
    all_trades_df = all_trades_df.sort_values('entry_time').reset_index(drop=True)

    metrics, trades_df = calculate_metrics(all_trades_df, initial_capital)

    return metrics, trades_df


# ================= STOCK RANKING =================
def find_best_stocks(trades_df):
    """Rank stocks by composite score = profit_factor × win_rate."""

    summary = trades_df.groupby('symbol').agg(
        total_pnl=('pnl', 'sum'),
        trades=('pnl', 'count')
    )

    wins   = trades_df[trades_df['pnl'] > 0].groupby('symbol').size().rename('wins')
    losses = trades_df[trades_df['pnl'] < 0].groupby('symbol').size().rename('losses')
    profit = trades_df[trades_df['pnl'] > 0].groupby('symbol')['pnl'].sum().rename('gross_profit')
    loss   = trades_df[trades_df['pnl'] < 0].groupby('symbol')['pnl'].sum().abs().rename('gross_loss')

    summary = summary.join([wins, losses, profit, loss]).fillna(0)

    summary['win_rate']      = (summary['wins'] / summary['trades']).round(3)
    summary['profit_factor'] = (summary['gross_profit'] / summary['gross_loss'].replace(0, np.nan)).round(2)
    summary['avg_pnl']       = (summary['total_pnl'] / summary['trades']).round(2)
    summary['score']         = (summary['profit_factor'] * summary['win_rate']).round(3)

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

    metrics, trades = backtest(
        obj,
        script_list,
        "2026-03-01 09:15",
        "2026-03-30 15:30",
        initial_capital=INITIAL_CAPITAL
    )

    if metrics and trades is not None:

        stock_summary = find_best_stocks(trades)

        print_report(metrics, trades, stock_summary)

        trades.to_csv("trade_log.csv", index=False)
        print("\n✅ Trade log saved to trade_log.csv")

    try:
        obj.terminateSession(username)
    except:
        pass