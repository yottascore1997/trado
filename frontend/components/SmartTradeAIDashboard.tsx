"use client";

import React, { useState, useEffect, useCallback } from "react";
import { apiUrl } from "@/lib/api";
import {
  Cpu,
  TrendingUp,
  TrendingDown,
  Activity,
  ShieldCheck,
  Target,
  Clock,
  RefreshCw,
  Layers,
  CheckCircle2,
  XCircle,
  Send,
  BarChart2,
  Sparkles,
  AlertTriangle,
  Eye,
} from "lucide-react";

const INDEX_PRESETS = ["NIFTY 50", "BANK NIFTY"];

export const SmartTradeAIDashboard: React.FC = () => {
  const [symbol, setSymbol] = useState<string>("NIFTY 50");
  const [capital, setCapital] = useState<number>(100000);
  const [riskPct, setRiskPct] = useState<number>(1.0);
  const [slippagePct, setSlippagePct] = useState<number>(0.02);

  const [overview, setOverview] = useState<any>(null);
  const [watchlist, setWatchlist] = useState<any[]>([]);
  const [scanMeta, setScanMeta] = useState<{
    scan_phase?: string;
    phase_message?: string;
    universe_scanned?: number;
    qualified_stocks_count?: number;
  }>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [watchlistLoading, setWatchlistLoading] = useState<boolean>(false);
  const [subView, setSubView] = useState<"today_trades" | "watchlist" | "candles" | "backtest" | "phases">("today_trades");
  const [telegramResult, setTelegramResult] = useState<any>(null);
  const [sendingAlert, setSendingAlert] = useState<boolean>(false);
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);

  const fetchOverview = useCallback(async () => {
    try {
      setLoading(true);
      const url = apiUrl(
        `/api/v1/market/smarttrade/overview?symbol=${encodeURIComponent(symbol)}&capital=${capital}&risk_pct=${riskPct}&slippage_pct=${slippagePct}`
      );
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setOverview(data);
      }
    } catch (e) {
      // handled gracefully in UI
    } finally {
      setLoading(false);
    }
  }, [symbol, capital, riskPct, slippagePct]);

  const fetchWatchlist = useCallback(async () => {
    try {
      setWatchlistLoading(true);
      const res = await fetch(apiUrl("/api/v1/market/smarttrade/watchlist"));
      if (res.ok) {
        const data = await res.json();
        setWatchlist(data.watchlist || []);
        setScanMeta({
          scan_phase: data.scan_phase,
          phase_message: data.phase_message,
          universe_scanned: data.universe_scanned,
          qualified_stocks_count: data.qualified_stocks_count,
        });
      }
    } catch (e) {
    } finally {
      setWatchlistLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchOverview();
  }, [fetchOverview]);

  useEffect(() => {
    fetchWatchlist();
  }, [fetchWatchlist]);

  // Auto-refresh every 15 seconds for live Upstox 5m prediction & NIFTY 100 updates
  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(() => {
      fetchOverview();
      fetchWatchlist();
    }, 15000);
    return () => clearInterval(timer);
  }, [autoRefresh, fetchOverview, fetchWatchlist]);

  const handleSendTelegram = async () => {
    try {
      setSendingAlert(true);
      const res = await fetch(apiUrl("/api/v1/market/smarttrade/telegram-alert"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol }),
      });
      if (res.ok) {
        const data = await res.json();
        setTelegramResult(data);
      }
    } catch (e) {
    } finally {
      setSendingAlert(false);
    }
  };

  const handleCloseLiveTrade = async (tradeId: string) => {
    try {
      const res = await fetch(apiUrl("/api/v1/market/smarttrade/close-trade"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trade_id: tradeId }),
      });
      if (res.ok) {
        fetchOverview();
      }
    } catch (e) {}
  };

  const handleResetToday = async () => {
    try {
      const res = await fetch(apiUrl("/api/v1/market/smarttrade/reset-today"), {
        method: "POST",
      });
      if (res.ok) {
        fetchOverview();
      }
    } catch (e) {}
  };

  const pred = overview?.prediction;
  const diag = overview?.model_diagnostics;
  const bt = overview?.backtest_report;
  const todayLedger = overview?.today_ledger;
  const ind = pred?.indicators;
  const opt = pred?.options_strategy;
  const recentCandles = overview?.recent_5m_candles || [];
  const phases = overview?.phases || [];

  const isBuy = pred?.trade_signal === "BUY";
  const isSell = pred?.trade_signal === "SELL";

  // SVG equity curve path builder
  const buildEquityPath = (pts: Array<{ equity: number }>) => {
    if (!pts || pts.length < 2) return "";
    const vals = pts.map((p) => p.equity);
    const minV = Math.min(...vals);
    const maxV = Math.max(...vals);
    const span = Math.max(maxV - minV, 1);
    const w = 600;
    const h = 120;
    return pts
      .map((p, i) => {
        const x = (i / (pts.length - 1)) * w;
        const y = h - ((p.equity - minV) / span) * (h - 16) - 8;
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  };

  return (
    <div className="space-y-6">
      {/* Top SmartTrade AI Header & Market Controls */}
      <div className="p-5 rounded-xl bg-gradient-to-br from-slate-900 via-[#0d1424] to-slate-950 border border-purple-500/30 shadow-xl space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-purple-500 to-cyan-500 flex items-center justify-center shadow-lg shadow-purple-500/20">
                <Cpu className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-lg font-extrabold tracking-tight text-white">
                    SmartTrade AI
                  </h2>
                  <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-purple-500/20 text-purple-300 border border-purple-500/40">
                    5M CANDLE ML ENGINE
                  </span>
                  {overview?.data_source && (
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-950/70 text-cyan-300 border border-cyan-800/60">
                      {overview.data_source}
                    </span>
                  )}
                  {overview && (
                    <span
                      className={`text-[10px] font-mono px-2 py-0.5 rounded border ${
                        overview.upstox_live_active
                          ? "bg-emerald-950/80 text-emerald-300 border-emerald-700/70"
                          : overview.upstox_token_configured
                          ? "bg-amber-950/70 text-amber-300 border-amber-700/60"
                          : "bg-rose-950/70 text-rose-300 border-rose-700/60"
                      }`}
                    >
                      {overview.upstox_live_active
                        ? "UPSTOX LIVE CONNECTED"
                        : overview.upstox_token_configured
                        ? "UPSTOX TOKEN SET (HISTORICAL / OFF-HOURS)"
                        : "UPSTOX TOKEN MISSING"}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-400">
                  NIFTY 50 • BANK NIFTY (Spot + F&amp;O Options) • NIFTY 100 Stocks — Quotes: 4s | 5m Candles: 60s | UI Auto-Refresh: 15s
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => setAutoRefresh((prev) => !prev)}
              className={`flex items-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-mono transition-colors cursor-pointer ${
                autoRefresh
                  ? "bg-emerald-950/60 border-emerald-700/70 text-emerald-300"
                  : "bg-slate-900 border-slate-700 text-slate-400"
              }`}
            >
              <Clock className="w-3.5 h-3.5" />
              <span>{autoRefresh ? "Auto: 15s ON" : "Auto: PAUSED"}</span>
            </button>
            <button
              onClick={handleSendTelegram}
              disabled={sendingAlert || !pred}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-mono text-cyan-300 transition-colors cursor-pointer disabled:opacity-50"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{sendingAlert ? "Sending..." : "Telegram Alert"}</span>
            </button>
            <button
              onClick={() => {
                fetchOverview();
                fetchWatchlist();
              }}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold transition-colors cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              <span>Refresh 5m Scan</span>
            </button>
          </div>
        </div>

        {/* Dynamic Market Pills: NIFTY 50, BANK NIFTY + Only Qualified NIFTY 100 Stocks */}
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800/80">
          <span className="text-[11px] font-mono text-slate-400 mr-1">MARKETS:</span>
          {INDEX_PRESETS.map((sym) => {
            const active = symbol === sym;
            return (
              <button
                key={sym}
                onClick={() => setSymbol(sym)}
                className={`px-3 py-1.5 rounded-lg text-xs font-mono font-semibold transition-all cursor-pointer border ${
                  active
                    ? "bg-purple-600/30 text-purple-200 border-purple-400 shadow-sm shadow-purple-500/20"
                    : "bg-slate-900 text-cyan-300 border-cyan-900/60 hover:border-cyan-600"
                }`}
              >
                {sym}
              </button>
            );
          })}
          <span className="text-[10px] font-mono text-slate-500 px-1">|</span>
          <span className="text-[11px] font-mono text-emerald-400">
            NIFTY 100 ({scanMeta.qualified_stocks_count ?? 0} Qualified):
          </span>
          {watchlist
            .filter((w) => w.category === "NSE_STOCK")
            .map((w) => {
              const active = symbol === w.symbol;
              return (
                <button
                  key={w.symbol}
                  onClick={() => setSymbol(w.symbol)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-mono font-semibold transition-all cursor-pointer border ${
                    active
                      ? "bg-purple-600/30 text-purple-200 border-purple-400 shadow-sm shadow-purple-500/20"
                      : "bg-emerald-950/40 text-emerald-300 border-emerald-800/60 hover:border-emerald-500"
                  }`}
                >
                  {w.symbol} • {w.action_label}
                </button>
              );
            })}
          {watchlist.filter((w) => w.category === "NSE_STOCK").length === 0 && (
            <span className="text-[11px] font-mono text-slate-400 italic">
              {scanMeta.scan_phase === "ORB_DISCOVERY_915_930"
                ? "Scanning NIFTY 100 for 9:30 AM setups..."
                : "No NIFTY 100 stock qualifies for entry right now"}
            </span>
          )}
        </div>

        {scanMeta.phase_message && (
          <div className="px-3 py-2 rounded-lg bg-slate-950/90 border border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
            <span className="text-cyan-300">{scanMeta.phase_message}</span>
            <span className="text-slate-400">
              Universe: <strong className="text-white">NIFTY 100 ({scanMeta.universe_scanned || 100} stocks)</strong>
            </span>
          </div>
        )}

        {/* Simulator Parameters */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2">
          <label className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-950/80 border border-slate-800 text-xs font-mono">
            <span className="text-slate-400">Simulator Capital (₹)</span>
            <input
              type="number"
              min={5000}
              step={5000}
              value={capital}
              onChange={(e) => setCapital(Math.max(5000, Number(e.target.value) || 100000))}
              className="w-24 text-right bg-transparent text-cyan-300 font-bold outline-none"
            />
          </label>
          <label className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-950/80 border border-slate-800 text-xs font-mono">
            <span className="text-slate-400">Risk / Trade (%)</span>
            <input
              type="number"
              min={0.25}
              max={5}
              step={0.25}
              value={riskPct}
              onChange={(e) => setRiskPct(Math.max(0.25, Math.min(5, Number(e.target.value) || 1)))}
              className="w-20 text-right bg-transparent text-amber-300 font-bold outline-none"
            />
          </label>
          <label className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-950/80 border border-slate-800 text-xs font-mono">
            <span className="text-slate-400">Slippage / Leg (%)</span>
            <input
              type="number"
              min={0}
              max={0.5}
              step={0.01}
              value={slippagePct}
              onChange={(e) => setSlippagePct(Math.max(0, Math.min(0.5, Number(e.target.value) || 0.02)))}
              className="w-20 text-right bg-transparent text-rose-300 font-bold outline-none"
            />
          </label>
        </div>

        {telegramResult && (
          <div className="p-3 rounded-lg bg-slate-950 border border-cyan-800/60 text-xs font-mono space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-cyan-300 font-bold">{telegramResult.message}</span>
              <button
                onClick={() => setTelegramResult(null)}
                className="text-slate-400 hover:text-white cursor-pointer"
              >
                Dismiss
              </button>
            </div>
            <pre className="text-[11px] text-slate-300 whitespace-pre-wrap">{telegramResult.preview}</pre>
          </div>
        )}
      </div>

      {loading && !pred ? (
        <div className="p-12 rounded-xl bg-slate-900/70 border border-slate-800 text-center space-y-2">
          <RefreshCw className="w-6 h-6 text-purple-400 animate-spin mx-auto" />
          <p className="text-sm font-mono text-slate-300">
            Training 5-minute ML model &amp; running unseen walk-forward backtest for {symbol}...
          </p>
        </div>
      ) : pred ? (
        <>
          {/* Hero Prediction + Spot vs Options Strategy */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {/* Main 5m Prediction Card */}
            <div className="lg:col-span-2 p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xl font-black text-white">{pred.symbol}</span>
                    <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                      5m Timeframe
                    </span>
                    <span className="text-base font-mono font-bold text-cyan-300">
                      ₹{pred.price}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5">{pred.confirmation_reason}</p>
                </div>

                <div
                  className={`px-4 py-2 rounded-lg font-mono font-extrabold text-sm border ${
                    isBuy
                      ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/50"
                      : isSell
                      ? "bg-rose-500/20 text-rose-300 border-rose-500/50"
                      : "bg-amber-500/15 text-amber-300 border-amber-500/40"
                  }`}
                >
                  {pred.action_label}
                </div>
              </div>

              {/* Next Candle + Probability + Confidence */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                  <div className="text-[10px] font-mono text-slate-400 uppercase">Next 5m Candle</div>
                  <div
                    className={`text-base font-extrabold mt-1 flex items-center gap-1.5 ${
                      pred.next_candle === "GREEN"
                        ? "text-emerald-400"
                        : pred.next_candle === "RED"
                        ? "text-rose-400"
                        : "text-amber-300"
                    }`}
                  >
                    {pred.next_candle === "GREEN" ? (
                      <TrendingUp className="w-4 h-4" />
                    ) : pred.next_candle === "RED" ? (
                      <TrendingDown className="w-4 h-4" />
                    ) : (
                      <Activity className="w-4 h-4" />
                    )}
                    <span>{pred.next_candle}</span>
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                  <div className="text-[10px] font-mono text-slate-400 uppercase">Next Candle Prob</div>
                  <div className="text-base font-extrabold text-cyan-300 mt-1 font-mono">
                    {pred.dominant_probability_pct}% {pred.dominant_direction}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                  <div className="text-[10px] font-mono text-slate-400 uppercase">Model Confidence</div>
                  <div className="text-base font-extrabold text-purple-300 mt-1">
                    {pred.model_confidence}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                  <div className="text-[10px] font-mono text-slate-400 uppercase">Exit / Position</div>
                  <div className="text-base font-extrabold text-slate-100 mt-1 font-mono">
                    {pred.exit_status}
                  </div>
                </div>
              </div>

              {/* Entry, SL, Target 1 (1:1), Target 2 (1:2) */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-3 rounded-lg bg-slate-950/70 border border-slate-800">
                  <div className="text-[10px] font-mono text-slate-400">ENTRY (ON CONFIRMATION)</div>
                  <div className="text-sm font-mono font-bold text-white mt-1">₹{pred.entry_price}</div>
                </div>
                <div className="p-3 rounded-lg bg-rose-950/25 border border-rose-900/50">
                  <div className="text-[10px] font-mono text-rose-300">CALCULATED SL (ATR)</div>
                  <div className="text-sm font-mono font-bold text-rose-400 mt-1">₹{pred.stop_loss}</div>
                </div>
                <div className="p-3 rounded-lg bg-emerald-950/25 border border-emerald-900/50">
                  <div className="text-[10px] font-mono text-emerald-300">TARGET 1 (1:1 R:R)</div>
                  <div className="text-sm font-mono font-bold text-emerald-400 mt-1">₹{pred.target_1}</div>
                </div>
                <div className="p-3 rounded-lg bg-emerald-950/40 border border-emerald-700/60">
                  <div className="text-[10px] font-mono text-emerald-200">TARGET 2 (1:2 R:R)</div>
                  <div className="text-sm font-mono font-bold text-emerald-300 mt-1">₹{pred.target_2}</div>
                </div>
              </div>

              {/* Confirmation Checklist */}
              <div className="pt-2 border-t border-slate-800">
                <div className="text-[11px] font-mono text-slate-400 mb-2">
                  MULTI-INDICATOR CONFLUENCE GATEKEEPER (EXECUTES ONLY WHEN &ge; 5/6 PASS)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2">
                  {Object.entries(pred.confluence_checks || {}).map(([rule, passed]: [string, any]) => (
                    <div
                      key={rule}
                      className={`flex items-center gap-2 px-2.5 py-1.5 rounded-md border text-[11px] font-mono ${
                        passed
                          ? "bg-emerald-950/30 border-emerald-800/60 text-emerald-300"
                          : "bg-slate-950 border-slate-800 text-slate-400"
                      }`}
                    >
                      {passed ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      ) : (
                        <XCircle className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                      )}
                      <span className="truncate">{rule}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Right Column: Index F&O Options Strategy OR Equity Model Card */}
            <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-4">
              {opt ? (
                <>
                  <div className="flex items-center justify-between pb-2 border-b border-slate-800">
                    <div>
                      <h3 className="text-sm font-bold text-cyan-300">
                        Index F&amp;O Options Strategy
                      </h3>
                      <p className="text-[11px] text-slate-400">
                        Separate from Spot Index chart
                      </p>
                    </div>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300 border border-cyan-800">
                      Delta ~{opt.delta}
                    </span>
                  </div>

                  <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 space-y-1">
                    <div className="text-[10px] font-mono text-slate-400">CONTRACT</div>
                    <div className="text-sm font-mono font-bold text-white">{opt.contract_name}</div>
                    <div className="text-[11px] font-mono text-slate-400">
                      Lot Size: {opt.lot_size} • Est. Premium: ₹{opt.estimated_premium}
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5 text-xs font-mono">
                    <div className="p-2.5 rounded bg-slate-950 border border-slate-800">
                      <div className="text-[10px] text-slate-400">Option Entry</div>
                      <div className="font-bold text-white">₹{opt.option_entry}</div>
                    </div>
                    <div className="p-2.5 rounded bg-rose-950/30 border border-rose-900/50">
                      <div className="text-[10px] text-rose-300">Option SL (15%)</div>
                      <div className="font-bold text-rose-400">₹{opt.option_sl}</div>
                    </div>
                    <div className="p-2.5 rounded bg-emerald-950/30 border border-emerald-900/50">
                      <div className="text-[10px] text-emerald-300">Opt Target 1 (1:1)</div>
                      <div className="font-bold text-emerald-400">₹{opt.option_target_1}</div>
                    </div>
                    <div className="p-2.5 rounded bg-emerald-950/40 border border-emerald-700/60">
                      <div className="text-[10px] text-emerald-200">Opt Target 2 (1:2)</div>
                      <div className="font-bold text-emerald-300">₹{opt.option_target_2}</div>
                    </div>
                  </div>

                  <div className="p-2.5 rounded-lg bg-amber-950/20 border border-amber-800/50 text-[11px] text-amber-200/90 leading-relaxed">
                    <span className="font-bold text-amber-300">Risk/Lot: ₹{opt.risk_per_lot_rs}</span> — {opt.strategy_note}
                  </div>
                </>
              ) : (
                <>
                  <div className="flex items-center justify-between pb-2 border-b border-slate-800">
                    <h3 className="text-sm font-bold text-purple-300">ML Model Diagnostics</h3>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-purple-950 text-purple-300 border border-purple-800">
                      WALK-FORWARD
                    </span>
                  </div>
                  <div className="space-y-2.5 text-xs font-mono">
                    <div className="flex justify-between p-2.5 rounded bg-slate-950 border border-slate-800">
                      <span className="text-slate-400">Model</span>
                      <span className="text-slate-200 font-bold">{diag?.model_name}</span>
                    </div>
                    <div className="flex justify-between p-2.5 rounded bg-slate-950 border border-slate-800">
                      <span className="text-slate-400">Train / Unseen Bars</span>
                      <span className="text-cyan-300 font-bold">
                        {diag?.train_bars} / {diag?.unseen_bars}
                      </span>
                    </div>
                    <div className="flex justify-between p-2.5 rounded bg-slate-950 border border-slate-800">
                      <span className="text-slate-400">Unseen Test Accuracy</span>
                      <span className="text-emerald-400 font-bold">{diag?.unseen_accuracy_pct}%</span>
                    </div>
                    <div className="flex justify-between p-2.5 rounded bg-slate-950 border border-slate-800">
                      <span className="text-slate-400">Unseen Period</span>
                      <span className="text-slate-300">{diag?.unseen_range}</span>
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>

          {/* 9-Component Technical Structure Table */}
          <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-purple-400" />
                <span>Multi-Indicator Algorithm Structure (No Single-Indicator Dependency)</span>
              </h3>
              {diag && (
                <span className="text-[11px] font-mono text-slate-400">
                  ML Unseen Accuracy: <strong className="text-emerald-400">{diag.unseen_accuracy_pct}%</strong> ({diag.unseen_range})
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 text-xs font-mono">
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">RSI (14)</div>
                <div className="font-bold text-cyan-300 mt-1">{ind?.rsi_14}</div>
                <div className="text-[10px] text-slate-500">Momentum</div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">MACD Hist</div>
                <div className={`font-bold mt-1 ${(ind?.macd_hist || 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {ind?.macd_hist}
                </div>
                <div className="text-[10px] text-slate-500">Trend Conf</div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">VWAP</div>
                <div className="font-bold text-slate-200 mt-1">₹{ind?.vwap}</div>
                <div className="text-[10px] text-slate-500">{ind?.vwap_dist_pct}% dist</div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">EMA 9/21/50</div>
                <div className="font-bold text-purple-300 mt-1">{ind?.ema_trend}</div>
                <div className="text-[10px] text-slate-500 truncate">
                  {ind?.ema_9} / {ind?.ema_21}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">Volume Ratio</div>
                <div className="font-bold text-amber-300 mt-1">{ind?.volume_ratio}x</div>
                <div className="text-[10px] text-slate-500">vs 20m SMA</div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">Support / Res</div>
                <div className="font-bold text-slate-200 mt-1">₹{ind?.support}</div>
                <div className="text-[10px] text-slate-500">R: ₹{ind?.resistance}</div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">ATR (14)</div>
                <div className="font-bold text-rose-300 mt-1">₹{ind?.atr_14}</div>
                <div className="text-[10px] text-slate-500">SL Volatility</div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-purple-800/60">
                <div className="text-[10px] text-purple-300">ML Classifier</div>
                <div className="font-bold text-emerald-400 mt-1">{pred.up_probability_pct}% UP</div>
                <div className="text-[10px] text-slate-400">{pred.model_confidence}</div>
              </div>
            </div>
          </div>

          {/* Today's Live Profit Strip (Always Visible) */}
          {todayLedger && (
            <div className="p-4 rounded-xl bg-slate-900/90 border border-emerald-800/40 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 font-mono text-xs">
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">AJ KA TOTAL PROFIT ({todayLedger.today_date})</div>
                <div className={`text-base font-black mt-1 ${todayLedger.today_total_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {todayLedger.today_total_pnl >= 0 ? "+" : ""}₹{todayLedger.today_total_pnl?.toFixed(2)}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">REALIZED NET P&amp;L</div>
                <div className={`text-sm font-bold mt-1 ${todayLedger.today_realized_net >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {todayLedger.today_realized_net >= 0 ? "+" : ""}₹{todayLedger.today_realized_net?.toFixed(2)}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">LIVE UNREALIZED MTM</div>
                <div className={`text-sm font-bold mt-1 ${todayLedger.today_unrealized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {todayLedger.today_unrealized_pnl >= 0 ? "+" : ""}₹{todayLedger.today_unrealized_pnl?.toFixed(2)}
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">ACTIVE / CLOSED</div>
                <div className="text-sm font-bold text-cyan-300 mt-1">
                  {todayLedger.active_count} Live / {todayLedger.closed_count} Exit
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <div className="text-[10px] text-slate-400">TODAY WIN RATE</div>
                <div className="text-sm font-bold text-purple-300 mt-1">
                  {todayLedger.win_rate_pct}% ({todayLedger.wins}W / {todayLedger.losses}L)
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between">
                <div>
                  <div className="text-[10px] text-slate-400">CHARGES</div>
                  <div className="text-sm font-bold text-amber-300 mt-1">-₹{todayLedger.today_charges?.toFixed(2)}</div>
                </div>
                <button
                  onClick={handleResetToday}
                  className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300 border border-slate-700 cursor-pointer"
                >
                  Reset
                </button>
              </div>
            </div>
          )}

          {/* Sub-Navigation for Dashboard Sections */}
          <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
            {[
              { id: "today_trades", label: `Today's Stocks & Profit (${todayLedger?.all_today_trades?.length || 0})`, icon: Target },
              { id: "watchlist", label: "Watchlist & Live Signals", icon: Eye },
              { id: "candles", label: "Historical 5m Candles & Accuracy", icon: BarChart2 },
              { id: "backtest", label: "Unseen Backtest & Daily P&L Simulator", icon: Layers },
              { id: "phases", label: "4 Development Phases", icon: CheckCircle2 },
            ].map((t) => {
              const Icon = t.icon;
              const active = subView === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setSubView(t.id as any)}
                  className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer border ${
                    active
                      ? "bg-cyan-950/70 text-cyan-300 border-cyan-600/60"
                      : "bg-slate-900 text-slate-400 border-slate-800 hover:text-slate-200"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{t.label}</span>
                </button>
              );
            })}
          </div>

          {/* SUB-VIEW 0: Today's All Entered & Exited Stocks + Profit List */}
          {subView === "today_trades" && (
            <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-100">
                    Today&apos;s All Stocks Entry / Exit &amp; Profit Ledger ({todayLedger?.today_date})
                  </h3>
                  <p className="text-[11px] text-slate-400">
                    Sabhi NIFTY 100 stocks jismein aaj entry li gayi — live entry, exit/current price, trailing SL/Target 1:1/1:2 aur aaj ka profit
                  </p>
                </div>
                <div className={`text-sm font-mono font-black px-3 py-1.5 rounded-lg border ${
                  (todayLedger?.today_total_pnl || 0) >= 0
                    ? "bg-emerald-950/60 text-emerald-300 border-emerald-700/70"
                    : "bg-rose-950/60 text-rose-300 border-rose-700/70"
                }`}>
                  Today Net: {(todayLedger?.today_total_pnl || 0) >= 0 ? "+" : ""}₹{(todayLedger?.today_total_pnl || 0).toFixed(2)}
                </div>
              </div>

              {(todayLedger?.all_today_trades || []).length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs font-mono">
                    <thead className="bg-slate-950 text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="p-2.5">Stock</th>
                        <th className="p-2.5">Side / Qty</th>
                        <th className="p-2.5">Entry</th>
                        <th className="p-2.5">Current / Exit</th>
                        <th className="p-2.5">SL</th>
                        <th className="p-2.5">T1 / T2</th>
                        <th className="p-2.5">Status / Exit Reason</th>
                        <th className="p-2.5">Today Profit (₹)</th>
                        <th className="p-2.5">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {todayLedger.all_today_trades.map((tr: any) => (
                        <tr key={tr.trade_id} className="hover:bg-slate-800/40">
                          <td className="p-2.5">
                            <div className="font-bold text-white">{tr.symbol}</div>
                            <div className="text-[10px] text-slate-400">{tr.sector}</div>
                          </td>
                          <td className="p-2.5">
                            <span className={`font-bold ${tr.side === "BUY" ? "text-emerald-400" : "text-rose-400"}`}>
                              {tr.side}
                            </span>{" "}
                            <span className="text-slate-300">{tr.qty}</span>
                          </td>
                          <td className="p-2.5 text-slate-200">₹{tr.entry_price}</td>
                          <td className="p-2.5 text-cyan-300">₹{tr.exit_or_current_price}</td>
                          <td className="p-2.5 text-rose-400">₹{tr.stop_loss}</td>
                          <td className="p-2.5 text-emerald-400">
                            ₹{tr.target_1} / ₹{tr.target_2}
                          </td>
                          <td className="p-2.5">
                            <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                              tr.status === "ACTIVE"
                                ? "bg-cyan-950 text-cyan-300 border border-cyan-700/60"
                                : "bg-slate-800 text-slate-200"
                            }`}>
                              {tr.exit_reason}
                            </span>
                          </td>
                          <td className={`p-2.5 font-extrabold ${tr.pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                            {tr.pnl >= 0 ? "+" : ""}₹{Number(tr.pnl).toFixed(2)}
                          </td>
                          <td className="p-2.5">
                            {tr.status === "ACTIVE" ? (
                              <button
                                onClick={() => handleCloseLiveTrade(tr.trade_id)}
                                className="px-2.5 py-1 rounded bg-rose-600/80 hover:bg-rose-500 text-white text-[10px] font-bold cursor-pointer"
                              >
                                Exit
                              </button>
                            ) : (
                              <span className="text-[10px] text-slate-500">{tr.exit_time?.slice(11, 16)}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="py-10 text-center text-xs font-mono text-slate-400 bg-slate-950/50 rounded-lg border border-slate-800">
                  Abhi tak aaj koi NIFTY 100 entry execute nahi hui hai (09:30 AM ke baad qualified setup aate hi automatic entry &amp; live profit yahan dikhega).
                </div>
              )}
            </div>
          )}

          {/* SUB-VIEW 1: Multi-Stock Watchlist (NIFTY 100 Dynamic Discovery & Entry-Only) */}
          {subView === "watchlist" && (
            <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-100">
                    NIFTY 100 Entry-Only Scanner + Benchmark Indices
                  </h3>
                  <p className="text-[11px] text-slate-400">
                    09:15–09:30 AM: Discovers active NIFTY 100 ORB candidates • Post-09:30 AM: Shows ONLY NIFTY 100 stocks with active BUY/SELL entry confirmation
                  </p>
                </div>
                {watchlistLoading && (
                  <span className="text-xs font-mono text-cyan-400">Scanning all 100 NIFTY 100 stocks...</span>
                )}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs font-mono">
                  <thead className="bg-slate-950 text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="p-2.5">Market / Stock</th>
                      <th className="p-2.5">Universe</th>
                      <th className="p-2.5">Price</th>
                      <th className="p-2.5">Next 5m</th>
                      <th className="p-2.5">Probability</th>
                      <th className="p-2.5">Signal</th>
                      <th className="p-2.5">Entry</th>
                      <th className="p-2.5">SL</th>
                      <th className="p-2.5">Target 1 / 2</th>
                      <th className="p-2.5">RSI / EMA</th>
                      <th className="p-2.5">Unseen Acc</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {watchlist.map((w) => (
                      <tr
                        key={w.symbol}
                        onClick={() => setSymbol(w.symbol)}
                        className={`cursor-pointer hover:bg-slate-800/50 transition-colors ${
                          symbol === w.symbol ? "bg-purple-950/20" : ""
                        }`}
                      >
                        <td className="p-2.5 font-bold text-white">{w.symbol}</td>
                        <td className="p-2.5">
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                            {w.universe || (w.category === "INDEX" ? "INDEX" : "NIFTY 100")}
                          </span>
                        </td>
                        <td className="p-2.5 text-cyan-300">₹{w.price}</td>
                        <td
                          className={`p-2.5 font-bold ${
                            w.next_candle === "GREEN"
                              ? "text-emerald-400"
                              : w.next_candle === "RED"
                              ? "text-rose-400"
                              : "text-amber-300"
                          }`}
                        >
                          {w.next_candle}
                        </td>
                        <td className="p-2.5 text-slate-200">
                          {w.dominant_probability_pct}% {w.dominant_direction}
                        </td>
                        <td className="p-2.5">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                              w.trade_signal === "BUY"
                                ? "bg-emerald-500/20 text-emerald-300"
                                : w.trade_signal === "SELL"
                                ? "bg-rose-500/20 text-rose-300"
                                : "bg-amber-500/15 text-amber-300"
                            }`}
                          >
                            {w.action_label}
                          </span>
                        </td>
                        <td className="p-2.5 text-slate-300">₹{w.entry_price}</td>
                        <td className="p-2.5 text-rose-400">₹{w.stop_loss}</td>
                        <td className="p-2.5 text-emerald-400">
                          ₹{w.target_1} / ₹{w.target_2}
                        </td>
                        <td className="p-2.5 text-slate-300">
                          {w.rsi_14} • {w.ema_trend}
                        </td>
                        <td className="p-2.5 text-purple-300">{w.unseen_accuracy_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* SUB-VIEW 2: Historical 5m Candles & Accuracy Tracking */}
          {subView === "candles" && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-slate-100">
                    Prediction Accuracy Tracking (Last 30 Unseen 5m Candles)
                  </h3>
                  <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800">
                    Hit Rate: {bt?.prediction_accuracy_recent_pct}%
                  </span>
                </div>
                <div className="overflow-x-auto max-h-96 overflow-y-auto">
                  <table className="w-full text-left text-xs font-mono">
                    <thead className="bg-slate-950 text-slate-400 sticky top-0">
                      <tr>
                        <th className="p-2">Time</th>
                        <th className="p-2">Close → Next</th>
                        <th className="p-2">Predicted</th>
                        <th className="p-2">Actual</th>
                        <th className="p-2">Result</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {(bt?.recent_predictions || []).map((rp: any, i: number) => (
                        <tr key={i} className="hover:bg-slate-800/30">
                          <td className="p-2 text-slate-400">{rp.timestamp}</td>
                          <td className="p-2 text-slate-200">
                            ₹{rp.close} → ₹{rp.next_close}
                          </td>
                          <td className={`p-2 font-bold ${rp.predicted === "GREEN" ? "text-emerald-400" : "text-rose-400"}`}>
                            {rp.predicted} ({rp.probability_pct}%)
                          </td>
                          <td className={`p-2 font-bold ${rp.actual === "GREEN" ? "text-emerald-400" : "text-rose-400"}`}>
                            {rp.actual}
                          </td>
                          <td className="p-2">
                            {rp.hit ? (
                              <span className="text-emerald-400 font-bold">HIT</span>
                            ) : (
                              <span className="text-rose-400 font-bold">MISS</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
                <h3 className="text-sm font-bold text-slate-100">
                  Recent 5-Minute Historical Candle Analysis ({symbol})
                </h3>
                <div className="overflow-x-auto max-h-96 overflow-y-auto">
                  <table className="w-full text-left text-xs font-mono">
                    <thead className="bg-slate-950 text-slate-400 sticky top-0">
                      <tr>
                        <th className="p-2">5m Bar</th>
                        <th className="p-2">O / H / L / C</th>
                        <th className="p-2">VWAP</th>
                        <th className="p-2">RSI</th>
                        <th className="p-2">Bar</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {recentCandles.map((c: any, idx: number) => (
                        <tr key={idx} className="hover:bg-slate-800/30">
                          <td className="p-2 text-slate-400">{c.timestamp}</td>
                          <td className="p-2 text-slate-200">
                            {c.open} / {c.high} / {c.low} / {c.close}
                          </td>
                          <td className="p-2 text-cyan-300">₹{c.vwap}</td>
                          <td className="p-2 text-purple-300">{c.rsi_14}</td>
                          <td className={`p-2 font-bold ${c.candle === "GREEN" ? "text-emerald-400" : "text-rose-400"}`}>
                            {c.candle}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* SUB-VIEW 3: Unseen 3-6M Backtest & Daily P&L Simulator */}
          {subView === "backtest" && bt && (
            <div className="space-y-5">
              {/* Summary KPIs */}
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 font-mono text-xs">
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">Unseen Trades</div>
                  <div className="text-base font-bold text-white mt-1">{bt.total_trades}</div>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">Win Rate</div>
                  <div className="text-base font-bold text-cyan-300 mt-1">{bt.win_rate_pct}%</div>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">Gross P&amp;L</div>
                  <div className={`text-base font-bold mt-1 ${bt.gross_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    ₹{bt.gross_pnl}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">Brok + STT + Slip</div>
                  <div className="text-base font-bold text-amber-300 mt-1">
                    -₹{bt.total_charges_and_slippage}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">Net P&amp;L</div>
                  <div className={`text-base font-bold mt-1 ${bt.net_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    ₹{bt.net_pnl}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">ROI %</div>
                  <div className={`text-base font-bold mt-1 ${bt.roi_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {bt.roi_pct}%
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <div className="text-[10px] text-slate-400">Max DD / PF</div>
                  <div className="text-base font-bold text-purple-300 mt-1">
                    {bt.max_drawdown_pct}% / {bt.profit_factor}
                  </div>
                </div>
              </div>

              {/* Equity Curve */}
              {bt.equity_curve && bt.equity_curve.length > 1 && (
                <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-2">
                  <div className="flex items-center justify-between text-xs font-mono">
                    <span className="text-slate-300 font-bold">
                      Out-of-Sample Equity Curve (Unseen Period: {diag?.unseen_range})
                    </span>
                    <span className="text-cyan-300 font-bold">
                      Start: ₹{capital.toLocaleString()} → End: ₹{bt.final_equity?.toLocaleString()}
                    </span>
                  </div>
                  <svg viewBox="0 0 600 120" className="w-full h-32 bg-slate-950 rounded-lg border border-slate-800">
                    <path
                      d={buildEquityPath(bt.equity_curve)}
                      fill="none"
                      stroke={bt.net_pnl >= 0 ? "#10b981" : "#f43f5e"}
                      strokeWidth="2.5"
                    />
                  </svg>
                </div>
              )}

              {/* Daily P&L Simulator & Trade History */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
                  <h3 className="text-sm font-bold text-slate-100">
                    Daily Profit / Loss Simulator (Net after Charges)
                  </h3>
                  <div className="overflow-x-auto max-h-80 overflow-y-auto">
                    <table className="w-full text-left text-xs font-mono">
                      <thead className="bg-slate-950 text-slate-400 sticky top-0">
                        <tr>
                          <th className="p-2">Date</th>
                          <th className="p-2">Trades (W/L)</th>
                          <th className="p-2">Charges</th>
                          <th className="p-2">Net P&amp;L</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60">
                        {(bt.daily_pnl_simulator || []).map((d: any) => (
                          <tr key={d.date}>
                            <td className="p-2 text-slate-300">{d.date}</td>
                            <td className="p-2 text-slate-200">
                              {d.trades} ({d.wins}W / {d.losses}L)
                            </td>
                            <td className="p-2 text-amber-300">-₹{d.charges}</td>
                            <td className={`p-2 font-bold ${d.net_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                              {d.net_pnl >= 0 ? "+" : ""}₹{d.net_pnl}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="p-5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3">
                  <h3 className="text-sm font-bold text-slate-100">
                    BUY / SELL Signal History (Unseen Walk-Forward)
                  </h3>
                  <div className="overflow-x-auto max-h-80 overflow-y-auto">
                    <table className="w-full text-left text-xs font-mono">
                      <thead className="bg-slate-950 text-slate-400 sticky top-0">
                        <tr>
                          <th className="p-2">Time</th>
                          <th className="p-2">Side</th>
                          <th className="p-2">Entry → Exit</th>
                          <th className="p-2">Reason</th>
                          <th className="p-2">Net P&amp;L</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60">
                        {(bt.recent_trades || []).map((t: any, idx: number) => (
                          <tr key={idx}>
                            <td className="p-2 text-slate-400">{t.entry_time}</td>
                            <td className={`p-2 font-bold ${t.side === "BUY" ? "text-emerald-400" : "text-rose-400"}`}>
                              {t.side} ({t.ml_prob_pct}%)
                            </td>
                            <td className="p-2 text-slate-200">
                              ₹{t.entry_price} → ₹{t.exit_price}
                            </td>
                            <td className="p-2 text-slate-300">{t.exit_reason}</td>
                            <td className={`p-2 font-bold ${t.net_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                              {t.net_pnl >= 0 ? "+" : ""}₹{t.net_pnl}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* SUB-VIEW 4: 4 Development Phases */}
          {subView === "phases" && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {phases.map((p: any) => (
                <div
                  key={p.phase}
                  className="p-4 rounded-xl bg-slate-900/90 border border-slate-800 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-mono font-bold px-2 py-0.5 rounded bg-purple-950 text-purple-300 border border-purple-700/60">
                      PHASE {p.phase}
                    </span>
                    <span className="text-[10px] font-mono font-bold text-emerald-400">
                      {p.status}
                    </span>
                  </div>
                  <h4 className="text-sm font-bold text-white">{p.title}</h4>
                  <p className="text-xs text-slate-400 leading-relaxed">{p.detail}</p>
                </div>
              ))}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
};

