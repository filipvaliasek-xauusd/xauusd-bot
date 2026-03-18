import pandas as pd
import numpy as np
from datetime import datetime
import pytz
import requests
import time
import logging

# ================= SETTINGS =================
ACCOUNT_BALANCE = 100000  # USD
BASE_RISK = 0.01
MAX_RISK = 0.015
MIN_RISK = 0.005
SPREAD = 0.5  # Gold is volatile, adjust for slippage

WEBHOOK_URL = "YOUR_TRADELOCKER_WEBHOOK_URL"  # Replace with your TradeLocker webhook

# Logging
logging.basicConfig(filename='tradelocker_bot.log', level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')

win_streak = 0
loss_streak = 0

# ================= SESSION FILTER =================
def is_session():
    # Active hours: 7:00 - 16:00 London/NY
    now = datetime.now(pytz.timezone("Europe/London"))
    return 7 <= now.hour <= 16

# ================= VOLATILITY FILTER =================
def volatility_ok(df):
    atr = (df['high'] - df['low']).rolling(14).mean().iloc[-1]
    return atr > 1.5

# ================= HTF BIAS =================
def get_bias(htf_df):
    last_high = htf_df['high'].iloc[-2]
    last_low = htf_df['low'].iloc[-2]
    close = htf_df['close'].iloc[-1]

    if close > last_high:
        return "BULLISH"
    elif close < last_low:
        return "BEARISH"
    return "RANGE"

# ================= BOLLINGER =================
def bollinger(df):
    df['mb'] = df['close'].rolling(20).mean()
    std = df['close'].rolling(20).std()
    df['upper'] = df['mb'] + 2 * std
    df['lower'] = df['mb'] - 2 * std
    return df

# ================= LIQUIDITY SWEEP =================
def sweep_high(df):
    return df['high'].iloc[-1] > df['high'].rolling(15).max().iloc[-2]

def sweep_low(df):
    return df['low'].iloc[-1] < df['low'].rolling(15).min().iloc[-2]

# ================= STRUCTURE =================
def choch_bull(df):
    return df['close'].iloc[-1] > df['high'].iloc[-2]

def choch_bear(df):
    return df['close'].iloc[-1] < df['low'].iloc[-2]

# ================= ORDER BLOCK =================
def order_block(df, direction):
    if direction == "BUY":
        return df['low'].rolling(5).min().iloc[-2]
    else:
        return df['high'].rolling(5).max().iloc[-2]

# ================= POC =================
def poc(df):
    if 'volume' not in df.columns:
        df['volume'] = 1
    bins = np.linspace(df['low'].min(), df['high'].max(), 40)
    hist, edges = np.histogram(df['close'], bins=bins, weights=df['volume'])
    return edges[np.argmax(hist)]

# ================= DYNAMIC RISK =================
def get_risk():
    global win_streak, loss_streak
    risk = BASE_RISK
    if win_streak >= 3:
        risk = min(MAX_RISK, BASE_RISK * 1.5)
    if loss_streak >= 2:
        risk = max(MIN_RISK, BASE_RISK * 0.5)
    return risk

# ================= POSITION SIZE =================
def lot_size(entry, sl, risk):
    risk_amount = ACCOUNT_BALANCE * risk
    distance = abs(entry - sl)
    pip_value = 100  # Gold: adjust pip value per contract
    return round(risk_amount / (distance * pip_value), 2) if distance != 0 else 0

# ================= SEND SIGNAL =================
def send_signal(signal):
    try:
        response = requests.post(WEBHOOK_URL, json=signal, timeout=5)
        logging.info(f"Signal sent: {signal} | Response: {response.status_code}")
    except Exception as e:
        logging.error(f"Failed to send signal: {signal} | Error: {e}")

# ================= SIGNAL ENGINE =================
def generate_signal(df, htf_df):
    if not is_session():
        return None
    if not volatility_ok(df):
        return None

    bias = get_bias(htf_df)
    df = bollinger(df)
    last = df.iloc[-1]
    p = poc(df)
    risk = get_risk()

    # ===== BUY SIGNAL =====
    if bias == "BULLISH":
        if last['close'] < last['lower'] and sweep_low(df) and choch_bull(df):
            ob = order_block(df, "BUY")
            if abs(last['close'] - ob) < 2 or last['close'] < p:
                entry = last['close'] + SPREAD
                sl = df['low'].iloc[-1] - 0.5
                tp1 = entry + (entry - sl)
                tp2 = entry + (entry - sl) * 2
                size = lot_size(entry, sl, risk)
                signal = {
                    "symbol": "XAUUSD",
                    "type": "BUY",
                    "entry": entry,
                    "sl": sl,
                    "tp1": tp1,
                    "tp2": tp2,
                    "size": size
                }
                send_signal(signal)
                return signal

    # ===== SELL SIGNAL =====
    if bias == "BEARISH":
        if last['close'] > last['upper'] and sweep_high(df) and choch_bear(df):
            ob = order_block(df, "SELL")
            if abs(last['close'] - ob) < 2 or last['close'] > p:
                entry = last['close'] - SPREAD
                sl = df['high'].iloc[-1] + 0.5
                tp1 = entry - (sl - entry)
                tp2 = entry - (sl - entry) * 2
                size = lot_size(entry, sl, risk)
                signal = {
                    "symbol": "XAUUSD",
                    "type": "SELL",
                    "entry": entry,
                    "sl": sl,
                    "tp1": tp1,
                    "tp2": tp2,
                    "size": size
                }
                send_signal(signal)
                return signal

    return None

# ================= BOT LOOP =================
def run_bot():
    while True:
        try:
            # Load your live XAUUSD candle data here
            # df = pd.read_csv("live_candles.csv")  # or fetch via API
            # htf_df = pd.read_csv("htf_candles.csv")
            
            # For testing, you can simulate with historical data
            if 'df' in globals() and 'htf_df' in globals():
                generate_signal(df, htf_df)

            time.sleep(60)  # Run every 1 minute

        except Exception as e:
            logging.error(f"Bot error: {e}")
            time.sleep(60)

# ================= START BOT =================
if __name__ == "__main__":
    run_bot()