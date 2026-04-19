import os
import calendar
import datetime
import pandas as pd
import pyotp
from SmartApi import SmartConnect
import login as l

# ================= LOGIN =================
obj = None

def ensure_session():
    global obj
    if obj is not None:
        return obj

    obj = SmartConnect(l.apikey)
    obj.generateSession(
        l.username,
        l.pwd,
        pyotp.TOTP(l.totp).now()
    )

    print("Angel One session created")
    return obj


# ================= FETCH DATA =================
def OHLCHistory(symbol, token, interval, fdate, todate):
    try:
        client = ensure_session()

        params = {
            "exchange": "NSE",
            "tradingsymbol": symbol,
            "symboltoken": token,
            "interval": interval,
            "fromdate": fdate,
            "todate": todate,
        }

        raw = client.getCandleData(params)["data"]

        if raw is None or len(raw) == 0:
            return None

        # handle 6/7 column response
        cols = ["date","open","high","low","close","volume"]
        if len(raw[0]) == 7:
            cols.append("oi")

        df = pd.DataFrame(raw, columns=cols)

        # keep only needed columns
        df = df[["date","open","high","low","close","volume"]]

        df["date"] = pd.to_datetime(df["date"], errors="coerce")

        return df.dropna()

    except Exception as e:
        print("Error:", e)
        return None


# ================= SYMBOL LIST =================
script_list = {
    "SBIN-EQ":"3045",
    "TATAMOTORS-EQ":"3456",
    "ITC-EQ":"1660",
    "WIPRO-EQ":"3787",
    "BEL-EQ":"383"
}

DATA_DIR = "market_data"
os.makedirs(DATA_DIR, exist_ok=True)


# ================= COMBINE =================
def combine_data(symbol, token, start_year=2016, interval="ONE_MINUTE"):

    file = f"{DATA_DIR}/{symbol}_{interval}.parquet"

    if os.path.exists(file):
        df_all = pd.read_parquet(file)
        last = df_all["date"].max()
        start_year = last.year
        print(symbol, "resume from", last)
    else:
        df_all = pd.DataFrame()

    now = datetime.datetime.now()

    for year in range(start_year, now.year + 1):
        for month in range(1, 13):

            if year == now.year and month > now.month:
                break

            last_day = calendar.monthrange(year, month)[1]

            start = f"{year}-{month:02d}-01 09:15"

            if year == now.year and month == now.month:
                end = now.strftime("%Y-%m-%d %H:%M")
            else:
                end = f"{year}-{month:02d}-{last_day} 15:30"

            df = OHLCHistory(symbol, token, interval, start, end)

            if df is not None:
                df_all = pd.concat([df_all, df])
                df_all = df_all.drop_duplicates("date")

            print(f"{symbol} ✔ {year}-{month:02d}")

    df_all = df_all.sort_values("date")
    df_all.to_parquet(file, index=False)

    print("Saved:", file)
    return df_all


# ================= DOWNLOAD =================
def download_all(start_year=2016, interval="ONE_MINUTE"):
    for symbol, token in script_list.items():
        print("\nDownloading:", symbol)
        combine_data(symbol, token, start_year, interval)


if __name__ == "__main__":
    download_all(2016, "ONE_MINUTE")