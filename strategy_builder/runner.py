from __future__ import annotations

from loguru import logger

from config.settings import settings
from storage.client import duckdb_client
from strategy_builder.builder import discover_strategies


def main() -> None:
    duckdb_client.create_tables()
    for sym in settings.collector.symbols:
        logger.info(f"Combinando padrões em estratégias para {sym}")
        discover_strategies(sym)


if __name__ == "__main__":
    main()
