import pandas as pd
from datetime import datetime, timedelta
from unittest.mock import patch

from app.services.bramha_engine import BramhaEngine
from app.services.liquidity_smc_engine import LiquiditySmcEngine, IST


def _make_smc_buy_df() -> pd.DataFrame:
    """
    Constructs a 5m DataFrame featuring:
      1. Warmup bars (~1002-1003) -> Base candle (bar 7) -> Explosive Demand Impulse (bar 8: 1003 -> 1012)
      2. Pullback forming Liquidity Pool Low (bars 10-12 low = 1007.0)
      3. Final bar: sharp wick sweep below 1007.0 (low = 1004.5, sweeping Demand/Pool) & strong bullish reclaim close at 1009.5
    """
    base = datetime(2026, 12, 12, 9, 15, tzinfo=IST)
    rows = []
    # Bars 0..6: steady range 1001..1003 (keeps ATR ~ 1.5)
    for i in range(7):
        ts = base + timedelta(minutes=5 * i)
        rows.append({"timestamp": ts, "open": 1002.0, "high": 1003.0, "low": 1001.2, "close": 1002.5, "volume": 10000})

    # Bar 7: Demand Zone Base candle (1001.8 - 1004.0)
    rows.append({"timestamp": base + timedelta(minutes=35), "open": 1003.2, "high": 1004.0, "low": 1001.8, "close": 1002.2, "volume": 14000})
    # Bar 8: Explosive Bullish Imbalance candle (+9 pts >> 1.25 * ATR)
    rows.append({"timestamp": base + timedelta(minutes=40), "open": 1002.4, "high": 1012.5, "low": 1002.2, "close": 1012.0, "volume": 32000})
    # Bars 9..12: Pullback hovering near 1007.0 (Liquidity Pool Low = 1007.0)
    for j, (o, h, l, c) in enumerate([
        (1012.0, 1013.0, 1009.5, 1010.0),
        (1010.0, 1010.8, 1007.2, 1008.2),
        (1008.2, 1009.4, 1007.0, 1008.8),
        (1008.8, 1009.2, 1007.4, 1007.8),
    ]):
        rows.append({"timestamp": base + timedelta(minutes=5 * (9 + j)), "open": o, "high": h, "low": l, "close": c, "volume": 12000})

    # Bar 13: Liquidity Sweep below 1007.0 (wick down to 1003.5 inside Demand Zone) + strong bullish close 1009.2
    rows.append({
        "timestamp": base + timedelta(minutes=65),
        "open": 1007.6,
        "high": 1009.6,
        "low": 1003.5,
        "close": 1009.2,
        "volume": 28000,
    })
    return pd.DataFrame(rows)


def _make_smc_sell_df() -> pd.DataFrame:
    """
    Constructs a 5m DataFrame featuring:
      1. Steady range (~1018) -> Base candle (bar 7) -> Explosive Bearish Supply Impulse (1018 -> 1008)
      2. Bounce creating Liquidity Pool High (1013.0)
      3. Final bar: upper wick sweep above 1013.0 (high = 1016.5 inside Supply Zone) & bearish close at 1010.8
    """
    base = datetime(2026, 12, 12, 9, 15, tzinfo=IST)
    rows = []
    for i in range(7):
        ts = base + timedelta(minutes=5 * i)
        rows.append({"timestamp": ts, "open": 1018.0, "high": 1018.8, "low": 1017.0, "close": 1017.5, "volume": 10000})

    # Bar 7: Supply Zone Base candle
    rows.append({"timestamp": base + timedelta(minutes=35), "open": 1016.8, "high": 1018.2, "low": 1016.0, "close": 1017.8, "volume": 14000})
    # Bar 8: Explosive Bearish Breakdown
    rows.append({"timestamp": base + timedelta(minutes=40), "open": 1017.6, "high": 1017.8, "low": 1007.5, "close": 1008.0, "volume": 32000})
    # Bars 9..12: Bounce creating Liquidity Pool High = 1013.0
    for j, (o, h, l, c) in enumerate([
        (1008.0, 1010.5, 1007.2, 1010.0),
        (1010.0, 1012.8, 1009.2, 1011.8),
        (1011.8, 1013.0, 1010.6, 1011.2),
        (1011.2, 1012.6, 1010.8, 1012.2),
    ]):
        rows.append({"timestamp": base + timedelta(minutes=5 * (9 + j)), "open": o, "high": h, "low": l, "close": c, "volume": 12000})

    # Bar 13: Upper Liquidity Sweep wick to 1016.5 + bearish rejection close at 1010.8
    rows.append({
        "timestamp": base + timedelta(minutes=65),
        "open": 1012.4,
        "high": 1016.5,
        "low": 1010.4,
        "close": 1010.8,
        "volume": 28000,
    })
    return pd.DataFrame(rows)


def test_liquidity_smc_demand_zone_sweep_and_pullback_buy():
    df_buy = _make_smc_buy_df()
    res = LiquiditySmcEngine.evaluate_smc_5m(
        symbol="RELIANCE",
        df_5m=df_buy,
        sector="Energy",
        nifty_trend="BULLISH",
        chop_guard_enabled=True,
        mtf_15m_enabled=True,
        current_time=datetime(2026, 12, 12, 10, 20, tzinfo=IST),
    )
    assert res is not None
    assert res["zone"]["type"] == "DEMAND"
    assert res["signal"] == "BUY"
    assert res["guard_blocked_reason"] is None
    assert res["sweep_wick_price"] == 1003.5
    assert res["smc_proof"]["checks"]["liquidity_sweep_passed"] is True
    assert any(b["is_zone_origin"] for b in res["chart_bars"])
    assert any(b["is_sweep"] for b in res["chart_bars"])
    assert any(b["is_trigger"] for b in res["chart_bars"])


def test_liquidity_smc_supply_zone_sweep_and_pullback_sell():
    df_sell = _make_smc_sell_df()
    res = LiquiditySmcEngine.evaluate_smc_5m(
        symbol="ICICIBANK",
        df_5m=df_sell,
        sector="Private Banking",
        nifty_trend="BEARISH",
        chop_guard_enabled=True,
        mtf_15m_enabled=True,
        current_time=datetime(2026, 12, 12, 10, 20, tzinfo=IST),
    )
    assert res is not None
    assert res["zone"]["type"] == "SUPPLY"
    assert res["signal"] == "SELL"
    assert res["sweep_wick_price"] == 1016.5
    assert res["stop_loss"] > res["price"]


def test_liquidity_smc_15m_mtf_blocks_counter_trend():
    df_buy = _make_smc_buy_df()
    bearish_mtf = {
        "available": True,
        "trend": "BEARISH",
        "supertrend_15m": 1025.0,
        "close_15m": 1009.2,
        "bars_15m": 8,
        "detail": "15m SuperTrend ₹1025.0 (BEARISH • 8 bars)",
    }
    with patch.object(BramhaEngine, "evaluate_15m_trend", return_value=bearish_mtf):
        blocked = LiquiditySmcEngine.evaluate_smc_5m(
            symbol="TATASTEEL",
            df_5m=df_buy,
            nifty_trend="BULLISH",
            chop_guard_enabled=True,
            mtf_15m_enabled=True,
            current_time=datetime(2026, 12, 12, 10, 20, tzinfo=IST),
        )
        allowed = LiquiditySmcEngine.evaluate_smc_5m(
            symbol="TATASTEEL",
            df_5m=df_buy,
            nifty_trend="BULLISH",
            chop_guard_enabled=True,
            mtf_15m_enabled=False,
            current_time=datetime(2026, 12, 12, 10, 20, tzinfo=IST),
        )

    assert blocked is not None and blocked["signal"] == "BUY"
    assert "15m MTF Filter" in blocked["guard_blocked_reason"]
    assert allowed is not None and allowed["guard_blocked_reason"] is None


def test_liquidity_smc_auto_entry_exit_and_total_pnl_ledger():
    engine = LiquiditySmcEngine(initial_budget=50000.0, persist=False)
    df_buy = _make_smc_buy_df()
    # Use a weekday (2026-12-11 Friday) so session guard permits entry cleanly
    t_enter = datetime(2026, 12, 11, 10, 20, tzinfo=IST)

    scan = engine.scan_nifty100(
        candles_by_symbol={"RELIANCE": df_buy},
        current_time=t_enter,
    )
    assert scan["confirmed_count"] == 1
    assert len(engine.open_positions) == 1
    pos = engine.open_positions[0]
    assert pos["position_id"].startswith("SMC-")
    assert pos["smc_proof"] is not None

    engine.process_live_tick(
        {"NSE_EQ:RELIANCE": {"last_price": pos["target_price"] + 1.0}},
        current_time=t_enter + timedelta(minutes=20),
    )
    assert len(engine.open_positions) == 0
    assert len(engine.closed_trades) == 1
    trade = engine.closed_trades[0]
    assert trade["exit_reason"] == "SMC_TARGET_HIT"
    assert trade["net_pnl"] > 0

    summary = engine.get_summary(t_enter + timedelta(minutes=20))
    assert summary["total_net_pnl"] == trade["net_pnl"]
    assert summary["total_win_rate_pct"] == 100.0

