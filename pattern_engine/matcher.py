from __future__ import annotations

import json
from typing import Optional

import pandas as pd


def apply_pattern_edges(df: pd.DataFrame, bin_edges: dict[str, Optional[list[float]]]) -> pd.DataFrame:
    """Aplica limites de bin (armazenados junto ao padrão) a um DataFrame de features brutas."""
    df = df.copy()
    for col, edges in bin_edges.items():
        bin_col = f"{col}_bin"
        if not edges or col not in df.columns:
            df[bin_col] = 0
            continue
        binned = pd.cut(df[col], bins=edges, labels=False, include_lowest=True)
        df[bin_col] = binned.fillna(-1).astype(int)
    return df


def pattern_mask(df_binned: pd.DataFrame, features: tuple[str, ...], bin_values: tuple[int, ...]) -> pd.Series:
    """Máscara booleana de onde as condições do padrão (feature_bin == valor) se aplicam."""
    mask = pd.Series(True, index=df_binned.index)
    for col, val in zip(features, bin_values):
        if col not in df_binned.columns:
            return pd.Series(False, index=df_binned.index)
        mask &= df_binned[col] == val
    return mask


def load_pattern_mask(row: pd.Series, df: pd.DataFrame) -> pd.Series:
    """Dado uma linha da tabela `patterns` e um DataFrame de features brutas, retorna a
    máscara booleana de onde o padrão se aplica (usando os bin_edges originais do padrão)."""
    features = tuple(json.loads(row["features"]))
    bin_values = tuple(json.loads(row["bin_values"]))
    bin_edges = json.loads(row["bin_edges"]) if row["bin_edges"] else {}
    base_cols = [f.replace("_bin", "") for f in features]
    edges_subset = {c: bin_edges.get(c) for c in base_cols}
    binned = apply_pattern_edges(df, edges_subset)
    return pattern_mask(binned, features, bin_values)
