from __future__ import annotations

import pandas as pd
from loguru import logger

from backtest.engine import BacktestReport, run_backtest


def walk_forward(pattern_id: int, start_ts, end_ts, n_windows: int = 4) -> list[BacktestReport]:
    """Divide o período em N janelas consecutivas e roda o backtest em cada uma,
    permitindo verificar se o padrão se mantém consistente ao longo do tempo
    (e não apenas numa janela específica/sortuda)."""
    start = pd.Timestamp(start_ts)
    end = pd.Timestamp(end_ts)
    total_seconds = (end - start).total_seconds()
    if total_seconds <= 0 or n_windows <= 0:
        return []
    window_seconds = total_seconds / n_windows

    reports: list[BacktestReport] = []
    for i in range(n_windows):
        w_start = start + pd.Timedelta(seconds=window_seconds * i)
        w_end = start + pd.Timedelta(seconds=window_seconds * (i + 1))
        report = run_backtest(pattern_id, w_start, w_end)
        if report:
            reports.append(report)
        else:
            logger.warning(f"Pattern {pattern_id}: janela {i + 1}/{n_windows} sem trades")
    return reports
