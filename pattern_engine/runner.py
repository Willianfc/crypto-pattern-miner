from __future__ import annotations

import json
from datetime import datetime, timezone

from loguru import logger

from config.settings import settings
from pattern_engine.binning import DEFAULT_FEATURES, apply_bins, compute_bin_edges
from pattern_engine.discovery import discover_candidates
from pattern_engine.validation import PatternResult, time_split, validate_pattern
from storage.client import duckdb_client


def load_features_and_labels(symbol: str):
    return duckdb_client.query_df(
        """
        SELECT f.ts, f.symbol, f.spread, f.book_imb, f.delta_1s,
               f.rolling_delta_30s, f.rolling_volume_30s,
               l.fwd_return_30s, l.label
        FROM features_1s f
        JOIN labels_1s l ON f.ts = l.ts AND f.symbol = l.symbol
        WHERE f.symbol = ?
        ORDER BY f.ts
        """,
        [symbol],
    )


def _store_patterns(symbol: str, patterns: list[PatternResult], edges: dict) -> None:
    rows = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for p in patterns:
        last_occ = p.last_occurrence
        if hasattr(last_occ, "to_pydatetime"):
            last_occ = last_occ.to_pydatetime()
        base_cols = [f.replace("_bin", "") for f in p.features]
        edges_subset = {c: edges.get(c) for c in base_cols}
        rows.append(
            (
                symbol,
                json.dumps(list(p.features)),
                json.dumps(list(p.bin_values)),
                p.direction,
                p.occurrences_train,
                p.win_rate_train,
                p.p_value_train,
                p.occurrences_test,
                p.win_rate_test,
                p.avg_return_test,
                p.profit_factor,
                p.expectancy,
                p.score,
                last_occ,
                "ACTIVE",
                json.dumps(edges_subset),
                now,
            )
        )
    duckdb_client.insert(
        "patterns",
        [
            "symbol",
            "features",
            "bin_values",
            "direction",
            "occurrences_train",
            "win_rate_train",
            "p_value_train",
            "occurrences_test",
            "win_rate_test",
            "avg_return_test",
            "profit_factor",
            "expectancy",
            "score",
            "last_occurrence",
            "status",
            "bin_edges",
            "created_at",
        ],
        rows,
    )


def run_for_symbol(symbol: str, min_occurrences: int = 30, max_combo: int = 2) -> int:
    df = load_features_and_labels(symbol)
    if df.empty or len(df) < min_occurrences * 4:
        logger.warning(f"{symbol}: dados insuficientes para mineração ({len(df)} linhas)")
        return 0

    train_df, test_df = time_split(df)

    edges = compute_bin_edges(train_df, DEFAULT_FEATURES)
    train_binned = apply_bins(train_df, edges)
    test_binned = apply_bins(test_df, edges)

    candidates = discover_candidates(train_binned, max_combo=max_combo, min_occurrences=min_occurrences)
    logger.info(f"{symbol}: {len(candidates)} candidatos gerados")

    validated: list[PatternResult] = []
    for cand in candidates:
        for direction in (1, -1):
            result = validate_pattern(
                train_binned,
                test_binned,
                cand["features"],
                cand["bin_values"],
                direction,
                min_occurrences=min_occurrences,
            )
            if result:
                validated.append(result)

    logger.info(f"{symbol}: {len(validated)} padrões validados (out-of-sample)")

    if validated:
        _store_patterns(symbol, validated, edges)

    return len(validated)


def main() -> None:
    duckdb_client.create_tables()
    for sym in settings.collector.symbols:
        logger.info(f"Minerando padrões para {sym}")
        run_for_symbol(sym)


if __name__ == "__main__":
    main()
