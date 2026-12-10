import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

from app.services.bramha_engine import BramhaEngine, IST


def _make_buy_confluence_df() -> pd.DataFrame:
    """
    Constructs a deterministic 5m intraday candle DataFrame ending in:
      1. SuperTrend(10,3) BULLISH (price > ST)
      2. Price pulled back cleanly near Session VWAP (within +0.45%)
      3. Fresh bottom-to-top MACD(12,26,9) crossover on the final candle
    """
    base = datetime(2026, 12, 10, 9, 15, tzinfo=IST)
    # Initial rally -> flat/shallow pullback near VWAP -> crisp bounce crossing MACD > Signal
    closes = (
        [1000.0, 1002.0, 1005.0, 1008.0, 1011.0, 1013.0, 1014.5, 1015.0, 1014.0, 1013.0]
        + [1012.2, 1011.6, 1011.2, 1011.0, 1010.8, 1010.7, 1010.6, 1010.6, 1010.6, 1010.6]
        + [1010.6, 1010.6, 1010.6, 1010.6, 1010.6, 1010.6, 1010.6, 1010.6, 1010.6, 1010.6]
        + [1010.7, 1010.8, 1011.1, 1012.3, 1014.1]
    )
    rows = []
    for idx, c in enumerate(closes):
        ts = base + timedelta(minutes=5 * idx)
        o = closes[idx - 1] if idx > 0 else c - 0.5
        wick = 2.0 if idx < 10 else 1.2
        h = max(o, c) + wick
        l = min(o, c) - wick
        v = 32000 if idx == len(closes) - 1 else (16000 if idx >= 10 else 10000)
        rows.append({"timestamp": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return pd.DataFrame(rows)


def _make_sell_confluence_df() -> pd.DataFrame:
    """
    Constructs a deterministic 5m intraday candle DataFrame ending in:
      1. SuperTrend(10,3) BEARISH (price < ST)
      2. Price pulled back near Session VWAP from below
      3. Fresh top-to-bottom MACD(12,26,9) crossover on the final candle
    """
    base = datetime(2026, 12, 10, 9, 15, tzinfo=IST)
    closes = (
        [1020.0, 1018.0, 1015.0, 1012.0, 1009.0, 1007.0, 1005.5, 1005.0, 1006.0, 1007.0]
        + [1007.8, 1008.4, 1008.8, 1009.0, 1009.2, 1009.3, 1009.4, 1009.4, 1009.4, 1009.4]
        + [1009.4, 1009.4, 1009.4, 1009.4, 1009.4, 1009.4, 1009.4, 1009.4, 1009.4, 1009.4]
        + [1009.3, 1009.2, 1008.9, 1007.7, 1005.9]
    )
    rows = []
    for idx, c in enumerate(closes):
        ts = base + timedelta(minutes=5 * idx)
        o = closes[idx - 1] if idx > 0 else c + 0.5
        wick = 2.0 if idx < 10 else 1.2
        h = max(o, c) + wick
        l = min(o, c) - wick
        v = 32000 if idx == len(closes) - 1 else (16000 if idx >= 10 else 10000)
        rows.append({"timestamp": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return pd.DataFrame(rows)


def test_bramha_triple_confluence_buy_signal_and_proof():
    df_buy = _make_buy_confluence_df()
    # Adjust final candle if needed? Verify computed indicators first
    res = BramhaEngine.evaluate_symbol_5m(
        symbol="RELIANCE",
        df_5m=df_buy,
        sector="Energy",
        nifty_trend="BULLISH",
        chop_guard_enabled=True,
        current_time=datetime(2026, 12, 10, 11, 15, tzinfo=IST),
    )
    assert res is not None
    assert res["entry_proof"]["supertrend"]["passed"] is True
    assert res["entry_proof"]["vwap"]["passed"] is True
    assert res["entry_proof"]["macd"]["passed"] is True
    assert res["confluence_score"] == 3
    assert res["signal"] == "BUY"
    assert res["cross_type"] == "CROSS_UP"
    assert res["guard_blocked_reason"] is None

    # Visual chart proof must highlight the exact trigger candle!
    trig_bars = [b for b in res["chart_bars"] if b["is_trigger"]]
    assert len(trig_bars) == 1
    assert trig_bars[0]["time"] == res["entry_proof"]["trigger_candle_time"]
    assert trig_bars[0]["trigger_side"] == "BUY"


def test_bramha_triple_confluence_sell_signal():
    df_sell = _make_sell_confluence_df()
    res = BramhaEngine.evaluate_symbol_5m(
        symbol="ICICIBANK",
        df_5m=df_sell,
        sector="Private Banking",
        nifty_trend="BEARISH",
        chop_guard_enabled=True,
        current_time=datetime(2026, 12, 10, 11, 15, tzinfo=IST),
    )
    assert res is not None
    assert res["entry_proof"]["supertrend"]["passed"] is True
    assert res["entry_proof"]["vwap"]["passed"] is True
    assert res["entry_proof"]["macd"]["passed"] is True
    assert res["confluence_score"] == 3
    assert res["signal"] == "SELL"
    assert res["cross_type"] == "CROSS_DOWN"


def test_bramha_blocks_extended_stock_far_from_vwap():
    df = _make_buy_confluence_df().copy()
    # Spike last close +3% away from VWAP (over-extended, not near VWAP!)
    df.loc[df.index[-1], "close"] = 1045.0
    df.loc[df.index[-1], "high"] = 1046.0
    res = BramhaEngine.evaluate_symbol_5m(
        symbol="TATASTEEL",
        df_5m=df,
        chop_guard_enabled=False,
    )
    assert res is not None
    assert res["entry_proof"]["vwap"]["passed"] is False
    assert res["signal"] == "NO_TRADE"


def test_bramha_auto_entry_and_closed_ledger_preserve_indicator_proof():
    engine = BramhaEngine(initial_budget=50000.0, persist=False)
    df_buy = _make_buy_confluence_df()
    t_enter = datetime(2026, 12, 10, 10, 30, tzinfo=IST)

    scan = engine.scan_nifty100(
        candles_by_symbol={"RELIANCE": df_buy},
        current_time=t_enter,
    )
    assert scan["confirmed_count"] == 1
    assert len(engine.open_positions) == 1

    pos = engine.open_positions[0]
    assert pos["symbol"] == "RELIANCE"
    assert pos["side"] == "BUY"
    assert pos["trigger_candle_time"] == scan["confirmed_signals"][0]["entry_proof"]["trigger_candle_time"]
    assert len(pos["chart_bars"]) > 0

    # Push price up to target_2 on next scan -> closes trade cleanly and preserves entry_proof & chart_bars
    df_exit = df_buy.copy()
    df_exit.loc[df_exit.index[-1], "close"] = pos["target_price"] + 1.0
    df_exit.loc[df_exit.index[-1], "high"] = pos["target_price"] + 2.0

    scan2 = engine.scan_nifty100(
        candles_by_symbol={"RELIANCE": df_exit},
        current_time=t_enter + timedelta(minutes=15),
    )
    assert len(engine.open_positions) == 0
    assert len(engine.closed_trades) == 1
    closed = engine.closed_trades[0]
    assert closed["exit_reason"] == "TARGET_HIT"
    assert closed["net_pnl"] > 0
    assert closed["entry_proof"] is not None
    assert len(closed["chart_bars"]) > 0
    assert scan2["summary"]["today_win_rate_pct"] == 100.0
    assert scan2["summary"]["total_net_pnl"] == closed["net_pnl"]
    assert scan2["summary"]["today_total_pnl"] == closed["net_pnl"]
    assert scan2["summary"]["total_trades_count"] == 1
    assert scan2["summary"]["total_wins"] == 1
    assert scan2["summary"]["total_charges"] == closed["charges"]

    # Also verify background process_live_tick updates MTM and auto-exits open Bramha positions
    engine.open_positions.append({
        "position_id": "BRM-LIVE1",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 10,
        "entry_price": 4000.0,
        "current_price": 4000.0,
        "stop_loss": 3970.0,
        "target_1": 4025.0,
        "target_price": 4060.0,
        "margin_required": 8000.0,
        "strategy_mode": "SNIPER_HYBRID",
        "partial_book_fraction": 0.70,
        "entry_time": (t_enter + timedelta(minutes=20)).isoformat(),
    })
    engine.process_live_tick(
        {"NSE_EQ:TCS": {"last_price": 4062.0}},
        current_time=t_enter + timedelta(minutes=25),
    )
    assert len(engine.open_positions) == 0
    assert len(engine.closed_trades) == 2
    assert engine.get_summary(t_enter + timedelta(minutes=25))["total_trades_count"] == 2
