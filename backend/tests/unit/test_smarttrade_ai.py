from datetime import datetime, timezone, timedelta
import pytest
from app.services.smarttrade_ai_engine import smarttrade_ai_engine
from app.services.stock_screener import stock_screener_service

IST = timezone(timedelta(hours=5, minutes=30))


def test_smarttrade_ai_nifty_overview_and_options_strategy():
    """
    Validates that SmartTradeAIEngine trains on 6m 5m-resampled NIFTY 50 candles,
    computes all 9 technical + ML components, generates Spot vs Options CE/PE levels,
    and runs an unseen walk-forward backtest with brokerage, STT & slippage.
    """
    res = smarttrade_ai_engine.get_overview(
        symbol="NIFTY 50",
        capital=100000.0,
        risk_pct=1.0,
        slippage_pct=0.02,
    )
    assert res["brand"] == "SmartTrade AI"
    assert res["symbol"] == "NIFTY 50"

    pred = res["prediction"]
    assert pred["timeframe"] == "5m"
    assert pred["next_candle"] in ("GREEN", "RED", "NEUTRAL")
    assert pred["trade_signal"] in ("BUY", "SELL", "WAIT")
    assert pred["model_confidence"] in ("High", "Medium", "Low")
    assert 0.0 <= pred["up_probability_pct"] <= 100.0
    assert pred["target_1"] != pred["stop_loss"]
    assert pred["target_2"] != pred["target_1"]

    ind = pred["indicators"]
    for key in ("rsi_14", "macd_hist", "vwap", "ema_9", "ema_21", "ema_50", "volume_ratio", "support", "resistance", "atr_14"):
        assert key in ind

    opt = pred["options_strategy"]
    assert opt is not None
    assert opt["instrument_type"] == "INDEX_OPTIONS"
    assert opt["lot_size"] == 25
    assert opt["option_sl"] < opt["option_entry"] < opt["option_target_1"] < opt["option_target_2"]

    diag = res["model_diagnostics"]
    assert diag["train_bars"] > 1000
    assert diag["unseen_bars"] > 1000

    bt = res["backtest_report"]
    assert bt["total_trades"] > 0
    assert bt["total_charges_and_slippage"] > 0
    assert len(bt["recent_predictions"]) > 0


def test_smarttrade_ai_nifty100_930_discovery_and_post_930_entry_only(monkeypatch):
    """
    Validates:
    1. Between 09:15-09:30 IST, scans NIFTY 100 and surfaces active ORB discovery stocks as ORB WATCH (WAIT 9:30).
    2. After 09:30 IST, returns ONLY NIFTY 100 stocks qualified for active BUY/SELL entry
       (strictly excludes WAIT_FOR_DIP, NO_TRADE, and non-NIFTY100 symbols).
    """
    mock_screener = {
        "all_screened_stocks": [
            {
                "symbol": "HDFCBANK",  # NIFTY 100, entry-ready BUY
                "sector": "Private Banking",
                "price": 1720.0,
                "vwap": 1712.0,
                "ema_9": 1718.0,
                "ema_20": 1710.0,
                "rvol": 1.9,
                "signal": "BUY",
                "setup_tier": "A+",
                "entry_status": "READY_NOW",
                "is_active_volatility": True,
                "stop_loss": 1702.0,
                "target_price": 1756.0,
                "ai_score": 88,
                "composite_rank_score": 90.0,
                "index_aligned": True,
                "sector_status": "BULLISH",
            },
            {
                "symbol": "TCS",  # NIFTY 100, NOT entry ready (WAIT_FOR_DIP) -> must be excluded post-9:30!
                "sector": "IT Services",
                "price": 4050.0,
                "vwap": 4020.0,
                "rvol": 1.6,
                "signal": "BUY",
                "setup_tier": "A",
                "entry_status": "WAIT_FOR_DIP",
                "is_active_volatility": True,
                "stop_loss": 4000.0,
                "target_price": 4150.0,
                "ai_score": 80,
                "composite_rank_score": 82.0,
            },
            {
                "symbol": "FAKE_NON_N100",  # Not in NIFTY 100 -> must ALWAYS be excluded!
                "sector": "Other",
                "price": 500.0,
                "rvol": 3.0,
                "signal": "BUY",
                "setup_tier": "A+",
                "entry_status": "READY_NOW",
                "is_active_volatility": True,
                "stop_loss": 490.0,
                "target_price": 520.0,
                "ai_score": 95,
                "composite_rank_score": 95.0,
            },
        ]
    }
    monkeypatch.setattr(stock_screener_service, "run_screener", lambda **kwargs: mock_screener)
    monkeypatch.setattr(stock_screener_service, "fetch_intraday_candles", lambda sym: [])

    # 1. 09:20 AM IST -> ORB Discovery phase
    t_orb = datetime(2026, 12, 7, 9, 20, tzinfo=IST)
    orb_res = smarttrade_ai_engine.get_watchlist(current_time=t_orb)
    assert orb_res["scan_phase"] == "ORB_DISCOVERY_915_930"
    assert orb_res["universe_scanned"] == 100
    orb_stocks = [w for w in orb_res["watchlist"] if w["category"] == "NSE_STOCK"]
    orb_syms = {w["symbol"] for w in orb_stocks}
    assert "FAKE_NON_N100" not in orb_syms
    assert "HDFCBANK" in orb_syms
    assert all(w["entry_phase"] == "ORB_WATCH_930" for w in orb_stocks)

    # 2. 10:15 AM IST -> Post-9:30 Entry-Only phase
    t_post = datetime(2026, 12, 7, 10, 15, tzinfo=IST)
    post_res = smarttrade_ai_engine.get_watchlist(current_time=t_post)
    assert post_res["scan_phase"] == "ENTRY_ONLY_POST_930"
    post_stocks = [w for w in post_res["watchlist"] if w["category"] == "NSE_STOCK"]
    post_syms = {w["symbol"] for w in post_stocks}
    assert post_syms == {"HDFCBANK"}  # Only entry-ready NIFTY 100 stock!
    assert "TCS" not in post_syms
    assert "FAKE_NON_N100" not in post_syms


def test_smarttrade_ai_morning_few_bars_no_nan():
    """Validates compute_features handles early morning 09:30 live sessions (<5 bars) with zero NaNs."""
    import pandas as pd
    df_morning = pd.DataFrame([
        {"timestamp": datetime(2026, 12, 7, 9, 15, tzinfo=IST), "open": 1700.0, "high": 1706.0, "low": 1698.0, "close": 1704.0, "volume": 120000.0},
        {"timestamp": datetime(2026, 12, 7, 9, 20, tzinfo=IST), "open": 1704.0, "high": 1712.0, "low": 1703.0, "close": 1711.0, "volume": 150000.0},
        {"timestamp": datetime(2026, 12, 7, 9, 25, tzinfo=IST), "open": 1711.0, "high": 1718.0, "low": 1710.0, "close": 1716.0, "volume": 180000.0},
    ])
    feat = smarttrade_ai_engine.compute_features(df_morning)
    assert not feat[["rsi_14", "atr_14", "support", "resistance", "vwap", "sr_position"]].isna().any().any()


def test_smarttrade_ai_live_entry_exit_and_today_profit_ledger():
    """
    Validates SmartTradeAIEngine live execution & today's profit ledger:
    - Auto-enters a qualified NIFTY 100 stock after 09:30 AM.
    - Tracks live unrealized profit, books 50% partial at Target 1 (1:1) & trails to BE,
      and closes at Target 2 (1:2) with positive today's profit in all_today_trades.
    """
    from app.services.smarttrade_ai_engine import SmartTradeAIEngine
    engine = SmartTradeAIEngine(persist=False, capital=100000.0)
    t_entry = datetime(2026, 12, 8, 10, 0, tzinfo=IST)

    screened = [
        {
            "symbol": "HDFCBANK",
            "sector": "Private Banking",
            "signal": "BUY",
            "price": 1700.0,
            "stop_loss": 1685.0,  # 15 pts risk -> T1=1715, T2=1730
            "entry_status": "READY_NOW",
            "setup_tier": "A+",
            "ai_score": 88,
        }
    ]
    engine.process_live_tick({"NSE_EQ:HDFCBANK": {"last_price": 1700.0}}, screened_stocks=screened, current_time=t_entry)
    ledger1 = engine.get_today_ledger(current_time=t_entry)
    assert ledger1["active_count"] == 1
    assert ledger1["all_today_trades"][0]["symbol"] == "HDFCBANK"

    # Price hits Target 1 (1715) -> partial book & Breakeven trail
    t_t1 = t_entry + timedelta(minutes=10)
    engine.process_live_tick({"NSE_EQ:HDFCBANK": {"last_price": 1716.0}}, current_time=t_t1)
    ledger2 = engine.get_today_ledger(current_time=t_t1)
    assert ledger2["active_count"] == 1
    assert ledger2["today_unrealized_pnl"] > 0

    # Price hits Target 2 (1730) -> closes trade in profit
    t_t2 = t_entry + timedelta(minutes=20)
    engine.process_live_tick({"NSE_EQ:HDFCBANK": {"last_price": 1731.0}}, current_time=t_t2)
    ledger3 = engine.get_today_ledger(current_time=t_t2)
    assert ledger3["active_count"] == 0
    assert ledger3["closed_count"] == 1
    assert ledger3["wins"] == 1
    assert ledger3["today_total_pnl"] > 0
    assert ledger3["all_today_trades"][0]["exit_reason"] == "TARGET_2_HIT"
