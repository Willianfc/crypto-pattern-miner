from __future__ import annotations

from datetime import datetime, timezone

from config.settings import settings
from storage.client import duckdb_client


def get_equity() -> float:
    """Equity atual = capital inicial + soma de todo PnL realizado (posições já fechadas)."""
    pnl_df = duckdb_client.query_df(
        "SELECT COALESCE(SUM(pnl_usd), 0) AS total FROM paper_positions WHERE status != 'OPEN'"
    )
    total_pnl = float(pnl_df.iloc[0]["total"]) if not pnl_df.empty else 0.0
    return settings.paper.initial_capital + total_pnl


def record_equity_snapshot() -> float:
    equity = get_equity()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duckdb_client.insert("paper_equity", ["ts", "equity", "available"], [(now, equity, equity)])
    return equity


def has_open_position(symbol: str) -> bool:
    df = duckdb_client.query_df(
        "SELECT COUNT(*) AS n FROM paper_positions WHERE symbol = ? AND status = 'OPEN'",
        [symbol],
    )
    return int(df.iloc[0]["n"]) > 0 if not df.empty else False
