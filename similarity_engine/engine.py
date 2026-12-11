from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

from pattern_engine.binning import DEFAULT_FEATURES
from storage.client import duckdb_client


@dataclass
class SimilarityResult:
    symbol: str
    k: int
    pct_up: float
    pct_down: float
    pct_neutral: float
    avg_distance: float
    similar_occurrences: int


def load_history(symbol: str) -> pd.DataFrame:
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


def find_similar(
    symbol: str,
    current_features: dict[str, float],
    k: int = 50,
    feature_cols: list[str] = DEFAULT_FEATURES,
) -> Optional[SimilarityResult]:
    """Responde: 'o mercado agora é parecido com algum momento do passado?'

    Usa k-NN (normalizado por z-score) sobre o histórico de features e retorna
    a distribuição de resultados (subiu/caiu/neutro) nas situações mais parecidas.
    """
    history = load_history(symbol)
    if history.empty or len(history) < k * 2:
        return None

    X = history[feature_cols].to_numpy(dtype=float)
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std == 0] = 1.0
    X_norm = (X - mean) / std

    query = np.array([[current_features.get(c, 0.0) for c in feature_cols]], dtype=float)
    query_norm = (query - mean) / std

    n_neighbors = min(k, len(history))
    nn = NearestNeighbors(n_neighbors=n_neighbors)
    nn.fit(X_norm)
    distances, indices = nn.kneighbors(query_norm)

    neighbors = history.iloc[indices[0]]
    pct_up = float((neighbors["label"] == 1).mean() * 100)
    pct_down = float((neighbors["label"] == -1).mean() * 100)
    pct_neutral = float((neighbors["label"] == 0).mean() * 100)
    avg_distance = float(distances[0].mean())

    return SimilarityResult(
        symbol=symbol,
        k=n_neighbors,
        pct_up=pct_up,
        pct_down=pct_down,
        pct_neutral=pct_neutral,
        avg_distance=avg_distance,
        similar_occurrences=n_neighbors,
    )
