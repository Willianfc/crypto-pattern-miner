from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from loguru import logger

from config.settings import settings
from execution.exchange_gateway import get_last_price
from storage.client import duckdb_client


def open_position(
    symbol: str,
    pattern_id: int,
    direction: int,
    capital_pct: float,
    leverage: float,
    stop_pct: float,
    take_pct: float,
    equity: float,
) -> Optional[int]:
    """Abre uma posição simulada (Paper Trading), aplicando slippage e calculando
    stop/take em preço absoluto a partir do stop_pct/take_pct definidos pelo Risk Engine."""
    snap = get_last_price(symbol)
    if snap is None:
        return None

    slippage_mult = 1 + (settings.paper.slippage_bps / 10000) * direction
    entry_price = snap.price * slippage_mult

    capital_usd = equity * capital_pct
    notional = capital_usd * leverage
    quantity = notional / entry_price if entry_price else 0.0

    if direction == 1:
        stop_price = entry_price * (1 - stop_pct)
        take_price = entry_price * (1 + take_pct)
    else:
        stop_price = entry_price * (1 + stop_pct)
        take_price = entry_price * (1 - take_pct)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duckdb_client.insert(
        "paper_positions",
        [
            "symbol",
            "pattern_id",
            "direction",
            "entry_price",
            "quantity",
            "leverage",
            "capital_pct",
            "capital_usd",
            "stop_price",
            "take_price",
            "status",
            "opened_at",
        ],
        [
            (
                symbol,
                pattern_id,
                direction,
                entry_price,
                quantity,
                leverage,
                capital_pct,
                capital_usd,
                stop_price,
                take_price,
                "OPEN",
                now,
            )
        ],
    )
    logger.info(
        f"[PAPER] Posição aberta: {symbol} dir={direction} entry={entry_price:.6f} "
        f"lev={leverage}x capital=${capital_usd:.2f} stop={stop_price:.6f} take={take_price:.6f}"
    )

    row = duckdb_client.query_df(
        "SELECT id FROM paper_positions WHERE symbol = ? ORDER BY id DESC LIMIT 1", [symbol]
    )
    return int(row.iloc[0]["id"]) if not row.empty else None


def _close_position(pos: pd.Series, close_price: float, reason: str) -> None:
    direction = int(pos["direction"])
    entry_price = float(pos["entry_price"])
    quantity = float(pos["quantity"])
    capital_usd = float(pos["capital_usd"])

    gross_pnl = (close_price - entry_price) * quantity * direction
    fees = (entry_price * quantity + close_price * quantity) * settings.paper.taker_fee_rate
    net_pnl = gross_pnl - fees
    pnl_pct = net_pnl / capital_usd if capital_usd else 0.0

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duckdb_client.execute(
        """
        UPDATE paper_positions
        SET status = ?, closed_at = ?, close_price = ?, pnl_pct = ?, pnl_usd = ?, fees_usd = ?
        WHERE id = ?
        """,
        [reason, now, close_price, pnl_pct, net_pnl, fees, int(pos["id"])],
    )
    logger.info(
        f"[PAPER] Posição fechada ({reason}): id={int(pos['id'])} "
        f"pnl_usd={net_pnl:.2f} ({pnl_pct * 100:.2f}%)"
    )


def _check_liquidation(pos: pd.Series, current_price: float) -> bool:
    """Estimativa simplificada de liquidação: quando o movimento contrário consome
    ~100% da margem (aproximação de 1/alavancagem), sem considerar funding/mmr exatos da exchange."""
    direction = int(pos["direction"])
    entry_price = float(pos["entry_price"])
    leverage = float(pos["leverage"])
    if leverage <= 0:
        return False
    liq_pct_move = 1.0 / leverage
    if direction == 1:
        liq_price = entry_price * (1 - liq_pct_move)
        return current_price <= liq_price
    liq_price = entry_price * (1 + liq_pct_move)
    return current_price >= liq_price


def manage_open_positions(symbol: str) -> None:
    """Verifica posições abertas do símbolo contra stop, take e liquidação simulada."""
    open_positions = duckdb_client.query_df(
        "SELECT * FROM paper_positions WHERE symbol = ? AND status = 'OPEN'", [symbol]
    )
    if open_positions.empty:
        return

    snap = get_last_price(symbol)
    if snap is None:
        return
    price = snap.price

    for _, pos in open_positions.iterrows():
        direction = int(pos["direction"])

        if _check_liquidation(pos, price):
            _close_position(pos, price, "CLOSED_LIQUIDATION")
            continue

        if direction == 1:
            if price >= float(pos["take_price"]):
                _close_position(pos, price, "CLOSED_TAKE")
                continue
            if price <= float(pos["stop_price"]):
                _close_position(pos, price, "CLOSED_STOP")
                continue
        else:
            if price <= float(pos["take_price"]):
                _close_position(pos, price, "CLOSED_TAKE")
                continue
            if price >= float(pos["stop_price"]):
                _close_position(pos, price, "CLOSED_STOP")
                continue
