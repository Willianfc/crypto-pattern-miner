from __future__ import annotations

from collections import defaultdict

import pandas as pd

from backtest.engine import Trade
from storage.client import duckdb_client


def classify_regime(symbol: str, ts, lookback_seconds: int = 60) -> str:
    """Classifica o regime de mercado ANTES do timestamp como TREND ou RANGE,
    com base na força do movimento direcional relativo à volatilidade (proxy simples)."""
    start = pd.Timestamp(ts) - pd.Timedelta(seconds=lookback_seconds)
    df = duckdb_client.query_df(
        "SELECT close FROM candles_1s WHERE symbol = ? AND open_time BETWEEN ? AND ? ORDER BY open_time",
        [symbol, start, ts],
    )
    if len(df) < 10:
        return "UNKNOWN"

    returns = df["close"].pct_change().dropna()
    if returns.empty or returns.std() == 0:
        return "UNKNOWN"

    net_move = abs(df["close"].iloc[-1] - df["close"].iloc[0]) / df["close"].iloc[0]
    trend_strength = net_move / (returns.std() * (len(returns) ** 0.5))
    return "TREND" if trend_strength > 1.0 else "RANGE"


def stress_test_by_regime(symbol: str, trades: list[Trade]) -> dict[str, dict]:
    """Stress test: separa os trades em regimes (TREND/RANGE) e calcula desempenho
    isolado em cada um — um padrão robusto deve funcionar (ou ao menos não quebrar)
    nos dois regimes, não só no que predominou no período de mineração."""
    buckets: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        regime = classify_regime(symbol, t.ts)
        buckets[regime].append(t.pnl_pct)

    result = {}
    for regime, pnls in buckets.items():
        if not pnls:
            continue
        wins = [p for p in pnls if p > 0]
        result[regime] = {
            "n_trades": len(pnls),
            "win_rate": len(wins) / len(pnls),
            "avg_return": sum(pnls) / len(pnls),
        }
    return result
