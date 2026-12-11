import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  ReferenceLine,
} from 'recharts'
import { API_BASE, get } from './api'
import './styles.css'

// ─── Types ───────────────────────────────────────────────────────────────────
type Health      = { status: string; time: string }
type Feature     = {
  ts: string; mid_price: number; spread: number; book_imb: number
  vwap_1s: number; delta_1s: number; rolling_delta_30s: number; rolling_volume_30s: number
}
type Label       = { ts: string; fwd_return_30s: number; label: number }
type Pattern     = {
  id: number; features: string; bin_values: string
  direction: number; win_rate_test: number; avg_return_test: number
  score: number; last_occurrence: string
}
type Equity      = { ts: string; equity: number }
type RowsMetrics = Record<string, { rows: number; max_ts: string | null }>
type TradingStats = {
  total_closed: number; wins: number; losses: number; open_count: number
  long_trades: number; short_trades: number
  total_pnl_usd: number; avg_pnl_usd: number; best_trade: number; worst_trade: number
  win_rate: number
}
type Position = {
  id: number; symbol: string; direction: number; entry_price: number
  close_price: number; pnl_usd: number; pnl_pct: number; status: string
  opened_at: string; closed_at: string
}
type AIDecision = {
  id: number; symbol: string; action: string; direction: number
  confidence: number; reasoning: string; pattern_agree: number
  pattern_dir: number; model: string; mid_price: number
  book_imb: number; spread: number; created_at: string
}
type AIStats = {
  total: number; operates: number; longs: number; shorts: number
  neutrals: number; pattern_agreements: number; avg_confidence: number
  predictions_evaluated: number; correct_predictions: number; accuracy: number
}

const POLL_MS = 5000

// ─── Helpers ─────────────────────────────────────────────────────────────────
const fmt = (n: number | null | undefined, dec = 2) =>
  n == null ? '—' : n.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec })

function safeParse(s: string): any[] {
  try { return JSON.parse(s) ?? [] } catch { return [] }
}

// ─── Signal Badge ─────────────────────────────────────────────────────────────
function SignalBadge({ dir }: { dir: number }) {
  return (
    <span className={`badge ${dir === 1 ? 'badge-long' : 'badge-short'}`}>
      {dir === 1 ? '▲ LONG' : '▼ SHORT'}
    </span>
  )
}

// ─── Order Book Imbalance Gauge ───────────────────────────────────────────────
function ImbGauge({ value }: { value: number }) {
  const clamped = Math.max(-1, Math.min(1, value))
  const isLong  = clamped > 0
  const fillPct = Math.abs(clamped) * 50
  return (
    <div className="imb-gauge">
      <div className="imb-track">
        <div className="imb-center-line" />
        <div
          className={`imb-fill ${isLong ? 'imb-fill-long' : 'imb-fill-short'}`}
          style={{ width: `${fillPct}%`, ...(isLong ? { left: '50%' } : { right: '50%' }) } as React.CSSProperties}
        />
      </div>
      <div className="imb-label">
        <span className={isLong ? 'text-long' : 'text-short'}>
          {value > 0 ? '+' : ''}{value.toFixed(3)} {isLong ? 'BUY BIAS' : 'SELL BIAS'}
        </span>
      </div>
    </div>
  )
}

// ─── Pattern Card ─────────────────────────────────────────────────────────────
function PatternCard({ p }: { p: Pattern }) {
  const isLong = p.direction === 1
  const feats  = safeParse(p.features) as string[]
  const wr     = (p.win_rate_test ?? 0) * 100
  return (
    <div className={`pcard ${isLong ? 'pcard-long' : 'pcard-short'}`}>
      <div className="pcard-header">
        <SignalBadge dir={p.direction} />
        <span className="pcard-score">Score {p.score.toFixed(1)}</span>
      </div>
      <div className="pcard-wr">
        <div className="wr-bar-bg">
          <div className="wr-bar-fill" style={{ width: `${wr}%` }} />
        </div>
        <span className="wr-val">{wr.toFixed(0)}%</span>
      </div>
      <div className="pcard-feats">
        {feats.slice(0, 3).map((f, i) => (
          <span key={i} className="feat-chip">{f.replace(/_bin$/, '')}</span>
        ))}
      </div>
    </div>
  )
}

// ─── App ──────────────────────────────────────────────────────────────────────
export default function App() {
  const [health,   setHealth]   = useState<Health | null>(null)
  const [symbols,  setSymbols]  = useState<string[]>([])
  const [symbol,   setSymbol]   = useState<string>('')
  const [rows,     setRows]     = useState<RowsMetrics>({})
  const [features, setFeatures] = useState<Feature[]>([])
  const [labels,   setLabels]   = useState<Label[]>([])
  const [patterns, setPatterns] = useState<Pattern[]>([])
  const [equity,     setEquity]     = useState<Equity[]>([])
  const [tradingStats, setTradingStats] = useState<TradingStats | null>(null)
  const [positions,    setPositions]    = useState<Position[]>([])
  const [aiDecisions,  setAiDecisions]  = useState<AIDecision[]>([])
  const [aiStats,      setAiStats]      = useState<AIStats | null>(null)
  const [countdown, setCountdown] = useState(POLL_MS / 1000)

  const fetchBase = useCallback(() => {
    get<Health>('/health').then(setHealth).catch(console.error)
    get<RowsMetrics>('/metrics/rows').then(setRows).catch(console.error)
  }, [])

  const fetchSymbol = useCallback((sym: string) => {
    if (!sym) return
    get<Feature[]>(`/features/latest?symbol=${encodeURIComponent(sym)}&limit=200`)
      .then(setFeatures).catch(() => setFeatures([]))
    get<Label[]>(`/labels/latest?symbol=${encodeURIComponent(sym)}&limit=200`)
      .then(setLabels).catch(() => setLabels([]))
    get<Pattern[]>(`/patterns/active?symbol=${encodeURIComponent(sym)}&limit=50`)
      .then(setPatterns).catch(() => setPatterns([]))
    get<Equity[]>('/paper/equity?limit=300')
      .then(setEquity).catch(() => setEquity([]))
    get<TradingStats>('/paper/stats')
      .then(setTradingStats).catch(console.error)
    get<Position[]>('/paper/positions?limit=50')
      .then(setPositions).catch(() => setPositions([]))
    get<AIDecision[]>(`/ai/latest?symbol=${encodeURIComponent(sym)}&limit=20`)
      .then(setAiDecisions).catch(() => setAiDecisions([]))
    get<AIStats>('/ai/stats')
      .then(setAiStats).catch(console.error)
  }, [])

  // Init
  useEffect(() => {
    get<{ symbols: string[] }>('/symbols')
      .then((r) => {
        setSymbols(r.symbols)
        if (r.symbols?.length) setSymbol((p) => p || r.symbols[0])
      }).catch(console.error)
    fetchBase()
  }, [])

  // Base polling (every 10s)
  useEffect(() => {
    const id = setInterval(fetchBase, POLL_MS * 2)
    return () => clearInterval(id)
  }, [fetchBase])

  // Symbol polling + countdown
  useEffect(() => {
    if (!symbol) return
    fetchSymbol(symbol)
    setCountdown(POLL_MS / 1000)

    const pollId = setInterval(() => {
      fetchSymbol(symbol)
      setCountdown(POLL_MS / 1000)
    }, POLL_MS)

    const cdId = setInterval(() => setCountdown((c) => Math.max(1, c - 1)), 1000)

    return () => { clearInterval(pollId); clearInterval(cdId) }
  }, [symbol])

  // ─── Derived ───────────────────────────────────────────────────────────────
  const latest    = features[0]
  const longPats  = patterns.filter((p) => p.direction === 1)
  const shortPats = patterns.filter((p) => p.direction === -1)
  const domDir    = longPats.length >= shortPats.length ? 1 : -1
  const topPat    = patterns[0]

  const midSeries = useMemo(
    () => [...features].reverse().map((f) => ({ t: f.ts.slice(11, 19), v: f.mid_price })),
    [features]
  )
  const retSeries = useMemo(
    () => [...labels].reverse().map((l) => ({ t: l.ts.slice(11, 19), v: l.fwd_return_30s })),
    [labels]
  )
  const eqSeries = useMemo(
    () => [...equity].reverse().map((e) => ({ t: e.ts.slice(11, 19), v: e.equity })),
    [equity]
  )

  return (
    <div className="app">
      {/* ── TOPBAR ─────────────────────────────────────────────────────── */}
      <div className="topbar">
        <div className="tb-left">
          <span className="tb-logo">⬡ Market Pattern Mining</span>
          <span className="tb-live">● LIVE</span>
        </div>
        <div className="tb-center">
          <select
            className="sym-select"
            value={symbol}
            onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSymbol(e.target.value)}
          >
            {symbols.map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>
        <div className="tb-right">
          <span className="tb-api">{API_BASE}</span>
          <span className="tb-countdown">⟳ {countdown}s</span>
          <span className={`tb-status ${health?.status === 'ok' ? 'st-ok' : 'st-err'}`}>
            {health?.status ?? '…'}
          </span>
        </div>
      </div>

      <div className="main">
        {/* ── HERO ROW ───────────────────────────────────────────────────── */}
        <div className="hero-row">
          {/* Price */}
          <div className="hcard hcard-neutral">
            <div className="hcard-label">Preço Atual — {symbol}</div>
            <div className="hcard-price">${fmt(latest?.mid_price)}</div>
            <div className="hcard-sub">Spread {fmt(latest?.spread)} · VWAP ${fmt(latest?.vwap_1s)}</div>
            <ImbGauge value={latest?.book_imb ?? 0} />
          </div>

          {/* Dominant Signal */}
          <div className={`hcard ${domDir === 1 ? 'hcard-long' : 'hcard-short'}`}>
            <div className="hcard-label">Sinal Dominante</div>
            <div className="hcard-signal">
              <span className="sig-arrow">{domDir === 1 ? '▲' : '▼'}</span>
              <span className="sig-word">{domDir === 1 ? 'LONG' : 'SHORT'}</span>
            </div>
            <div className="hcard-sub">
              {longPats.length} ▲ LONG · {shortPats.length} ▼ SHORT · {patterns.length} padrões ativos
            </div>
            {topPat && (
              <div className="hcard-sub">
                Top Score: {topPat.score.toFixed(1)} · Win Rate: {(topPat.win_rate_test * 100).toFixed(0)}%
              </div>
            )}
          </div>

          {/* Equity */}
          <div className="hcard hcard-neutral">
            <div className="hcard-label">Paper Equity</div>
            <div className="hcard-price">${fmt(equity[0]?.equity)}</div>
            <div className="hcard-sub">
              {rows['paper_positions']?.rows ?? 0} posição(ões) abertas
            </div>
            <div style={{ height: 60, marginTop: 8 }}>
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={eqSeries.slice(-60)} margin={{ left: 0, right: 0, top: 0, bottom: 0 }}>
                  <Area type="monotone" dataKey="v" stroke="#00c853" fill="#00c85322" dot={false} strokeWidth={1.5} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        {/* ── AI ANALYSIS ────────────────────────────────────────────────── */}
        <div className="card">
          <div className="card-title">
            Análise IA — {aiDecisions[0]?.model?.split('/').pop() ?? 'LLM'}
            <span className="cnt-badge">{aiStats?.total ?? 0}</span>
          </div>
          {!aiDecisions.length
            ? <div className="empty">IA ainda não analisou {symbol}. Aguardando primeiro ciclo...</div>
            : (
              <>
                <div className="stats-row" style={{ marginBottom: 14 }}>
                  <div className="stat-chip">
                    <span className="sc-label">Análises</span>
                    <span className="sc-val">{aiStats?.total ?? '—'}</span>
                  </div>
                  <div className="stat-chip stat-win">
                    <span className="sc-label">▲ Longs</span>
                    <span className="sc-val sc-win">{aiStats?.longs ?? '—'}</span>
                  </div>
                  <div className="stat-chip stat-loss">
                    <span className="sc-label">▼ Shorts</span>
                    <span className="sc-val sc-loss">{aiStats?.shorts ?? '—'}</span>
                  </div>
                  <div className="stat-chip">
                    <span className="sc-label">Neutros</span>
                    <span className="sc-val">{aiStats?.neutrals ?? '—'}</span>
                  </div>
                  <div className="stat-chip">
                    <span className="sc-label">Conf. Média</span>
                    <span className="sc-val">{aiStats?.avg_confidence?.toFixed(0) ?? '—'}%</span>
                  </div>
                  <div className="stat-chip">
                    <span className="sc-label">Concorda Padrão</span>
                    <span className="sc-val">{aiStats?.pattern_agreements ?? '—'}</span>
                  </div>
                  <div className="stat-chip">
                    <span className="sc-label">Avaliadas</span>
                    <span className="sc-val">{aiStats?.predictions_evaluated ?? '—'}</span>
                  </div>
                  <div className="stat-chip">
                    <span className="sc-label">Acertos</span>
                    <span className="sc-val sc-win">{aiStats?.correct_predictions ?? '—'}</span>
                  </div>
                  <div className="stat-chip">
                    <span className="sc-label">Acurácia IA</span>
                    <span className={`sc-val ${(aiStats?.accuracy ?? 0) >= 50 ? 'sc-win' : 'sc-loss'}`}>
                      {aiStats ? aiStats.accuracy.toFixed(1) + '%' : '—'}
                    </span>
                  </div>
                </div>

                {aiDecisions[0] && (
                  <div className={`hcard ${aiDecisions[0].direction === 1 ? 'hcard-long' : aiDecisions[0].direction === -1 ? 'hcard-short' : 'hcard-neutral'}`} style={{ marginBottom: 14 }}>
                    <div className="hcard-label">Última análise IA — {aiDecisions[0].symbol}</div>
                    <div className="hcard-signal">
                      <span className="sig-arrow">{aiDecisions[0].direction === 1 ? '▲' : aiDecisions[0].direction === -1 ? '▼' : '■'}</span>
                      <span className="sig-word">{aiDecisions[0].direction === 1 ? 'LONG' : aiDecisions[0].direction === -1 ? 'SHORT' : 'NEUTRAL'}</span>
                      <span className="pcard-score" style={{ marginLeft: 12 }}>Confiança: {aiDecisions[0].confidence?.toFixed(0)}%</span>
                    </div>
                    <div className="hcard-sub">{aiDecisions[0].reasoning}</div>
                    <div className="hcard-sub">
                      Padrão: {aiDecisions[0].pattern_agree === 1 ? '✓ Concorda' : '✗ Discorda'} ·
                      Modelo: {aiDecisions[0].model?.split('/').pop()} ·
                      Hora: {aiDecisions[0].created_at?.slice(11, 19)}
                    </div>
                  </div>
                )}

                <div className="table-wrap">
                  <table className="dtable">
                    <thead>
                      <tr>
                        <th>Hora</th><th>Símbolo</th><th>Dir</th><th>Action</th>
                        <th>Conf</th><th>Padrão</th><th>Reasoning</th>
                      </tr>
                    </thead>
                    <tbody>
                      {aiDecisions.map((d) => (
                        <tr key={d.id} className={d.direction === 1 ? 'tr-long' : d.direction === -1 ? 'tr-short' : ''}>
                          <td>{d.created_at?.slice(11, 19)}</td>
                          <td>{d.symbol}</td>
                          <td><SignalBadge dir={d.direction} /></td>
                          <td>{d.action}</td>
                          <td>{d.confidence?.toFixed(0)}%</td>
                          <td>{d.pattern_agree === 1 ? '✓' : '✗'}</td>
                          <td style={{ maxWidth: 300, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{d.reasoning}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
        </div>

        {/* ── TRADING STATS ──────────────────────────────────────────────── */}
        <div className="card">
          <div className="card-title">Paper Trading — Desempenho</div>
          <div className="stats-row">
            <div className="stat-chip">
              <span className="sc-label">Trades</span>
              <span className="sc-val">{tradingStats?.total_closed ?? '—'}</span>
            </div>
            <div className="stat-chip stat-win">
              <span className="sc-label">✓ Wins</span>
              <span className="sc-val sc-win">{tradingStats?.wins ?? '—'}</span>
            </div>
            <div className="stat-chip stat-loss">
              <span className="sc-label">✗ Losses</span>
              <span className="sc-val sc-loss">{tradingStats?.losses ?? '—'}</span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">Win Rate</span>
              <span className={`sc-val ${(tradingStats?.win_rate ?? 0) >= 0.5 ? 'sc-win' : 'sc-loss'}`}>
                {tradingStats ? (tradingStats.win_rate * 100).toFixed(1) + '%' : '—'}
              </span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">▲ Longs</span>
              <span className="sc-val text-long">{tradingStats?.long_trades ?? '—'}</span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">▼ Shorts</span>
              <span className="sc-val text-short">{tradingStats?.short_trades ?? '—'}</span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">P&L Total</span>
              <span className={`sc-val ${(tradingStats?.total_pnl_usd ?? 0) >= 0 ? 'sc-win' : 'sc-loss'}`}>
                {tradingStats ? (tradingStats.total_pnl_usd >= 0 ? '+' : '') + '$' + tradingStats.total_pnl_usd.toFixed(2) : '—'}
              </span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">Avg P&L</span>
              <span className={`sc-val ${(tradingStats?.avg_pnl_usd ?? 0) >= 0 ? 'sc-win' : 'sc-loss'}`}>
                {tradingStats ? (tradingStats.avg_pnl_usd >= 0 ? '+' : '') + '$' + tradingStats.avg_pnl_usd.toFixed(3) : '—'}
              </span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">Melhor</span>
              <span className="sc-val sc-win">
                {tradingStats ? '+$' + tradingStats.best_trade.toFixed(2) : '—'}
              </span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">Pior</span>
              <span className="sc-val sc-loss">
                {tradingStats ? '$' + tradingStats.worst_trade.toFixed(2) : '—'}
              </span>
            </div>
            <div className="stat-chip">
              <span className="sc-label">Abertas</span>
              <span className="sc-val">{tradingStats?.open_count ?? '—'}</span>
            </div>
          </div>

          {positions.length > 0 && (
            <div className="table-wrap" style={{ marginTop: 14 }}>
              <table className="dtable">
                <thead>
                  <tr>
                    <th>ID</th><th>Símbolo</th><th>Dir</th><th>Status</th>
                    <th>Entrada</th><th>Saída</th><th>P&L $</th><th>P&L %</th><th>Fechado</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.filter((p) => p.status !== 'OPEN').slice(0, 20).map((p) => (
                    <tr key={p.id} className={p.pnl_usd > 0 ? 'tr-long' : 'tr-short'}>
                      <td>{p.id}</td>
                      <td>{p.symbol}</td>
                      <td><SignalBadge dir={p.direction} /></td>
                      <td><span className={`badge ${p.pnl_usd > 0 ? 'badge-long' : 'badge-short'}`}>{p.status}</span></td>
                      <td>${p.entry_price?.toFixed(2)}</td>
                      <td>{p.close_price ? '$' + p.close_price.toFixed(2) : '—'}</td>
                      <td className={p.pnl_usd > 0 ? 'sc-win' : 'sc-loss'}>
                        {p.pnl_usd > 0 ? '+' : ''}${p.pnl_usd?.toFixed(3)}
                      </td>
                      <td className={p.pnl_pct > 0 ? 'sc-win' : 'sc-loss'}>
                        {p.pnl_pct > 0 ? '+' : ''}{(p.pnl_pct * 100)?.toFixed(2)}%
                      </td>
                      <td>{p.closed_at?.slice(11, 19) ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* ── PATTERNS ───────────────────────────────────────────────────── */}
        <div className="card">
          <div className="card-title">
            Padrões Ativos
            <span className="cnt-badge">{patterns.length}</span>
          </div>
          {!patterns.length
            ? <div className="empty">Nenhum padrão ativo para {symbol} ainda.</div>
            : (
              <>
                <div className="pcards-grid">
                  {patterns.slice(0, 12).map((p) => <PatternCard key={p.id} p={p} />)}
                </div>
                {patterns.length > 12 && (
                  <details className="more-details">
                    <summary>Ver todos ({patterns.length} padrões)</summary>
                    <div className="table-wrap">
                      <table className="dtable">
                        <thead>
                          <tr>
                            <th>ID</th><th>Direção</th><th>Features</th><th>Bins</th>
                            <th>WR%</th><th>Score</th><th>Avg Ret</th><th>Última Occ</th>
                          </tr>
                        </thead>
                        <tbody>
                          {patterns.map((p) => (
                            <tr key={p.id} className={p.direction === 1 ? 'tr-long' : 'tr-short'}>
                              <td>{p.id}</td>
                              <td><SignalBadge dir={p.direction} /></td>
                              <td>{safeParse(p.features).join(', ')}</td>
                              <td>{p.bin_values}</td>
                              <td>{(p.win_rate_test * 100).toFixed(1)}%</td>
                              <td>{p.score.toFixed(2)}</td>
                              <td>{p.avg_return_test?.toFixed(6)}</td>
                              <td>{p.last_occurrence?.slice(11, 19)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                )}
              </>
            )}
        </div>

        {/* ── CHARTS ─────────────────────────────────────────────────────── */}
        <div className="two-col">
          <div className="card">
            <div className="card-title">Mid Price — {symbol}</div>
            {!features.length
              ? <div className="empty">Sem dados de features.</div>
              : (
                <div style={{ height: 200 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={midSeries} margin={{ left: 4, right: 8, top: 8, bottom: 0 }}>
                      <defs>
                        <linearGradient id="gMid" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%"  stopColor="#00b0ff" stopOpacity={0.5} />
                          <stop offset="95%" stopColor="#00b0ff" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#252840" />
                      <XAxis dataKey="t" hide tick={{ fill: '#555', fontSize: 10 }} />
                      <YAxis
                        domain={['auto', 'auto']}
                        tick={{ fill: '#666', fontSize: 10 }}
                        width={80}
                        tickFormatter={(v) => `$${(+v).toLocaleString()}`}
                      />
                      <Tooltip
                        contentStyle={{ background: '#12152a', border: '1px solid #252840', borderRadius: 6, fontSize: 12 }}
                        formatter={(v) => [`$${(+v).toLocaleString()}`, 'Mid']}
                        labelStyle={{ color: '#888' }}
                      />
                      <Area type="monotone" dataKey="v" stroke="#00b0ff" strokeWidth={2} fill="url(#gMid)" dot={false} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
          </div>

          <div className="card">
            <div className="card-title">Forward Return 30s</div>
            {!labels.length
              ? <div className="empty">Sem dados de labels.</div>
              : (
                <div style={{ height: 200 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={retSeries} margin={{ left: 4, right: 8, top: 8, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#252840" />
                      <XAxis dataKey="t" hide tick={{ fill: '#555', fontSize: 10 }} />
                      <YAxis
                        domain={['auto', 'auto']}
                        tick={{ fill: '#666', fontSize: 10 }}
                        width={80}
                        tickFormatter={(v) => (+v).toFixed(5)}
                      />
                      <ReferenceLine y={0} stroke="#444" strokeDasharray="4 4" />
                      <Tooltip
                        contentStyle={{ background: '#12152a', border: '1px solid #252840', borderRadius: 6, fontSize: 12 }}
                        formatter={(v) => [(+v).toFixed(6), 'fwd_ret_30s']}
                        labelStyle={{ color: '#888' }}
                      />
                      <Area type="monotone" dataKey="v" stroke="#82ca9d" strokeWidth={2} fill="#82ca9d22" dot={false} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
          </div>
        </div>

        {/* ── DB METRICS ─────────────────────────────────────────────────── */}
        <div className="card">
          <div className="card-title">Métricas DB</div>
          <div className="metrics-row">
            {Object.entries(rows).map(([t, v]) => (
              <div key={t} className="metric-chip">
                <span className="mc-table">{t}</span>
                <span className="mc-rows">{v.rows.toLocaleString()}</span>
                <span className="mc-ts">{v.max_ts?.slice(11, 19) ?? 'NaT'}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="footer">
        Market Pattern Mining · auto-refresh {POLL_MS / 1000}s · {API_BASE}
      </div>
    </div>
  )
}
