from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd


@dataclass
class FeatureRow:
    ts: pd.Timestamp
    symbol: str
    mid_price: float
    spread: float
    book_imb: float
    vwap_1s: float
    delta_1s: float
    rolling_delta_30s: float
    rolling_volume_30s: float


def compute_features_1s(book_df: pd.DataFrame, trades_df: pd.DataFrame) -> Optional[pd.DataFrame]:
    """
    book_df: colunas ['event_time', 'symbol', 'bids', 'asks']
    trades_df: colunas ['event_time', 'symbol', 'price', 'quantity', 'is_buyer_maker']

    Retorna DataFrame com as colunas de FeatureRow.
    """
    if book_df.empty:
        return None

    def _mid_spread(row):
        try:
            best_bid = row['bids'][0][0]
            best_ask = row['asks'][0][0]
            mid = (best_bid + best_ask) / 2
            spread = best_ask - best_bid
            return pd.Series([mid, spread])
        except Exception:
            return pd.Series([pd.NA, pd.NA])

    book_tmp = book_df.copy()
    book_tmp[['mid_price', 'spread']] = book_tmp.apply(_mid_spread, axis=1)

    def _imb(row):
        try:
            bid_qty = sum(q for _, q in row['bids'])
            ask_qty = sum(q for _, q in row['asks'])
            denom = bid_qty + ask_qty
            if denom == 0:
                return pd.NA
            return (bid_qty - ask_qty) / denom
        except Exception:
            return pd.NA

    book_tmp['book_imb'] = book_tmp.apply(_imb, axis=1)
    book_tmp['sec'] = pd.to_datetime(book_tmp['event_time']).dt.floor('s')
    book_sec = (
        book_tmp.groupby('sec').agg(
            symbol=('symbol', 'last'),
            mid_price=('mid_price', 'last'),
            spread=('spread', 'last'),
            book_imb=('book_imb', 'last'),
        )
    )

    trades_df = trades_df.copy()
    trades_df['notional'] = trades_df['price'] * trades_df['quantity']
    trades_df['signed_qty'] = trades_df.apply(lambda r: -r['quantity'] if r['is_buyer_maker'] else r['quantity'], axis=1)
    trades_df['sec'] = pd.to_datetime(trades_df['event_time']).dt.floor('s')

    vwap_series = trades_df.groupby('sec').apply(lambda g: g['notional'].sum() / g['quantity'].sum()) if not trades_df.empty else pd.Series(dtype=float)
    delta_series = trades_df.groupby('sec')['signed_qty'].sum() if not trades_df.empty else pd.Series(dtype=float)
    volume_series = trades_df.groupby('sec')['quantity'].sum() if not trades_df.empty else pd.Series(dtype=float)

    feat = book_sec.copy()
    feat['vwap_1s'] = vwap_series.reindex(feat.index)
    feat['delta_1s'] = delta_series.reindex(feat.index)
    feat['rolling_delta_30s'] = feat['delta_1s'].rolling(window=30, min_periods=1).sum()
    feat['rolling_volume_30s'] = volume_series.reindex(feat.index).rolling(window=30, min_periods=1).sum()
    feat[['vwap_1s', 'delta_1s', 'rolling_delta_30s', 'rolling_volume_30s']] = (
        feat[['vwap_1s', 'delta_1s', 'rolling_delta_30s', 'rolling_volume_30s']].fillna(0.0)
    )

    feat = feat.dropna(subset=['mid_price', 'spread', 'book_imb'])
    feat.reset_index(inplace=True)
    feat.rename(columns={'sec': 'ts'}, inplace=True)

    return feat[['ts', 'symbol', 'mid_price', 'spread', 'book_imb', 'vwap_1s', 'delta_1s', 'rolling_delta_30s', 'rolling_volume_30s']]
