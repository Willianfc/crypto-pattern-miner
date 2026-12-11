from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Optional

import pandas as pd

from pattern_engine.binning import DEFAULT_FEATURES
from pattern_engine.matcher import apply_pattern_edges, pattern_mask
from similarity_engine.engine import find_similar
from storage.client import duckdb_client

MIN_SCORE = 50.0
MIN_SIMILARITY_PCT = 60.0  # % de vizinhos históricos concordando com a direção do padrão


@dataclass
class Decision:
    symbol: str
    action: str  # "OPERATE" ou "NO_OPERATE"
    pattern_id: Optional[int]
    direction: Optional[int]
    confidence: Optional[float]
    similarity_pct: Optional[float]
    reason: str


def _current_features(symbol: str) -> Optional[dict[str, float]]:
    df = duckdb_client.query_df(
        "SELECT * FROM features_1s WHERE symbol = ? ORDER BY ts DESC LIMIT 1",
        [symbol],
    )
    if df.empty:
        return None
    row = df.iloc[0]
    return {c: float(row[c]) for c in DEFAULT_FEATURES}


def _active_patterns(symbol: str) -> pd.DataFrame:
    return duckdb_client.query_df(
        "SELECT * FROM patterns WHERE symbol = ? AND status = 'ACTIVE' ORDER BY score DESC",
        [symbol],
    )


def decide(symbol: str) -> Decision:
    """O robô NUNCA decide sozinho: só libera sinal se (1) existir padrão ativo cujas
    condições batem com o mercado agora, (2) o score do padrão for suficiente, e
    (3) o mercado atual for de fato parecido com o histórico do padrão (Similarity Engine).
    Caso contrário, retorna NO_OPERATE."""
    current = _current_features(symbol)
    if current is None:
        return Decision(symbol, "NO_OPERATE", None, None, None, None, "sem features recentes")

    patterns = _active_patterns(symbol)
    if patterns.empty:
        return Decision(symbol, "NO_OPERATE", None, None, None, None, "sem padrões ativos")

    current_df = pd.DataFrame([current])

    for _, prow in patterns.iterrows():
        score = float(prow["score"])
        if score < MIN_SCORE:
            continue

        features = tuple(json.loads(prow["features"]))
        bin_values = tuple(json.loads(prow["bin_values"]))
        bin_edges = json.loads(prow["bin_edges"]) if prow["bin_edges"] else {}
        base_cols = [f.replace("_bin", "") for f in features]
        edges_subset = {c: bin_edges.get(c) for c in base_cols}

        binned = apply_pattern_edges(current_df, edges_subset)
        mask = pattern_mask(binned, features, bin_values)
        if not bool(mask.iloc[0]):
            continue  # mercado atual não bate com as condições desse padrão

        direction = int(prow["direction"])
        sim = find_similar(symbol, current)
        if sim is None:
            continue
        similarity_pct = sim.pct_up if direction == 1 else sim.pct_down

        if similarity_pct < MIN_SIMILARITY_PCT:
            continue  # mercado atual não é suficientemente parecido com o histórico do padrão

        return Decision(
            symbol=symbol,
            action="OPERATE",
            pattern_id=int(prow["id"]),
            direction=direction,
            confidence=score,
            similarity_pct=similarity_pct,
            reason="padrão ativo + similaridade histórica confirmada",
        )

    return Decision(symbol, "NO_OPERATE", None, None, None, None, "nenhum padrão ativo bate com o mercado atual")
