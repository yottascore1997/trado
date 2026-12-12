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


def test_bramha_multiday_supertrend_sync_and_daily_vwap_reset():
    """
    Validates that prepending yesterday's strong downtrend keeps SuperTrend BEARISH at today's open
    (instead of flipping falsely on Bar 0), while Session VWAP resets cleanly to today's morning bars.
    """
    yest_base = datetime(2026, 12, 9, 9, 15, tzinfo=IST)
    today_base = datetime(2026, 12, 10, 9, 15, tzinfo=IST)

    # Yesterday: 50 bars dropping steadily from 1100 -> 1005 (firm BEARISH SuperTrend)
    rows = []
    for i in range(50):
        c = 1100.0 - (i * 1.9)
        o = c + 1.5
        rows.append({
            "timestamp": yest_base + timedelta(minutes=5 * i),
            "open": o,
            "high": o + 1.0,
            "low": c - 1.0,
            "close": c,
            "volume": 12000,
        })

    # Today morning 4 bars: tiny bounce to 1007 (would flip SuperTrend if intraday-only, stays BEARISH with multi-day history!)
    today_closes = [1006.0, 1006.5, 1007.0, 1007.2]
    for j, c in enumerate(today_closes):
        o = c - 0.5
        rows.append({
            "timestamp": today_base + timedelta(minutes=5 * j),
            "open": o,
            "high": c + 0.5,
            "low": o - 0.5,
            "close": c,
            "volume": 15000,
        })

    df_multi = pd.DataFrame(rows)
    df_ind = BramhaEngine.compute_bramha_indicators(df_multi)

    # With 54 continuous bars, SuperTrend stays BEARISH (-1) rather than resetting at today Bar 0
    assert len(df_ind) == 54
    assert int(df_ind.iloc[-1]["st_dir"]) == -1
    # Session VWAP resets for Dec 10 (today VWAP near ~1006.6, NOT yesterday's ~1050!)
    assert 1005.0 <= float(df_ind.iloc[-1]["vwap"]) <= 1008.0


def test_bramha_pullback_chop_guard_ignores_915_opening_volume_spike():
    """
    Validates that a healthy 09:50 pullback candle passes Chop Guard even when 09:15 had a huge
    opening-bell spike (pushing 20-bar RVOL < 1.2x), while genuinely dry ticks (< 0.75x 8-bar median) stay blocked.
    """
    df = _make_buy_confluence_df().copy()
    # Huge earlier volume spike inside the 20-bar window (at bars 16-17, near VWAP) pushes 20-bar mean RVOL < 1.2x,
    # while trigger bar volume (18,000) stays >= 0.75x recent 8-bar median (16,000).
    df.loc[df.index[16], "volume"] = 250000
    df.loc[df.index[17], "volume"] = 200000
    df.loc[df.index[-1], "volume"] = 18000

    ev_pass = BramhaEngine.evaluate_symbol_5m(
        symbol="GAIL",
        df_5m=df,
        nifty_trend="BULLISH",
        chop_guard_enabled=True,
        current_time=datetime(2026, 12, 10, 9, 55, tzinfo=IST),
    )
    assert ev_pass is not None
    assert ev_pass["signal"] == "BUY"
    assert ev_pass["guard_blocked_reason"] is None

    # Now make trigger bar genuinely dry (0.40x of recent 8-bar median) -> must be blocked!
    df_dry = df.copy()
    df_dry.loc[df_dry.index[-1], "volume"] = 6000
    ev_dry = BramhaEngine.evaluate_symbol_5m(
        symbol="GAIL",
        df_5m=df_dry,
        nifty_trend="BULLISH",
        chop_guard_enabled=True,
        current_time=datetime(2026, 12, 10, 9, 55, tzinfo=IST),
    )
    assert ev_dry is not None
    assert ev_dry["signal"] == "BUY"
    assert ev_dry["guard_blocked_reason"] is not None
    assert "Dry Pullback Volume" in ev_dry["guard_blocked_reason"]


def test_bramha_fetch_multi_day_5m_df_blends_history_and_live_1m():
    """Validates timezone normalization & deduplication when merging multi-day 5m history with live 1m intraday candles."""
    from unittest.mock import patch
    from app.services.stock_screener import stock_screener_service

    hist_5m = [
        {"timestamp": datetime(2026, 12, 9, 15, 20, tzinfo=IST), "open": 100.0, "high": 101.0, "low": 99.5, "close": 100.5, "volume": 5000.0},
        {"timestamp": datetime(2026, 12, 9, 15, 25, tzinfo=IST), "open": 100.5, "high": 101.2, "low": 100.2, "close": 101.0, "volume": 6000.0},
    ]
    live_1m = [
        {"timestamp": datetime(2026, 12, 10, 9, 15, tzinfo=IST) + timedelta(minutes=m), "open": 101.0, "high": 101.8, "low": 100.8, "close": 101.5, "volume": 1000.0}
        for m in range(10)
    ]

    with patch.object(stock_screener_service, "fetch_historical_5m_candles", return_value=hist_5m), \
         patch.object(stock_screener_service, "fetch_intraday_candles", return_value=live_1m):
        df = BramhaEngine.fetch_multi_day_5m_df("RELIANCE")

    assert len(df) == 4  # 2 yesterday 5m bars + 2 today 5m bars (09:15 & 09:20)
    assert list(df["close"]) == [100.5, 101.0, 101.5, 101.5]


def test_bramha_15m_mtf_blocks_counter_trend_and_toggles():
    """Validates 15m SuperTrend Trend Confirmation blocks counter-trend 5m BUY when ON and allows when toggled OFF."""
    from unittest.mock import patch

    df_buy = _make_buy_confluence_df()
    bearish_mtf = {
        "available": True,
        "trend": "BEARISH",
        "supertrend_15m": 1030.0,
        "close_15m": 1014.1,
        "bars_15m": 12,
        "detail": "15m SuperTrend ₹1030.0 (BEARISH • 12 bars)",
    }

    with patch.object(BramhaEngine, "evaluate_15m_trend", return_value=bearish_mtf):
        blocked = BramhaEngine.evaluate_symbol_5m(
            symbol="RELIANCE",
            df_5m=df_buy,
            nifty_trend="BULLISH",
            chop_guard_enabled=True,
            mtf_15m_enabled=True,
            current_time=datetime(2026, 12, 10, 10, 30, tzinfo=IST),
        )
        allowed = BramhaEngine.evaluate_symbol_5m(
            symbol="RELIANCE",
            df_5m=df_buy,
            nifty_trend="BULLISH",
            chop_guard_enabled=True,
            mtf_15m_enabled=False,
            current_time=datetime(2026, 12, 10, 10, 30, tzinfo=IST),
        )

    assert blocked is not None and blocked["signal"] == "BUY"
    assert blocked["guard_blocked_reason"] is not None
    assert "15m MTF Filter" in blocked["guard_blocked_reason"]
    assert allowed is not None and allowed["guard_blocked_reason"] is None

    engine = BramhaEngine(initial_budget=50000.0, persist=False)
    assert engine.mtf_15m_enabled is True
    assert engine.toggle_mtf_15m(False) is False
    assert engine.get_summary()["mtf_15m_enabled"] is False
