"""Processo único (produção/Research + Paper Trading contínuos).

DuckDB é embutido: apenas UM processo pode manter conexão de escrita aberta no
arquivo .duckdb por vez. Por isso, ao invés de rodar collector/runner.py,
event_engine/runner.py, pattern_engine/runner.py, ranking/runner.py,
strategy_builder/runner.py e execution/runner.py em terminais separados
(o que causaria erro de lock), este arquivo os executa todos DENTRO do mesmo
processo Python, compartilhando a mesma conexão (storage.client.duckdb_client),
que já é thread-safe internamente via lock.

Uso:
    python main.py

Não rode collector/runner.py, execution/runner.py etc. em paralelo a este
processo — eles disputariam o mesmo arquivo DuckDB. Use main.py como único
ponto de entrada para operação contínua. Os runners individuais continuam
úteis para testes pontuais (com o main.py parado).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Callable

from loguru import logger

from collector.binance_streams import parse_event, stream
from config.settings import settings
from event_engine.processor import compute_and_store_features, compute_and_store_labels
from execution.order_manager import tick_all
from pattern_engine.runner import run_for_symbol as run_pattern_mining
from ranking.scorer import rescore_all
from storage.client import duckdb_client
from strategy_builder.builder import discover_strategies
from api.app import app as api_app, set_shutdown_event
import uvicorn
import signal

from decision.llm_engine import ai_decide_all


async def collector_task() -> None:
    """Coleta contínua via WSS e grava direto no DuckDB (mesma thread do event loop —
    inserts são rápidos o suficiente para não travar o processamento de mensagens)."""
    logger.info("[Collector] iniciado")
    async for payload in stream():
        event = parse_event(payload)
        if not event:
            continue
        table = event["table"]
        columns = event["columns"]
        values = event["values"]
        normalized = []
        for v in values:
            if isinstance(v, datetime) and v.tzinfo is not None:
                v = v.astimezone(timezone.utc).replace(tzinfo=None)
            normalized.append(v)
        try:
            duckdb_client.insert(table, columns, [normalized])
        except Exception as exc:  # noqa: BLE001
            logger.exception("[Collector] falha ao gravar evento", table=table, error=exc)
            await asyncio.sleep(0.1)


async def _periodic(name: str, interval: int, fn: Callable[[], None], initial_delay: int = 5) -> None:
    """Executa fn() periodicamente em thread separada (asyncio.to_thread) para não
    bloquear o loop de eventos do collector durante processamento pesado (pandas/numpy).
    A serialização de acesso ao DuckDB é garantida pelo lock interno do DuckDBClient."""
    await asyncio.sleep(initial_delay)
    while True:
        try:
            await asyncio.to_thread(fn)
        except Exception as exc:  # noqa: BLE001
            logger.exception(f"[{name}] erro no ciclo periódico", error=exc)
        await asyncio.sleep(interval)


def _run_features_and_labels() -> None:
    for sym in settings.collector.symbols:
        n_feat = compute_and_store_features(sym) or 0
        n_lab = compute_and_store_labels(sym) or 0
        if n_feat or n_lab:
            logger.info(f"[Features/Labels] {sym}: +{n_feat} features, +{n_lab} labels")


def _run_pattern_mining() -> None:
    for sym in settings.collector.symbols:
        run_pattern_mining(sym)


def _run_ranking() -> None:
    for sym in settings.collector.symbols:
        rescore_all(sym)


def _run_strategy_builder() -> None:
    for sym in settings.collector.symbols:
        discover_strategies(sym)


def _run_execution_tick() -> None:
    tick_all(list(settings.collector.symbols))


def _run_purge() -> None:
    duckdb_client.purge_old_data(days=settings.orchestrator.purge_days)


def _run_ai_analysis() -> None:
    if settings.ai.enabled:
        ai_decide_all(list(settings.collector.symbols))


async def main() -> None:
    duckdb_client.create_tables()
    logger.info("=== Market Pattern Mining: processo único iniciado (Research + Paper Trading) ===")
    logger.info(f"Símbolos: {settings.collector.symbols}")

    shutdown_event = asyncio.Event()
    set_shutdown_event(shutdown_event)

    # Windows: signal.signal só funciona no thread principal
    def _signal_handler(sig, frame):
        logger.info(f"Recebido sinal {sig}, encerrando...")
        shutdown_event.set()

    try:
        signal.signal(signal.SIGINT, _signal_handler)
        signal.signal(signal.SIGTERM, _signal_handler)
    except (ValueError, OSError):
        pass  # não estamos no thread principal

    server = uvicorn.Server(uvicorn.Config(api_app, host=settings.api.host, port=settings.api.port, log_level="info"))

    async def _run_api() -> None:
        await server.serve()

    tasks = [
        asyncio.create_task(collector_task(), name="collector"),
        asyncio.create_task(
            _periodic(
                "Features/Labels",
                settings.orchestrator.features_interval_seconds,
                _run_features_and_labels,
                initial_delay=5,
            ),
            name="features_labels",
        ),
        asyncio.create_task(
            _periodic(
                "Pattern Mining",
                settings.orchestrator.pattern_mining_interval_seconds,
                _run_pattern_mining,
                initial_delay=120,
            ),
            name="pattern_mining",
        ),
        asyncio.create_task(
            _periodic(
                "Ranking",
                settings.orchestrator.ranking_interval_seconds,
                _run_ranking,
                initial_delay=90,
            ),
            name="ranking",
        ),
        asyncio.create_task(
            _periodic(
                "Strategy Builder",
                settings.orchestrator.strategy_interval_seconds,
                _run_strategy_builder,
                initial_delay=150,
            ),
            name="strategy_builder",
        ),
        asyncio.create_task(
            _periodic(
                "Execution (Paper)",
                settings.paper.tick_interval_seconds,
                _run_execution_tick,
                initial_delay=5,
            ),
            name="execution",
        ),
        asyncio.create_task(
            _periodic("Purge", settings.orchestrator.purge_interval_seconds, _run_purge, initial_delay=60),
            name="purge",
        ),
        asyncio.create_task(
            _periodic(
                "AI Analysis",
                settings.ai.interval_seconds,
                _run_ai_analysis,
                initial_delay=30,
            ),
            name="ai_analysis",
        ),
        asyncio.create_task(_run_api(), name="api"),
        asyncio.create_task(shutdown_event.wait(), name="shutdown_watcher"),
    ]

    # Espera o shutdown ou todas as tasks
    done, pending = await asyncio.wait(
        tasks, return_when=asyncio.FIRST_COMPLETED
    )

    # Se foi o shutdown_watcher que completou, cancela o resto
    logger.info("Encerrando tasks...")
    server.should_exit = True
    for t in tasks:
        if t is not asyncio.current_task():
            t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    logger.info("Processo encerrado.")


if __name__ == "__main__":
    asyncio.run(main())
