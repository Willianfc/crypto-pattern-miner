from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from storage.client import duckdb_client


@dataclass
class MarketSnapshot:
    symbol: str
    price: float
    ts: object


def get_last_price(symbol: str) -> Optional[MarketSnapshot]:
    """Abstração de preço de mercado. Em modo Paper Trading usamos o mid_price
    calculado pelo Feature Engine como proxy do preço executável.

    Em modo Live, este módulo seria substituído por uma chamada real à exchange
    (Binance/Bybit/OKX) via REST/WS de execução — a interface (get_last_price)
    permanece a mesma para o resto do sistema não precisar mudar.
    """
    df = duckdb_client.query_df(
        "SELECT ts, mid_price FROM features_1s WHERE symbol = ? ORDER BY ts DESC LIMIT 1",
        [symbol],
    )
    if df.empty:
        return None
    row = df.iloc[0]
    return MarketSnapshot(symbol=symbol, price=float(row["mid_price"]), ts=row["ts"])
