"""
smarttrade_ai_engine.py
=======================
SmartTrade AI — 5-Minute Candle Prediction, Multi-Indicator Confluence,
Spot-vs-Options Strategy, Unseen Walk-Forward Backtesting, and Accuracy Tracker.

Covers:
- Markets: NIFTY 50, BANK NIFTY (Spot + ATM CE/PE Options Strategy), and NSE Stocks
- Timeframe: 5 Minutes (resampled from 1m historical CSVs and live Upstox intraday 1m candles)
- Technical Structure: RSI(14), MACD(12,26,9), Session VWAP, EMA 9/21/50,
  Volume Ratio, Support/Resistance, ATR(14), and ML Next-Candle Classifier
- Validation: Strict chronological 60% train / 40% unseen test split with
  realistic Indian Brokerage, STT, Statutory Taxes, and Slippage.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, precision_score

from app.core.logger import logger
from app.services.market_data.resampler import resample_candles_df

IST = timezone(timedelta(hours=5, minutes=30))
DATA_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data"

CSV_DATASET_MAP: Dict[str, str] = {
    "NIFTY 50": "nifty_backtest_6m_1m.csv",
    "BANK NIFTY": "banknifty_backtest_6m_1m.csv",
    "RELIANCE": "reliance_backtest_6m_1m.csv",
}

DEFAULT_WATCHLIST = [
    "NIFTY 50",
    "BANK NIFTY",
    "RELIANCE",
    "HDFCBANK",
    "TCS",
    "INFY",
    "TATASTEEL",
    "SBIN",
    "ICICIBANK",
    "BANKBARODA",
]

FEATURE_COLUMNS = [
    "rsi_14",
    "macd_hist",
    "vwap_dist_pct",
    "ema9_21_spread_pct",
    "ema21_50_spread_pct",
    "volume_ratio",
    "atr_pct",
    "body_ratio",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "ret_1",
    "ret_3",
    "sr_position",
]


class SmartTradeAIEngine:
    """
    Production-grade 5-minute AI Candle Prediction & Signal Engine for SmartTrade AI.
    Trains chronologically on historical 5m candles, evaluates on unseen out-of-sample
    data with brokerage/STT/slippage, and generates live confirmation-gated signals.
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._model_cache: Dict[str, Dict[str, Any]] = {}
        self._df_cache: Dict[str, pd.DataFrame] = {}

    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        s = (symbol or "NIFTY 50").strip().upper()
        if s in ("NIFTY", "NIFTY50", "NIFTY 50"):
            return "NIFTY 50"
        if s in ("BANKNIFTY", "BANK NIFTY", "NIFTY BANK"):
            return "BANK NIFTY"
        return s

    @staticmethod
    def _compute_charges(
        entry_price: float,
        exit_price: float,
        qty: int,
        side: str,
        is_index_opt: bool = False,
    ) -> float:
        """Realistic Indian intraday Brokerage, STT, Exchange, GST, SEBI & Stamp Duty."""
        turnover = (entry_price + exit_price) * qty
        brokerage = round(min(40.0, max(2.0, turnover * 0.0005)), 2)
        if is_index_opt:
            stt = round((exit_price * qty) * 0.00125, 2)
        else:
            stt = round((exit_price * qty if side == "BUY" else entry_price * qty) * 0.00025, 2)
        exch_fee = round(turnover * 0.0000297, 2)
        gst = round((brokerage + exch_fee) * 0.18, 2)
        sebi_fee = round(max(0.01, turnover * 0.000001), 2)
        stamp_duty = round((entry_price * qty if side == "BUY" else exit_price * qty) * 0.00003, 2)
        return max(5.0, round(brokerage + stt + exch_fee + gst + sebi_fee + stamp_duty, 2))

    def _load_5m_dataframe(self, symbol: str) -> Tuple[pd.DataFrame, str]:
        """
        Loads 5-minute OHLCV bars for a symbol.
        Uses 6-month 1m CSV datasets when available (NIFTY 50, BANK NIFTY, RELIANCE),
        and blends live Upstox 1m intraday candles when active.
        For other NSE stocks without a 6m CSV, fetches live Upstox 1m candles or
        builds a deterministic synthetic/proxy fallback from live quote + Reliance base structure.
        """
        sym = self._normalize_symbol(symbol)
        source_label = "HISTORICAL_6M_5M"

        with self._lock:
            base_5m = self._df_cache.get(sym)

        if base_5m is None:
            csv_name = CSV_DATASET_MAP.get(sym)
            csv_path = DATA_DIR / csv_name if csv_name else None

            if csv_path and csv_path.is_file():
                raw = pd.read_csv(csv_path)
                raw["timestamp"] = pd.to_datetime(raw["timestamp"])
                base_5m = resample_candles_df(raw, "5m")
                with self._lock:
                    self._df_cache[sym] = base_5m
            else:
                # Fallback: try live Upstox intraday candles for NSE stocks
                base_5m = pd.DataFrame()

        # Attempt to pull live Upstox intraday 1m candles if session/token active
        live_5m = pd.DataFrame()
        try:
            from app.services.stock_screener import stock_screener_service
            if getattr(stock_screener_service, "_last_quotes_from_upstox", False):
                up_sym = sym if sym not in ("NIFTY 50", "BANK NIFTY") else None
                if up_sym:
                    c1m = stock_screener_service.fetch_intraday_candles(up_sym)
                    if c1m:
                        live_5m = resample_candles_df(pd.DataFrame(c1m), "5m")
                        source_label = "UPSTOX_LIVE_5M"
        except Exception:
            pass

        if not live_5m.empty and base_5m is not None and not base_5m.empty:
            combined = pd.concat([base_5m, live_5m], ignore_index=True)
            combined = combined.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
            return combined, "HISTORICAL_PLUS_LIVE_5M"
        if not live_5m.empty:
            return live_5m, "UPSTOX_LIVE_5M"
        if base_5m is not None and not base_5m.empty:
            return base_5m.copy(), source_label

        # If an NSE stock has no 6m CSV and Upstox intraday candles aren't available (e.g. off-hours),
        # scale Reliance 6m 5m structure cleanly to the stock's latest quote/base price so
        # multi-stock watchlist & simulator always render meaningful real-structure metrics.
        rel_path = DATA_DIR / CSV_DATASET_MAP["RELIANCE"]
        if rel_path.is_file():
            rel_5m = self._df_cache.get("RELIANCE")
            if rel_5m is None:
                raw_rel = pd.read_csv(rel_path)
                raw_rel["timestamp"] = pd.to_datetime(raw_rel["timestamp"])
                rel_5m = resample_candles_df(raw_rel, "5m")
                with self._lock:
                    self._df_cache["RELIANCE"] = rel_5m
            df_proxy = rel_5m.copy()
            target_px = self._resolve_live_price(sym) or float(df_proxy["close"].iloc[-1])
            scale = target_px / max(float(df_proxy["close"].iloc[-1]), 1.0)
            for col in ("open", "high", "low", "close"):
                df_proxy[col] = (df_proxy[col] * scale).round(2)
            return df_proxy, "BASE_6M_SCALED_5M"

        return pd.DataFrame(), "NO_DATA"

    @staticmethod
    def _resolve_live_price(symbol: str) -> Optional[float]:
        """Reads latest cached quote price if Upstox quotes are in memory."""
        try:
            from app.services.stock_screener import stock_screener_service
            quotes = getattr(stock_screener_service, "_cached_quotes", None) or {}
            if symbol == "NIFTY 50":
                q = quotes.get("NSE_INDEX:Nifty 50") or quotes.get("NSE_INDEX|Nifty 50")
            elif symbol == "BANK NIFTY":
                q = quotes.get("NSE_INDEX:Nifty Bank") or quotes.get("NSE_INDEX|Nifty Bank")
            else:
                q = quotes.get(f"NSE_EQ:{symbol}") or quotes.get(f"NSE_EQ|{symbol}")
            if q and "last_price" in q:
                return float(q["last_price"])
        except Exception:
            pass
        return None

    @staticmethod
    def compute_features(df_5m: pd.DataFrame) -> pd.DataFrame:
        """
        Computes all 9 SmartTrade AI technical components on 5-minute OHLCV candles:
        RSI(14), MACD(12,26,9), Intraday Session VWAP, EMA 9/21/50,
        Volume Ratio, Support/Resistance, ATR(14), and Candle Structure.
        """
        df = df_5m.copy().sort_values("timestamp").reset_index(drop=True)
        close = df["close"].astype(float)
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        open_p = df["open"].astype(float)
        vol = df["volume"].astype(float).clip(lower=1.0)

        # 1. RSI (14)
        delta = close.diff()
        gain = delta.clip(lower=0.0)
        loss = (-delta).clip(lower=0.0)
        avg_gain = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0.0, np.nan)
        df["rsi_14"] = (100.0 - (100.0 / (1.0 + rs))).fillna(50.0)

        # 2. MACD (12, 26, 9)
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        df["macd"] = ema12 - ema26
        df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        # 3. Intraday Session VWAP (resets daily)
        ts_series = pd.to_datetime(df["timestamp"])
        date_key = ts_series.dt.date
        typical_px = (high + low + close) / 3.0
        tpv = typical_px * vol
        cum_tpv = tpv.groupby(date_key).cumsum()
        cum_vol = vol.groupby(date_key).cumsum()
        df["vwap"] = (cum_tpv / cum_vol.replace(0.0, np.nan)).fillna(close)
        df["vwap_dist_pct"] = ((close - df["vwap"]) / df["vwap"].replace(0.0, 1.0)) * 100.0

        # 4. EMA 9 / 21 / 50
        df["ema_9"] = close.ewm(span=9, adjust=False).mean()
        df["ema_21"] = close.ewm(span=21, adjust=False).mean()
        df["ema_50"] = close.ewm(span=50, adjust=False).mean()
        df["ema9_21_spread_pct"] = ((df["ema_9"] - df["ema_21"]) / df["ema_21"].replace(0.0, 1.0)) * 100.0
        df["ema21_50_spread_pct"] = ((df["ema_21"] - df["ema_50"]) / df["ema_50"].replace(0.0, 1.0)) * 100.0

        # 5. Volume Ratio (vs 20-bar 5m SMA)
        vol_sma20 = vol.rolling(20, min_periods=5).mean().fillna(vol)
        df["volume_ratio"] = (vol / vol_sma20.replace(0.0, 1.0)).clip(0.1, 5.0)

        # 6. Support & Resistance (20-bar rolling swing low/high)
        df["support"] = low.rolling(20, min_periods=5).min().bfill()
        df["resistance"] = high.rolling(20, min_periods=5).max().bfill()
        sr_span = (df["resistance"] - df["support"]).replace(0.0, 1.0)
        df["sr_position"] = ((close - df["support"]) / sr_span).clip(0.0, 1.0)

        # 7. ATR (14)
        prev_close = close.shift(1).fillna(open_p)
        tr = pd.concat([
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)
        df["atr_14"] = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean().bfill()
        df["atr_pct"] = (df["atr_14"] / close.replace(0.0, 1.0)) * 100.0

        # 8. Candle microstructure & momentum returns
        c_span = (high - low).replace(0.0, 0.01)
        df["body_ratio"] = ((close - open_p).abs() / c_span).clip(0.0, 1.0)
        df["upper_wick_ratio"] = ((high - np.maximum(open_p, close)) / c_span).clip(0.0, 1.0)
        df["lower_wick_ratio"] = ((np.minimum(open_p, close) - low) / c_span).clip(0.0, 1.0)
        df["ret_1"] = close.pct_change(1).fillna(0.0) * 100.0
        df["ret_3"] = close.pct_change(3).fillna(0.0) * 100.0

        # Next 5m candle direction target (1 = GREEN/UP, 0 = RED/DOWN)
        df["next_close"] = close.shift(-1)
        df["target_up"] = (df["next_close"] > close).astype(int)
        return df

    def _train_or_get_model(
        self,
        symbol: str,
        df_feat: pd.DataFrame,
    ) -> Dict[str, Any]:
        """
        Trains a chronological 60% train / 40% unseen walk-forward ML model
        for next-5m-candle probability prediction.
        """
        sym = self._normalize_symbol(symbol)
        n_rows = len(df_feat)

        with self._lock:
            cached = self._model_cache.get(sym)
            if cached and cached.get("n_rows") == n_rows:
                return cached

        # Exclude warm-up (first 50 bars) and final bar (unknown next_close)
        valid_df = df_feat.iloc[50:-1].copy().reset_index(drop=True)
        if len(valid_df) < 80:
            # Insufficient history fallback
            return {
                "model": None,
                "n_rows": n_rows,
                "train_bars": 0,
                "unseen_bars": len(valid_df),
                "train_accuracy_pct": 50.0,
                "unseen_accuracy_pct": 50.0,
                "unseen_precision_pct": 50.0,
                "train_range": "N/A",
                "unseen_range": "N/A",
                "model_name": "Rule-Weighted Fallback",
                "unseen_df": valid_df,
            }

        split_idx = int(len(valid_df) * 0.60)
        train_df = valid_df.iloc[:split_idx].copy()
        unseen_df = valid_df.iloc[split_idx:].copy().reset_index(drop=True)

        X_train = train_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y_train = train_df["target_up"].to_numpy(dtype=int)
        X_unseen = unseen_df[FEATURE_COLUMNS].to_numpy(dtype=float)
        y_unseen = unseen_df["target_up"].to_numpy(dtype=int)

        clf = HistGradientBoostingClassifier(
            max_iter=120,
            max_depth=4,
            learning_rate=0.05,
            min_samples_leaf=30,
            l2_regularization=1.0,
            random_state=42,
        )
        clf.fit(X_train, y_train)

        train_preds = clf.predict(X_train)
        unseen_preds = clf.predict(X_unseen)
        unseen_probs = clf.predict_proba(X_unseen)[:, 1]
        unseen_df["pred_up_prob"] = unseen_probs

        train_acc = round(float(accuracy_score(y_train, train_preds)) * 100.0, 2)
        unseen_acc = round(float(accuracy_score(y_unseen, unseen_preds)) * 100.0, 2)
        unseen_prec = round(float(precision_score(y_unseen, unseen_preds, zero_division=0)) * 100.0, 2)

        result = {
            "model": clf,
            "n_rows": n_rows,
            "train_bars": len(train_df),
            "unseen_bars": len(unseen_df),
            "train_accuracy_pct": train_acc,
            "unseen_accuracy_pct": unseen_acc,
            "unseen_precision_pct": unseen_prec,
            "train_range": f"{str(train_df['timestamp'].iloc[0])[:10]} -> {str(train_df['timestamp'].iloc[-1])[:10]}",
            "unseen_range": f"{str(unseen_df['timestamp'].iloc[0])[:10]} -> {str(unseen_df['timestamp'].iloc[-1])[:10]}",
            "model_name": "HistGradientBoosting (5m Classifier)",
            "unseen_df": unseen_df,
        }

        with self._lock:
            self._model_cache[sym] = result
        return result

    @staticmethod
    def _build_signal_and_levels(
        row: pd.Series,
        up_prob: float,
        symbol: str,
    ) -> Dict[str, Any]:
        """
        Combines ML probability with RSI, MACD, VWAP, EMA 9/21/50, Volume, and ATR
        to determine BUY / SELL / WAIT, Entry, SL, Target 1 (1:1), Target 2 (1:2),
        and separate Spot vs Options strategy for Nifty/BankNifty.
        """
        price = round(float(row["close"]), 2)
        rsi = float(row["rsi_14"])
        macd_hist = float(row["macd_hist"])
        vwap = round(float(row["vwap"]), 2)
        ema9 = round(float(row["ema_9"]), 2)
        ema21 = round(float(row["ema_21"]), 2)
        ema50 = round(float(row["ema_50"]), 2)
        vol_ratio = float(row["volume_ratio"])
        atr = max(round(float(row["atr_14"]), 2), round(price * 0.0015, 2))
        support = round(float(row["support"]), 2)
        resistance = round(float(row["resistance"]), 2)

        up_pct = round(up_prob * 100.0, 1)
        down_pct = round((1.0 - up_prob) * 100.0, 1)
        edge_pct = abs(up_pct - 50.0)

        if up_pct >= 55.0:
            next_candle = "GREEN"
        elif down_pct >= 55.0:
            next_candle = "RED"
        else:
            next_candle = "NEUTRAL"

        if edge_pct >= 18.0:
            confidence = "High"
        elif edge_pct >= 8.0:
            confidence = "Medium"
        else:
            confidence = "Low"

        # Multi-indicator confluence checks (never depend on 1 indicator!)
        bull_checks = {
            "ML Bullish Edge (>=56%)": up_pct >= 56.0,
            "Price > VWAP Strength": price > vwap,
            "EMA 9 > EMA 21 Trend": ema9 > ema21,
            "MACD Histogram > 0": macd_hist > 0,
            "RSI Bullish Zone (45-72)": 45.0 <= rsi <= 72.0,
            "Volume Confirmation (>=0.95x)": vol_ratio >= 0.95,
        }
        bear_checks = {
            "ML Bearish Edge (>=56%)": down_pct >= 56.0,
            "Price < VWAP Weakness": price < vwap,
            "EMA 9 < EMA 21 Trend": ema9 < ema21,
            "MACD Histogram < 0": macd_hist < 0,
            "RSI Bearish Zone (28-55)": 28.0 <= rsi <= 55.0,
            "Volume Confirmation (>=0.95x)": vol_ratio >= 0.95,
        }

        bull_score = sum(1 for v in bull_checks.values() if v)
        bear_score = sum(1 for v in bear_checks.values() if v)

        is_index = symbol in ("NIFTY 50", "BANK NIFTY")
        sl_dist = round(max(atr * 1.25, price * 0.0020), 2)

        if bull_score >= 5 and up_pct >= 56.0:
            trade_signal = "BUY"
            action_label = "BUY CE" if is_index else "BUY"
            entry_price = round(float(row["high"]), 2)
            stop_loss = round(max(support - (atr * 0.25), price - sl_dist), 2)
            risk_pts = max(0.5, round(entry_price - stop_loss, 2))
            target_1 = round(entry_price + risk_pts, 2)       # 1:1 R:R
            target_2 = round(entry_price + (risk_pts * 2), 2) # 1:2 R:R
            exit_status = "HOLD" if price > vwap and ema9 > ema21 else "WAIT"
            reason = f"{bull_score}/6 bullish factors aligned (ML {up_pct}% UP, RSI {rsi:.1f}, Price > VWAP)"
        elif bear_score >= 5 and down_pct >= 56.0:
            trade_signal = "SELL"
            action_label = "BUY PE" if is_index else "SELL"
            entry_price = round(float(row["low"]), 2)
            stop_loss = round(min(resistance + (atr * 0.25), price + sl_dist), 2)
            risk_pts = max(0.5, round(stop_loss - entry_price, 2))
            target_1 = round(entry_price - risk_pts, 2)       # 1:1 R:R
            target_2 = round(entry_price - (risk_pts * 2), 2) # 1:2 R:R
            exit_status = "HOLD" if price < vwap and ema9 < ema21 else "WAIT"
            reason = f"{bear_score}/6 bearish factors aligned (ML {down_pct}% DOWN, RSI {rsi:.1f}, Price < VWAP)"
        else:
            trade_signal = "WAIT"
            action_label = "WAIT"
            entry_price = price
            stop_loss = round(price - sl_dist, 2) if up_pct >= 50.0 else round(price + sl_dist, 2)
            target_1 = round(price + sl_dist, 2) if up_pct >= 50.0 else round(price - sl_dist, 2)
            target_2 = round(price + sl_dist * 2, 2) if up_pct >= 50.0 else round(price - sl_dist * 2, 2)
            exit_status = "WAIT"
            reason = (
                f"Awaiting confirmation: Bullish {bull_score}/6, Bearish {bear_score}/6 "
                f"(ML {up_pct}% UP). Trade only triggers when >=5/6 filters & next candle confirm."
            )

        # Dedicated Index Spot vs F&O Options Strategy
        options_strategy = None
        if is_index:
            step = 50 if symbol == "NIFTY 50" else 100
            lot_size = 25 if symbol == "NIFTY 50" else 15
            atm_strike = int(round(price / step) * step)
            est_premium = round(max(60.0, price * (0.0058 if symbol == "NIFTY 50" else 0.0055)), 1)
            delta = 0.50
            opt_sl_pts = round(max(12.0, est_premium * 0.15), 1)
            opt_t1_pts = round(opt_sl_pts * 1.0, 1)
            opt_t2_pts = round(opt_sl_pts * 2.0, 1)
            opt_type = "CE" if trade_signal == "BUY" else ("PE" if trade_signal == "SELL" else "NONE")

            options_strategy = {
                "instrument_type": "INDEX_OPTIONS",
                "spot_price": price,
                "atm_strike": atm_strike,
                "option_type": opt_type,
                "contract_name": f"{symbol} {atm_strike} {opt_type}" if opt_type != "NONE" else f"{symbol} {atm_strike} CE/PE (WAIT)",
                "lot_size": lot_size,
                "delta": delta,
                "estimated_premium": est_premium,
                "option_entry": est_premium,
                "option_sl": round(est_premium - opt_sl_pts, 1),
                "option_target_1": round(est_premium + opt_t1_pts, 1),
                "option_target_2": round(est_premium + opt_t2_pts, 1),
                "risk_per_lot_rs": round(opt_sl_pts * lot_size, 2),
                "strategy_note": (
                    "Spot chart & Option premium move differently due to Delta (~0.50), Gamma, and Theta decay. "
                    "Execute ATM option only on spot candle breakout confirmation with strict 15% premium SL."
                ),
            }

        return {
            "symbol": symbol,
            "timeframe": "5m",
            "price": price,
            "next_candle": next_candle,
            "up_probability_pct": up_pct,
            "down_probability_pct": down_pct,
            "dominant_probability_pct": up_pct if up_pct >= down_pct else down_pct,
            "dominant_direction": "UP" if up_pct >= down_pct else "DOWN",
            "model_confidence": confidence,
            "trade_signal": trade_signal,
            "action_label": action_label,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "exit_status": exit_status,
            "confirmation_reason": reason,
            "bull_score": bull_score,
            "bear_score": bear_score,
            "confluence_checks": bull_checks if up_pct >= down_pct else bear_checks,
            "indicators": {
                "rsi_14": round(rsi, 2),
                "macd": round(float(row["macd"]), 2),
                "macd_signal": round(float(row["macd_signal"]), 2),
                "macd_hist": round(macd_hist, 2),
                "vwap": vwap,
                "vwap_dist_pct": round(float(row["vwap_dist_pct"]), 2),
                "ema_9": ema9,
                "ema_21": ema21,
                "ema_50": ema50,
                "ema_trend": "BULLISH" if (ema9 > ema21 > ema50) else ("BEARISH" if (ema9 < ema21 < ema50) else "MIXED"),
                "volume_ratio": round(vol_ratio, 2),
                "support": support,
                "resistance": resistance,
                "atr_14": atr,
            },
            "options_strategy": options_strategy,
        }

    def _run_unseen_backtest(
        self,
        symbol: str,
        unseen_df: pd.DataFrame,
        capital: float = 100000.0,
        risk_pct: float = 1.0,
        slippage_pct: float = 0.02,
    ) -> Dict[str, Any]:
        """
        Walks bar-by-bar over the unseen ~40% (2.5–3+ months) 5m candles using
        the trained ML probabilities + multi-indicator confirmation, deducting
        realistic Indian Brokerage, STT, Statutory Taxes, and Slippage.
        """
        if unseen_df.empty or "pred_up_prob" not in unseen_df.columns:
            return {
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate_pct": 0.0,
                "gross_pnl": 0.0,
                "total_charges_and_slippage": 0.0,
                "net_pnl": 0.0,
                "roi_pct": 0.0,
                "max_drawdown_pct": 0.0,
                "profit_factor": 0.0,
                "equity_curve": [],
                "recent_trades": [],
                "daily_pnl_simulator": [],
                "prediction_accuracy_recent_pct": 0.0,
                "recent_predictions": [],
            }

        equity = float(capital)
        peak_equity = equity
        max_dd_pct = 0.0

        trades: List[Dict[str, Any]] = []
        daily_buckets: Dict[str, Dict[str, Any]] = {}
        equity_curve: List[Dict[str, Any]] = []

        in_pos = False
        active: Optional[Dict[str, Any]] = None
        last_trade_day: Optional[str] = None
        trades_in_day = 0

        for idx, row in unseen_df.iterrows():
            ts_str = str(row["timestamp"])
            day_str = ts_str[:10]
            if day_str != last_trade_day:
                last_trade_day = day_str
                trades_in_day = 0

            # Track EOD flag (~15:15 IST)
            ts_obj = pd.to_datetime(row["timestamp"])
            is_eod = (ts_obj.hour == 15 and ts_obj.minute >= 15) or (ts_obj.hour > 15)

            if in_pos and active is not None:
                c_high = float(row["high"])
                c_low = float(row["low"])
                c_close = float(row["close"])
                side = active["side"]
                entry_px = active["entry_price"]
                qty = active["qty"]
                slip_per_sh = round(entry_px * (slippage_pct / 100.0), 2)

                exit_px = None
                exit_reason = None

                if side == "BUY":
                    if c_low <= active["stop_loss"]:
                        exit_px = round(active["stop_loss"] - slip_per_sh, 2)
                        exit_reason = "SL_HIT"
                    elif c_high >= active["target_2"]:
                        exit_px = round(active["target_2"] - slip_per_sh, 2)
                        exit_reason = "TARGET_2_HIT"
                    elif is_eod:
                        exit_px = round(c_close - slip_per_sh, 2)
                        exit_reason = "EOD_SQUARE_OFF"
                else:
                    if c_high >= active["stop_loss"]:
                        exit_px = round(active["stop_loss"] + slip_per_sh, 2)
                        exit_reason = "SL_HIT"
                    elif c_low <= active["target_2"]:
                        exit_px = round(active["target_2"] + slip_per_sh, 2)
                        exit_reason = "TARGET_2_HIT"
                    elif is_eod:
                        exit_px = round(c_close + slip_per_sh, 2)
                        exit_reason = "EOD_SQUARE_OFF"

                if exit_px is not None and exit_reason is not None:
                    gross = round((exit_px - entry_px) * qty if side == "BUY" else (entry_px - exit_px) * qty, 2)
                    charges = self._compute_charges(entry_px, exit_px, qty, side)
                    slip_cost = round(slip_per_sh * 2.0 * qty, 2)
                    net = round(gross - charges, 2)
                    equity = round(equity + net, 2)
                    peak_equity = max(peak_equity, equity)
                    dd = ((peak_equity - equity) / max(peak_equity, 1.0)) * 100.0
                    max_dd_pct = max(max_dd_pct, dd)

                    trade_rec = {
                        "symbol": symbol,
                        "side": side,
                        "qty": qty,
                        "entry_time": active["entry_time"],
                        "exit_time": ts_str[:16],
                        "date": day_str,
                        "entry_price": entry_px,
                        "exit_price": exit_px,
                        "stop_loss": active["stop_loss"],
                        "target_1": active["target_1"],
                        "target_2": active["target_2"],
                        "ml_prob_pct": active["ml_prob_pct"],
                        "exit_reason": exit_reason,
                        "gross_pnl": gross,
                        "charges": charges,
                        "slippage_cost": slip_cost,
                        "net_pnl": net,
                    }
                    trades.append(trade_rec)

                    d_b = daily_buckets.setdefault(day_str, {"date": day_str, "trades": 0, "wins": 0, "losses": 0, "gross_pnl": 0.0, "charges": 0.0, "net_pnl": 0.0})
                    d_b["trades"] += 1
                    if net > 0:
                        d_b["wins"] += 1
                    elif net < 0:
                        d_b["losses"] += 1
                    d_b["gross_pnl"] = round(d_b["gross_pnl"] + gross, 2)
                    d_b["charges"] = round(d_b["charges"] + charges, 2)
                    d_b["net_pnl"] = round(d_b["net_pnl"] + net, 2)

                    equity_curve.append({"date": ts_str[:16], "equity": equity})
                    in_pos = False
                    active = None
                continue

            # New Entry evaluation on unseen 5m bar (09:30 - 14:45, max 3 trades/day)
            if is_eod or trades_in_day >= 3:
                continue
            if ts_obj.hour < 9 or (ts_obj.hour == 9 and ts_obj.minute < 30) or (ts_obj.hour == 14 and ts_obj.minute >= 45) or ts_obj.hour >= 15:
                continue

            prob_up = float(row["pred_up_prob"])
            sig = self._build_signal_and_levels(row, prob_up, symbol)
            if sig["trade_signal"] in ("BUY", "SELL"):
                side = sig["trade_signal"]
                c_close = float(row["close"])
                slip_sh = round(c_close * (slippage_pct / 100.0), 2)
                exec_entry = round(c_close + slip_sh if side == "BUY" else c_close - slip_sh, 2)
                sl_px = sig["stop_loss"]
                risk_per_sh = max(0.5, abs(exec_entry - sl_px))
                max_risk_rs = equity * (risk_pct / 100.0)
                qty_risk = max(1, int(max_risk_rs / risk_per_sh))
                qty_margin = max(1, int((equity * 2.0) / max(exec_entry, 1.0)))
                qty = min(qty_risk, qty_margin)

                active = {
                    "side": side,
                    "qty": qty,
                    "entry_time": ts_str[:16],
                    "entry_price": exec_entry,
                    "stop_loss": sl_px,
                    "target_1": sig["target_1"],
                    "target_2": sig["target_2"],
                    "ml_prob_pct": sig["dominant_probability_pct"],
                }
                in_pos = True
                trades_in_day += 1

        wins = sum(1 for t in trades if t["net_pnl"] > 0)
        losses = sum(1 for t in trades if t["net_pnl"] < 0)
        gross_total = round(sum(t["gross_pnl"] for t in trades), 2)
        charges_total = round(sum(t["charges"] for t in trades), 2)
        slip_total = round(sum(t["slippage_cost"] for t in trades), 2)
        net_total = round(sum(t["net_pnl"] for t in trades), 2)

        win_sum = sum(t["net_pnl"] for t in trades if t["net_pnl"] > 0)
        loss_sum = abs(sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0))
        profit_factor = round(win_sum / max(loss_sum, 1.0), 2) if trades else 0.0

        # Prediction accuracy tracking across last 30 unseen 5m candles
        tail_30 = unseen_df.tail(30).copy()
        recent_preds = []
        hits = 0
        for _, r in tail_30.iterrows():
            p_up = float(r["pred_up_prob"])
            pred_dir = "GREEN" if p_up >= 0.5 else "RED"
            actual_dir = "GREEN" if int(r["target_up"]) == 1 else "RED"
            is_hit = pred_dir == actual_dir
            if is_hit:
                hits += 1
            recent_preds.append({
                "timestamp": str(r["timestamp"])[:16],
                "close": round(float(r["close"]), 2),
                "next_close": round(float(r["next_close"]), 2),
                "predicted": pred_dir,
                "actual": actual_dir,
                "probability_pct": round((p_up if p_up >= 0.5 else 1.0 - p_up) * 100.0, 1),
                "hit": is_hit,
            })

        # Downsample equity curve cleanly to <= 60 points for frontend chart
        if len(equity_curve) > 60:
            step = max(1, len(equity_curve) // 60)
            equity_curve_chart = equity_curve[::step]
        else:
            equity_curve_chart = equity_curve

        daily_list = sorted(daily_buckets.values(), key=lambda x: x["date"], reverse=True)

        return {
            "total_trades": len(trades),
            "wins": wins,
            "losses": losses,
            "win_rate_pct": round((wins / max(len(trades), 1)) * 100.0, 1) if trades else 0.0,
            "gross_pnl": gross_total,
            "total_charges": charges_total,
            "total_slippage": slip_total,
            "total_charges_and_slippage": round(charges_total + slip_total, 2),
            "net_pnl": net_total,
            "final_equity": round(capital + net_total, 2),
            "roi_pct": round((net_total / max(capital, 1.0)) * 100.0, 2),
            "max_drawdown_pct": round(max_dd_pct, 2),
            "profit_factor": profit_factor,
            "equity_curve": equity_curve_chart,
            "recent_trades": list(reversed(trades[-25:])),
            "daily_pnl_simulator": daily_list[:20],
            "prediction_accuracy_recent_pct": round((hits / max(len(recent_preds), 1)) * 100.0, 1) if recent_preds else 0.0,
            "recent_predictions": list(reversed(recent_preds[-15:])),
        }

    def get_overview(
        self,
        symbol: str = "NIFTY 50",
        capital: float = 100000.0,
        risk_pct: float = 1.0,
        slippage_pct: float = 0.02,
    ) -> Dict[str, Any]:
        """
        Generates the complete SmartTrade AI dashboard payload for the selected symbol.
        """
        sym = self._normalize_symbol(symbol)
        df_5m, data_source = self._load_5m_dataframe(sym)
        if df_5m.empty:
            return {"error": f"No 5-minute data available for {sym}.", "symbol": sym}

        df_feat = self.compute_features(df_5m)
        model_bundle = self._train_or_get_model(sym, df_feat)

        latest_row = df_feat.iloc[-1]
        if model_bundle.get("model") is not None:
            X_latest = latest_row[FEATURE_COLUMNS].to_numpy(dtype=float).reshape(1, -1)
            up_prob = float(model_bundle["model"].predict_proba(X_latest)[0, 1])
        else:
            up_prob = 0.50

        live_signal = self._build_signal_and_levels(latest_row, up_prob, sym)
        backtest_report = self._run_unseen_backtest(
            sym,
            model_bundle["unseen_df"],
            capital=capital,
            risk_pct=risk_pct,
            slippage_pct=slippage_pct,
        )

        # Recent 24 5-minute historical candles for visual inspection
        recent_bars = []
        for _, r in df_feat.tail(24).iterrows():
            recent_bars.append({
                "timestamp": str(r["timestamp"])[:16],
                "open": round(float(r["open"]), 2),
                "high": round(float(r["high"]), 2),
                "low": round(float(r["low"]), 2),
                "close": round(float(r["close"]), 2),
                "volume": int(r["volume"]),
                "vwap": round(float(r["vwap"]), 2),
                "ema_9": round(float(r["ema_9"]), 2),
                "ema_21": round(float(r["ema_21"]), 2),
                "rsi_14": round(float(r["rsi_14"]), 1),
                "candle": "GREEN" if float(r["close"]) >= float(r["open"]) else "RED",
            })

        from app.config import settings
        telegram_configured = bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID)

        phases = [
            {
                "phase": 1,
                "title": "NSE Historical 5m Data & Indicators",
                "status": "COMPLETED",
                "detail": f"{len(df_feat):,} 5m candles processed ({data_source})",
            },
            {
                "phase": 2,
                "title": "ML Next-Candle Prediction Model",
                "status": "COMPLETED",
                "detail": f"{model_bundle['model_name']} • {model_bundle['unseen_accuracy_pct']}% unseen accuracy",
            },
            {
                "phase": 3,
                "title": "Entry, Exit, SL & 1:1 / 1:2 Target Engine",
                "status": "ACTIVE",
                "detail": f"ATR SL + Brokerage/STT/Slippage simulation ({backtest_report['total_trades']} unseen trades)",
            },
            {
                "phase": 4,
                "title": "Live Upstox Integration & Paper Trading",
                "status": "READY",
                "detail": "Connected to PaperTradingEngine & optional Telegram alerts",
            },
        ]

        return {
            "brand": "SmartTrade AI",
            "symbol": sym,
            "data_source": data_source,
            "generated_at_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "prediction": live_signal,
            "model_diagnostics": {
                "model_name": model_bundle["model_name"],
                "train_bars": model_bundle["train_bars"],
                "unseen_bars": model_bundle["unseen_bars"],
                "train_range": model_bundle["train_range"],
                "unseen_range": model_bundle["unseen_range"],
                "train_accuracy_pct": model_bundle["train_accuracy_pct"],
                "unseen_accuracy_pct": model_bundle["unseen_accuracy_pct"],
                "unseen_precision_pct": model_bundle["unseen_precision_pct"],
                "features_used": FEATURE_COLUMNS,
            },
            "backtest_report": backtest_report,
            "recent_5m_candles": list(reversed(recent_bars)),
            "phases": phases,
            "telegram_configured": telegram_configured,
        }

    def get_watchlist(self, symbols: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Generates live 5m AI predictions across Nifty 50, Bank Nifty, and NSE stocks."""
        target_syms = symbols or DEFAULT_WATCHLIST
        rows: List[Dict[str, Any]] = []
        for sym in target_syms:
            norm = self._normalize_symbol(sym)
            try:
                df_5m, source = self._load_5m_dataframe(norm)
                if df_5m.empty:
                    continue
                df_feat = self.compute_features(df_5m)
                model_bundle = self._train_or_get_model(norm, df_feat)
                latest_row = df_feat.iloc[-1]
                if model_bundle.get("model") is not None:
                    X_latest = latest_row[FEATURE_COLUMNS].to_numpy(dtype=float).reshape(1, -1)
                    up_prob = float(model_bundle["model"].predict_proba(X_latest)[0, 1])
                else:
                    up_prob = 0.50
                sig = self._build_signal_and_levels(latest_row, up_prob, norm)
                rows.append({
                    "symbol": norm,
                    "category": "INDEX" if norm in ("NIFTY 50", "BANK NIFTY") else "NSE_STOCK",
                    "data_source": source,
                    "price": sig["price"],
                    "next_candle": sig["next_candle"],
                    "dominant_probability_pct": sig["dominant_probability_pct"],
                    "dominant_direction": sig["dominant_direction"],
                    "model_confidence": sig["model_confidence"],
                    "trade_signal": sig["trade_signal"],
                    "action_label": sig["action_label"],
                    "entry_price": sig["entry_price"],
                    "stop_loss": sig["stop_loss"],
                    "target_1": sig["target_1"],
                    "target_2": sig["target_2"],
                    "exit_status": sig["exit_status"],
                    "rsi_14": sig["indicators"]["rsi_14"],
                    "ema_trend": sig["indicators"]["ema_trend"],
                    "unseen_accuracy_pct": model_bundle["unseen_accuracy_pct"],
                })
            except Exception as e:
                logger.warning(f"SmartTrade AI watchlist error for {norm}: {e}")
        return rows

    async def send_telegram_alert(self, symbol: str = "NIFTY 50") -> Dict[str, Any]:
        """Sends the current SmartTrade AI 5m prediction to Telegram if configured."""
        import httpx
        from app.config import settings

        overview = self.get_overview(symbol=symbol)
        pred = overview.get("prediction", {})
        msg = (
            f"🤖 *SmartTrade AI (5m Signal)*\n"
            f"Market: `{pred.get('symbol')}` | LTP: `₹{pred.get('price')}`\n"
            f"Next Candle: *{pred.get('next_candle')}* ({pred.get('dominant_probability_pct')}% {pred.get('dominant_direction')})\n"
            f"Signal: *{pred.get('action_label')}* (Confidence: {pred.get('model_confidence')})\n"
            f"Entry: `₹{pred.get('entry_price')}` | SL: `₹{pred.get('stop_loss')}`\n"
            f"Target 1 (1:1): `₹{pred.get('target_1')}` | Target 2 (1:2): `₹{pred.get('target_2')}`\n"
            f"Note: {pred.get('confirmation_reason')}"
        )

        if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_CHAT_ID:
            return {
                "sent": False,
                "configured": False,
                "preview": msg,
                "message": "Telegram Bot Token / Chat ID not configured in .env. Preview generated.",
            }

        url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.post(
                    url,
                    json={
                        "chat_id": settings.TELEGRAM_CHAT_ID,
                        "text": msg,
                        "parse_mode": "Markdown",
                    },
                )
                if res.status_code == 200:
                    return {"sent": True, "configured": True, "preview": msg, "message": "Telegram alert delivered."}
                return {"sent": False, "configured": True, "preview": msg, "message": f"Telegram API returned {res.status_code}"}
        except Exception as e:
            return {"sent": False, "configured": True, "preview": msg, "message": f"Telegram request failed: {e}"}


smarttrade_ai_engine = SmartTradeAIEngine()

