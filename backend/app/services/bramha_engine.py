"""
bramha_engine.py
================
Bramha Strategy Engine — NIFTY 100 Triple-Confluence Intraday System:
  1. SuperTrend (10, 3.0) on 5-minute candles (Trend Direction)
  2. Price Near Session VWAP (Institutional Mean-Reversion Sweet Spot)
  3. MACD (12, 26, 9) Crossover (Bottom-to-Top BUY / Top-to-Bottom SELL)

Enters ONLY when all 3 indicators agree on the same signal, and preserves complete
"Where & Why" candle-by-candle indicator proof + 5m chart bars on every signal & trade.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from app.core.logger import logger
from app.services.market_data.resampler import resample_candles_df
from app.services.paper_trading_engine import PaperTradingEngine

IST = timezone(timedelta(hours=5, minutes=30))
DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
STATE_FILE = DATA_DIR / "bramha_state.json"


class BramhaEngine:
    """
    Triple-Confluence NIFTY 100 Engine (SuperTrend + VWAP Zone + MACD Crossover)
    with dedicated automated paper portfolio, day-wise P&L ledger, and visual proof metadata.
    """

    def __init__(self, initial_budget: float = 50000.0, persist: bool = True):
        self._lock = threading.RLock()
        self.persist = persist
        self.wallet_budget = float(initial_budget)
        self.available_balance = float(initial_budget)
        self.margin_locked = 0.0
        self.auto_trading_enabled = True
        self.chop_guard_enabled = True
        self.mtf_15m_enabled = True
        self.last_scan_time: Optional[datetime] = None
        self._cached_scan: Optional[Dict[str, Any]] = None
        self._cached_scan_at: Optional[datetime] = None

        self.open_positions: List[Dict[str, Any]] = []
        self.closed_trades: List[Dict[str, Any]] = []

        if self.persist:
            self._load_state()

    def _load_state(self):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if STATE_FILE.is_file():
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.wallet_budget = float(data.get("wallet_budget", self.wallet_budget))
                    self.auto_trading_enabled = bool(data.get("auto_trading_enabled", True))
                    self.chop_guard_enabled = bool(data.get("chop_guard_enabled", True))
                    self.mtf_15m_enabled = bool(data.get("mtf_15m_enabled", True))
                    self.open_positions = data.get("open_positions", [])
                    self.closed_trades = data.get("closed_trades", [])
        except Exception as e:
            logger.warning(f"Could not load Bramha state: {e}")
        self._recalculate_margins()

    def _save_state(self):
        if not self.persist or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            payload = {
                "wallet_budget": self.wallet_budget,
                "available_balance": self.available_balance,
                "margin_locked": self.margin_locked,
                "auto_trading_enabled": self.auto_trading_enabled,
                "chop_guard_enabled": self.chop_guard_enabled,
                "mtf_15m_enabled": self.mtf_15m_enabled,
                "open_positions": self.open_positions,
                "closed_trades": self.closed_trades[-300:],
                "last_updated": datetime.now(timezone.utc).isoformat(),
            }
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
        except Exception as e:
            logger.warning(f"Could not save Bramha state: {e}")

    def _recalculate_margins(self, current_time: Optional[datetime] = None):
        now = current_time if current_time is not None else datetime.now(IST)
        today_str = now.strftime("%Y-%m-%d")
        realized_today = round(
            sum(t.get("net_pnl", 0.0) for t in self.closed_trades if t.get("date") == today_str), 2
        )
        locked = round(sum(float(p.get("margin_required", 0.0)) for p in self.open_positions), 2)
        self.margin_locked = locked
        self.available_balance = round(max(0.0, self.wallet_budget + realized_today - locked), 2)

    @staticmethod
    def compute_bramha_indicators(
        df_5m: pd.DataFrame,
        st_period: int = 10,
        st_multiplier: float = 3.0,
    ) -> pd.DataFrame:
        """
        Computes SuperTrend(10,3), Session VWAP, MACD(12,26,9), ATR(10), and RVOL
        on 5-minute OHLCV candles without NaNs.
        """
        df = df_5m.copy().sort_values("timestamp").reset_index(drop=True)
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        close = df["close"].astype(float)
        open_p = df["open"].astype(float)
        vol = df["volume"].astype(float).clip(lower=1.0)

        # 1. ATR(10)
        prev_close = close.shift(1).fillna(open_p)
        tr = pd.concat(
            [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
            axis=1,
        ).max(axis=1)
        atr = tr.ewm(alpha=1.0 / max(st_period, 1), min_periods=1, adjust=False).mean().bfill().fillna(1.0)
        df["atr"] = atr

        # 2. SuperTrend (10, 3.0)
        hl2 = (high + low) / 2.0
        basic_ub = hl2 + (st_multiplier * atr)
        basic_lb = hl2 - (st_multiplier * atr)

        n = len(df)
        c_arr = close.to_numpy(dtype=float)
        bu_arr = basic_ub.to_numpy(dtype=float)
        bl_arr = basic_lb.to_numpy(dtype=float)
        hl2_arr = hl2.to_numpy(dtype=float)

        fub = np.zeros(n, dtype=float)
        flb = np.zeros(n, dtype=float)
        st_val = np.zeros(n, dtype=float)
        st_dir = np.ones(n, dtype=int)

        if n > 0:
            fub[0] = bu_arr[0]
            flb[0] = bl_arr[0]
            st_dir[0] = 1 if c_arr[0] >= hl2_arr[0] else -1
            st_val[0] = flb[0] if st_dir[0] == 1 else fub[0]

        for i in range(1, n):
            fub[i] = bu_arr[i] if (bu_arr[i] < fub[i - 1] or c_arr[i - 1] > fub[i - 1]) else fub[i - 1]
            flb[i] = bl_arr[i] if (bl_arr[i] > flb[i - 1] or c_arr[i - 1] < flb[i - 1]) else flb[i - 1]

            if st_dir[i - 1] == 1:
                if c_arr[i] < flb[i]:
                    st_dir[i] = -1
                    st_val[i] = fub[i]
                else:
                    st_dir[i] = 1
                    st_val[i] = flb[i]
            else:
                if c_arr[i] > fub[i]:
                    st_dir[i] = 1
                    st_val[i] = flb[i]
                else:
                    st_dir[i] = -1
                    st_val[i] = fub[i]

        df["supertrend"] = st_val
        df["st_dir"] = st_dir

        # 3. Intraday Session VWAP
        ts_series = pd.to_datetime(df["timestamp"])
        date_key = ts_series.dt.date
        typical = (high + low + close) / 3.0
        tpv = typical * vol
        cum_tpv = tpv.groupby(date_key).cumsum()
        cum_vol = vol.groupby(date_key).cumsum()
        df["vwap"] = (cum_tpv / cum_vol.replace(0.0, np.nan)).fillna(close)
        df["vwap_dist_pct"] = ((close - df["vwap"]) / df["vwap"].replace(0.0, 1.0)) * 100.0
        df["vwap_dist_atr"] = (close - df["vwap"]).abs() / atr.replace(0.0, 1.0)

        # 4. MACD (12, 26, 9)
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        df["macd"] = ema12 - ema26
        df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        # 5. Relative Volume vs 20-bar 5m average + Pullback RVOL vs recent 8-bar median (immune to 9:15 opening spike)
        vol_sma = vol.rolling(20, min_periods=1).mean().fillna(vol)
        df["rvol"] = (vol / vol_sma.replace(0.0, 1.0)).clip(0.1, 6.0)
        vol_med8 = vol.rolling(8, min_periods=1).median().fillna(vol)
        df["pullback_rvol"] = (vol / vol_med8.replace(0.0, 1.0)).clip(0.1, 6.0)
        candle_span = (high - low).replace(0.0, 0.01)
        df["body_ratio"] = ((close - open_p).abs() / candle_span).clip(0.0, 1.0)

        return df

    @staticmethod
    def _normalize_ts_df(df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty:
            return pd.DataFrame()
        out = df.copy()
        ts = pd.to_datetime(out["timestamp"])
        if ts.dt.tz is None:
            ts = ts.dt.tz_localize(IST)
        else:
            ts = ts.dt.tz_convert(IST)
        out["timestamp"] = ts
        return out

    @staticmethod
    def fetch_multi_day_5m_df(symbol: str) -> pd.DataFrame:
        """
        Combines past ~10 trading days of 5m historical candles + today's live 1m->5m candles
        so ATR(10), SuperTrend(10,3), and MACD(12,26,9) match TradingView / broker charts cleanly
        while Session VWAP resets daily at 09:15 IST.
        """
        from app.services.stock_screener import stock_screener_service

        hist_list = stock_screener_service.fetch_historical_5m_candles(symbol)
        c1m_list = stock_screener_service.fetch_intraday_candles(symbol)

        hist_df = BramhaEngine._normalize_ts_df(pd.DataFrame(hist_list)) if hist_list else pd.DataFrame()
        live_df = (
            BramhaEngine._normalize_ts_df(resample_candles_df(pd.DataFrame(c1m_list), "5m"))
            if c1m_list else pd.DataFrame()
        )

        frames = [f for f in (hist_df, live_df) if not f.empty]
        if not frames:
            return pd.DataFrame()
        combined = pd.concat(frames, ignore_index=True)
        combined = combined.drop_duplicates(subset=["timestamp"], keep="last").sort_values("timestamp").reset_index(drop=True)
        return combined

    @staticmethod
    def _format_bar_time(ts_val: Any) -> str:
        ts = pd.to_datetime(ts_val)
        if ts.tzinfo is not None:
            ts = ts.tz_convert(IST)
        return ts.strftime("%H:%M")

    @staticmethod
    def evaluate_15m_trend(df_5m: pd.DataFrame) -> Dict[str, Any]:
        """
        Resamples 5m OHLCV candles into 15m bars and evaluates higher-timeframe SuperTrend(10,3)
        to prevent taking 5m trades counter to the 15m institutional trend.
        """
        if df_5m is None or df_5m.empty:
            return {"available": False, "trend": "NEUTRAL", "supertrend_15m": None, "bars_15m": 0, "detail": "No 15m bars"}

        norm_df = BramhaEngine._normalize_ts_df(df_5m)
        df_15m = resample_candles_df(norm_df, "15m")
        if df_15m.empty or len(df_15m) < 4:
            return {
                "available": False,
                "trend": "NEUTRAL",
                "supertrend_15m": None,
                "bars_15m": len(df_15m),
                "detail": f"Warming 15m trend ({len(df_15m)}/4 15m bars)",
            }

        ind_15m = BramhaEngine.compute_bramha_indicators(df_15m)
        last = ind_15m.iloc[-1]
        st_dir = int(last["st_dir"])
        st_val = round(float(last["supertrend"]), 2)
        c_val = round(float(last["close"]), 2)
        trend = "BULLISH" if st_dir == 1 else "BEARISH"
        return {
            "available": True,
            "trend": trend,
            "supertrend_15m": st_val,
            "close_15m": c_val,
            "bars_15m": len(ind_15m),
            "detail": f"15m SuperTrend ₹{st_val} ({trend} • {len(ind_15m)} bars)",
        }

    @staticmethod
    def check_mtf_15m_guard(
        signal: str,
        df_5m: pd.DataFrame,
        mtf_15m_enabled: bool = True,
    ) -> Tuple[Dict[str, Any], Optional[str]]:
        """Shared Multi-Timeframe (15m trend + 5m entry) validator for Bramha and Fibonacci."""
        mtf = BramhaEngine.evaluate_15m_trend(df_5m)
        if mtf_15m_enabled and mtf["available"] and signal in ("BUY", "SELL"):
            if signal == "BUY" and mtf["trend"] != "BULLISH":
                return mtf, f"15m MTF Filter: 15m Trend is {mtf['trend']} (ST ₹{mtf['supertrend_15m']}) — No 5m BUY"
            if signal == "SELL" and mtf["trend"] != "BEARISH":
                return mtf, f"15m MTF Filter: 15m Trend is {mtf['trend']} (ST ₹{mtf['supertrend_15m']}) — No 5m SELL"
        return mtf, None

    @staticmethod
    def evaluate_symbol_5m(
        symbol: str,
        df_5m: pd.DataFrame,
        sector: str = "NSE Equity",
        nifty_trend: str = "NEUTRAL",
        chop_guard_enabled: bool = True,
        current_time: Optional[datetime] = None,
        mtf_15m_enabled: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """
        Evaluates one NIFTY 100 stock for Triple-Confluence:
          1. SuperTrend (BULLISH / BEARISH)
          2. Price Near VWAP (-0.05%..+0.45% for BUY, -0.45%..+0.05% for SELL)
          3. MACD Crossover (Cross UP for BUY, Cross DOWN for SELL within last 1 bar)
        Returns complete telemetry including indicator proof and chart bars.
        """
        if df_5m is None or len(df_5m) < 4:
            return None

        df_ind = BramhaEngine.compute_bramha_indicators(df_5m)
        latest = df_ind.iloc[-1]
        prev = df_ind.iloc[-2]

        price = round(float(latest["close"]), 2)
        vwap = round(float(latest["vwap"]), 2)
        atr = round(float(latest["atr"]), 2)
        supertrend = round(float(latest["supertrend"]), 2)
        st_dir = int(latest["st_dir"])
        vwap_dist_pct = round(float(latest["vwap_dist_pct"]), 3)
        vwap_dist_atr = round(float(latest["vwap_dist_atr"]), 2)
        rvol = round(float(latest["rvol"]), 2)
        pullback_rvol = round(float(latest["pullback_rvol"]), 2)
        body_ratio = round(float(latest["body_ratio"]), 2)

        curr_macd = round(float(latest["macd"]), 4)
        curr_sig = round(float(latest["macd_signal"]), 4)
        curr_hist = round(float(latest["macd_hist"]), 4)
        prev_macd = round(float(prev["macd"]), 4)
        prev_sig = round(float(prev["macd_signal"]), 4)

        # Find most recent MACD crossover bar index (current bar = 0 bars ago, prev bar = 1 bar ago)
        macd_vals = df_ind["macd"].to_numpy(dtype=float)
        sig_vals = df_ind["macd_signal"].to_numpy(dtype=float)
        cross_idx: Optional[int] = None
        cross_type: str = "NONE"
        bars_since_cross: int = 999

        for idx in range(len(df_ind) - 1, 0, -1):
            pm, ps = macd_vals[idx - 1], sig_vals[idx - 1]
            cm, cs = macd_vals[idx], sig_vals[idx]
            if pm <= ps and cm > cs:
                cross_idx = idx
                cross_type = "CROSS_UP"
                bars_since_cross = (len(df_ind) - 1) - idx
                break
            if pm >= ps and cm < cs:
                cross_idx = idx
                cross_type = "CROSS_DOWN"
                bars_since_cross = (len(df_ind) - 1) - idx
                break

        # Also keep cross valid for 0 or 1 bar ago if MACD still holds that side
        macd_buy = (cross_type == "CROSS_UP" and bars_since_cross <= 1 and curr_macd > curr_sig)
        macd_sell = (cross_type == "CROSS_DOWN" and bars_since_cross <= 1 and curr_macd < curr_sig)

        # Condition 1: SuperTrend direction
        st_buy = st_dir == 1
        st_sell = st_dir == -1

        # Condition 2: Price near Session VWAP (tight institutional pullback zone: within ±0.45% of VWAP)
        vwap_buy = (-0.10 <= vwap_dist_pct <= 0.45) and (vwap_dist_atr <= 1.25 or abs(vwap_dist_pct) <= 0.40)
        vwap_sell = (-0.45 <= vwap_dist_pct <= 0.10) and (vwap_dist_atr <= 1.25 or abs(vwap_dist_pct) <= 0.40)

        buy_score = int(st_buy) + int(vwap_buy) + int(macd_buy)
        sell_score = int(st_sell) + int(vwap_sell) + int(macd_sell)

        if buy_score >= sell_score:
            dominant_side = "BUY"
            confluence_score = buy_score
        else:
            dominant_side = "SELL"
            confluence_score = sell_score

        confirmed_signal = "NO_TRADE"
        if buy_score == 3:
            confirmed_signal = "BUY"
        elif sell_score == 3:
            confirmed_signal = "SELL"

        trigger_idx = cross_idx if (cross_idx is not None and bars_since_cross <= 1) else (len(df_ind) - 1)
        trigger_row = df_ind.iloc[trigger_idx]
        pre_trigger_row = df_ind.iloc[max(0, trigger_idx - 1)]
        trigger_time_str = BramhaEngine._format_bar_time(trigger_row["timestamp"])
        latest_time_str = BramhaEngine._format_bar_time(latest["timestamp"])

        # Stop-loss anchored safely near SuperTrend (clamped between 0.40% and 1.00% of price)
        side_for_levels = confirmed_signal if confirmed_signal in ("BUY", "SELL") else dominant_side
        if side_for_levels == "BUY":
            raw_sl_dist = max(price * 0.0040, abs(price - supertrend) + (atr * 0.20))
            sl_dist = min(raw_sl_dist, price * 0.010)
            stop_loss = round(price - sl_dist, 2)
            target_1 = round(price + max(sl_dist, price * 0.0055), 2)
            target_2 = round(price + (sl_dist * 2.0), 2)
        else:
            raw_sl_dist = max(price * 0.0040, abs(supertrend - price) + (atr * 0.20))
            sl_dist = min(raw_sl_dist, price * 0.010)
            stop_loss = round(price + sl_dist, 2)
            target_1 = round(price - max(sl_dist, price * 0.0055), 2)
            target_2 = round(price - (sl_dist * 2.0), 2)

        # Optional Chop Guard diagnostics (NIFTY alignment + Pullback-aware volume & candle body + lunch chop)
        t_pb_rvol = round(float(trigger_row["pullback_rvol"]), 2)
        t_body_ratio = round(float(trigger_row["body_ratio"]), 2)
        t_close = float(trigger_row["close"])
        t_open = float(trigger_row["open"])
        guard_blocked_reason: Optional[str] = None
        if confirmed_signal in ("BUY", "SELL") and chop_guard_enabled:
            dt_now = current_time if current_time is not None else datetime.now(IST)
            mins = dt_now.hour * 60 + dt_now.minute
            is_lunch = (11 * 60 + 30) <= mins < (13 * 60 + 15)
            wrong_dir_candle = (confirmed_signal == "BUY" and t_close <= t_open) or (confirmed_signal == "SELL" and t_close >= t_open)
            if is_lunch:
                guard_blocked_reason = "Chop Guard: Midday Chop Hours (11:30-13:15 IST)"
            elif t_pb_rvol < 0.75:
                guard_blocked_reason = f"Chop Guard: Dry Pullback Volume ({t_pb_rvol}x < 0.75x 8-bar median)"
            elif t_body_ratio < 0.30 or wrong_dir_candle:
                guard_blocked_reason = f"Chop Guard: Weak / Indecisive Trigger Candle (Body {int(t_body_ratio * 100)}%)"
            elif nifty_trend == "BEARISH" and confirmed_signal == "BUY":
                guard_blocked_reason = "Chop Guard: Counter-trend BUY vs Bearish NIFTY"
            elif nifty_trend == "BULLISH" and confirmed_signal == "SELL":
                guard_blocked_reason = "Chop Guard: Counter-trend SELL vs Bullish NIFTY"

        mtf_info, mtf_block = BramhaEngine.check_mtf_15m_guard(confirmed_signal, df_5m, mtf_15m_enabled)
        if not guard_blocked_reason and mtf_block:
            guard_blocked_reason = mtf_block

        # Find how many bars ago SuperTrend flipped to current trend
        st_flip_bars_ago = 0
        for idx in range(len(df_ind) - 1, 0, -1):
            if int(df_ind.iloc[idx - 1]["st_dir"]) != st_dir:
                st_flip_bars_ago = (len(df_ind) - 1) - idx
                break

        # Build explicit "Where & Why" visual proof object
        entry_proof = {
            "trigger_candle_time": trigger_time_str,
            "latest_candle_time": latest_time_str,
            "trigger_candle_price": round(float(trigger_row["close"]), 2),
            "bars_since_crossover": bars_since_cross if cross_idx is not None else None,
            "crossover_freshness": (
                "LIVE CANDLE CROSSOVER" if bars_since_cross == 0
                else (f"CONFIRMED {bars_since_cross} BAR AGO ({trigger_time_str})" if bars_since_cross <= 1 else "NO FRESH CROSS")
            ),
            "supertrend": {
                "passed": st_buy if side_for_levels == "BUY" else st_sell,
                "direction": "BULLISH (GREEN)" if st_dir == 1 else "BEARISH (RED)",
                "value": supertrend,
                "distance_pct": round(((price - supertrend) / max(supertrend, 1.0)) * 100.0, 2),
                "flipped_bars_ago": st_flip_bars_ago,
                "detail": (
                    f"Close ₹{price} {'>' if st_dir == 1 else '<'} SuperTrend(10,3) ₹{supertrend} "
                    f"({'BULLISH' if st_dir == 1 else 'BEARISH'}, active {st_flip_bars_ago + 1} bars)"
                ),
            },
            "vwap": {
                "passed": vwap_buy if side_for_levels == "BUY" else vwap_sell,
                "value": vwap,
                "distance_pct": vwap_dist_pct,
                "distance_atr": vwap_dist_atr,
                "detail": (
                    f"Price ₹{price} vs Session VWAP ₹{vwap} ({vwap_dist_pct:+}% | {vwap_dist_atr}x ATR — "
                    f"{'Inside Sweet-Spot <=0.45%' if (vwap_buy if side_for_levels == 'BUY' else vwap_sell) else 'Outside VWAP Near Zone'})"
                ),
            },
            "macd": {
                "passed": macd_buy if side_for_levels == "BUY" else macd_sell,
                "prev_macd": round(float(pre_trigger_row["macd"]), 4),
                "prev_signal": round(float(pre_trigger_row["macd_signal"]), 4),
                "curr_macd": curr_macd,
                "curr_signal": curr_sig,
                "histogram": curr_hist,
                "cross_type": cross_type,
                "detail": (
                    f"Bar {BramhaEngine._format_bar_time(pre_trigger_row['timestamp'])} MACD {round(float(pre_trigger_row['macd']), 3)} "
                    f"vs Sig {round(float(pre_trigger_row['macd_signal']), 3)} → "
                    f"Bar {trigger_time_str} MACD {round(float(trigger_row['macd']), 3)} vs Sig {round(float(trigger_row['macd_signal']), 3)} "
                    f"({cross_type})"
                ),
            },
        }

        # Tail 32 bars of 5m candles + indicators for interactive chart inspection
        tail_df = df_ind.tail(32)
        chart_bars = []
        for idx_row, r in tail_df.iterrows():
            bar_t = BramhaEngine._format_bar_time(r["timestamp"])
            is_trig = (idx_row == trigger_idx) and (confirmed_signal in ("BUY", "SELL"))
            chart_bars.append({
                "time": bar_t,
                "open": round(float(r["open"]), 2),
                "high": round(float(r["high"]), 2),
                "low": round(float(r["low"]), 2),
                "close": round(float(r["close"]), 2),
                "volume": int(float(r["volume"])),
                "vwap": round(float(r["vwap"]), 2),
                "supertrend": round(float(r["supertrend"]), 2),
                "st_dir": int(r["st_dir"]),
                "macd": round(float(r["macd"]), 4),
                "macd_signal": round(float(r["macd_signal"]), 4),
                "macd_hist": round(float(r["macd_hist"]), 4),
                "is_trigger": is_trig,
                "trigger_side": confirmed_signal if is_trig else None,
            })

        return {
            "symbol": symbol,
            "sector": sector,
            "price": price,
            "vwap": vwap,
            "supertrend": supertrend,
            "st_dir": st_dir,
            "vwap_dist_pct": vwap_dist_pct,
            "vwap_dist_atr": vwap_dist_atr,
            "macd": curr_macd,
            "macd_signal": curr_sig,
            "macd_hist": curr_hist,
            "prev_macd": prev_macd,
            "prev_signal": prev_sig,
            "cross_type": cross_type,
            "rvol": rvol,
            "pullback_rvol": pullback_rvol,
            "trigger_pullback_rvol": t_pb_rvol,
            "trigger_body_ratio": t_body_ratio,
            "is_multiday_warmed": len(df_ind) >= 50,
            "mtf_15m": mtf_info,
            "atr": atr,
            "confluence_score": confluence_score,
            "dominant_side": dominant_side,
            "signal": confirmed_signal,
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "guard_blocked_reason": guard_blocked_reason,
            "entry_proof": entry_proof,
            "chart_bars": chart_bars,
            "candle_count": len(df_ind),
        }

    def scan_nifty100(
        self,
        candles_by_symbol: Optional[Dict[str, pd.DataFrame]] = None,
        current_time: Optional[datetime] = None,
        bypass_session_guard: bool = False,
        force_refresh: bool = False,
        live_quotes_override: Optional[Dict[str, Any]] = None,
        nifty_trend_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Scans NIFTY 100 universe for Bramha Triple-Confluence setups.
        Uses live Upstox 1m->5m intraday candles in production (or injected DataFrames in tests),
        evaluates open paper positions on latest prices, and auto-enters confirmed 3/3 setups.
        """
        from app.services.stock_screener import stock_screener_service

        now_ist = current_time if current_time is not None else datetime.now(IST)

        # Short 20s cache for live scans so 15s dashboard polling never hammers Upstox
        if (
            candles_by_symbol is None
            and not force_refresh
            and self._cached_scan is not None
            and self._cached_scan_at is not None
            and (datetime.now(timezone.utc) - self._cached_scan_at).total_seconds() < 20.0
        ):
            cached = dict(self._cached_scan)
            cached["summary"] = self.get_summary(now_ist)
            cached["daywise_pnl"] = self.get_daywise_pnl(now_ist)
            return cached

        universe_meta = {s["symbol"]: s.get("sector", "NSE Equity") for s in stock_screener_service.STOCKS_UNIVERSE}
        nifty_trend = nifty_trend_override or "NEUTRAL"
        live_quotes: Dict[str, Any] = dict(live_quotes_override) if live_quotes_override else {}

        if candles_by_symbol is None:
            # Refresh live Upstox batch quotes & broad market trend only when not passed by background screener
            if live_quotes_override is None:
                try:
                    screener_res = stock_screener_service.run_screener(mode="INTRADAY_STOCKS")
                    nifty_trend = screener_res.get("nifty_status", {}).get("trend", "NEUTRAL")
                    live_quotes = getattr(stock_screener_service, "_cached_quotes", None) or {}
                except Exception as e:
                    logger.warning(f"Bramha screener batch quote warning: {e}")

            # Pre-select active/near-VWAP NIFTY 100 candidates + open position symbols for concurrent 5m candle fetch
            open_syms = {p["symbol"] for p in self.open_positions}
            candidates: List[str] = list(open_syms)

            for sym in universe_meta:
                if sym in open_syms:
                    continue
                q = live_quotes.get(f"NSE_EQ:{sym}") or live_quotes.get(f"NSE_EQ|{sym}")
                if q and "last_price" in q:
                    ltp = float(q["last_price"])
                    avg_px = float(q.get("average_price") or 0.0)
                    if avg_px > 0:
                        dist_pct = abs((ltp - avg_px) / avg_px) * 100.0
                        if dist_pct <= 0.75:
                            candidates.append(sym)
                    else:
                        candidates.append(sym)

            if not candidates and getattr(stock_screener_service, "_last_quotes_from_upstox", False):
                candidates = list(universe_meta.keys())[:40]
            candidates = candidates[:45]

            fetched_dfs: Dict[str, pd.DataFrame] = {}
            if candidates and getattr(stock_screener_service, "_last_quotes_from_upstox", False):
                def _load_one(s: str) -> Tuple[str, pd.DataFrame]:
                    try:
                        return s, self.fetch_multi_day_5m_df(s)
                    except Exception:
                        pass
                    return s, pd.DataFrame()

                with ThreadPoolExecutor(max_workers=10) as pool:
                    futures = [pool.submit(_load_one, s) for s in candidates]
                    for fut in as_completed(futures):
                        s, df_res = fut.result()
                        if not df_res.empty:
                            fetched_dfs[s] = df_res
        else:
            fetched_dfs = candles_by_symbol
            # Populate live_quotes dict from latest bars for open-position MTM updates
            for sym, df in fetched_dfs.items():
                if df is not None and not df.empty:
                    last_r = df.iloc[-1]
                    live_quotes[f"NSE_EQ:{sym}"] = {
                        "last_price": float(last_r["close"]),
                        "ohlc": {
                            "open": float(last_r["open"]),
                            "high": float(last_r["high"]),
                            "low": float(last_r["low"]),
                            "close": float(last_r["close"]),
                        },
                    }

        evaluated: List[Dict[str, Any]] = []
        for sym, df_5m in fetched_dfs.items():
            res = self.evaluate_symbol_5m(
                symbol=sym,
                df_5m=df_5m,
                sector=universe_meta.get(sym, "NSE Equity"),
                nifty_trend=nifty_trend,
                chop_guard_enabled=self.chop_guard_enabled,
                current_time=now_ist,
                mtf_15m_enabled=self.mtf_15m_enabled,
            )
            if res:
                evaluated.append(res)

        confirmed_signals = [r for r in evaluated if r["signal"] in ("BUY", "SELL")]
        confirmed_signals.sort(key=lambda r: (0 if r["guard_blocked_reason"] is None else 1, -r["rvol"]))
        forming_radar = [r for r in evaluated if r["confluence_score"] == 2 and r["signal"] == "NO_TRADE"]
        forming_radar.sort(key=lambda r: -r["rvol"])

        # Update open positions MTM/trailing exits & auto-enter eligible 3/3 confirmed signals
        self._process_positions_and_entries(
            live_quotes=live_quotes,
            eval_map={r["symbol"]: r for r in evaluated},
            confirmed_signals=confirmed_signals,
            now_ist=now_ist,
            bypass_session_guard=bypass_session_guard,
        )

        self.last_scan_time = now_ist
        payload = {
            "strategy_name": "Bramha Triple-Confluence (SuperTrend + VWAP + MACD)",
            "universe_count": len(universe_meta),
            "candles_analyzed_count": len(evaluated),
            "nifty_trend": nifty_trend,
            "confirmed_count": len(confirmed_signals),
            "confirmed_signals": confirmed_signals,
            "forming_radar_count": len(forming_radar),
            "forming_radar": forming_radar[:15],
            "summary": self.get_summary(now_ist),
            "daywise_pnl": self.get_daywise_pnl(now_ist),
            "last_scan_ist": now_ist.strftime("%H:%M:%S IST"),
        }

        if candles_by_symbol is None:
            self._cached_scan = payload
            self._cached_scan_at = datetime.now(timezone.utc)

        return payload

    def _process_positions_and_entries(
        self,
        live_quotes: Dict[str, Any],
        eval_map: Dict[str, Dict[str, Any]],
        confirmed_signals: List[Dict[str, Any]],
        now_ist: datetime,
        bypass_session_guard: bool = False,
    ) -> None:
        is_square_off = (now_ist.hour > 15) or (now_ist.hour == 15 and now_ist.minute >= 15)
        to_close: List[Tuple[str, str, float]] = []

        with self._lock:
            for pos in self.open_positions:
                sym = pos["symbol"]
                ev = eval_map.get(sym)
                q = live_quotes.get(f"NSE_EQ:{sym}") or live_quotes.get(f"NSE_EQ|{sym}")
                current_price: Optional[float] = None
                if ev:
                    current_price = float(ev["price"])
                elif q and "last_price" in q:
                    current_price = float(q["last_price"])

                if current_price is None:
                    if is_square_off:
                        to_close.append((pos["position_id"], "INTRADAY_SQUARE_OFF", float(pos.get("current_price", pos["entry_price"]))))
                    continue

                pos["current_price"] = round(current_price, 2)
                pos["last_updated"] = now_ist.isoformat()
                if ev:
                    pos["latest_indicators"] = {
                        "supertrend": ev["supertrend"],
                        "st_dir": ev["st_dir"],
                        "vwap": ev["vwap"],
                        "macd": ev["macd"],
                        "macd_signal": ev["macd_signal"],
                    }

                entry = float(pos["entry_price"])
                side = pos["side"]
                qty = int(pos["quantity"])
                target = float(pos["target_price"])

                pos["unrealized_pnl"] = round((current_price - entry) * qty if side == "BUY" else (entry - current_price) * qty, 2)
                pos["pnl_pct"] = round((((current_price - entry) if side == "BUY" else (entry - current_price)) / max(entry, 0.01)) * 100.0, 2)

                est_charges = PaperTradingEngine._estimate_round_trip_charges(entry, entry, qty, side)
                friction = max(0.05, round((est_charges / max(qty, 1)) + 0.05, 2))
                be_sl = round(entry + friction if side == "BUY" else entry - friction, 2)

                PaperTradingEngine._update_trailing_and_partial(
                    pos=pos,
                    sym=sym,
                    side=side,
                    current_price=current_price,
                    entry=entry,
                    target=target,
                    be_sl=be_sl,
                    friction=friction,
                )

                # Exit priority
                if is_square_off:
                    to_close.append((pos["position_id"], "INTRADAY_SQUARE_OFF", current_price))
                elif (side == "BUY" and current_price >= target) or (side == "SELL" and current_price <= target):
                    to_close.append((pos["position_id"], "TARGET_HIT", current_price))
                elif (side == "BUY" and current_price <= pos["stop_loss"]) or (side == "SELL" and current_price >= pos["stop_loss"]):
                    stage = pos.get("trailing_stage", "INITIAL")
                    reason = "TRAILING_SL_HIT" if stage == "PROFIT_LOCK" else ("BREAKEVEN_EXIT" if stage == "BREAKEVEN" else "STOP_LOSS_HIT")
                    to_close.append((pos["position_id"], reason, current_price))

            closed_ids = set()
            for pos_id, reason, exit_px in to_close:
                if pos_id not in closed_ids:
                    self.close_position(pos_id, reason=reason, exit_price=exit_px, current_time=now_ist)
                    closed_ids.add(pos_id)

            # Evaluate new automated Bramha entries
            if self.auto_trading_enabled and not is_square_off and confirmed_signals:
                if not bypass_session_guard:
                    allowed, _ = PaperTradingEngine.is_entry_window_active(now_ist)
                    if not allowed:
                        self._recalculate_margins(now_ist)
                        return

                today_str = now_ist.strftime("%Y-%m-%d")
                today_trades = [t for t in self.closed_trades if t.get("date") == today_str]
                if len(today_trades) >= 4:
                    self._recalculate_margins(now_ist)
                    return

                today_realized = sum(t.get("net_pnl", 0.0) for t in today_trades)
                if today_realized <= -(self.wallet_budget * 0.03):
                    self._recalculate_margins(now_ist)
                    return

                max_active = 2 if self.wallet_budget <= 50000.0 else 3
                open_syms = {p["symbol"] for p in self.open_positions}

                for sig_item in confirmed_signals:
                    if len(self.open_positions) >= max_active:
                        break
                    if sig_item.get("guard_blocked_reason"):
                        continue

                    sym = sig_item["symbol"]
                    if sym in open_syms:
                        continue

                    # 1-SL lock per symbol per day
                    sym_today = [t for t in today_trades if t.get("symbol") == sym]
                    if len(sym_today) >= 2 or any(t.get("net_pnl", 0.0) < 0 for t in sym_today):
                        continue

                    entry_px = float(sig_item["price"])
                    sl_px = float(sig_item["stop_loss"])
                    t2_px = float(sig_item["target_2"])
                    side = sig_item["signal"]

                    risk_rs = self.wallet_budget * 0.015
                    risk_per_sh = max(0.05, abs(entry_px - sl_px))
                    qty_risk = max(1, int(risk_rs / risk_per_sh))
                    allowed_margin = min(self.available_balance, self.wallet_budget / max_active)
                    qty_margin = max(1, int((allowed_margin * 5.0) / max(entry_px, 1.0)))
                    qty = min(qty_risk, qty_margin)
                    if qty < 1:
                        continue

                    margin_req = round((qty * entry_px) / 5.0, 2)
                    if margin_req > self.available_balance:
                        continue

                    pos_id = f"BRM-{uuid.uuid4().hex[:8].upper()}"
                    pos = {
                        "position_id": pos_id,
                        "symbol": sym,
                        "sector": sig_item.get("sector", "NSE Equity"),
                        "side": side,
                        "quantity": qty,
                        "entry_price": round(entry_px, 2),
                        "current_price": round(entry_px, 2),
                        "initial_stop_loss": round(sl_px, 2),
                        "stop_loss": round(sl_px, 2),
                        "target_1": round(float(sig_item["target_1"]), 2),
                        "target_price": round(t2_px, 2),
                        "trailing_stage": "INITIAL",
                        "strategy_mode": "SNIPER_HYBRID",
                        "partial_book_fraction": 0.70,
                        "margin_required": margin_req,
                        "unrealized_pnl": 0.0,
                        "pnl_pct": 0.0,
                        "entry_time": now_ist.isoformat(),
                        "last_updated": now_ist.isoformat(),
                        "trigger_candle_time": sig_item["entry_proof"]["trigger_candle_time"],
                        "entry_proof": sig_item["entry_proof"],
                        "chart_bars": sig_item["chart_bars"],
                        "rvol": sig_item["rvol"],
                    }
                    self.open_positions.append(pos)
                    self._recalculate_margins(now_ist)
                    self._save_state()
                    logger.info(
                        f"🔱 [BRAMHA 3/3 ENTRY] {pos_id} {side} {qty}x {sym} @ ₹{entry_px} "
                        f"(Candle {sig_item['entry_proof']['trigger_candle_time']} | ST ₹{sig_item['supertrend']} | VWAP ₹{sig_item['vwap']})"
                    )
                    break  # Max 1 fresh entry per scan tick

            self._recalculate_margins(now_ist)

    def close_position(
        self,
        position_id: str,
        reason: str = "MANUAL_CLOSE",
        exit_price: Optional[float] = None,
        current_time: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            idx = next((i for i, p in enumerate(self.open_positions) if p["position_id"] == position_id), None)
            if idx is None:
                return None

            pos = self.open_positions.pop(idx)
            now = current_time if current_time is not None else datetime.now(IST)
            exit_px = float(exit_price if exit_price is not None else pos.get("current_price", pos["entry_price"]))
            entry = float(pos["entry_price"])
            side = pos["side"]
            rem_qty = int(pos["quantity"])
            total_qty = int(pos.get("initial_qty", rem_qty))

            rem_gross = round((exit_px - entry) * rem_qty if side == "BUY" else (entry - exit_px) * rem_qty, 2)
            gross = round(float(pos.get("partial_gross", 0.0)) + rem_gross, 2)
            charges = PaperTradingEngine._estimate_round_trip_charges(entry, exit_px, total_qty, side)
            net = round(gross - charges, 2)

            trade = {
                "trade_id": pos["position_id"],
                "symbol": pos["symbol"],
                "sector": pos.get("sector", "NSE Equity"),
                "side": side,
                "quantity": total_qty,
                "entry_price": entry,
                "exit_price": round(exit_px, 2),
                "initial_stop_loss": pos.get("initial_stop_loss", pos["stop_loss"]),
                "stop_loss": pos["stop_loss"],
                "target_1": pos.get("target_1"),
                "target_price": pos["target_price"],
                "entry_time": pos["entry_time"],
                "exit_time": now.isoformat(),
                "date": now.strftime("%Y-%m-%d"),
                "gross_pnl": gross,
                "charges": charges,
                "net_pnl": net,
                "exit_reason": reason,
                "trailing_stage": pos.get("trailing_stage", "INITIAL"),
                "trigger_candle_time": pos.get("trigger_candle_time"),
                "entry_proof": pos.get("entry_proof"),
                "chart_bars": pos.get("chart_bars", []),
            }
            self.closed_trades.append(trade)
            self._recalculate_margins(now)
            self._save_state()
            return trade

    def inspect_symbol(self, symbol: str, candles_df: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
        """Inspects any single NIFTY 100 symbol in detail with full 5m chart & 3-indicator proof."""
        sym = symbol.strip().upper()
        if candles_df is None:
            candles_df = self.fetch_multi_day_5m_df(sym)

        if candles_df is None or candles_df.empty:
            return {"error": f"No live 5m Upstox intraday candles available for {sym}.", "symbol": sym}

        ev = self.evaluate_symbol_5m(
            sym,
            candles_df,
            chop_guard_enabled=self.chop_guard_enabled,
            mtf_15m_enabled=self.mtf_15m_enabled,
        )
        if not ev:
            return {"error": f"Insufficient 5m bars (<4) yet for {sym}.", "symbol": sym}
        return ev

    def toggle_auto_trading(self, enabled: Optional[bool] = None) -> bool:
        self.auto_trading_enabled = (not self.auto_trading_enabled) if enabled is None else bool(enabled)
        self._save_state()
        return self.auto_trading_enabled

    def toggle_chop_guard(self, enabled: Optional[bool] = None) -> bool:
        self.chop_guard_enabled = (not self.chop_guard_enabled) if enabled is None else bool(enabled)
        self._cached_scan = None
        self._save_state()
        return self.chop_guard_enabled

    def toggle_mtf_15m(self, enabled: Optional[bool] = None) -> bool:
        self.mtf_15m_enabled = (not self.mtf_15m_enabled) if enabled is None else bool(enabled)
        self._cached_scan = None
        self._save_state()
        return self.mtf_15m_enabled

    def reset_account(self, budget: Optional[float] = None) -> None:
        if budget is not None:
            self.wallet_budget = max(1000.0, float(budget))
        self.open_positions = []
        self.closed_trades = []
        self._recalculate_margins()
        self._save_state()

    def get_daywise_pnl(self, current_time: Optional[datetime] = None) -> List[Dict[str, Any]]:
        now = current_time if current_time is not None else datetime.now(IST)
        today_str = now.strftime("%Y-%m-%d")
        buckets: Dict[str, List[Dict[str, Any]]] = {today_str: []}
        for t in self.closed_trades:
            buckets.setdefault(t.get("date", today_str), []).append(t)

        results = []
        for d in sorted(buckets.keys(), reverse=True):
            trades = buckets[d]
            wins = sum(1 for t in trades if t.get("net_pnl", 0.0) > 0)
            losses = sum(1 for t in trades if t.get("net_pnl", 0.0) < 0)
            total = len(trades)
            gross = round(sum(t.get("gross_pnl", 0.0) for t in trades), 2)
            charges = round(sum(t.get("charges", 0.0) for t in trades), 2)
            net = round(sum(t.get("net_pnl", 0.0) for t in trades), 2)
            results.append({
                "date": d,
                "is_today": d == today_str,
                "total_trades": total,
                "wins": wins,
                "losses": losses,
                "win_rate_pct": round((wins / max(total, 1)) * 100.0, 1) if total > 0 else 0.0,
                "gross_pnl": gross,
                "charges": charges,
                "net_pnl": net,
                "roi_pct": round((net / max(self.wallet_budget, 1.0)) * 100.0, 2),
                "trades": trades,
            })
        return results

    def process_live_tick(
        self,
        live_quotes: Dict[str, Any],
        nifty_trend: str = "NEUTRAL",
        current_time: Optional[datetime] = None,
    ) -> None:
        """
        Called by background market poller on every live Upstox tick:
        - Immediately updates MTM & trailing exits for open Bramha positions
        - Periodically (every 25s when live Upstox feed active) scans NIFTY 100 5m candles for new 3/3 entries
        """
        now_ist = current_time if current_time is not None else datetime.now(IST)
        if live_quotes and self.open_positions:
            self._process_positions_and_entries(
                live_quotes=live_quotes,
                eval_map={},
                confirmed_signals=[],
                now_ist=now_ist,
            )

        from app.services.stock_screener import stock_screener_service
        if (
            not os.environ.get("PYTEST_CURRENT_TEST")
            and getattr(stock_screener_service, "_last_quotes_from_upstox", False)
            and (
                self._cached_scan_at is None
                or (datetime.now(timezone.utc) - self._cached_scan_at).total_seconds() >= 25.0
            )
        ):
            self.scan_nifty100(
                force_refresh=True,
                live_quotes_override=live_quotes,
                nifty_trend_override=nifty_trend,
                current_time=now_ist,
            )

    def get_summary(self, current_time: Optional[datetime] = None) -> Dict[str, Any]:
        now = current_time if current_time is not None else datetime.now(IST)
        today_str = now.strftime("%Y-%m-%d")
        today_trades = [t for t in self.closed_trades if t.get("date") == today_str]
        today_realized = round(sum(t.get("net_pnl", 0.0) for t in today_trades), 2)
        total_gross = round(sum(t.get("gross_pnl", 0.0) for t in self.closed_trades), 2)
        total_charges = round(sum(t.get("charges", 0.0) for t in self.closed_trades), 2)
        total_realized = round(sum(t.get("net_pnl", 0.0) for t in self.closed_trades), 2)
        unrealized_mtm = round(sum(float(p.get("unrealized_pnl", 0.0)) for p in self.open_positions), 2)
        today_total_pnl = round(today_realized + unrealized_mtm, 2)
        total_net_pnl = round(total_realized + unrealized_mtm, 2)
        total_roi_pct = round((total_net_pnl / max(self.wallet_budget, 1.0)) * 100.0, 2)
        wins = sum(1 for t in today_trades if t.get("net_pnl", 0.0) > 0)
        total_wins = sum(1 for t in self.closed_trades if t.get("net_pnl", 0.0) > 0)
        total_losses = sum(1 for t in self.closed_trades if t.get("net_pnl", 0.0) < 0)

        return {
            "wallet_budget": self.wallet_budget,
            "available_balance": self.available_balance,
            "margin_locked": self.margin_locked,
            "unrealized_mtm": unrealized_mtm,
            "today_realized_pnl": today_realized,
            "today_total_pnl": today_total_pnl,
            "total_gross_pnl": total_gross,
            "total_charges": total_charges,
            "total_realized_pnl": total_realized,
            "total_net_pnl": total_net_pnl,
            "total_roi_pct": total_roi_pct,
            "net_equity": round(self.wallet_budget + total_realized + unrealized_mtm, 2),
            "today_trades_count": len(today_trades),
            "today_wins": wins,
            "today_win_rate_pct": round((wins / max(len(today_trades), 1)) * 100.0, 1) if today_trades else 0.0,
            "total_trades_count": len(self.closed_trades),
            "total_wins": total_wins,
            "total_losses": total_losses,
            "total_win_rate_pct": round((total_wins / max(len(self.closed_trades), 1)) * 100.0, 1) if self.closed_trades else 0.0,
            "auto_trading_enabled": self.auto_trading_enabled,
            "chop_guard_enabled": self.chop_guard_enabled,
            "mtf_15m_enabled": self.mtf_15m_enabled,
            "open_positions_count": len(self.open_positions),
            "open_positions": self.open_positions,
            "today_closed_trades": today_trades[::-1],
        }


bramha_engine = BramhaEngine(initial_budget=50000.0)
