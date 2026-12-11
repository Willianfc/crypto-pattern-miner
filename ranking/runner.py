from __future__ import annotations

from loguru import logger

from config.settings import settings
from ranking.scorer import rescore_all
from storage.client import duckdb_client


def leaderboard(symbol: str | None = None, top_n: int = 20):
    """Retorna os melhores padrões ATIVOS ordenados por score (ranking dinâmico)."""
    if symbol:
        return duckdb_client.query_df(
            """
            SELECT id, symbol, features, bin_values, direction, occurrences_test,
                   win_rate_test, avg_return_test, profit_factor, expectancy, score, status
            FROM patterns
            WHERE symbol = ? AND status = 'ACTIVE'
            ORDER BY score DESC
            LIMIT ?
            """,
            [symbol, top_n],
        )
    return duckdb_client.query_df(
        """
        SELECT id, symbol, features, bin_values, direction, occurrences_test,
               win_rate_test, avg_return_test, profit_factor, expectancy, score, status
        FROM patterns
        WHERE status = 'ACTIVE'
        ORDER BY score DESC
        LIMIT ?
        """,
        [top_n],
    )


def main() -> None:
    duckdb_client.create_tables()
    for sym in settings.collector.symbols:
        logger.info(f"Reavaliando ranking de padrões para {sym}")
        rescore_all(sym)

    top = leaderboard(top_n=10)
    logger.info(f"Top 10 padrões ativos:\n{top}")


if __name__ == "__main__":
    main()
