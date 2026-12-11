"""Runner isolado do Execution Engine — útil para testes pontuais.
AVISO: não rode isso junto com main.py (ambos disputariam o mesmo arquivo DuckDB).
Para operação contínua real, use `python main.py` na raiz do projeto."""
from __future__ import annotations

import asyncio

from loguru import logger

from config.settings import settings
from execution.order_manager import tick_all
from storage.client import duckdb_client


async def main() -> None:
    duckdb_client.create_tables()
    logger.info(
        f"Execution Engine iniciado em modo PAPER TRADING "
        f"(capital inicial=${settings.paper.initial_capital:.2f})"
    )
    while True:
        try:
            tick_all(list(settings.collector.symbols))
        except Exception as exc:  # noqa: BLE001
            logger.exception("Erro no ciclo de execução (paper)", error=exc)
        await asyncio.sleep(settings.paper.tick_interval_seconds)


if __name__ == "__main__":
    asyncio.run(main())
