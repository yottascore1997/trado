import pandas as pd
from datetime import datetime, timedelta, timezone

from app.services.fibonacci_engine import FibonacciEngine, IST


def _make_fib_buy_df() -> pd.DataFrame:
    """
    Constructs a 5m DataFrame with a clean UP impulse (1000 -> 1020 = +2.0%),
    pullback touching ~55% (0.55 Golden Zone ~1009.0), and a bullish bounce closing at 1010.2.
    """
    base = datetime(2026, 12, 11, 9, 15, tzinfo=IST)
    closes = [
        1002.0, 1001.0, 1000.5, 1003.0, 1007.0, 1011.0, 1015.0, 1018.5, 1019.5,
        1017.0, 1014.5, 1012.0, 1010.2, 1008.6, 1010.4,
    ]
    rows = []
    for idx, c in enumerate(closes):
        ts = base + timedelta(minutes=5 * idx)
        if idx == 2:  # Swing Low anchor = 1000.0
            o, h, l = 1001.2, 1002.0, 1000.0
        elif idx == 8:  # Swing High anchor = 1020.0
            o, h, l = 1018.2, 1020.0, 1018.0
        elif idx == len(closes) - 1:  # Rejection bounce inside Golden Zone (0.50=1010, 0.618=1007.64)
            o, h, l = 1008.6, 1010.8, 1008.2
        else:
            o = closes[idx - 1] if idx > 0 else c - 0.3
            h = min(1019.6, max(o, c) + 0.4)
            l = max(1000.4, min(o, c) - 0.4)
        v = 24000 if idx == len(closes) - 1 else 15000
        rows.append({"timestamp": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return pd.DataFrame(rows)


def _make_fib_sell_df() -> pd.DataFrame:
    """
    Constructs a 5m DataFrame with a clean DOWN impulse (1020 -> 1000 = -1.96%),
    bounce touching ~55% (Golden Zone ~1011.0), and bearish rejection closing at 1009.4.
    """
    base = datetime(2026, 12, 11, 9, 15, tzinfo=IST)
    closes = [
        1018.0, 1019.0, 1019.5, 1017.0, 1013.0, 1009.0, 1005.0, 1001.5, 1000.5,
        1003.0, 1005.5, 1008.0, 1009.8, 1011.2, 1009.2,
    ]
    rows = []
    for idx, c in enumerate(closes):
        ts = base + timedelta(minutes=5 * idx)
        if idx == 2:  # Swing High anchor = 1020.0
            o, h, l = 1018.8, 1020.0, 1018.0
        elif idx == 8:  # Swing Low anchor = 1000.0
            o, h, l = 1001.8, 1002.0, 1000.0
        elif idx == len(closes) - 1:  # Bearish rejection candle off 0.56 retrace
            o, h, l = 1011.2, 1011.6, 1008.8
        else:
            o = closes[idx - 1] if idx > 0 else c + 0.3
            h = min(1019.6, max(o, c) + 0.4)
            l = max(1000.4, min(o, c) - 0.4)
        v = 24000 if idx == len(closes) - 1 else 15000
        rows.append({"timestamp": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return pd.DataFrame(rows)


def test_fibonacci_golden_zone_buy_retracement_and_extensions():
    df_buy = _make_fib_buy_df()
    res = FibonacciEngine.evaluate_fibonacci_5m(
        symbol="RELIANCE",
        df_5m=df_buy,
        sector="Energy",
        nifty_trend="BULLISH",
        chop_guard_enabled=True,
        current_time=datetime(2026, 12, 11, 10, 30, tzinfo=IST),
    )
    assert res is not None
    assert res["impulse_dir"] == "UP"
    assert res["swing_low"] == 1000.0
    assert res["swing_high"] == 1020.0
    assert res["signal"] == "BUY"
    assert res["guard_blocked_reason"] is None
    assert res["fib_levels"]["0.500"] == 1010.0
    assert res["fib_levels"]["0.618"] == 1007.64
    assert res["fib_levels"]["1.272"] == 1025.44
    assert res["fib_levels"]["1.618"] == 1032.36
    assert res["fib_proof"]["checks"]["golden_zone_passed"] is True
    assert res["fib_proof"]["checks"]["rejection_candle_passed"] is True
    assert any(b["is_trigger"] for b in res["chart_bars"])


def test_fibonacci_golden_zone_sell_retracement():
    df_sell = _make_fib_sell_df()
    res = FibonacciEngine.evaluate_fibonacci_5m(
        symbol="AXISBANK",
        df_5m=df_sell,
        sector="Private Banking",
        nifty_trend="BEARISH",
        chop_guard_enabled=True,
        current_time=datetime(2026, 12, 11, 10, 30, tzinfo=IST),
    )
    assert res is not None
    assert res["impulse_dir"] == "DOWN"
    assert res["swing_high"] == 1020.0
    assert res["swing_low"] == 1000.0
    assert res["signal"] == "SELL"
    assert res["guard_blocked_reason"] is None
    assert res["fib_levels"]["1.272"] == 994.56
    assert res["fib_levels"]["1.618"] == 987.64


def test_fibonacci_rejects_shallow_retracement():
    df = _make_fib_buy_df().copy()
    # Final candle barely pulled back (1018.5 = ~7.5% retrace -> outside 0.382-0.618 Golden Zone)
    df.loc[df.index[-1], "open"] = 1018.0
    df.loc[df.index[-1], "low"] = 1017.8
    df.loc[df.index[-1], "high"] = 1019.0
    df.loc[df.index[-1], "close"] = 1018.6

    res = FibonacciEngine.evaluate_fibonacci_5m("TCS", df, chop_guard_enabled=False)
    assert res is not None
    assert res["fib_proof"]["checks"]["golden_zone_passed"] is False
    assert res["signal"] == "NO_TRADE"


def test_fibonacci_auto_entry_trailing_and_total_pnl_ledger():
    engine = FibonacciEngine(initial_budget=50000.0, persist=False)
    df_buy = _make_fib_buy_df()
    t_enter = datetime(2026, 12, 11, 10, 30, tzinfo=IST)

    scan = engine.scan_nifty100(
        candles_by_symbol={"RELIANCE": df_buy},
        current_time=t_enter,
    )
    assert scan["confirmed_count"] == 1
    assert len(engine.open_positions) == 1

    pos = engine.open_positions[0]
    assert pos["position_id"].startswith("FIB-")
    assert pos["fib_proof"] is not None
    assert len(pos["chart_bars"]) > 0

    # Live tick pushes price to 1.272 extension target -> closes cleanly & updates all-time P&L summary
    engine.process_live_tick(
        {"NSE_EQ:RELIANCE": {"last_price": pos["target_price"] + 1.0}},
        current_time=t_enter + timedelta(minutes=20),
    )
    assert len(engine.open_positions) == 0
    assert len(engine.closed_trades) == 1
    trade = engine.closed_trades[0]
    assert trade["exit_reason"] == "FIB_EXTENSION_TARGET_HIT"
    assert trade["net_pnl"] > 0

    summary = engine.get_summary(t_enter + timedelta(minutes=20))
    assert summary["total_net_pnl"] == trade["net_pnl"]
    assert summary["today_total_pnl"] == trade["net_pnl"]
    assert summary["total_win_rate_pct"] == 100.0


def test_fibonacci_15m_mtf_alignment_and_toggle():
    """Validates 15m MTF Trend Guard blocks counter-trend 5m Fib entries when enabled and toggles cleanly."""
    from unittest.mock import patch
    from app.services.bramha_engine import BramhaEngine

    df_buy = _make_fib_buy_df()
    bearish_mtf = {
        "available": True,
        "trend": "BEARISH",
        "supertrend_15m": 1030.0,
        "close_15m": 1010.4,
        "bars_15m": 10,
        "detail": "15m SuperTrend ₹1030.0 (BEARISH • 10 bars)",
    }

    with patch.object(BramhaEngine, "evaluate_15m_trend", return_value=bearish_mtf):
        blocked = FibonacciEngine.evaluate_fibonacci_5m(
            symbol="RELIANCE",
            df_5m=df_buy,
            nifty_trend="BULLISH",
            chop_guard_enabled=True,
            mtf_15m_enabled=True,
            current_time=datetime(2026, 12, 11, 10, 30, tzinfo=IST),
        )
        allowed = FibonacciEngine.evaluate_fibonacci_5m(
            symbol="RELIANCE",
            df_5m=df_buy,
            nifty_trend="BULLISH",
            chop_guard_enabled=True,
            mtf_15m_enabled=False,
            current_time=datetime(2026, 12, 11, 10, 30, tzinfo=IST),
        )

    assert blocked is not None and blocked["signal"] == "BUY"
    assert "15m MTF Filter" in blocked["guard_blocked_reason"]
    assert allowed is not None and allowed["guard_blocked_reason"] is None

    fib_eng = FibonacciEngine(initial_budget=50000.0, persist=False)
    assert fib_eng.toggle_mtf_15m(False) is False
    assert fib_eng.get_summary()["mtf_15m_enabled"] is False
