"""Runner isolado do collector — útil para testes pontuais.
AVISO: não rode isso junto com main.py (ambos disputariam o mesmo arquivo DuckDB).
Para operação contínua real, use `python main.py` na raiz do projeto."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from loguru import logger

from collector.binance_streams import parse_event, stream
from storage.client import duckdb_client


async def main() -> None:
    duckdb_client.create_tables()
    logger.info("Collector iniciado em modo Research")
    async for payload in stream():
        event = parse_event(payload)
        if not event:
            continue
        table = event["table"]
        columns = event["columns"]
        values = event["values"]
        # DuckDB TIMESTAMP é naive; convertemos para UTC e removemos tzinfo
        normalized = []
        for v in values:
            if isinstance(v, datetime):
                if v.tzinfo is not None:
                    v = v.astimezone(timezone.utc).replace(tzinfo=None)
            normalized.append(v)
        try:
            duckdb_client.insert(table, columns, [normalized])
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao gravar evento", table=table, error=exc)
            await asyncio.sleep(0.1)
            continue


def run() -> None:
    asyncio.run(main())


if __name__ == "__main__":
    run()
