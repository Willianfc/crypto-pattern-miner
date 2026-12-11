from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from loguru import logger

from storage.client import duckdb_client

MIN_RECENT_OCCURRENCES = 10
MIN_WIN_RATE = 0.55
GENERALIZATION_TOLERANCE = 0.8
RECENT_WINDOW_HOURS = 24


def _load_recent_data(symbol: str, hours: int = RECENT_WINDOW_HOURS) -> pd.DataFrame:
    return duckdb_client.query_df(
        f"""
        SELECT f.ts, f.symbol, f.spread, f.book_imb, f.delta_1s,
               f.rolling_delta_30s, f.rolling_volume_30s,
               l.fwd_return_30s, l.label
        FROM features_1s f
        JOIN labels_1s l ON f.ts = l.ts AND f.symbol = l.symbol
        WHERE f.symbol = ? AND f.ts >= current_timestamp - INTERVAL '{hours} HOUR'
        ORDER BY f.ts
        """,
        [symbol],
    )


def _apply_stored_edges(df: pd.DataFrame, bin_edges: dict[str, Optional[list[float]]]) -> pd.DataFrame:
    df = df.copy()
    for col, edges in bin_edges.items():
        bin_col = f"{col}_bin"
        if not edges or col not in df.columns:
            df[bin_col] = 0
            continue
        binned = pd.cut(df[col], bins=edges, labels=False, include_lowest=True)
        df[bin_col] = binned.fillna(-1).astype(int)
    return df


def rescore_pattern(pattern_row: pd.Series, recent_df: pd.DataFrame) -> Optional[dict]:
    """Reavalia um padrão contra a janela recente de dados, usando os MESMOS bin_edges
    calculados na descoberta original (evita inconsistência de re-binagem)."""
    features = tuple(json.loads(pattern_row["features"]))
    bin_values = tuple(json.loads(pattern_row["bin_values"]))
    direction = int(pattern_row["direction"])
    bin_edges = json.loads(pattern_row["bin_edges"]) if pattern_row["bin_edges"] else {}

    base_cols = [f.replace("_bin", "") for f in features]
    edges_subset = {c: bin_edges.get(c) for c in base_cols}

    binned_df = _apply_stored_edges(recent_df, edges_subset)

    mask = pd.Series(True, index=binned_df.index)
    for col, val in zip(features, bin_values):
        if col not in binned_df.columns:
            return None
        mask &= binned_df[col] == val
    group = binned_df[mask]

    n = len(group)
    if n < MIN_RECENT_OCCURRENCES:
        return None  # dado recente insuficiente; mantém status atual sem alterar

    win_rate_recent = float((group["label"] == direction).mean())
    expectancy_recent = float((group["fwd_return_30s"] * direction).mean())

    status = "ACTIVE" if win_rate_recent >= MIN_WIN_RATE * GENERALIZATION_TOLERANCE else "INACTIVE"
    score = float(win_rate_recent * 100 * min(1.0, n / 1000))

    return {
        "id": int(pattern_row["id"]),
        "occurrences_recent": n,
        "win_rate_recent": win_rate_recent,
        "expectancy_recent": expectancy_recent,
        "score": score,
        "status": status,
    }


def rescore_all(symbol: str, hours: int = RECENT_WINDOW_HOURS) -> int:
    """Reavalia todos os padrões do símbolo com base na janela recente. Padrões que
    caem de performance perdem status ACTIVE; os que se mantêm/sobem têm score atualizado."""
    patterns_df = duckdb_client.query_df("SELECT * FROM patterns WHERE symbol = ?", [symbol])
    if patterns_df.empty:
        return 0

    recent_df = _load_recent_data(symbol, hours=hours)
    if recent_df.empty:
        logger.warning(f"{symbol}: sem dados recentes ({hours}h) para reavaliação de padrões")
        return 0

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    updated = 0
    for _, row in patterns_df.iterrows():
        result = rescore_pattern(row, recent_df)
        if result is None:
            continue
        duckdb_client.execute(
            """
            UPDATE patterns
            SET win_rate_test = ?, avg_return_test = ?, score = ?, status = ?, last_occurrence = ?
            WHERE id = ?
            """,
            [
                result["win_rate_recent"],
                result["expectancy_recent"],
                result["score"],
                result["status"],
                now,
                result["id"],
            ],
        )
        updated += 1
    logger.info(f"{symbol}: {updated} padrões reavaliados (janela {hours}h)")
    return updated
