from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Optional

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from config.settings import settings
from storage.client import duckdb_client


app = FastAPI()
_shutdown_event: Any = None


def set_shutdown_event(event) -> None:
    global _shutdown_event
    _shutdown_event = event


@app.post("/_admin/shutdown")
def admin_shutdown():
    import os
    if _shutdown_event:
        _shutdown_event.set()
    return {"status": "shutting down"}

# CORS para dashboard local (Vite padrão 5173)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "time": datetime.utcnow().isoformat() + "Z",
        "symbols": list(settings.collector.symbols),
    }


@app.get("/")
def root():
    return {
        "message": "API online. Use /docs para explorar os endpoints ou acesse o Dashboard em http://localhost:5173",
        "docs": "/docs",
    }


@app.get("/symbols")
def symbols():
    return {"symbols": list(settings.collector.symbols)}


@app.get("/metrics/rows")
def metrics_rows():
    tables = {
        "book_snapshot": "event_time",
        "trades": "event_time",
        "candles_1s": "close_time",
        "features_1s": "ts",
        "labels_1s": "ts",
        "patterns": "created_at",
        "strategies": "created_at",
        "paper_positions": "opened_at",
        "paper_equity": "ts",
        "ai_decisions": "created_at",
    }
    out = {}
    for t, col in tables.items():
        try:
            df = duckdb_client.query_df(f"SELECT COUNT(*) AS n, MAX({col}) AS max_ts FROM {t}")
            out[t] = {"rows": int(df.loc[0, "n"] or 0), "max_ts": str(df.loc[0, "max_ts"]) if df.loc[0, "max_ts"] is not None else None}
        except Exception:
            out[t] = {"rows": 0, "max_ts": None}
    return out


@app.get("/features/latest")
def features_latest(symbol: str = Query(...), limit: int = Query(200, ge=1, le=2000)):
    df = duckdb_client.query_df(
        """
        SELECT ts, symbol, mid_price, spread, book_imb, vwap_1s, delta_1s, rolling_delta_30s, rolling_volume_30s
        FROM features_1s WHERE symbol = ? ORDER BY ts DESC LIMIT ?
        """,
        [symbol, limit],
    )
    return df.to_dict(orient="records")


@app.get("/labels/latest")
def labels_latest(symbol: str = Query(...), limit: int = Query(200, ge=1, le=2000)):
    df = duckdb_client.query_df(
        """
        SELECT ts, symbol, fwd_return_30s, label
        FROM labels_1s WHERE symbol = ? ORDER BY ts DESC LIMIT ?
        """,
        [symbol, limit],
    )
    return df.to_dict(orient="records")


@app.get("/patterns/active")
def patterns_active(symbol: str = Query(...), limit: int = Query(100, ge=1, le=1000)):
    df = duckdb_client.query_df(
        """
        SELECT id, symbol, features, bin_values, direction, occurrences_train, win_rate_train,
               occurrences_test, win_rate_test, avg_return_test, profit_factor, expectancy, score,
               last_occurrence, status
        FROM patterns WHERE symbol = ? AND status = 'ACTIVE' ORDER BY score DESC LIMIT ?
        """,
        [symbol, limit],
    )
    return df.to_dict(orient="records")


@app.get("/strategies/active")
def strategies_active(symbol: str = Query(...), limit: int = Query(100, ge=1, le=1000)):
    df = duckdb_client.query_df(
        """
        SELECT id, symbol, pattern_ids, direction, occurrences, win_rate, expectancy, score, status
        FROM strategies WHERE symbol = ? AND status = 'ACTIVE' ORDER BY score DESC LIMIT ?
        """,
        [symbol, limit],
    )
    return df.to_dict(orient="records")


@app.get("/paper/positions")
def paper_positions(status: Optional[str] = Query(None), limit: int = Query(200, ge=1, le=2000)):
    if status:
        df = duckdb_client.query_df(
            """
            SELECT * FROM paper_positions WHERE status = ? ORDER BY opened_at DESC LIMIT ?
            """,
            [status, limit],
        )
    else:
        df = duckdb_client.query_df(
            """
            SELECT * FROM paper_positions ORDER BY opened_at DESC LIMIT ?
            """,
            [limit],
        )
    records = df.to_dict(orient="records")
    for r in records:
        for k, v in r.items():
            if isinstance(v, float) and math.isnan(v):
                r[k] = None
    return records


@app.get("/paper/equity")
def paper_equity(limit: int = Query(200, ge=1, le=5000)):
    df = duckdb_client.query_df(
        """
        SELECT ts, equity, available FROM paper_equity ORDER BY ts DESC LIMIT ?
        """,
        [limit],
    )
    return df.to_dict(orient="records")


@app.get("/paper/stats")
def paper_stats():
    df = duckdb_client.query_df(
        """
        SELECT
            COUNT(*) FILTER (WHERE status != 'OPEN')                           AS total_closed,
            COUNT(*) FILTER (WHERE status != 'OPEN' AND pnl_usd > 0)          AS wins,
            COUNT(*) FILTER (WHERE status != 'OPEN' AND pnl_usd <= 0)         AS losses,
            COUNT(*) FILTER (WHERE status = 'OPEN')                            AS open_count,
            COUNT(*) FILTER (WHERE status != 'OPEN' AND direction = 1)        AS long_trades,
            COUNT(*) FILTER (WHERE status != 'OPEN' AND direction = -1)       AS short_trades,
            COALESCE(SUM(pnl_usd)  FILTER (WHERE status != 'OPEN'), 0)        AS total_pnl,
            COALESCE(AVG(pnl_usd)  FILTER (WHERE status != 'OPEN'), 0)        AS avg_pnl,
            COALESCE(MAX(pnl_usd)  FILTER (WHERE status != 'OPEN'), 0)        AS best_trade,
            COALESCE(MIN(pnl_usd)  FILTER (WHERE status != 'OPEN'), 0)        AS worst_trade
        FROM paper_positions
        """
    )
    row = df.iloc[0].to_dict() if len(df) > 0 else {}
    total_closed = int(row.get("total_closed") or 0)
    wins         = int(row.get("wins")         or 0)
    return {
        "total_closed":  total_closed,
        "wins":          wins,
        "losses":        int(row.get("losses")       or 0),
        "open_count":    int(row.get("open_count")   or 0),
        "long_trades":   int(row.get("long_trades")  or 0),
        "short_trades":  int(row.get("short_trades") or 0),
        "total_pnl_usd": round(float(row.get("total_pnl")   or 0), 4),
        "avg_pnl_usd":   round(float(row.get("avg_pnl")     or 0), 4),
        "best_trade":    round(float(row.get("best_trade")   or 0), 4),
        "worst_trade":   round(float(row.get("worst_trade")  or 0), 4),
        "win_rate":      round(wins / total_closed, 4) if total_closed > 0 else 0,
    }


@app.get("/ai/latest")
def ai_latest(symbol: Optional[str] = Query(None), limit: int = Query(20, ge=1, le=200)):
    if symbol:
        df = duckdb_client.query_df(
            "SELECT * FROM ai_decisions WHERE symbol = ? ORDER BY created_at DESC LIMIT ?",
            [symbol, limit],
        )
    else:
        df = duckdb_client.query_df(
            "SELECT * FROM ai_decisions ORDER BY created_at DESC LIMIT ?",
            [limit],
        )
    records = df.to_dict(orient="records")
    for r in records:
        for k, v in r.items():
            if isinstance(v, float) and math.isnan(v):
                r[k] = None
    return records


@app.get("/ai/stats")
def ai_stats():
    df = duckdb_client.query_df(
        """
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (WHERE action = 'OPERATE') AS operates,
            COUNT(*) FILTER (WHERE direction = 1)     AS longs,
            COUNT(*) FILTER (WHERE direction = -1)    AS shorts,
            COUNT(*) FILTER (WHERE direction = 0)     AS neutrals,
            COUNT(*) FILTER (WHERE pattern_agree = 1) AS pattern_agreements,
            COALESCE(AVG(confidence), 0)              AS avg_confidence
        FROM ai_decisions
        """
    )
    row = df.iloc[0].to_dict() if len(df) > 0 else {}
    total = int(row.get("total") or 0)

    # Calcula acurácia: compara direção prevista com label real
    acc_df = duckdb_client.query_df(
        """
        SELECT
            COUNT(*) AS evaluated,
            COUNT(*) FILTER (WHERE
                (a.direction = 1 AND l.label = 1) OR
                (a.direction = -1 AND l.label = -1) OR
                (a.direction = 1 AND l.fwd_return_30s > 0) OR
                (a.direction = -1 AND l.fwd_return_30s < 0)
            ) AS correct
        FROM ai_decisions a
        JOIN labels_1s l
          ON l.symbol = a.symbol
         AND l.ts = (
             SELECT MIN(ts) FROM labels_1s
             WHERE symbol = a.symbol AND ts > a.created_at
         )
        WHERE a.direction != 0
        """
    )
    acc_row = acc_df.iloc[0].to_dict() if not acc_df.empty else {}
    evaluated = int(acc_row.get("evaluated") or 0)
    correct = int(acc_row.get("correct") or 0)

    return {
        "total": total,
        "operates": int(row.get("operates") or 0),
        "longs": int(row.get("longs") or 0),
        "shorts": int(row.get("shorts") or 0),
        "neutrals": int(row.get("neutrals") or 0),
        "pattern_agreements": int(row.get("pattern_agreements") or 0),
        "avg_confidence": round(float(row.get("avg_confidence") or 0), 1),
        "predictions_evaluated": evaluated,
        "correct_predictions": correct,
        "accuracy": round(correct / evaluated * 100, 1) if evaluated > 0 else 0,
    }
