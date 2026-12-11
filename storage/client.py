from __future__ import annotations

import os
import threading
from typing import Any, Iterable

import duckdb
from loguru import logger

from config.settings import settings


class DuckDBClient:
    """Wrapper simples para DuckDB (modo Research, sem servidor/Docker).

    DuckDB é embutido: o "banco" é apenas um arquivo local. Não há TTL nativo
    como no ClickHouse, então oferecemos purge_old_data() para limpeza manual/periódica.
    """

    def __init__(self) -> None:
        db_path = settings.duckdb.path
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self.conn = duckdb.connect(db_path)
        logger.info("DuckDB conectado", path=db_path)

    def create_tables(self) -> None:
        statements = [
            """
            CREATE TABLE IF NOT EXISTS book_snapshot (
                event_time  TIMESTAMP,
                symbol      VARCHAR,
                bids        VARCHAR, -- JSON: [[price, qty], ...]
                asks        VARCHAR, -- JSON: [[price, qty], ...]
                received_at TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS trades (
                event_time     TIMESTAMP,
                symbol         VARCHAR,
                price          DOUBLE,
                quantity       DOUBLE,
                is_buyer_maker TINYINT,
                trade_id       BIGINT,
                received_at    TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS mark_price (
                event_time        TIMESTAMP,
                symbol            VARCHAR,
                mark_price        DOUBLE,
                funding_rate      DOUBLE,
                next_funding_time TIMESTAMP,
                received_at       TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS open_interest (
                event_time  TIMESTAMP,
                symbol      VARCHAR,
                oi          DOUBLE,
                received_at TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS liquidations (
                event_time  TIMESTAMP,
                symbol      VARCHAR,
                side        VARCHAR,
                price       DOUBLE,
                quantity    DOUBLE,
                received_at TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS candles_1s (
                open_time   TIMESTAMP,
                close_time  TIMESTAMP,
                symbol      VARCHAR,
                open        DOUBLE,
                high        DOUBLE,
                low         DOUBLE,
                close       DOUBLE,
                volume      DOUBLE,
                trades      BIGINT,
                received_at TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS features_1s (
                ts                 TIMESTAMP,
                symbol             VARCHAR,
                mid_price          DOUBLE,
                spread             DOUBLE,
                book_imb           DOUBLE,
                vwap_1s            DOUBLE,
                delta_1s           DOUBLE,
                rolling_delta_30s  DOUBLE,
                rolling_volume_30s DOUBLE,
                created_at         TIMESTAMP DEFAULT current_timestamp
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS labels_1s (
                ts             TIMESTAMP,
                symbol         VARCHAR,
                fwd_return_30s DOUBLE,
                label          TINYINT, -- 1 alta, -1 baixa, 0 neutro
                created_at     TIMESTAMP DEFAULT current_timestamp
            )
            """,
            "CREATE SEQUENCE IF NOT EXISTS patterns_id_seq START 1",
            """
            CREATE TABLE IF NOT EXISTS patterns (
                id                 BIGINT DEFAULT nextval('patterns_id_seq'),
                symbol             VARCHAR,
                features           VARCHAR, -- JSON: nomes das colunas de bin envolvidas
                bin_values         VARCHAR, -- JSON: valores de bin correspondentes
                direction          TINYINT, -- 1 alta, -1 baixa
                occurrences_train  BIGINT,
                win_rate_train     DOUBLE,
                p_value_train      DOUBLE,
                occurrences_test   BIGINT,
                win_rate_test      DOUBLE,
                avg_return_test    DOUBLE,
                profit_factor      DOUBLE,
                expectancy         DOUBLE,
                score              DOUBLE,
                last_occurrence    TIMESTAMP,
                status             VARCHAR, -- ACTIVE / INACTIVE
                bin_edges          VARCHAR, -- JSON: {feature: [edges]} usado para reavaliação futura
                created_at         TIMESTAMP DEFAULT current_timestamp
            )
            """,
            "CREATE SEQUENCE IF NOT EXISTS strategies_id_seq START 1",
            """
            CREATE TABLE IF NOT EXISTS strategies (
                id           BIGINT DEFAULT nextval('strategies_id_seq'),
                symbol       VARCHAR,
                pattern_ids  VARCHAR, -- JSON: lista de IDs de patterns combinados
                direction    TINYINT,
                occurrences  BIGINT,
                win_rate     DOUBLE,
                expectancy   DOUBLE,
                score        DOUBLE,
                status       VARCHAR, -- ACTIVE / INACTIVE
                created_at   TIMESTAMP DEFAULT current_timestamp
            )
            """,
            "CREATE SEQUENCE IF NOT EXISTS paper_positions_id_seq START 1",
            """
            CREATE TABLE IF NOT EXISTS paper_positions (
                id           BIGINT DEFAULT nextval('paper_positions_id_seq'),
                symbol       VARCHAR,
                pattern_id   BIGINT,
                direction    TINYINT,
                entry_price  DOUBLE,
                quantity     DOUBLE,
                leverage     DOUBLE,
                capital_pct  DOUBLE,
                capital_usd  DOUBLE,
                stop_price   DOUBLE,
                take_price   DOUBLE,
                status       VARCHAR, -- OPEN / CLOSED_TAKE / CLOSED_STOP / CLOSED_LIQUIDATION
                opened_at    TIMESTAMP,
                closed_at    TIMESTAMP,
                close_price  DOUBLE,
                pnl_pct      DOUBLE,
                pnl_usd      DOUBLE,
                fees_usd     DOUBLE
            )
            """,
            "CREATE SEQUENCE IF NOT EXISTS paper_equity_id_seq START 1",
            """
            CREATE TABLE IF NOT EXISTS paper_equity (
                id        BIGINT DEFAULT nextval('paper_equity_id_seq'),
                ts        TIMESTAMP,
                equity    DOUBLE,
                available DOUBLE
            )
            """,
            "CREATE SEQUENCE IF NOT EXISTS backtest_reports_id_seq START 1",
            """
            CREATE TABLE IF NOT EXISTS backtest_reports (
                id            BIGINT DEFAULT nextval('backtest_reports_id_seq'),
                pattern_id    BIGINT,
                symbol        VARCHAR,
                period_start  TIMESTAMP,
                period_end    TIMESTAMP,
                n_trades      BIGINT,
                win_rate      DOUBLE,
                avg_return    DOUBLE,
                total_return  DOUBLE,
                max_drawdown  DOUBLE,
                sharpe        DOUBLE,
                profit_factor DOUBLE,
                expectancy    DOUBLE,
                leverage      DOUBLE,
                kind          VARCHAR, -- FULL / WALK_FORWARD_n
                created_at    TIMESTAMP DEFAULT current_timestamp
            )
            """,
            "CREATE SEQUENCE IF NOT EXISTS ai_decisions_id_seq START 1",
            """
            CREATE TABLE IF NOT EXISTS ai_decisions (
                id              BIGINT DEFAULT nextval('ai_decisions_id_seq'),
                symbol          VARCHAR,
                action          VARCHAR,  -- OPERATE / NO_OPERATE
                direction       TINYINT,  -- 1 long, -1 short, 0 neutral
                confidence      DOUBLE,   -- 0-100
                reasoning       VARCHAR,  -- LLM explanation
                pattern_agree   TINYINT,  -- 1 if pattern engine agrees, 0 otherwise
                pattern_dir     TINYINT,  -- direction from pattern engine
                model           VARCHAR,  -- which LLM model was used
                mid_price       DOUBLE,
                book_imb        DOUBLE,
                spread          DOUBLE,
                created_at      TIMESTAMP DEFAULT current_timestamp
            )
            """,
        ]
        with self._lock:
            for stmt in statements:
                self.conn.execute(stmt)
        logger.info("Tabelas DuckDB criadas/verificadas")

    def insert(self, table: str, columns: list[str], data: Iterable[Iterable[Any]]) -> None:
        rows = list(data)
        if not rows:
            return
        placeholders = ", ".join(["?"] * len(columns))
        col_list = ", ".join(columns)
        sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})"
        with self._lock:
            self.conn.executemany(sql, rows)

    def query_df(self, sql: str, params: list[Any] | None = None):
        with self._lock:
            return self.conn.execute(sql, params or []).fetch_df()

    def execute(self, sql: str, params: list[Any] | None = None) -> None:
        with self._lock:
            self.conn.execute(sql, params or [])

    def purge_old_data(self, days: int = 30) -> None:
        """Remove dados mais antigos que N dias (equivalente ao TTL do ClickHouse)."""
        tables_ts_col = {
            "book_snapshot": "event_time",
            "trades": "event_time",
            "mark_price": "event_time",
            "open_interest": "event_time",
            "liquidations": "event_time",
            "candles_1s": "open_time",
            "features_1s": "ts",
            "labels_1s": "ts",
        }
        with self._lock:
            for table, col in tables_ts_col.items():
                self.conn.execute(
                    f"DELETE FROM {table} WHERE {col} < current_timestamp - INTERVAL {days} DAY"
                )
        logger.info(f"Purge executado (> {days} dias)")


duckdb_client = DuckDBClient()
