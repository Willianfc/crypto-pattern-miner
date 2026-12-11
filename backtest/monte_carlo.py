from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from backtest.engine import BacktestReport


@dataclass
class MonteCarloResult:
    n_simulations: int
    mean_final_return: float
    worst_drawdown_p95: float
    prob_of_loss: float


def monte_carlo(report: BacktestReport, n_simulations: int = 1000, leverage: float = 1.0) -> MonteCarloResult:
    """Reamostra (bootstrap) a ordem dos trades para estimar a robustez do resultado
    a diferentes sequências possíveis — evita a ilusão de que a sequência histórica
    observada foi a única possível."""
    returns = np.array([t.pnl_pct * leverage for t in report.trades])
    if len(returns) == 0:
        return MonteCarloResult(n_simulations, 0.0, 0.0, 1.0)

    rng = np.random.default_rng(42)
    final_returns = np.empty(n_simulations)
    worst_drawdowns = np.empty(n_simulations)

    for i in range(n_simulations):
        sample = rng.choice(returns, size=len(returns), replace=True)
        equity = np.cumsum(sample)
        running_max = np.maximum.accumulate(equity)
        drawdown = equity - running_max
        final_returns[i] = equity[-1]
        worst_drawdowns[i] = drawdown.min()

    return MonteCarloResult(
        n_simulations=n_simulations,
        mean_final_return=float(final_returns.mean()),
        worst_drawdown_p95=float(np.percentile(worst_drawdowns, 5)),  # 5º percentil = pior 5% dos casos
        prob_of_loss=float((final_returns < 0).mean()),
    )
