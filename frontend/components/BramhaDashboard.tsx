"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiUrl } from "@/lib/api";
import {
  Sparkles,
  RefreshCw,
  Power,
  ShieldCheck,
  TrendingUp,
  TrendingDown,
  Target,
  Eye,
  X,
  CheckCircle2,
  XCircle,
  Clock,
  RotateCcw,
  Activity,
  BarChart2,
} from "lucide-react";

interface ChartBar {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  vwap: number;
  supertrend: number;
  st_dir: number;
  macd: number;
  macd_signal: number;
  macd_hist: number;
  is_trigger: boolean;
  trigger_side?: string | null;
}

interface IndicatorProof {
  trigger_candle_time: string;
  latest_candle_time: string;
  trigger_candle_price: number;
  bars_since_crossover?: number | null;
  crossover_freshness: string;
  supertrend: {
    passed: boolean;
    direction: string;
    value: number;
    distance_pct: number;
    flipped_bars_ago: number;
    detail: string;
  };
  vwap: {
    passed: boolean;
    value: number;
    distance_pct: number;
    distance_atr: number;
    detail: string;
  };
  macd: {
    passed: boolean;
    prev_macd: number;
    prev_signal: number;
    curr_macd: number;
    curr_signal: number;
    histogram: number;
    cross_type: string;
    detail: string;
  };
}

interface InspectedItem {
  symbol: string;
  side?: string;
  signal?: string;
  price?: number;
  entry_price?: number;
  stop_loss?: number;
  target_1?: number;
  target_price?: number;
  target_2?: number;
  trigger_candle_time?: string;
  entry_proof?: IndicatorProof;
  chart_bars?: ChartBar[];
}

const BramhaChartModal: React.FC<{
  item: InspectedItem;
  onClose: () => void;
}> = ({ item, onClose }) => {
  const bars = item.chart_bars || [];
  const proof = item.entry_proof;
  const sideLabel = item.side || (item.signal === "SELL" ? "SELL" : "BUY");
  const entryPx = item.entry_price ?? item.price ?? (bars.length ? bars[bars.length - 1].close : 0);
  const t2Px = item.target_price ?? item.target_2;

  // SVG layout math for Price + SuperTrend + VWAP (top) and MACD Crossover (bottom)
  const W = 820;
  const H1 = 240;
  const H2 = 135;
  const PAD_L = 58;
  const PAD_R = 68;
  const plotW = W - PAD_L - PAD_R;

  let minP = Infinity;
  let maxP = -Infinity;
  for (const b of bars) {
    minP = Math.min(minP, b.low, b.vwap, b.supertrend);
    maxP = Math.max(maxP, b.high, b.vwap, b.supertrend);
  }
  if (item.stop_loss) {
    minP = Math.min(minP, item.stop_loss);
    maxP = Math.max(maxP, item.stop_loss);
  }
  if (t2Px) {
    minP = Math.min(minP, t2Px);
    maxP = Math.max(maxP, t2Px);
  }
  if (!Number.isFinite(minP) || !Number.isFinite(maxP) || minP === maxP) {
    minP = entryPx * 0.99;
    maxP = entryPx * 1.01;
  }
  const padP = (maxP - minP) * 0.08;
  minP -= padP;
  maxP += padP;

  const yPrice = (v: number) => 16 + ((maxP - v) / Math.max(maxP - minP, 0.01)) * (H1 - 36);
  const xAt = (idx: number) =>
    PAD_L + ((idx + 0.5) / Math.max(bars.length, 1)) * plotW;

  let minM = 0;
  let maxM = 0;
  for (const b of bars) {
    minM = Math.min(minM, b.macd, b.macd_signal, b.macd_hist);
    maxM = Math.max(maxM, b.macd, b.macd_signal, b.macd_hist);
  }
  const spanM = Math.max(maxM - minM, 0.05);
  minM -= spanM * 0.15;
  maxM += spanM * 0.15;
  const yMacd = (v: number) => 12 + ((maxM - v) / Math.max(maxM - minM, 0.001)) * (H2 - 28);

  const vwapPoints = bars.map((b, i) => `${xAt(i).toFixed(1)},${yPrice(b.vwap).toFixed(1)}`).join(" ");
  const macdPoints = bars.map((b, i) => `${xAt(i).toFixed(1)},${yMacd(b.macd).toFixed(1)}`).join(" ");
  const sigPoints = bars.map((b, i) => `${xAt(i).toFixed(1)},${yMacd(b.macd_signal).toFixed(1)}`).join(" ");

  const triggerIdx = bars.findIndex((b) => b.is_trigger);
  const barWidth = Math.max(4, Math.min(14, (plotW / Math.max(bars.length, 1)) * 0.62));

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 overflow-y-auto">
      <div className="w-full max-w-4xl rounded-2xl bg-slate-950 border border-slate-800 shadow-2xl overflow-hidden my-4">
        {/* Modal Header */}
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
              {sideLabel} • 3/3 CONFLUENCE PROOF
            </span>
            {proof?.trigger_candle_time && (
              <span className="text-xs font-mono px-2 py-0.5 rounded bg-amber-950/70 text-amber-300 border border-amber-700/60">
                📍 Entry Candle: {proof.trigger_candle_time} IST @ ₹{proof.trigger_candle_price}
              </span>
            )}
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {/* 5m Chart with SuperTrend + VWAP + MACD Crossover Highlight */}
          {bars.length > 0 ? (
            <div className="rounded-xl bg-[#070b14] border border-slate-800/90 p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-400 px-1">
                <span>5m Candles + SuperTrend(10,3) + Session VWAP + MACD(12,26,9) Crossover</span>
                <div className="flex items-center gap-3">
                  <span className="text-emerald-400">● ST Bullish</span>
                  <span className="text-rose-400">● ST Bearish</span>
                  <span className="text-cyan-400">--- VWAP</span>
                  <span className="text-amber-300">★ Exact Trigger Candle</span>
                </div>
              </div>

              {/* Price Pane SVG */}
              <svg viewBox={`0 0 ${W} ${H1}`} className="w-full h-56 overflow-visible">
                {/* Horizontal grid */}
                {[0.2, 0.5, 0.8].map((r) => {
                  const pVal = minP + (maxP - minP) * r;
                  const y = yPrice(pVal);
                  return (
                    <g key={r}>
                      <line x1={PAD_L} y1={y} x2={W - PAD_R} y2={y} stroke="#1e293b" strokeDasharray="3,3" />
                      <text x={PAD_L - 6} y={y + 3} textAnchor="end" fontSize="10" fill="#64748b" fontFamily="monospace">
                        {pVal.toFixed(1)}
                      </text>
                    </g>
                  );
                })}

                {/* Entry / SL / T1 / T2 levels */}
                {entryPx > 0 && (
                  <g>
                    <line x1={PAD_L} y1={yPrice(entryPx)} x2={W - PAD_R} y2={yPrice(entryPx)} stroke="#f59e0b" strokeDasharray="4,4" strokeWidth="1" />
                    <text x={W - PAD_R + 4} y={yPrice(entryPx) + 3} fontSize="9.5" fill="#fbbf24" fontFamily="monospace">
                      ENT {entryPx.toFixed(1)}
                    </text>
                  </g>
                )}
                {item.stop_loss && (
                  <g>
                    <line x1={PAD_L} y1={yPrice(item.stop_loss)} x2={W - PAD_R} y2={yPrice(item.stop_loss)} stroke="#ef4444" strokeDasharray="3,3" strokeWidth="1" />
                    <text x={W - PAD_R + 4} y={yPrice(item.stop_loss) + 3} fontSize="9.5" fill="#f87171" fontFamily="monospace">
                      SL {item.stop_loss.toFixed(1)}
                    </text>
                  </g>
                )}
                {t2Px && (
                  <g>
                    <line x1={PAD_L} y1={yPrice(t2Px)} x2={W - PAD_R} y2={yPrice(t2Px)} stroke="#10b981" strokeDasharray="3,3" strokeWidth="1" />
                    <text x={W - PAD_R + 4} y={yPrice(t2Px) + 3} fontSize="9.5" fill="#34d399" fontFamily="monospace">
                      T2 {t2Px.toFixed(1)}
                    </text>
                  </g>
                )}

                {/* Trigger Candle Highlight Column */}
                {triggerIdx >= 0 && (
                  <rect
                    x={xAt(triggerIdx) - barWidth}
                    y={6}
                    width={barWidth * 2}
                    height={H1 - 24}
                    fill="#f59e0b"
                    fillOpacity="0.14"
                    stroke="#f59e0b"
                    strokeOpacity="0.45"
                    rx="4"
                  />
                )}

                {/* VWAP Line */}
                <polyline fill="none" stroke="#22d3ee" strokeWidth="1.6" strokeDasharray="5,3" points={vwapPoints} />

                {/* SuperTrend Segment Line (green / red per bar direction) */}
                {bars.map((b, i) => {
                  if (i === 0) return null;
                  const prev = bars[i - 1];
                  return (
                    <line
                      key={`st-${i}`}
                      x1={xAt(i - 1)}
                      y1={yPrice(prev.supertrend)}
                      x2={xAt(i)}
                      y2={yPrice(b.supertrend)}
                      stroke={b.st_dir === 1 ? "#10b981" : "#f43f5e"}
                      strokeWidth="2.2"
                    />
                  );
                })}

                {/* Candlesticks */}
                {bars.map((b, i) => {
                  const x = xAt(i);
                  const isUp = b.close >= b.open;
                  const col = isUp ? "#10b981" : "#f43f5e";
                  const topY = yPrice(Math.max(b.open, b.close));
                  const botY = yPrice(Math.min(b.open, b.close));
                  const bodyH = Math.max(2, botY - topY);
                  return (
                    <g key={`c-${i}`}>
                      <line x1={x} y1={yPrice(b.high)} x2={x} y2={yPrice(b.low)} stroke={col} strokeWidth="1.3" />
                      <rect
                        x={x - barWidth / 2}
                        y={topY}
                        width={barWidth}
                        height={bodyH}
                        fill={col}
                        stroke={b.is_trigger ? "#fbbf24" : col}
                        strokeWidth={b.is_trigger ? 2 : 0.6}
                        rx="1.2"
                      />
                      {b.is_trigger && (
                        <g>
                          <text
                            x={x}
                            y={Math.max(12, yPrice(b.high) - 8)}
                            textAnchor="middle"
                            fontSize="11"
                            fontWeight="bold"
                            fill="#fbbf24"
                            fontFamily="monospace"
                          >
                            ★ {b.trigger_side} @ {b.time}
                          </text>
                        </g>
                      )}
                      {i % Math.max(1, Math.floor(bars.length / 6)) === 0 && (
                        <text x={x} y={H1 - 4} textAnchor="middle" fontSize="9.5" fill="#64748b" fontFamily="monospace">
                          {b.time}
                        </text>
                      )}
                    </g>
                  );
                })}
              </svg>

              {/* Bottom Subplot: MACD(12,26,9) Crossover Proof */}
              <div className="pt-1 border-t border-slate-800/70">
                <div className="flex items-center justify-between text-[10px] font-mono text-slate-400 px-1 mb-1">
                  <span>MACD (12, 26, 9) Crossover Subplot</span>
                  <div className="flex items-center gap-3">
                    <span className="text-sky-400">━ MACD Line</span>
                    <span className="text-orange-400">━ Signal Line</span>
                    <span className="text-amber-300">◎ Exact Cross Point</span>
                  </div>
                </div>
                <svg viewBox={`0 0 ${W} ${H2}`} className="w-full h-32 overflow-visible">
                  <line x1={PAD_L} y1={yMacd(0)} x2={W - PAD_R} y2={yMacd(0)} stroke="#334155" strokeWidth="1" />
                  <text x={PAD_L - 6} y={yMacd(0) + 3} textAnchor="end" fontSize="9.5" fill="#64748b" fontFamily="monospace">
                    0.0
                  </text>

                  {triggerIdx >= 0 && (
                    <rect
                      x={xAt(triggerIdx) - barWidth}
                      y={4}
                      width={barWidth * 2}
                      height={H2 - 12}
                      fill="#f59e0b"
                      fillOpacity="0.14"
                      rx="3"
                    />
                  )}

                  {/* Histogram */}
                  {bars.map((b, i) => {
                    const x = xAt(i);
                    const y0 = yMacd(0);
                    const yH = yMacd(b.macd_hist);
                    const hTop = Math.min(y0, yH);
                    const hHeight = Math.max(1.5, Math.abs(yH - y0));
                    return (
                      <rect
                        key={`hist-${i}`}
                        x={x - barWidth * 0.4}
                        y={hTop}
                        width={barWidth * 0.8}
                        height={hHeight}
                        fill={b.macd_hist >= 0 ? "#10b98166" : "#f43f5e66"}
                      />
                    );
                  })}

                  <polyline fill="none" stroke="#38bdf8" strokeWidth="1.8" points={macdPoints} />
                  <polyline fill="none" stroke="#fb923c" strokeWidth="1.6" points={sigPoints} />

                  {triggerIdx >= 0 && (
                    <circle
                      cx={xAt(triggerIdx)}
                      cy={yMacd(bars[triggerIdx].macd)}
                      r="5.5"
                      fill="#fbbf24"
                      stroke="#0f172a"
                      strokeWidth="2"
                    />
                  )}
                </svg>
              </div>
            </div>
          ) : (
            <div className="p-4 rounded-xl bg-slate-900 border border-slate-800 text-xs font-mono text-slate-400">
              5m bar series unavailable for chart rendering.
            </div>
          )}

          {/* Exact 3-Indicator Proof Breakdown */}
          {proof && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {/* Condition 1: SuperTrend */}
              <div
                className={`p-3.5 rounded-xl border ${
                  proof.supertrend.passed ? "bg-emerald-950/25 border-emerald-800/60" : "bg-rose-950/20 border-rose-800/50"
                }`}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-xs font-bold text-slate-200">1. SuperTrend (10,3)</span>
                  {proof.supertrend.passed ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-400" />
                  )}
                </div>
                <div className="text-xs font-mono font-bold text-slate-100">{proof.supertrend.direction}</div>
                <p className="text-[11px] text-slate-400 mt-1 font-mono">{proof.supertrend.detail}</p>
              </div>

              {/* Condition 2: VWAP Near Zone */}
              <div
                className={`p-3.5 rounded-xl border ${
                  proof.vwap.passed ? "bg-emerald-950/25 border-emerald-800/60" : "bg-rose-950/20 border-rose-800/50"
                }`}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-xs font-bold text-slate-200">2. Session VWAP Zone</span>
                  {proof.vwap.passed ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-400" />
                  )}
                </div>
                <div className="text-xs font-mono font-bold text-cyan-300">
                  VWAP ₹{proof.vwap.value} ({proof.vwap.distance_pct >= 0 ? "+" : ""}
                  {proof.vwap.distance_pct}%)
                </div>
                <p className="text-[11px] text-slate-400 mt-1 font-mono">{proof.vwap.detail}</p>
              </div>

              {/* Condition 3: MACD Crossover */}
              <div
                className={`p-3.5 rounded-xl border ${
                  proof.macd.passed ? "bg-emerald-950/25 border-emerald-800/60" : "bg-rose-950/20 border-rose-800/50"
                }`}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-xs font-bold text-slate-200">3. MACD (12,26,9) Cross</span>
                  {proof.macd.passed ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-400" />
                  )}
                </div>
                <div className="text-xs font-mono font-bold text-amber-300">{proof.crossover_freshness}</div>
                <p className="text-[11px] text-slate-400 mt-1 font-mono">{proof.macd.detail}</p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const BramhaDashboard: React.FC = () => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [subView, setSubView] = useState<"signals" | "ledger" | "radar">("signals");
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [inspected, setInspected] = useState<InspectedItem | null>(null);

  const fetchDashboard = useCallback(async (force = false) => {
    try {
      setLoading(true);
      const res = await fetch(apiUrl(`/api/v1/market/bramha/dashboard?force_refresh=${force}`));
      if (res.ok) {
        const json = await res.json();
        setData(json);
      }
    } catch (e) {
      // handled in UI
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
    const res = await fetch(apiUrl("/api/v1/market/bramha/toggle-auto"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) fetchDashboard(false);
  };

  const handleToggleChopGuard = async () => {
    const res = await fetch(apiUrl("/api/v1/market/bramha/toggle-chop-guard"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) fetchDashboard(true);
  };

  const handleToggleMtf = async () => {
    const res = await fetch(apiUrl("/api/v1/market/bramha/toggle-mtf"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) fetchDashboard(true);
  };

  const handleClosePosition = async (positionId: string) => {
    const res = await fetch(apiUrl("/api/v1/market/bramha/close-position"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ position_id: positionId }),
    });
    if (res.ok) fetchDashboard(false);
  };

  const handleReset = async () => {
    if (!window.confirm("Reset Bramha ₹50,000 paper wallet & ledger?")) return;
    const res = await fetch(apiUrl("/api/v1/market/bramha/reset"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ budget: 50000 }),
    });
    if (res.ok) fetchDashboard(true);
  };

  const summary = data?.summary || {};
  const openPositions: any[] = summary.open_positions || [];
  const confirmedSignals: any[] = data?.confirmed_signals || [];
  const formingRadar: any[] = data?.forming_radar || [];
  const daywisePnl: any[] = data?.daywise_pnl || [];
  const todayClosed: any[] = summary.today_closed_trades || [];

  return (
    <div className="space-y-6">
      {/* Top Bramha Header */}
      <div className="p-4 rounded-xl bg-gradient-to-r from-slate-900/95 via-amber-950/20 to-slate-900/95 border border-amber-800/40 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-amber-950/80 border border-amber-600/50 flex items-center justify-center text-amber-400">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-black text-base text-white tracking-tight">Bramha — NIFTY 100 Triple Confluence</h2>
              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60">
                ST(10,3) + VWAP + MACD(12,26,9)
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 text-cyan-300 border border-slate-700">
                5m UPSTOX LIVE
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5 font-mono">
              Scanned: {data?.universe_count || 100} NIFTY 100 • Analyzed: {data?.candles_analyzed_count || 0} stocks • Last Scan: {data?.last_scan_ist || "Syncing..."} • NIFTY Trend: {data?.nifty_trend || "NEUTRAL"}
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
            <span>{summary.auto_trading_enabled !== false ? "BRAMHA AUTO: ARMED" : "BRAMHA AUTO: PAUSED"}</span>
          </button>

          <button
            onClick={handleToggleChopGuard}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer border ${
              summary.chop_guard_enabled !== false
                ? "bg-cyan-950/80 text-cyan-300 border-cyan-700/70"
                : "bg-slate-800 text-slate-400 border-slate-700"
            }`}
            title="Filter out low RVOL (<1.2x), Lunch Chop (11:30-13:15), and counter-NIFTY entries"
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
            title="Require 15m SuperTrend Trend Confirmation before taking 5m entry"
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
            title="Force Scan NIFTY 100 Now"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-amber-400" : ""}`} />
          </button>

          <button
            onClick={handleReset}
            className="p-2 rounded-lg bg-slate-900 hover:bg-rose-950/50 border border-slate-800 text-slate-400 hover:text-rose-300 cursor-pointer"
            title="Reset Bramha Wallet"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* 4 Key Metrics + Total Overall Profit/Loss */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
          <span className="text-xs font-mono text-slate-400">Total Profit / Loss (All-Time Net)</span>
          <div
            className={`text-2xl font-black font-mono mt-1 ${
              (summary.total_net_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {(summary.total_net_pnl ?? 0) >= 0 ? "+" : ""}₹{(summary.total_net_pnl ?? 0).toFixed(2)}
          </div>
          <div className="text-[11px] font-mono text-slate-400 mt-1.5 flex justify-between">
            <span>ROI: {summary.total_roi_pct ?? 0}%</span>
            <span>Equity: ₹{(summary.net_equity ?? 50000).toLocaleString("en-IN")}</span>
          </div>
        </div>

        <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800">
          <span className="text-xs font-mono text-slate-400">Today Total P&amp;L (Realized + MTM)</span>
          <div
            className={`text-2xl font-black font-mono mt-1 ${
              (summary.today_total_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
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
          <span className="text-xs font-mono text-slate-400">Wallet &amp; NIFTY 100 Radar</span>
          <div className="text-2xl font-black font-mono text-amber-300 mt-1">
            {confirmedSignals.length} <span className="text-sm font-normal text-slate-400">3/3 Ready</span>
          </div>
          <div className="text-[11px] font-mono text-slate-400 mt-1.5 flex justify-between">
            <span>Open: {openPositions.length}</span>
            <span>Avail: ₹{(summary.available_balance ?? 50000).toLocaleString("en-IN")}</span>
          </div>
        </div>
      </div>

      {/* Sub-Navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        <button
          onClick={() => setSubView("signals")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-bold cursor-pointer ${
            subView === "signals" ? "bg-amber-600 text-white" : "bg-slate-900 text-slate-400 border border-slate-800"
          }`}
        >
          🔱 Open Trades &amp; 3/3 Entries ({openPositions.length + confirmedSignals.length})
        </button>
        <button
          onClick={() => setSubView("ledger")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-bold cursor-pointer ${
            subView === "ledger" ? "bg-amber-600 text-white" : "bg-slate-900 text-slate-400 border border-slate-800"
          }`}
        >
          📒 Today&apos;s Profit &amp; Entry Proof Ledger ({todayClosed.length})
        </button>
        <button
          onClick={() => setSubView("radar")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-bold cursor-pointer ${
            subView === "radar" ? "bg-amber-600 text-white" : "bg-slate-900 text-slate-400 border border-slate-800"
          }`}
        >
          📡 2/3 Forming Watchlist ({formingRadar.length})
        </button>
      </div>

      {/* SUBVIEW 1: OPEN POSITIONS + 3/3 CONFIRMED SIGNALS */}
      {subView === "signals" && (
        <div className="space-y-6">
          {/* Open Positions with exact Where-It-Triggered proof */}
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-emerald-400" />
                <h3 className="text-sm font-bold text-slate-100">Active Bramha Positions ({openPositions.length})</h3>
              </div>
              <span className="text-[11px] font-mono text-slate-400">
                Click &quot;Where Entry Triggered&quot; on any trade to inspect exact 5m SuperTrend + VWAP + MACD Crossover
              </span>
            </div>

            {openPositions.length === 0 ? (
              <div className="p-6 text-center text-xs font-mono text-slate-500">
                Abhi koi open Bramha position nahi hai — jaise hi NIFTY 100 mein teeno indicators (SuperTrend + Near VWAP + MACD Cross) match honge, auto-entry yahin dikhegi.
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {openPositions.map((pos) => (
                  <div key={pos.position_id} className="p-4 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1.5 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-black text-sm text-white">{pos.symbol}</span>
                        <span
                          className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded ${
                            pos.side === "BUY" ? "bg-emerald-950 text-emerald-300 border border-emerald-700" : "bg-rose-950 text-rose-300 border border-rose-700"
                          }`}
                        >
                          {pos.side} {pos.quantity} Qty
                        </span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-950/70 text-amber-300 border border-amber-700/60">
                          📍 Trigger Candle: {pos.trigger_candle_time || "--"} IST
                        </span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-cyan-300">
                          {pos.trailing_stage}
                        </span>
                      </div>

                      <div className="text-xs font-mono text-slate-300">
                        Entry: ₹{pos.entry_price} → LTP: ₹{pos.current_price} | SL: ₹{pos.stop_loss} | T1: ₹{pos.target_1} | T2: ₹{pos.target_price}
                      </div>

                      {pos.entry_proof && (
                        <div className="text-[11px] font-mono text-slate-400 space-y-0.5 bg-slate-950/70 p-2.5 rounded-lg border border-slate-800/80">
                          <div>✅ <span className="text-emerald-300">SuperTrend:</span> {pos.entry_proof.supertrend?.detail}</div>
                          <div>✅ <span className="text-cyan-300">VWAP Zone:</span> {pos.entry_proof.vwap?.detail}</div>
                          <div>✅ <span className="text-amber-300">MACD Cross:</span> {pos.entry_proof.macd?.detail}</div>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-col items-end gap-2">
                      <div className={`text-lg font-black font-mono ${pos.unrealized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                        {pos.unrealized_pnl >= 0 ? "+" : ""}₹{Number(pos.unrealized_pnl).toFixed(2)} ({pos.pnl_pct}%)
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setInspected(pos)}
                          className="px-3 py-1.5 rounded-lg bg-amber-600/90 hover:bg-amber-500 text-white text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>Where Entry Triggered</span>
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

          {/* Live 3/3 Confirmed NIFTY 100 Setups */}
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Target className="w-4 h-4 text-amber-400" />
                <h3 className="text-sm font-bold text-slate-100">
                  Live NIFTY 100 3/3 Confirmed Signals ({confirmedSignals.length})
                </h3>
              </div>
              <span className="text-[11px] font-mono text-slate-400">All 3 indicators aligned on 5m Upstox candles</span>
            </div>

            {confirmedSignals.length === 0 ? (
              <div className="p-6 text-center text-xs font-mono text-slate-500">
                Abhi NIFTY 100 mein koi stock 3/3 exact crossover par nahi hai. Niche &quot;2/3 Forming Watchlist&quot; tab mein paas aane wale stocks dekh sakte hain.
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {confirmedSignals.map((sig) => (
                  <div key={sig.symbol} className="p-4 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1.5 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-black text-sm text-white">{sig.symbol}</span>
                        <span className="text-[10px] font-mono text-slate-400">{sig.sector}</span>
                        <span
                          className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded ${
                            sig.signal === "BUY" ? "bg-emerald-950 text-emerald-300 border border-emerald-700" : "bg-rose-950 text-rose-300 border border-rose-700"
                          }`}
                        >
                          {sig.signal} 3/3 • {sig.cross_type}
                        </span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-950/70 text-amber-300 border border-amber-700/60">
                          📍 Candle {sig.entry_proof?.trigger_candle_time} IST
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
                        Price: ₹{sig.price} | ST: ₹{sig.supertrend} | VWAP: ₹{sig.vwap} ({sig.vwap_dist_pct >= 0 ? "+" : ""}{sig.vwap_dist_pct}%) | PB-Vol: {sig.trigger_pullback_rvol ?? sig.pullback_rvol ?? sig.rvol}x | Bars: {sig.candle_count || 0}{sig.is_multiday_warmed ? " (TV Sync)" : ""} | SL: ₹{sig.stop_loss} → T1: ₹{sig.target_1} / T2: ₹{sig.target_2}
                      </div>
                      <div className="text-[11px] font-mono text-slate-400">
                        {sig.entry_proof?.macd?.detail}
                      </div>
                    </div>

                    <button
                      onClick={() => setInspected(sig)}
                      className="px-3.5 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-mono font-bold flex items-center gap-1.5 cursor-pointer"
                    >
                      <BarChart2 className="w-4 h-4" />
                      <span>Inspect 5m Proof Chart</span>
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUBVIEW 2: TODAY ENTRY/EXIT & DAY-WISE P&L LEDGER */}
      {subView === "ledger" && (
        <div className="space-y-4">
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-100">Today&apos;s Bramha Entries &amp; Exits ({todayClosed.length})</h3>
              <span className="text-xs font-mono text-slate-400">
                Net Realized: ₹{(summary.today_realized_pnl ?? 0).toFixed(2)}
              </span>
            </div>
            {todayClosed.length === 0 ? (
              <div className="p-6 text-center text-xs font-mono text-slate-500">No closed Bramha trades today yet.</div>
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
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-amber-300">
                          📍 Triggered {t.trigger_candle_time || "--"} IST
                        </span>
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
                      {t.entry_proof && (
                        <button
                          onClick={() => setInspected(t)}
                          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-amber-600 text-slate-200 hover:text-white text-xs font-mono flex items-center gap-1.5 cursor-pointer"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>Entry Proof</span>
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Day-Wise P&L Table */}
          <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead className="bg-slate-950 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="p-3">DATE</th>
                  <th className="p-3">TRADES</th>
                  <th className="p-3">W / L</th>
                  <th className="p-3">WIN RATE</th>
                  <th className="p-3">GROSS P&amp;L</th>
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

      {/* SUBVIEW 3: 2/3 FORMING WATCHLIST */}
      {subView === "radar" && (
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-100">Stocks Near Entry (2/3 Confluence Forming)</h3>
            <span className="text-[11px] font-mono text-slate-400">Waiting on final 3rd indicator match before entry</span>
          </div>
          {formingRadar.length === 0 ? (
            <div className="p-6 text-center text-xs font-mono text-slate-500">No 2/3 forming setups scanned right now.</div>
          ) : (
            <div className="divide-y divide-slate-800/80">
              {formingRadar.map((item) => (
                <div key={item.symbol} className="p-4 flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-sm text-white">{item.symbol}</span>
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-amber-300">
                        2/3 {item.dominant_side} FORMING
                      </span>
                      <span className="text-[11px] font-mono text-slate-400">LTP ₹{item.price} • RVOL {item.rvol}x</span>
                    </div>
                    <div className="flex flex-wrap gap-2 text-[11px] font-mono">
                      <span className={item.entry_proof?.supertrend?.passed ? "text-emerald-400" : "text-rose-400"}>
                        {item.entry_proof?.supertrend?.passed ? "✓" : "✗"} SuperTrend
                      </span>
                      <span className={item.entry_proof?.vwap?.passed ? "text-emerald-400" : "text-rose-400"}>
                        {item.entry_proof?.vwap?.passed ? "✓" : "✗"} VWAP ({item.vwap_dist_pct}%)
                      </span>
                      <span className={item.entry_proof?.macd?.passed ? "text-emerald-400" : "text-rose-400"}>
                        {item.entry_proof?.macd?.passed ? "✓" : "✗"} MACD Cross
                      </span>
                    </div>
                  </div>
                  <button
                    onClick={() => setInspected(item)}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-mono flex items-center gap-1.5 cursor-pointer"
                  >
                    <Eye className="w-3.5 h-3.5" />
                    <span>View 5m Chart</span>
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Visual Proof Modal */}
      {inspected && <BramhaChartModal item={inspected} onClose={() => setInspected(null)} />}
    </div>
  );
};

