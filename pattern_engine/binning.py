from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd

# Features "estacionárias"/limitadas escolhidas para binning.
# mid_price e vwap_1s ficam de fora por serem níveis de preço absolutos (não estacionários).
DEFAULT_FEATURES = [
    "spread",
    "book_imb",
    "delta_1s",
    "rolling_delta_30s",
    "rolling_volume_30s",
]


def compute_bin_edges(
    df: pd.DataFrame,
    features: Iterable[str] = DEFAULT_FEATURES,
    n_bins: int = 4,
) -> dict[str, Optional[list[float]]]:
    """Calcula os limites de bin (quantis) a partir do conjunto de treino."""
    edges: dict[str, Optional[list[float]]] = {}
    for col in features:
        try:
            _, bins = pd.qcut(df[col], q=n_bins, retbins=True, duplicates="drop")
            edges[col] = list(bins)
        except (ValueError, KeyError):
            edges[col] = None
    return edges


def apply_bins(df: pd.DataFrame, edges: dict[str, Optional[list[float]]]) -> pd.DataFrame:
    """Aplica os limites de bin (calculados no treino) a qualquer DataFrame (treino ou teste)."""
    df = df.copy()
    for col, bins in edges.items():
        bin_col = f"{col}_bin"
        if not bins or col not in df.columns:
            df[bin_col] = 0
            continue
        binned = pd.cut(df[col], bins=bins, labels=False, include_lowest=True)
        df[bin_col] = binned.fillna(-1).astype(int)
    return df
