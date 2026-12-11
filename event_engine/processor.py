from __future__ import annotations

import json
from typing import Optional

import pandas as pd

from features.core import compute_features_1s
from label_generator.core import generate_labels_30s
from storage.client import duckdb_client


def load_book_and_trades(symbol: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    book = duckdb_client.query_df(
        "SELECT event_time, symbol, bids, asks FROM book_snapshot WHERE symbol = ? ORDER BY event_time",
        [symbol],
    )
    if not book.empty:
        book["bids"] = book["bids"].apply(json.loads)
        book["asks"] = book["asks"].apply(json.loads)

    trades = duckdb_client.query_df(
        "SELECT event_time, symbol, price, quantity, is_buyer_maker FROM trades WHERE symbol = ? ORDER BY event_time",
        [symbol],
    )
    return book, trades


def load_candles(symbol: str) -> pd.DataFrame:
    candles = duckdb_client.query_df(
        "SELECT close_time, symbol, close FROM candles_1s WHERE symbol = ? ORDER BY close_time",
        [symbol],
    )
    if not candles.empty:
        return candles
    # Fallback: sintetiza candles de 1s a partir de trades (último preço do segundo)
    trades = duckdb_client.query_df(
        "SELECT event_time, symbol, price FROM trades WHERE symbol = ? ORDER BY event_time",
        [symbol],
    )
    if trades.empty:
        # Fallback 2: sintetiza a partir do livro (mid price por segundo)
        book = duckdb_client.query_df(
            "SELECT event_time, symbol, bids, asks FROM book_snapshot WHERE symbol = ? ORDER BY event_time",
            [symbol],
        )
        if book.empty:
            return trades.rename(columns={})  # vazio
        book['bids'] = book['bids'].apply(json.loads)
        book['asks'] = book['asks'].apply(json.loads)
        def _mid(row):
            try:
                bb = row['bids'][0][0]
                ba = row['asks'][0][0]
                return (bb + ba) / 2
            except Exception:
                return pd.NA
        book['mid'] = book.apply(_mid, axis=1)
        book = book.dropna(subset=['mid'])
        book['close_time'] = pd.to_datetime(book['event_time']).dt.floor('s')
        close_series = book.groupby('close_time')['mid'].last()
        out = close_series.reset_index().rename(columns={'mid': 'close'})
        out['symbol'] = symbol
        return out[['close_time', 'symbol', 'close']]
    trades['close_time'] = pd.to_datetime(trades['event_time']).dt.floor('s')
    close_series = trades.groupby('close_time')['price'].last()
    out = close_series.reset_index().rename(columns={'price': 'close'})
    out['symbol'] = symbol
    return out[['close_time', 'symbol', 'close']]


def compute_and_store_features(symbol: str) -> Optional[int]:
    book, trades = load_book_and_trades(symbol)
    feat_df = compute_features_1s(book, trades)
    if feat_df is None or feat_df.empty:
        return 0
    duckdb_client.insert(
        "features_1s",
        [
            "ts",
            "symbol",
            "mid_price",
            "spread",
            "book_imb",
            "vwap_1s",
            "delta_1s",
            "rolling_delta_30s",
            "rolling_volume_30s",
        ],
        feat_df.itertuples(index=False, name=None),
    )
    return len(feat_df)


def compute_and_store_labels(symbol: str) -> Optional[int]:
    candles = load_candles(symbol)
    labels_df = generate_labels_30s(candles)
    if labels_df is None or labels_df.empty:
        return 0
    duckdb_client.insert(
        "labels_1s",
        ["ts", "symbol", "fwd_return_30s", "label"],
        labels_df.itertuples(index=False, name=None),
    )
    return len(labels_df)
