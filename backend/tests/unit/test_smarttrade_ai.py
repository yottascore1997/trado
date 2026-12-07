import pytest
from app.services.smarttrade_ai_engine import smarttrade_ai_engine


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


def test_smarttrade_ai_banknifty_and_stock_watchlist():
    """
    Validates BANK NIFTY (15 lot size) and NSE Stocks watchlist generation.
    """
    bn = smarttrade_ai_engine.get_overview(symbol="BANK NIFTY")
    assert bn["prediction"]["options_strategy"]["lot_size"] == 15

    watchlist = smarttrade_ai_engine.get_watchlist(["NIFTY 50", "BANK NIFTY", "RELIANCE", "HDFCBANK"])
    assert len(watchlist) == 4
    syms = {w["symbol"] for w in watchlist}
    assert syms == {"NIFTY 50", "BANK NIFTY", "RELIANCE", "HDFCBANK"}

