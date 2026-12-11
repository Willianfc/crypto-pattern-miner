from __future__ import annotations

from itertools import combinations
from typing import Iterable

import pandas as pd

from pattern_engine.binning import DEFAULT_FEATURES


def candidate_combos(
    features: Iterable[str] = DEFAULT_FEATURES,
    max_combo: int = 2,
) -> list[tuple[str, ...]]:
    """Gera combinações de colunas de bin (1 a max_combo features por padrão)."""
    bin_cols = [f"{c}_bin" for c in features]
    combos: list[tuple[str, ...]] = []
    for r in range(1, max_combo + 1):
        combos.extend(combinations(bin_cols, r))
    return combos


def discover_candidates(
    train_df: pd.DataFrame,
    max_combo: int = 2,
    min_occurrences: int = 30,
) -> list[dict]:
    """Percorre o treino e retorna combinações (feature, bin) com ocorrência mínima.

    Cada candidato: {"features": (colA, colB, ...), "bin_values": (v1, v2, ...), "n_train": int}
    """
    candidates: list[dict] = []
    for combo in candidate_combos(max_combo=max_combo):
        cols = list(combo)
        if not all(c in train_df.columns for c in cols):
            continue
        grouped = train_df.groupby(cols).size().reset_index(name="n")
        grouped = grouped[grouped["n"] >= min_occurrences]
        for _, row in grouped.iterrows():
            bin_values = tuple(int(row[c]) for c in cols)
            candidates.append({"features": tuple(cols), "bin_values": bin_values, "n_train": int(row["n"])})
    return candidates
