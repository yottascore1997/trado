"""
fibonacci_engine.py
===================
Fibonacci Retracement & Extension Engine for NIFTY 100 (5m Live Upstox Candles):
  1. Automatic Impulse Swing High / Swing Low detection (multi-day warmed 5m bars)
  2. Golden Retracement Zone Entry (0.382 - 0.500 - 0.618 pullback + rejection candle)
  3. Structural Fib Stop-Loss (beyond 0.786) & Targets (0.0 Swing / 1.272 & 1.618 Extensions)
  4. Dedicated Virtual Portfolio (₹50,000), Total P&L Ledger & Visual Fib Proof Bars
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
from app.services.bramha_engine import BramhaEngine
from app.services.paper_trading_engine import PaperTradingEngine

IST = timezone(timedelta(hours=5, minutes=30))
DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
STATE_FILE = DATA_DIR / "fibonacci_state.json"


class FibonacciEngine:
    """
    Automated NIFTY 100 Fibonacci Golden-Zone Scanner & Paper Portfolio Engine.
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
            logger.warning(f"Could not load Fibonacci state: {e}")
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
            logger.warning(f"Could not save Fibonacci state: {e}")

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
    def _compute_fib_indicators(df_5m: pd.DataFrame) -> pd.DataFrame:
        df = BramhaEngine.compute_bramha_indicators(df_5m)
        close = df["close"].astype(float)
        df["ema_20"] = close.ewm(span=20, adjust=False).mean()
        df["ema_50"] = close.ewm(span=50, adjust=False).mean()
        return df

    @staticmethod
    def evaluate_fibonacci_5m(
        symbol: str,
        df_5m: pd.DataFrame,
        sector: str = "NSE Equity",
        nifty_trend: str = "NEUTRAL",
        chop_guard_enabled: bool = True,
        current_time: Optional[datetime] = None,
        mtf_15m_enabled: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """
        Evaluates one NIFTY 100 stock for Fibonacci Golden-Zone Retracement (0.382 - 0.618):
          - Automatically anchors Swing High & Swing Low over recent ~36 5m bars
          - Detects bounce/rejection candle inside Golden Retracement Zone
          - Computes exact 0.786 SL & 0.0 / 1.272 / 1.618 Extension Targets + Chart Proof
        """
        if df_5m is None or len(df_5m) < 12:
            return None

        df_ind = FibonacciEngine._compute_fib_indicators(df_5m)
        tail_bars = df_ind.tail(36).reset_index(drop=True)
        latest = tail_bars.iloc[-1]

        price = round(float(latest["close"]), 2)
        open_p = round(float(latest["open"]), 2)
        high_p = round(float(latest["high"]), 2)
        low_p = round(float(latest["low"]), 2)
        atr = round(float(latest["atr"]), 2)
        vwap = round(float(latest["vwap"]), 2)
        ema_50 = float(latest["ema_50"])
        rvol = round(float(latest["rvol"]), 2)
        pullback_rvol = round(float(latest["pullback_rvol"]), 2)
        body_ratio = round(float(latest["body_ratio"]), 2)

        # Look for Swing Anchor in bars [0 .. len-2] so latest bar is the pullback/bounce evaluation bar
        anchor_df = tail_bars.iloc[:-1]
        if len(anchor_df) < 8:
            return None

        hi_pos = int(anchor_df["high"].astype(float).idxmax())
        lo_pos = int(anchor_df["low"].astype(float).idxmin())
        swing_high = round(float(anchor_df.loc[hi_pos, "high"]), 2)
        swing_low = round(float(anchor_df.loc[lo_pos, "low"]), 2)
        swing_high_time = BramhaEngine._format_bar_time(anchor_df.loc[hi_pos, "timestamp"])
        swing_low_time = BramhaEngine._format_bar_time(anchor_df.loc[lo_pos, "timestamp"])

        span = round(swing_high - swing_low, 2)
        min_impulse = max(price * 0.0055, atr * 1.4)
        if span < min_impulse or hi_pos == lo_pos:
            return None

        # Uptrend leg if Swing Low appeared before Swing High; Downtrend leg if Swing High appeared before Swing Low
        impulse_dir = "UP" if lo_pos < hi_pos else "DOWN"
        span_pct = round((span / max(swing_low, 1.0)) * 100.0, 2)

        candle_span = max(high_p - low_p, 0.01)
        upper_close_pos = round((price - low_p) / candle_span, 2)
        lower_close_pos = round((high_p - price) / candle_span, 2)

        if impulse_dir == "UP":
            fib_0 = swing_high
            fib_236 = round(swing_high - 0.236 * span, 2)
            fib_382 = round(swing_high - 0.382 * span, 2)
            fib_500 = round(swing_high - 0.500 * span, 2)
            fib_618 = round(swing_high - 0.618 * span, 2)
            fib_786 = round(swing_high - 0.786 * span, 2)
            ext_1272 = round(swing_low + 1.272 * span, 2)
            ext_1618 = round(swing_low + 1.618 * span, 2)

            curr_retrace = round((swing_high - price) / span, 3)
            wick_retrace = round((swing_high - low_p) / span, 3)

            in_golden_zone = (0.35 <= wick_retrace <= 0.76) and (0.30 <= curr_retrace <= 0.68)
            near_golden_watch = (0.20 <= curr_retrace <= 0.75)
            candle_confirmed = (price > open_p) and (upper_close_pos >= 0.50) and (price > fib_786)
            trend_ok = swing_high >= ema_50 * 0.998

            signal = "BUY" if (in_golden_zone and candle_confirmed and trend_ok) else "NO_TRADE"
            watch_side = "BUY"

            # SL just below 0.786 Fib invalidation (capped safely between 0.40% and 1.10% from entry)
            raw_sl_dist = max(price * 0.0040, abs(price - fib_786) + max(0.15, atr * 0.20))
            sl_dist = min(raw_sl_dist, price * 0.0110)
            stop_loss = round(price - sl_dist, 2)
            target_1 = fib_0
            target_2 = ext_1272
            target_3 = ext_1618
        else:
            fib_0 = swing_low
            fib_236 = round(swing_low + 0.236 * span, 2)
            fib_382 = round(swing_low + 0.382 * span, 2)
            fib_500 = round(swing_low + 0.500 * span, 2)
            fib_618 = round(swing_low + 0.618 * span, 2)
            fib_786 = round(swing_low + 0.786 * span, 2)
            ext_1272 = round(swing_high - 1.272 * span, 2)
            ext_1618 = round(swing_high - 1.618 * span, 2)

            curr_retrace = round((price - swing_low) / span, 3)
            wick_retrace = round((high_p - swing_low) / span, 3)

            in_golden_zone = (0.35 <= wick_retrace <= 0.76) and (0.30 <= curr_retrace <= 0.68)
            near_golden_watch = (0.20 <= curr_retrace <= 0.75)
            candle_confirmed = (price < open_p) and (lower_close_pos >= 0.50) and (price < fib_786)
            trend_ok = swing_low <= ema_50 * 1.002

            signal = "SELL" if (in_golden_zone and candle_confirmed and trend_ok) else "NO_TRADE"
            watch_side = "SELL"

            raw_sl_dist = max(price * 0.0040, abs(fib_786 - price) + max(0.15, atr * 0.20))
            sl_dist = min(raw_sl_dist, price * 0.0110)
            stop_loss = round(price + sl_dist, 2)
            target_1 = fib_0
            target_2 = ext_1272
            target_3 = ext_1618

        if 0.48 <= wick_retrace <= 0.65:
            zone_label = f"{round(wick_retrace * 100, 1)}% (CORE GOLDEN 0.50-0.618)"
        elif in_golden_zone:
            zone_label = f"{round(wick_retrace * 100, 1)}% (GOLDEN ZONE 0.382-0.618)"
        else:
            zone_label = f"{round(curr_retrace * 100, 1)}% Retrace"

        trigger_time_str = BramhaEngine._format_bar_time(latest["timestamp"])

        # Optional Chop Guard
        guard_blocked_reason: Optional[str] = None
        if signal in ("BUY", "SELL") and chop_guard_enabled:
            dt_now = current_time if current_time is not None else datetime.now(IST)
            mins = dt_now.hour * 60 + dt_now.minute
            is_lunch = (11 * 60 + 30) <= mins < (13 * 60 + 15)
            if is_lunch:
                guard_blocked_reason = "Chop Guard: Midday Chop Hours (11:30-13:15 IST)"
            elif pullback_rvol < 0.75:
                guard_blocked_reason = f"Chop Guard: Dry Bounce Volume ({pullback_rvol}x < 0.75x 8-bar median)"
            elif body_ratio < 0.30:
                guard_blocked_reason = f"Chop Guard: Weak Rejection Candle (Body {int(body_ratio * 100)}%)"
            elif nifty_trend == "BEARISH" and signal == "BUY":
                guard_blocked_reason = "Chop Guard: Counter-trend BUY vs Bearish NIFTY"
            elif nifty_trend == "BULLISH" and signal == "SELL":
                guard_blocked_reason = "Chop Guard: Counter-trend SELL vs Bullish NIFTY"

        mtf_info, mtf_block = BramhaEngine.check_mtf_15m_guard(signal, df_5m, mtf_15m_enabled)
        if not guard_blocked_reason and mtf_block:
            guard_blocked_reason = mtf_block

        fib_levels = {
            "0.0": fib_0,
            "0.236": fib_236,
            "0.382": fib_382,
            "0.500": fib_500,
            "0.618": fib_618,
            "0.786": fib_786,
            "1.272": ext_1272,
            "1.618": ext_1618,
        }

        fib_proof = {
            "trigger_candle_time": trigger_time_str,
            "trigger_candle_price": price,
            "impulse_direction": impulse_dir,
            "impulse_span_pct": span_pct,
            "swing_low": swing_low,
            "swing_low_time": swing_low_time,
            "swing_high": swing_high,
            "swing_high_time": swing_high_time,
            "retrace_ratio": curr_retrace,
            "wick_retrace_ratio": wick_retrace,
            "zone_label": zone_label,
            "fib_levels": fib_levels,
            "checks": {
                "impulse_passed": True,
                "golden_zone_passed": in_golden_zone,
                "rejection_candle_passed": candle_confirmed,
                "trend_passed": trend_ok,
            },
            "detail": (
                f"{'Rally' if impulse_dir == 'UP' else 'Drop'} ₹{swing_low if impulse_dir == 'UP' else swing_high} "
                f"({swing_low_time if impulse_dir == 'UP' else swing_high_time}) → "
                f"₹{swing_high if impulse_dir == 'UP' else swing_low} ({swing_high_time if impulse_dir == 'UP' else swing_low_time}) | "
                f"Pullback touched {zone_label} → Bounce ₹{price}"
            ),
        }

        chart_bars = []
        for idx_r, r in tail_bars.iterrows():
            is_trig = (idx_r == len(tail_bars) - 1) and (signal in ("BUY", "SELL"))
            chart_bars.append({
                "time": BramhaEngine._format_bar_time(r["timestamp"]),
                "open": round(float(r["open"]), 2),
                "high": round(float(r["high"]), 2),
                "low": round(float(r["low"]), 2),
                "close": round(float(r["close"]), 2),
                "volume": int(float(r["volume"])),
                "vwap": round(float(r["vwap"]), 2),
                "ema_20": round(float(r["ema_20"]), 2),
                "is_swing_high": (idx_r == hi_pos),
                "is_swing_low": (idx_r == lo_pos),
                "is_trigger": is_trig,
                "trigger_side": signal if is_trig else None,
            })

        return {
            "symbol": symbol,
            "sector": sector,
            "price": price,
            "vwap": vwap,
            "atr": atr,
            "rvol": rvol,
            "pullback_rvol": pullback_rvol,
            "body_ratio": body_ratio,
            "impulse_dir": impulse_dir,
            "span_pct": span_pct,
            "swing_high": swing_high,
            "swing_low": swing_low,
            "retrace_pct": round(wick_retrace * 100.0, 1),
            "zone_label": zone_label,
            "watch_side": watch_side,
            "near_golden_watch": near_golden_watch,
            "signal": signal,
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "target_3": target_3,
            "fib_levels": fib_levels,
            "guard_blocked_reason": guard_blocked_reason,
            "fib_proof": fib_proof,
            "chart_bars": chart_bars,
            "candle_count": len(df_ind),
            "is_multiday_warmed": len(df_ind) >= 50,
            "mtf_15m": mtf_info,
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
        Scans NIFTY 100 for Golden-Zone Fibonacci retracement setups on 5m Upstox candles.
        """
        from app.services.stock_screener import stock_screener_service

        now_ist = current_time if current_time is not None else datetime.now(IST)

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
            if live_quotes_override is None:
                try:
                    screener_res = stock_screener_service.run_screener(mode="INTRADAY_STOCKS")
                    nifty_trend = screener_res.get("nifty_status", {}).get("trend", "NEUTRAL")
                    live_quotes = getattr(stock_screener_service, "_cached_quotes", None) or {}
                except Exception as e:
                    logger.warning(f"Fibonacci screener batch quote warning: {e}")

            open_syms = {p["symbol"] for p in self.open_positions}
            candidates: List[str] = list(open_syms)
            for sym in universe_meta:
                if sym in open_syms:
                    continue
                q = live_quotes.get(f"NSE_EQ:{sym}") or live_quotes.get(f"NSE_EQ|{sym}")
                if q and "ohlc" in q:
                    ohlc = q["ohlc"]
                    op = float(ohlc.get("open") or 0.0)
                    hi = float(ohlc.get("high") or 0.0)
                    lo = float(ohlc.get("low") or 0.0)
                    # Focus on active movers that have already formed >= 0.55% intraday range
                    if op > 0 and ((hi - lo) / op) * 100.0 >= 0.55:
                        candidates.append(sym)

            if not candidates and getattr(stock_screener_service, "_last_quotes_from_upstox", False):
                candidates = list(universe_meta.keys())[:35]
            candidates = candidates[:45]

            fetched_dfs: Dict[str, pd.DataFrame] = {}
            if candidates and getattr(stock_screener_service, "_last_quotes_from_upstox", False):
                def _load_one(s: str) -> Tuple[str, pd.DataFrame]:
                    try:
                        return s, BramhaEngine.fetch_multi_day_5m_df(s)
                    except Exception:
                        return s, pd.DataFrame()

                with ThreadPoolExecutor(max_workers=10) as pool:
                    for fut in as_completed([pool.submit(_load_one, s) for s in candidates]):
                        s, df_res = fut.result()
                        if not df_res.empty:
                            fetched_dfs[s] = df_res
        else:
            fetched_dfs = candles_by_symbol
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
            ev = self.evaluate_fibonacci_5m(
                symbol=sym,
                df_5m=df_5m,
                sector=universe_meta.get(sym, "NSE Equity"),
                nifty_trend=nifty_trend,
                chop_guard_enabled=self.chop_guard_enabled,
                current_time=now_ist,
                mtf_15m_enabled=self.mtf_15m_enabled,
            )
            if ev:
                evaluated.append(ev)

        confirmed_signals = [r for r in evaluated if r["signal"] in ("BUY", "SELL")]
        confirmed_signals.sort(key=lambda r: (0 if r["guard_blocked_reason"] is None else 1, -r["pullback_rvol"]))
        watching_radar = [r for r in evaluated if r["near_golden_watch"] and r["signal"] == "NO_TRADE"]
        watching_radar.sort(key=lambda r: -r["span_pct"])

        self._process_positions_and_entries(
            live_quotes=live_quotes,
            eval_map={r["symbol"]: r for r in evaluated},
            confirmed_signals=confirmed_signals,
            now_ist=now_ist,
            bypass_session_guard=bypass_session_guard,
        )

        payload = {
            "strategy_name": "Fibonacci Golden Zone (0.382-0.618 Retracement + 1.272/1.618 Extension)",
            "universe_count": len(universe_meta),
            "candles_analyzed_count": len(evaluated),
            "nifty_trend": nifty_trend,
            "confirmed_count": len(confirmed_signals),
            "confirmed_signals": confirmed_signals,
            "watching_radar_count": len(watching_radar),
            "watching_radar": watching_radar[:15],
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

                if is_square_off:
                    to_close.append((pos["position_id"], "INTRADAY_SQUARE_OFF", current_price))
                elif (side == "BUY" and current_price >= target) or (side == "SELL" and current_price <= target):
                    to_close.append((pos["position_id"], "FIB_EXTENSION_TARGET_HIT", current_price))
                elif (side == "BUY" and current_price <= pos["stop_loss"]) or (side == "SELL" and current_price >= pos["stop_loss"]):
                    stage = pos.get("trailing_stage", "INITIAL")
                    reason = "TRAILING_SL_HIT" if stage == "PROFIT_LOCK" else ("BREAKEVEN_EXIT" if stage == "BREAKEVEN" else "FIB_0786_SL_HIT")
                    to_close.append((pos["position_id"], reason, current_price))

            closed_ids = set()
            for pos_id, reason, exit_px in to_close:
                if pos_id not in closed_ids:
                    self.close_position(pos_id, reason=reason, exit_price=exit_px, current_time=now_ist)
                    closed_ids.add(pos_id)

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

                    sym_today = [t for t in today_trades if t.get("symbol") == sym]
                    if len(sym_today) >= 2 or any(t.get("net_pnl", 0.0) < 0 for t in sym_today):
                        continue

                    entry_px = float(sig_item["price"])
                    sl_px = float(sig_item["stop_loss"])
                    t2_px = float(sig_item["target_2"])
                    side = sig_item["signal"]

                    risk_rs = self.wallet_budget * 0.015
                    risk_per_sh = max(0.05, abs(entry_px - sl_px))
                    qty = min(
                        max(1, int(risk_rs / risk_per_sh)),
                        max(1, int((min(self.available_balance, self.wallet_budget / max_active) * 5.0) / max(entry_px, 1.0))),
                    )
                    if qty < 1:
                        continue

                    margin_req = round((qty * entry_px) / 5.0, 2)
                    if margin_req > self.available_balance:
                        continue

                    pos_id = f"FIB-{uuid.uuid4().hex[:8].upper()}"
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
                        "target_3": round(float(sig_item["target_3"]), 2),
                        "trailing_stage": "INITIAL",
                        "strategy_mode": "SNIPER_HYBRID",
                        "partial_book_fraction": 0.70,
                        "margin_required": margin_req,
                        "unrealized_pnl": 0.0,
                        "pnl_pct": 0.0,
                        "entry_time": now_ist.isoformat(),
                        "last_updated": now_ist.isoformat(),
                        "zone_label": sig_item["zone_label"],
                        "fib_levels": sig_item["fib_levels"],
                        "fib_proof": sig_item["fib_proof"],
                        "chart_bars": sig_item["chart_bars"],
                    }
                    self.open_positions.append(pos)
                    self._recalculate_margins(now_ist)
                    self._save_state()
                    logger.info(
                        f"📐 [FIBONACCI {side}] {pos_id} {qty}x {sym} @ ₹{entry_px} "
                        f"({sig_item['zone_label']} | SL ₹{sl_px} → T2 ₹{t2_px})"
                    )
                    break

            self._recalculate_margins(now_ist)

    def process_live_tick(
        self,
        live_quotes: Dict[str, Any],
        nifty_trend: str = "NEUTRAL",
        current_time: Optional[datetime] = None,
    ) -> None:
        """Called by background Upstox market loop to update MTM, exits, and scan NIFTY 100 every 25s."""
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
                "target_3": pos.get("target_3"),
                "entry_time": pos["entry_time"],
                "exit_time": now.isoformat(),
                "date": now.strftime("%Y-%m-%d"),
                "gross_pnl": gross,
                "charges": charges,
                "net_pnl": net,
                "exit_reason": reason,
                "trailing_stage": pos.get("trailing_stage", "INITIAL"),
                "zone_label": pos.get("zone_label"),
                "fib_levels": pos.get("fib_levels"),
                "fib_proof": pos.get("fib_proof"),
                "chart_bars": pos.get("chart_bars", []),
            }
            self.closed_trades.append(trade)
            self._recalculate_margins(now)
            self._save_state()
            return trade

    def inspect_symbol(self, symbol: str, candles_df: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        if candles_df is None:
            candles_df = BramhaEngine.fetch_multi_day_5m_df(sym)
        if candles_df is None or candles_df.empty:
            return {"error": f"No live 5m Upstox candles available for {sym}.", "symbol": sym}
        ev = self.evaluate_fibonacci_5m(
            sym,
            candles_df,
            chop_guard_enabled=self.chop_guard_enabled,
            mtf_15m_enabled=self.mtf_15m_enabled,
        )
        if not ev:
            return {"error": f"No qualifying >=0.55% Fib impulse swing detected yet on {sym}.", "symbol": sym}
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


fibonacci_engine = FibonacciEngine(initial_budget=50000.0)

