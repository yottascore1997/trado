"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiUrl } from "@/lib/api";
import {
  Layers,
  RefreshCw,
  Power,
  ShieldCheck,
  Target,
  Eye,
  X,
  CheckCircle2,
  XCircle,
  RotateCcw,
  Activity,
  BarChart2,
} from "lucide-react";

interface FibBar {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  vwap: number;
  ema_20: number;
  is_swing_high: boolean;
  is_swing_low: boolean;
  is_trigger: boolean;
  trigger_side?: string | null;
}

interface FibProof {
  trigger_candle_time: string;
  trigger_candle_price: number;
  impulse_direction: string;
  impulse_span_pct: number;
  swing_low: number;
  swing_low_time: string;
  swing_high: number;
  swing_high_time: string;
  retrace_ratio: number;
  wick_retrace_ratio: number;
  zone_label: string;
  fib_levels: Record<string, number>;
  checks: {
    impulse_passed: boolean;
    golden_zone_passed: boolean;
    rejection_candle_passed: boolean;
    trend_passed: boolean;
  };
  detail: string;
}

interface InspectedFib {
  symbol: string;
  side?: string;
  signal?: string;
  watch_side?: string;
  price?: number;
  entry_price?: number;
  stop_loss?: number;
  target_1?: number;
  target_2?: number;
  target_price?: number;
  target_3?: number;
  zone_label?: string;
  fib_levels?: Record<string, number>;
  fib_proof?: FibProof;
  chart_bars?: FibBar[];
}

const FIB_COLORS: Record<string, string> = {
  "0.0": "#34d399",
  "0.236": "#94a3b8",
  "0.382": "#38bdf8",
  "0.500": "#fbbf24",
  "0.618": "#f59e0b",
  "0.786": "#f43f5e",
  "1.272": "#10b981",
  "1.618": "#a855f7",
};

const FibonacciChartModal: React.FC<{
  item: InspectedFib;
  onClose: () => void;
}> = ({ item, onClose }) => {
  const bars = item.chart_bars || [];
  const proof = item.fib_proof;
  const levels = proof?.fib_levels || item.fib_levels || {};
  const sideLabel = item.side || (item.signal && item.signal !== "NO_TRADE" ? item.signal : item.watch_side || "BUY");
  const entryPx = item.entry_price ?? item.price ?? (bars.length ? bars[bars.length - 1].close : 0);

  const W = 840;
  const H = 290;
  const PAD_L = 58;
  const PAD_R = 115;
  const plotW = W - PAD_L - PAD_R;

  let minP = Infinity;
  let maxP = -Infinity;
  for (const b of bars) {
    minP = Math.min(minP, b.low, b.vwap);
    maxP = Math.max(maxP, b.high, b.vwap);
  }
  for (const key of ["0.0", "0.382", "0.500", "0.618", "0.786", "1.272"]) {
    const val = levels[key];
    if (typeof val === "number" && Number.isFinite(val)) {
      minP = Math.min(minP, val);
      maxP = Math.max(maxP, val);
    }
  }
  if (!Number.isFinite(minP) || !Number.isFinite(maxP) || minP === maxP) {
    minP = entryPx * 0.99;
    maxP = entryPx * 1.01;
  }
  const pad = (maxP - minP) * 0.08;
  minP -= pad;
  maxP += pad;

  const yAt = (v: number) => 16 + ((maxP - v) / Math.max(maxP - minP, 0.01)) * (H - 36);
  const xAt = (idx: number) => PAD_L + ((idx + 0.5) / Math.max(bars.length, 1)) * plotW;
  const barW = Math.max(4, Math.min(13, (plotW / Math.max(bars.length, 1)) * 0.6));

  const vwapPoints = bars.map((b, i) => `${xAt(i).toFixed(1)},${yAt(b.vwap).toFixed(1)}`).join(" ");
  const triggerIdx = bars.findIndex((b) => b.is_trigger);

  const fib50 = levels["0.500"];
  const fib618 = levels["0.618"];
  const hasGoldBand = typeof fib50 === "number" && typeof fib618 === "number";
  const goldTop = hasGoldBand ? Math.min(yAt(fib50), yAt(fib618)) : 0;
  const goldH = hasGoldBand ? Math.max(2, Math.abs(yAt(fib50) - yAt(fib618))) : 0;

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 overflow-y-auto">
      <div className="w-full max-w-4xl rounded-2xl bg-slate-950 border border-slate-800 shadow-2xl overflow-hidden my-4">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-800 bg-slate-900/90">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="text-base font-black text-white">{item.symbol}</span>
            <span
              className={`text-xs font-mono font-bold px-2.5 py-0.5 rounded border ${
                sideLabel === "SELL"
                  ? "bg-rose-950 text-rose-300 border-rose-700"
                  : "bg-emerald-950 text-emerald-300 border-emerald-700"
              }`}
            >
              {sideLabel} • FIBONACCI {proof?.zone_label || item.zone_label || "GOLDEN ZONE"}
            </span>
            {proof?.trigger_candle_time && (
              <span className="text-xs font-mono px-2 py-0.5 rounded bg-amber-950/70 text-amber-300 border border-amber-700/60">
                📍 Entry Candle: {proof.trigger_candle_time} IST @ ₹{proof.trigger_candle_price}
              </span>
            )}
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {bars.length > 0 && (
            <div className="rounded-xl bg-[#070b14] border border-slate-800/90 p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-400 px-1">
                <span>5m Auto-Fibonacci Retracement &amp; Extension Chart</span>
                <div className="flex items-center gap-3">
                  <span className="text-amber-300">■ 0.50–0.618 Golden Zone</span>
                  <span className="text-rose-400">--- 0.786 SL</span>
                  <span className="text-emerald-400">--- 1.272 Ext T2</span>
                </div>
              </div>

              <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-72 overflow-visible">
                {/* Golden Retracement Band (0.500 - 0.618) */}
                {hasGoldBand && (
                  <rect
                    x={PAD_L}
                    y={goldTop}
                    width={plotW}
                    height={goldH}
                    fill="#f59e0b"
                    fillOpacity="0.16"
                  />
                )}

                {/* Horizontal Fib Levels */}
                {["0.0", "0.382", "0.500", "0.618", "0.786", "1.272", "1.618"].map((k) => {
                  const val = levels[k];
                  if (typeof val !== "number" || !Number.isFinite(val)) return null;
                  const y = yAt(val);
                  if (y < 0 || y > H) return null;
                  const color = FIB_COLORS[k] || "#64748b";
                  return (
                    <g key={k}>
                      <line
                        x1={PAD_L}
                        y1={y}
                        x2={W - PAD_R}
                        y2={y}
                        stroke={color}
                        strokeDasharray={k === "0.500" || k === "0.618" ? "none" : "4,3"}
                        strokeOpacity={k === "0.500" || k === "0.618" ? "0.85" : "0.6"}
                        strokeWidth={k === "0.500" || k === "0.618" ? "1.3" : "1"}
                      />
                      <text x={W - PAD_R + 6} y={y + 3} fontSize="10" fill={color} fontFamily="monospace">
                        Fib {k} · ₹{val.toFixed(1)}
                      </text>
                    </g>
                  );
                })}

                {/* Highlight Trigger Column */}
                {triggerIdx >= 0 && (
                  <rect
                    x={xAt(triggerIdx) - barW}
                    y={6}
                    width={barW * 2}
                    height={H - 22}
                    fill="#f59e0b"
                    fillOpacity="0.14"
                    stroke="#f59e0b"
                    strokeOpacity="0.45"
                    rx="4"
                  />
                )}

                {/* Session VWAP */}
                <polyline fill="none" stroke="#22d3ee" strokeWidth="1.4" strokeDasharray="3,3" points={vwapPoints} />

                {/* Candlesticks + Swing Anchors */}
                {bars.map((b, i) => {
                  const x = xAt(i);
                  const isUp = b.close >= b.open;
                  const col = isUp ? "#10b981" : "#f43f5e";
                  const topY = yAt(Math.max(b.open, b.close));
                  const botY = yAt(Math.min(b.open, b.close));
                  return (
                    <g key={i}>
                      <line x1={x} y1={yAt(b.high)} x2={x} y2={yAt(b.low)} stroke={col} strokeWidth="1.3" />
                      <rect
                        x={x - barW / 2}
                        y={topY}
                        width={barW}
                        height={Math.max(2, botY - topY)}
                        fill={col}
                        stroke={b.is_trigger ? "#fbbf24" : col}
                        strokeWidth={b.is_trigger ? 2 : 0.6}
                        rx="1.2"
                      />
                      {b.is_swing_high && (
                        <text x={x} y={Math.max(12, yAt(b.high) - 5)} textAnchor="middle" fontSize="9.5" fill="#34d399" fontFamily="monospace">
                          ▼ SW HIGH
                        </text>
                      )}
                      {b.is_swing_low && (
                        <text x={x} y={Math.min(H - 14, yAt(b.low) + 11)} textAnchor="middle" fontSize="9.5" fill="#f87171" fontFamily="monospace">
                          ▲ SW LOW
                        </text>
                      )}
                      {b.is_trigger && (
                        <text x={x} y={Math.max(12, yAt(b.high) - 9)} textAnchor="middle" fontSize="10.5" fontWeight="bold" fill="#fbbf24" fontFamily="monospace">
                          ★ {b.trigger_side} @ {b.time}
                        </text>
                      )}
                      {i % Math.max(1, Math.floor(bars.length / 6)) === 0 && (
                        <text x={x} y={H - 4} textAnchor="middle" fontSize="9.5" fill="#64748b" fontFamily="monospace">
                          {b.time}
                        </text>
                      )}
                    </g>
                  );
                })}
              </svg>
            </div>
          )}

          {proof && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs font-bold text-slate-200">1. Impulse Leg ({proof.impulse_direction})</span>
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                </div>
                <div className="text-xs font-mono text-amber-300">
                  Swing ₹{proof.swing_low} ({proof.swing_low_time}) ↔ ₹{proof.swing_high} ({proof.swing_high_time})
                </div>
                <p className="text-[11px] text-slate-400 mt-1 font-mono">Move Span: {proof.impulse_span_pct}%</p>
              </div>

              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs font-bold text-slate-200">2. Golden Retracement Zone</span>
                  {proof.checks.golden_zone_passed ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-400" />
                  )}
                </div>
                <div className="text-xs font-mono text-cyan-300">{proof.zone_label}</div>
                <p className="text-[11px] text-slate-400 mt-1 font-mono">
                  0.50: ₹{levels["0.500"]} | 0.618: ₹{levels["0.618"]}
                </p>
              </div>

              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs font-bold text-slate-200">3. Bounce &amp; Fib Targets</span>
                  {proof.checks.rejection_candle_passed ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-400" />
                  )}
                </div>
                <div className="text-xs font-mono text-emerald-300">
                  SL (0.786): ₹{item.stop_loss} → T1: ₹{item.target_1}
                </div>
                <p className="text-[11px] text-slate-400 mt-1 font-mono">
                  T2 (1.272): ₹{levels["1.272"]} | T3 (1.618): ₹{levels["1.618"]}
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const FibonacciDashboard: React.FC = () => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [subView, setSubView] = useState<"signals" | "ledger" | "radar">("signals");
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [inspected, setInspected] = useState<InspectedFib | null>(null);

  const fetchDashboard = useCallback(async (force = false) => {
    try {
      setLoading(true);
      const res = await fetch(apiUrl(`/api/v1/market/fibonacci/dashboard?force_refresh=${force}`));
      if (res.ok) {
        setData(await res.json());
      }
    } catch (e) {
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchDashboard(false);
  }, [fetchDashboard]);

  useEffect(() => {
    if (!autoRefresh) return;
    const t = setInterval(() => fetchDashboard(false), 15000);
    return () => clearInterval(t);
  }, [autoRefresh, fetchDashboard]);

  const handleToggleAuto = async () => {
    const res = await fetch(apiUrl("/api/v1/market/fibonacci/toggle-auto"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) fetchDashboard(false);
  };

  const handleToggleChopGuard = async () => {
    const res = await fetch(apiUrl("/api/v1/market/fibonacci/toggle-chop-guard"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) fetchDashboard(true);
  };

  const handleToggleMtf = async () => {
    const res = await fetch(apiUrl("/api/v1/market/fibonacci/toggle-mtf"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) fetchDashboard(true);
  };

  const handleClosePosition = async (positionId: string) => {
    const res = await fetch(apiUrl("/api/v1/market/fibonacci/close-position"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ position_id: positionId }),
    });
    if (res.ok) fetchDashboard(false);
  };

  const handleReset = async () => {
    if (!window.confirm("Reset Fibonacci ₹50,000 paper wallet & ledger?")) return;
    const res = await fetch(apiUrl("/api/v1/market/fibonacci/reset"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ budget: 50000 }),
    });
    if (res.ok) fetchDashboard(true);
  };

  const summary = data?.summary || {};
  const openPositions: any[] = summary.open_positions || [];
  const confirmedSignals: any[] = data?.confirmed_signals || [];
  const watchingRadar: any[] = data?.watching_radar || [];
  const daywisePnl: any[] = data?.daywise_pnl || [];
  const todayClosed: any[] = summary.today_closed_trades || [];

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="p-4 rounded-xl bg-gradient-to-r from-slate-900/95 via-sky-950/20 to-slate-900/95 border border-sky-800/40 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-sky-950/80 border border-sky-600/50 flex items-center justify-center text-sky-400">
            <Layers className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-black text-base text-white tracking-tight">Fibonacci — Golden Zone Retracement</h2>
              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60">
                0.382–0.618 • SL 0.786 • T2 1.272/1.618
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 text-cyan-300 border border-slate-700">
                5m UPSTOX LIVE
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5 font-mono">
              Scanned: {data?.universe_count || 100} NIFTY 100 • Swings Analyzed: {data?.candles_analyzed_count || 0} • Last Scan: {data?.last_scan_ist || "Syncing..."} • NIFTY: {data?.nifty_trend || "NEUTRAL"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleToggleAuto}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer border ${
              summary.auto_trading_enabled !== false
                ? "bg-emerald-600 hover:bg-emerald-500 text-white border-emerald-500"
                : "bg-slate-800 text-slate-300 border-slate-700"
            }`}
          >
            <Power className="w-3.5 h-3.5" />
            <span>{summary.auto_trading_enabled !== false ? "FIB AUTO: ARMED" : "FIB AUTO: PAUSED"}</span>
          </button>

          <button
            onClick={handleToggleChopGuard}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer border ${
              summary.chop_guard_enabled !== false
                ? "bg-cyan-950/80 text-cyan-300 border-cyan-700/70"
                : "bg-slate-800 text-slate-400 border-slate-700"
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>{summary.chop_guard_enabled !== false ? "CHOP GUARD: ON" : "CHOP GUARD: OFF"}</span>
          </button>

          <button
            onClick={handleToggleMtf}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer border ${
              summary.mtf_15m_enabled !== false
                ? "bg-purple-950/80 text-purple-300 border-purple-700/70"
                : "bg-slate-800 text-slate-400 border-slate-700"
            }`}
            title="Require 15m SuperTrend Trend Confirmation before taking 5m Fibonacci entry"
          >
            <span>{summary.mtf_15m_enabled !== false ? "📊 15m TREND: ON" : "📊 15m TREND: OFF"}</span>
          </button>

          <button
            onClick={() => setAutoRefresh((p) => !p)}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-mono border cursor-pointer ${
              autoRefresh ? "bg-slate-900 text-emerald-400 border-emerald-800/60" : "bg-slate-900 text-slate-400 border-slate-800"
            }`}
          >
            {autoRefresh ? "15s LIVE" : "PAUSED"}
          </button>

          <button
            onClick={() => fetchDashboard(true)}
            disabled={loading}
            className="p-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-sky-400" : ""}`} />
          </button>

          <button
            onClick={handleReset}
            className="p-2 rounded-lg bg-slate-900 hover:bg-rose-950/50 border border-slate-800 text-slate-400 hover:text-rose-300 cursor-pointer"
            title="Reset Fibonacci Wallet"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* 4 Total Profit / Loss & Equity Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
          <span className="text-xs font-mono text-slate-400">Total Profit / Loss (All-Time Net)</span>
          <div className={`text-2xl font-black font-mono mt-1 ${(summary.total_net_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
            {(summary.total_net_pnl ?? 0) >= 0 ? "+" : ""}₹{(summary.total_net_pnl ?? 0).toFixed(2)}
          </div>
          <div className="text-[11px] font-mono text-slate-400 mt-1.5 flex justify-between">
            <span>ROI: {summary.total_roi_pct ?? 0}%</span>
            <span>Equity: ₹{(summary.net_equity ?? 50000).toLocaleString("en-IN")}</span>
          </div>
        </div>

        <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
          <span className="text-xs font-mono text-slate-400">Today Total P&amp;L (Realized + MTM)</span>
          <div className={`text-2xl font-black font-mono mt-1 ${(summary.today_total_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
            {(summary.today_total_pnl ?? 0) >= 0 ? "+" : ""}₹{(summary.today_total_pnl ?? 0).toFixed(2)}
          </div>
          <div className="text-[11px] font-mono text-slate-400 mt-1.5 flex justify-between">
            <span>Realized: ₹{(summary.today_realized_pnl ?? 0).toFixed(2)}</span>
            <span>MTM: ₹{(summary.unrealized_mtm ?? 0).toFixed(2)}</span>
          </div>
        </div>

        <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
          <span className="text-xs font-mono text-slate-400">Overall Record &amp; Win Rate</span>
          <div className="text-2xl font-black font-mono text-white mt-1">
            {summary.total_wins ?? 0}W / {summary.total_losses ?? 0}L{" "}
            <span className="text-sm text-emerald-400">({summary.total_win_rate_pct ?? 0}%)</span>
          </div>
          <div className="text-[11px] font-mono text-slate-400 mt-1.5 flex justify-between">
            <span>Total Trades: {summary.total_trades_count ?? 0}</span>
            <span>Taxes: -₹{(summary.total_charges ?? 0).toFixed(2)}</span>
          </div>
        </div>

        <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
          <span className="text-xs font-mono text-slate-400">Golden Zone Radar (NIFTY 100)</span>
          <div className="text-2xl font-black font-mono text-amber-300 mt-1">
            {confirmedSignals.length} <span className="text-sm font-normal text-slate-400">Entries Ready</span>
          </div>
          <div className="text-[11px] font-mono text-slate-400 mt-1.5 flex justify-between">
            <span>Open: {openPositions.length}</span>
            <span>Watchlist: {watchingRadar.length}</span>
          </div>
        </div>
      </div>

      {/* Sub-Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        <button
          onClick={() => setSubView("signals")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-bold cursor-pointer ${
            subView === "signals" ? "bg-sky-600 text-white" : "bg-slate-900 text-slate-400 border border-slate-800"
          }`}
        >
          📐 Open Trades &amp; Golden Zone Entries ({openPositions.length + confirmedSignals.length})
        </button>
        <button
          onClick={() => setSubView("ledger")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-bold cursor-pointer ${
            subView === "ledger" ? "bg-sky-600 text-white" : "bg-slate-900 text-slate-400 border border-slate-800"
          }`}
        >
          📒 Today&apos;s Profit &amp; Fib Proof Ledger ({todayClosed.length})
        </button>
        <button
          onClick={() => setSubView("radar")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-bold cursor-pointer ${
            subView === "radar" ? "bg-sky-600 text-white" : "bg-slate-900 text-slate-400 border border-slate-800"
          }`}
        >
          📡 Pullback Watchlist ({watchingRadar.length})
        </button>
      </div>

      {subView === "signals" && (
        <div className="space-y-6">
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-emerald-400" />
                <h3 className="text-sm font-bold text-slate-100">Active Fibonacci Positions ({openPositions.length})</h3>
              </div>
              <span className="text-[11px] font-mono text-slate-400">Auto-books 70% @ +0.55% • Trails to 1.272/1.618 Extension</span>
            </div>

            {openPositions.length === 0 ? (
              <div className="p-6 text-center text-xs font-mono text-slate-500">
                Abhi koi open Fibonacci trade nahi hai — jaise hi NIFTY 100 mein 0.382–0.618 Golden Zone par rejection candle confirm hogi, auto-entry yahin aayegi.
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {openPositions.map((pos) => (
                  <div key={pos.position_id} className="p-4 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1.5 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-black text-sm text-white">{pos.symbol}</span>
                        <span className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded ${pos.side === "BUY" ? "bg-emerald-950 text-emerald-300" : "bg-rose-950 text-rose-300"}`}>
                          {pos.side} {pos.quantity} Qty
                        </span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-950/70 text-amber-300 border border-amber-700/60">
                          {pos.zone_label}
                        </span>
                      </div>
                      <div className="text-xs font-mono text-slate-300">
                        Entry ₹{pos.entry_price} → LTP ₹{pos.current_price} | SL(0.786) ₹{pos.stop_loss} | T1(0.0) ₹{pos.target_1} | T2(1.272) ₹{pos.target_price}
                      </div>
                      {pos.fib_proof && <div className="text-[11px] font-mono text-slate-400">{pos.fib_proof.detail}</div>}
                    </div>
                    <div className="flex flex-col items-end gap-2">
                      <div className={`text-lg font-black font-mono ${pos.unrealized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                        {pos.unrealized_pnl >= 0 ? "+" : ""}₹{Number(pos.unrealized_pnl).toFixed(2)} ({pos.pnl_pct}%)
                      </div>
                      <div className="flex gap-2">
                        <button
                          onClick={() => setInspected(pos)}
                          className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>Fib Chart Proof</span>
                        </button>
                        <button
                          onClick={() => handleClosePosition(pos.position_id)}
                          className="px-2.5 py-1.5 rounded-lg bg-rose-950/70 hover:bg-rose-900 border border-rose-800 text-rose-200 text-xs font-mono cursor-pointer"
                        >
                          Exit
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Target className="w-4 h-4 text-sky-400" />
                <h3 className="text-sm font-bold text-slate-100">Golden Zone Confirmed Entries ({confirmedSignals.length})</h3>
              </div>
              <span className="text-[11px] font-mono text-slate-400">0.382–0.618 Retrace + Rejection Candle</span>
            </div>
            {confirmedSignals.length === 0 ? (
              <div className="p-6 text-center text-xs font-mono text-slate-500">
                Abhi koi confirmed Fibonacci bounce nahi mila — &quot;Pullback Watchlist&quot; mein near-zone stocks check karein.
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {confirmedSignals.map((sig) => (
                  <div key={sig.symbol} className="p-4 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1.5 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-black text-sm text-white">{sig.symbol}</span>
                        <span className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded ${sig.signal === "BUY" ? "bg-emerald-950 text-emerald-300" : "bg-rose-950 text-rose-300"}`}>
                          {sig.signal} • {sig.zone_label}
                        </span>
                        {sig.mtf_15m?.available && (
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-purple-950/70 text-purple-300 border border-purple-700/60">
                            15m {sig.mtf_15m.trend} (ST ₹{sig.mtf_15m.supertrend_15m})
                          </span>
                        )}
                        {sig.guard_blocked_reason && (
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-rose-950 text-rose-300 border border-rose-800">
                            ⚠️ {sig.guard_blocked_reason}
                          </span>
                        )}
                      </div>
                      <div className="text-xs font-mono text-slate-300">
                        Price: ₹{sig.price} | PB-Vol: {sig.pullback_rvol}x | SL(0.786): ₹{sig.stop_loss} → T1: ₹{sig.target_1} / T2(1.272): ₹{sig.target_2}
                      </div>
                      <div className="text-[11px] font-mono text-slate-400">{sig.fib_proof?.detail}</div>
                    </div>
                    <button
                      onClick={() => setInspected(sig)}
                      className="px-3.5 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer"
                    >
                      <BarChart2 className="w-4 h-4" />
                      <span>Inspect Fib Chart</span>
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {subView === "ledger" && (
        <div className="space-y-4">
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-100">Today&apos;s Fibonacci Closed Trades ({todayClosed.length})</h3>
              <span className="text-xs font-mono text-slate-400">Net Realized: ₹{(summary.today_realized_pnl ?? 0).toFixed(2)}</span>
            </div>
            {todayClosed.length === 0 ? (
              <div className="p-6 text-center text-xs font-mono text-slate-500">No closed Fibonacci trades today yet.</div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {todayClosed.map((t: any) => (
                  <div key={t.trade_id} className="p-4 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-sm text-white">{t.symbol}</span>
                        <span className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded ${t.side === "BUY" ? "bg-emerald-950 text-emerald-300" : "bg-rose-950 text-rose-300"}`}>
                          {t.side} {t.quantity} Qty
                        </span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-amber-300">{t.zone_label}</span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300">{t.exit_reason}</span>
                      </div>
                      <div className="text-xs font-mono text-slate-400">
                        Entry ₹{t.entry_price} → Exit ₹{t.exit_price} | Gross ₹{t.gross_pnl} | Taxes -₹{t.charges}
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className={`text-base font-black font-mono ${t.net_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                        {t.net_pnl >= 0 ? "+" : ""}₹{Number(t.net_pnl).toFixed(2)}
                      </span>
                      {t.fib_proof && (
                        <button
                          onClick={() => setInspected(t)}
                          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-sky-600 text-slate-200 hover:text-white text-xs font-mono flex items-center gap-1.5 cursor-pointer"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>Fib Proof</span>
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead className="bg-slate-950 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="p-3">DATE</th>
                  <th className="p-3">TRADES</th>
                  <th className="p-3">W / L</th>
                  <th className="p-3">WIN RATE</th>
                  <th className="p-3">GROSS</th>
                  <th className="p-3">CHARGES</th>
                  <th className="p-3">NET P&amp;L</th>
                  <th className="p-3">ROI</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {daywisePnl.map((d) => (
                  <tr key={d.date}>
                    <td className="p-3 font-bold text-slate-200">{d.date} {d.is_today ? "(TODAY)" : ""}</td>
                    <td className="p-3">{d.total_trades}</td>
                    <td className="p-3">{d.wins}W / {d.losses}L</td>
                    <td className="p-3">{d.win_rate_pct}%</td>
                    <td className="p-3">₹{Number(d.gross_pnl).toFixed(2)}</td>
                    <td className="p-3 text-rose-400">-₹{Number(d.charges).toFixed(2)}</td>
                    <td className={`p-3 font-bold ${d.net_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {d.net_pnl >= 0 ? "+" : ""}₹{Number(d.net_pnl).toFixed(2)}
                    </td>
                    <td className="p-3">{d.roi_pct}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subView === "radar" && (
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-100">Stocks Approaching Golden Retracement ({watchingRadar.length})</h3>
            <span className="text-[11px] font-mono text-slate-400">Waiting for bullish/bearish bounce candle</span>
          </div>
          {watchingRadar.length === 0 ? (
            <div className="p-6 text-center text-xs font-mono text-slate-500">No active Fibonacci pullbacks in 0.20–0.75 range right now.</div>
          ) : (
            <div className="divide-y divide-slate-800/80">
              {watchingRadar.map((w) => (
                <div key={w.symbol} className="p-4 flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-sm text-white">{w.symbol}</span>
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-amber-300">
                        {w.watch_side} WATCH · {w.retrace_pct}% Retrace
                      </span>
                      <span className="text-[11px] font-mono text-slate-400">LTP ₹{w.price} • Impulse {w.span_pct}%</span>
                    </div>
                    <div className="text-[11px] font-mono text-slate-400">{w.fib_proof?.detail}</div>
                  </div>
                  <button
                    onClick={() => setInspected(w)}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-mono flex items-center gap-1.5 cursor-pointer"
                  >
                    <Eye className="w-3.5 h-3.5" />
                    <span>View Fib Chart</span>
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {inspected && <FibonacciChartModal item={inspected} onClose={() => setInspected(null)} />}
    </div>
  );
};

