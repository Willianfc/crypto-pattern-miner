from __future__ import annotations

import sys
from datetime import datetime, timezone

from loguru import logger

from backtest.engine import BacktestReport, run_backtest
from backtest.monte_carlo import monte_carlo
from backtest.regime import stress_test_by_regime
from backtest.walk_forward import walk_forward
from storage.client import duckdb_client


def _store_report(pattern_id: int, symbol: str, report: BacktestReport, start_ts, end_ts, kind: str, leverage: float) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duckdb_client.insert(
        "backtest_reports",
        [
            "pattern_id",
            "symbol",
            "period_start",
            "period_end",
            "n_trades",
            "win_rate",
            "avg_return",
            "total_return",
            "max_drawdown",
            "sharpe",
            "profit_factor",
            "expectancy",
            "leverage",
            "kind",
            "created_at",
        ],
        [
            (
                pattern_id,
                symbol,
                start_ts,
                end_ts,
                report.n_trades,
                report.win_rate,
                report.avg_return,
                report.total_return,
                report.max_drawdown,
                report.sharpe,
                report.profit_factor,
                report.expectancy,
                leverage,
                kind,
                now,
            )
        ],
    )


def run_full_report(pattern_id: int, start_ts=None, end_ts=None) -> None:
    duckdb_client.create_tables()

    report = run_backtest(pattern_id, start_ts, end_ts)
    if report is None:
        logger.warning(f"Pattern {pattern_id}: sem trades no período informado")
        return

    logger.info(
        f"[BACKTEST] pattern={pattern_id} symbol={report.symbol} n={report.n_trades} "
        f"win_rate={report.win_rate * 100:.1f}% total_return={report.total_return * 100:.2f}% "
        f"max_dd={report.max_drawdown * 100:.2f}% sharpe={report.sharpe:.2f} pf={report.profit_factor:.2f}"
    )
    _store_report(pattern_id, report.symbol, report, start_ts, end_ts, "FULL", 1.0)

    mc = monte_carlo(report)
    logger.info(
        f"[MONTE CARLO] pattern={pattern_id} retorno_medio={mc.mean_final_return * 100:.2f}% "
        f"pior_dd_p95={mc.worst_drawdown_p95 * 100:.2f}% prob_perda={mc.prob_of_loss * 100:.1f}%"
    )

    stress = stress_test_by_regime(report.symbol, report.trades)
    for regime, stats in stress.items():
        logger.info(
            f"[STRESS TEST {regime}] n={stats['n_trades']} win_rate={stats['win_rate'] * 100:.1f}% "
            f"avg_return={stats['avg_return'] * 100:.2f}%"
        )

    if start_ts and end_ts:
        wf_reports = walk_forward(pattern_id, start_ts, end_ts, n_windows=4)
        for i, wf in enumerate(wf_reports):
            logger.info(
                f"[WALK-FORWARD {i + 1}] n={wf.n_trades} win_rate={wf.win_rate * 100:.1f}% "
                f"total_return={wf.total_return * 100:.2f}%"
            )
            _store_report(pattern_id, wf.symbol, wf, start_ts, end_ts, f"WALK_FORWARD_{i + 1}", 1.0)


def main() -> None:
    if len(sys.argv) < 2:
        logger.error("Uso: python -m backtest.runner <pattern_id> [start_ts] [end_ts]")
        return
    pattern_id = int(sys.argv[1])
    start_ts = sys.argv[2] if len(sys.argv) > 2 else None
    end_ts = sys.argv[3] if len(sys.argv) > 3 else None
    run_full_report(pattern_id, start_ts, end_ts)


if __name__ == "__main__":
    main()
