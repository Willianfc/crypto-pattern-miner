from __future__ import annotations

from typing import Optional

import pandas as pd


def generate_labels_30s(candles_df: pd.DataFrame, horizon_seconds: int = 30, threshold: float = 0.0) -> Optional[pd.DataFrame]:
    """
    candles_df: colunas ['open_time', 'close_time', 'symbol', 'close'] (agrupadas em 1s)
    horizon_seconds: janela futura para retorno
    threshold: margem morta para classificar neutro (ex: 0.0005 = 5 bps)
    label: 1 (alta), -1 (baixa), 0 (neutro)
    """
    if candles_df.empty:
        return None

    df = candles_df.sort_values('close_time').copy()
    df['fwd_close'] = df['close'].shift(-horizon_seconds)
    df['fwd_return_30s'] = (df['fwd_close'] - df['close']) / df['close']

    def _label(ret):
        if pd.isna(ret):
            return pd.NA
        if ret > threshold:
            return 1
        if ret < -threshold:
            return -1
        return 0

    df['label'] = df['fwd_return_30s'].apply(_label)
    df = df.dropna(subset=['label'])
    df = df.rename(columns={'close_time': 'ts'})
    return df[['ts', 'symbol', 'fwd_return_30s', 'label']]
