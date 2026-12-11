from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd
from scipy.stats import binomtest


@dataclass
class PatternResult:
    features: tuple[str, ...]
    bin_values: tuple[int, ...]
    direction: int  # 1 = alta, -1 = baixa
    occurrences_train: int
    win_rate_train: float
    p_value_train: float
    occurrences_test: int
    win_rate_test: float
    avg_return_test: float
    profit_factor: float
    expectancy: float
    score: float
    last_occurrence: Any


def time_split(df: pd.DataFrame, ts_col: str = "ts", train_frac: float = 0.7) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split temporal (out-of-sample): treino = primeiros X%, teste = restante mais recente."""
    df_sorted = df.sort_values(ts_col).reset_index(drop=True)
    split_idx = int(len(df_sorted) * train_frac)
    return df_sorted.iloc[:split_idx], df_sorted.iloc[split_idx:]


def _filter_by_bins(df: pd.DataFrame, features: tuple[str, ...], bin_values: tuple[int, ...]) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    for col, val in zip(features, bin_values):
        mask &= df[col] == val
    return df[mask]


def validate_pattern(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    features: tuple[str, ...],
    bin_values: tuple[int, ...],
    direction: int,
    min_occurrences: int = 30,
    min_win_rate: float = 0.55,
    max_p_value: float = 0.05,
    generalization_tolerance: float = 0.8,
) -> Optional[PatternResult]:
    """Valida um padrão candidato: significância estatística no treino + generalização no teste (out-of-sample)."""
    train_group = _filter_by_bins(train_df, features, bin_values)
    n_train = len(train_group)
    if n_train < min_occurrences:
        return None

    hits_train = int((train_group["label"] == direction).sum())
    win_rate_train = hits_train / n_train
    if win_rate_train < min_win_rate:
        return None

    p_value = binomtest(hits_train, n_train, 0.5, alternative="greater").pvalue
    if p_value > max_p_value:
        return None

    test_group = _filter_by_bins(test_df, features, bin_values)
    n_test = len(test_group)
    min_test_occurrences = max(5, min_occurrences // 3)
    if n_test < min_test_occurrences:
        return None

    win_rate_test = (test_group["label"] == direction).mean()
    if win_rate_test < min_win_rate * generalization_tolerance:
        return None

    wins = test_group[test_group["label"] == direction]
    losses = test_group[test_group["label"] == -direction]
    gross_profit = wins["fwd_return_30s"].abs().sum()
    gross_loss = losses["fwd_return_30s"].abs().sum()
    profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else 999.0

    expectancy = float((test_group["fwd_return_30s"] * direction).mean())
    avg_return_test = expectancy

    # Score simples: combina taxa de acerto out-of-sample com robustez da amostra (satura em 1000 ocorrências)
    score = float(win_rate_test * 100 * min(1.0, n_test / 1000))

    last_occurrence = test_group["ts"].max() if not test_group.empty else train_group["ts"].max()

    return PatternResult(
        features=features,
        bin_values=bin_values,
        direction=direction,
        occurrences_train=n_train,
        win_rate_train=win_rate_train,
        p_value_train=float(p_value),
        occurrences_test=n_test,
        win_rate_test=float(win_rate_test),
        avg_return_test=avg_return_test,
        profit_factor=profit_factor,
        expectancy=expectancy,
        score=score,
        last_occurrence=last_occurrence,
    )
