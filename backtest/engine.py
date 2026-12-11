from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd
from loguru import logger

from pattern_engine.matcher import load_pattern_mask
from risk_engine.engine import compute_risk
from storage.client import duckdb_client

HORIZON_SECONDS = 30  # mesma janela usada no label_generator


@dataclass
class Trade:
    ts: pd.Timestamp
    entry_price: float
    exit_price: float
    direction: int
    pnl_pct: float
    exit_reason: str  # TAKE / STOP / LIQUIDATION / TIMEOUT


@dataclass
class BacktestReport:
    pattern_id: int
    symbol: str
    n_trades: int
    win_rate: float
    avg_return: float
    total_return: float
    max_drawdown: float
    sharpe: float
    profit_factor: float
    expectancy: float
    trades: list[Trade] = field(default_factory=list)


def _load_pattern(pattern_id: int) -> Optional[pd.Series]:
    df = duckdb_client.query_df("SELECT * FROM patterns WHERE id = ?", [pattern_id])
    return None if df.empty else df.iloc[0]


def _load_price_path(symbol: str, start_ts, end_ts) -> pd.DataFrame:
    return duckdb_client.query_df(
        "SELECT open_time AS ts, close FROM candles_1s WHERE symbol = ? AND open_time BETWEEN ? AND ? ORDER BY open_time",
        [symbol, start_ts, end_ts],
    )


def _load_features_labels(symbol: str, start_ts=None, end_ts=None) -> pd.DataFrame:
    sql = """
        SELECT f.ts, f.symbol, f.spread, f.book_imb, f.delta_1s,
               f.rolling_delta_30s, f.rolling_volume_30s,
               l.fwd_return_30s, l.label
        FROM features_1s f
        JOIN labels_1s l ON f.ts = l.ts AND f.symbol = l.symbol
        WHERE f.symbol = ?
    """
    params: list = [symbol]
    if start_ts is not None:
        sql += " AND f.ts >= ?"
        params.append(start_ts)
    if end_ts is not None:
        sql += " AND f.ts <= ?"
        params.append(end_ts)
    sql += " ORDER BY f.ts"
    return duckdb_client.query_df(sql, params)


def _pattern_occurrences(prow: pd.Series, data: pd.DataFrame) -> pd.DataFrame:
    mask = load_pattern_mask(prow, data)
    return data[mask]


def _simulate_trade(
    symbol: str,
    ts,
    direction: int,
    stop_pct: float,
    take_pct: float,
    leverage: float,
) -> Optional[Trade]:
    """Simula um trade percorrendo o caminho real de preço (candles_1s) até o horizonte,
    verificando stop/take/liquidação intrabar — mais realista que usar só o retorno final."""
    entry_df = duckdb_client.query_df(
        "SELECT close FROM candles_1s WHERE symbol = ? AND open_time = ?", [symbol, ts]
    )
    if entry_df.empty:
        return None
    entry_price = float(entry_df.iloc[0]["close"])

    end_ts = pd.Timestamp(ts) + pd.Timedelta(seconds=HORIZON_SECONDS)
    path = _load_price_path(symbol, ts, end_ts)
    if path.empty:
        return None

    liq_pct_move = 1.0 / leverage if leverage > 0 else 1.0
    if direction == 1:
        stop_price = entry_price * (1 - stop_pct)
        take_price = entry_price * (1 + take_pct)
        liq_price = entry_price * (1 - liq_pct_move)
    else:
        stop_price = entry_price * (1 + stop_pct)
        take_price = entry_price * (1 - take_pct)
        liq_price = entry_price * (1 + liq_pct_move)

    exit_price = float(path.iloc[-1]["close"])
    exit_reason = "TIMEOUT"

    for _, row in path.iterrows():
        price = float(row["close"])
        if direction == 1:
            if price <= liq_price:
                exit_price, exit_reason = liq_price, "LIQUIDATION"
                break
            if price <= stop_price:
                exit_price, exit_reason = stop_price, "STOP"
                break
            if price >= take_price:
                exit_price, exit_reason = take_price, "TAKE"
                break
        else:
            if price >= liq_price:
                exit_price, exit_reason = liq_price, "LIQUIDATION"
                break
            if price >= stop_price:
                exit_price, exit_reason = stop_price, "STOP"
                break
            if price <= take_price:
                exit_price, exit_reason = take_price, "TAKE"
                break

    pnl_pct = ((exit_price - entry_price) / entry_price) * direction
    if exit_reason == "LIQUIDATION":
        pnl_pct = -1.0 / leverage  # perda total da margem

    return Trade(
        ts=ts,
        entry_price=entry_price,
        exit_price=exit_price,
        direction=direction,
        pnl_pct=pnl_pct,
        exit_reason=exit_reason,
    )


def _build_report(pattern_id: int, symbol: str, trades: list[Trade], leverage: float) -> BacktestReport:
    returns = np.array([t.pnl_pct * leverage for t in trades])
    wins = returns[returns > 0]
    losses = returns[returns <= 0]

    win_rate = float(len(wins) / len(returns)) if len(returns) else 0.0
    avg_return = float(returns.mean()) if len(returns) else 0.0
    total_return = float(returns.sum()) if len(returns) else 0.0

    equity_curve = np.cumsum(returns)
    running_max = np.maximum.accumulate(equity_curve) if len(equity_curve) else np.array([0.0])
    drawdown = equity_curve - running_max
    max_drawdown = float(drawdown.min()) if len(drawdown) else 0.0

    sharpe = float(returns.mean() / returns.std() * np.sqrt(len(returns))) if len(returns) > 1 and returns.std() > 0 else 0.0
    gross_profit = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(abs(losses.sum())) if len(losses) else 0.0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999.0

    return BacktestReport(
        pattern_id=pattern_id,
        symbol=symbol,
        n_trades=len(trades),
        win_rate=win_rate,
        avg_return=avg_return,
        total_return=total_return,
        max_drawdown=max_drawdown,
        sharpe=sharpe,
        profit_factor=profit_factor,
        expectancy=avg_return,
        trades=trades,
    )


def run_backtest(
    pattern_id: int,
    start_ts=None,
    end_ts=None,
    leverage: Optional[float] = None,
) -> Optional[BacktestReport]:
    """Executa o padrão contra o período histórico informado, simulando stop/take/liquidação
    de forma realista via candles reais (não apenas o retorno determinístico do label)."""
    prow = _load_pattern(pattern_id)
    if prow is None:
        logger.warning(f"Pattern {pattern_id} não encontrado")
        return None

    symbol = prow["symbol"]
    direction = int(prow["direction"])

    risk = compute_risk(pattern_id)
    if risk is None:
        logger.warning(f"Pattern {pattern_id}: risco não calculável, usando defaults conservadores (1x, stop=0.2%, take=0.4%)")
        stop_pct, take_pct, lev = 0.002, 0.004, 1.0
    else:
        stop_pct, take_pct, lev = risk.stop_pct, risk.take_pct, risk.leverage

    if leverage is not None:
        lev = leverage

    data = _load_features_labels(symbol, start_ts, end_ts)
    if data.empty:
        return None

    occurrences = _pattern_occurrences(prow, data)
    if occurrences.empty:
        return None

    trades: list[Trade] = []
    for ts in occurrences["ts"]:
        trade = _simulate_trade(symbol, ts, direction, stop_pct, take_pct, lev)
        if trade:
            trades.append(trade)

    if not trades:
        return None

    return _build_report(pattern_id, symbol, trades, lev)
