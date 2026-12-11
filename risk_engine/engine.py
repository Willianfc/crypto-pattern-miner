from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from pattern_engine.matcher import load_pattern_mask
from pattern_engine.runner import load_features_and_labels
from storage.client import duckdb_client

KELLY_FRACTION = 0.3  # Kelly FRACIONÁRIO — nunca Kelly puro em futuros alavancados
MAX_LEVERAGE = 10.0
MIN_LEVERAGE = 1.0
MAX_CAPITAL_PCT = 0.05  # nunca arriscar mais que 5% do capital por trade, mesmo com Kelly alto


@dataclass
class RiskParams:
    pattern_id: int
    leverage: float
    capital_pct: float
    stop_pct: float
    take_pct: float
    kelly_fraction: float


def _pattern_group(prow: pd.Series) -> pd.DataFrame:
    data = load_features_and_labels(prow["symbol"])
    if data.empty:
        return data
    mask = load_pattern_mask(prow, data)
    return data[mask]


def compute_risk(pattern_id: int) -> Optional[RiskParams]:
    """Traduz confiança/score de um padrão em parâmetros de risco: alavancagem,
    % de capital (Kelly fracionário) e stop/take derivados do histórico real do padrão."""
    prow_df = duckdb_client.query_df("SELECT * FROM patterns WHERE id = ?", [pattern_id])
    if prow_df.empty:
        return None
    prow = prow_df.iloc[0]
    direction = int(prow["direction"])

    group = _pattern_group(prow)
    if group.empty:
        return None

    wins = group[group["label"] == direction]
    losses = group[group["label"] == -direction]
    if wins.empty or losses.empty:
        return None

    win_rate = len(wins) / len(group)
    avg_win = float(wins["fwd_return_30s"].abs().mean())
    avg_loss = float(losses["fwd_return_30s"].abs().mean())
    if avg_loss == 0:
        return None

    payoff = avg_win / avg_loss
    kelly = max(0.0, win_rate - (1 - win_rate) / payoff)
    kelly_frac = kelly * KELLY_FRACTION
    capital_pct = min(kelly_frac, MAX_CAPITAL_PCT)

    score = float(prow["score"])
    leverage = MIN_LEVERAGE + (MAX_LEVERAGE - MIN_LEVERAGE) * min(1.0, score / 100)

    return RiskParams(
        pattern_id=pattern_id,
        leverage=round(leverage, 2),
        capital_pct=round(capital_pct, 4),
        stop_pct=round(avg_loss, 4),
        take_pct=round(avg_win, 4),
        kelly_fraction=round(kelly_frac, 4),
    )
