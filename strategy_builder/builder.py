from __future__ import annotations

import json
from datetime import datetime, timezone
from itertools import combinations

import pandas as pd
from loguru import logger

from pattern_engine.matcher import load_pattern_mask
from pattern_engine.runner import load_features_and_labels
from storage.client import duckdb_client

MIN_OCCURRENCES = 20
MIN_IMPROVEMENT = 0.03  # estratégia composta deve superar o melhor padrão individual em >= 3 p.p.


def _load_active_patterns(symbol: str) -> pd.DataFrame:
    return duckdb_client.query_df(
        "SELECT * FROM patterns WHERE symbol = ? AND status = 'ACTIVE'",
        [symbol],
    )


def _store_strategy(
    symbol: str,
    pattern_ids: list[int],
    direction: int,
    occurrences: int,
    win_rate: float,
    expectancy: float,
    score: float,
) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duckdb_client.insert(
        "strategies",
        ["symbol", "pattern_ids", "direction", "occurrences", "win_rate", "expectancy", "score", "status", "created_at"],
        [(symbol, json.dumps(pattern_ids), direction, occurrences, win_rate, expectancy, score, "ACTIVE", now)],
    )


def discover_strategies(symbol: str, max_patterns: int = 2) -> int:
    """Combina padrões ativos complementares (mesma direção) em estratégias compostas,
    apenas quando a combinação supera o melhor padrão individual isoladamente."""
    patterns_df = _load_active_patterns(symbol)
    if len(patterns_df) < 2:
        return 0

    data = load_features_and_labels(symbol)
    if data.empty:
        return 0

    created = 0
    for combo_size in range(2, max_patterns + 1):
        for combo in combinations(patterns_df.index, combo_size):
            rows = patterns_df.loc[list(combo)]
            if rows["direction"].nunique() != 1:
                continue  # só combina padrões que apontam para a mesma direção
            direction = int(rows["direction"].iloc[0])

            mask = pd.Series(True, index=data.index)
            for _, prow in rows.iterrows():
                mask &= load_pattern_mask(prow, data)

            group = data[mask]
            n = len(group)
            if n < MIN_OCCURRENCES:
                continue

            win_rate_combo = float((group["label"] == direction).mean())
            best_individual = float(rows["win_rate_test"].max())
            if win_rate_combo < best_individual + MIN_IMPROVEMENT:
                continue

            expectancy = float((group["fwd_return_30s"] * direction).mean())
            score = float(win_rate_combo * 100 * min(1.0, n / 1000))

            _store_strategy(symbol, [int(i) for i in rows["id"]], direction, n, win_rate_combo, expectancy, score)
            created += 1

    logger.info(f"{symbol}: {created} estratégias compostas criadas")
    return created
