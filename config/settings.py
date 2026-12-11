"""Configuração básica para modo Research (sem Docker, usando DuckDB embutido).
Usa dotenv se disponível. Ajuste conforme necessário.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class DuckDBSettings:
    path: str = os.getenv("DUCKDB_PATH", "./data/market_data.duckdb")


@dataclass
class CollectorSettings:
    exchange: str = os.getenv("EXCHANGE", "binance")
    symbols: tuple[str, ...] = tuple(
        sym.strip() for sym in os.getenv("SYMBOLS", "BTCUSDT,ETHUSDT").split(",") if sym.strip()
    )
    # Streams para Binance Futures USDT-M; ajuste conforme necessidade
    streams: tuple[str, ...] = (
        "bookTicker",
        "aggTrade",
        "depth20@100ms",
        "markPrice",
        "forceOrder",
        "openInterest",
        "kline_1s",
    )


@dataclass
class PaperTradingSettings:
    initial_capital: float = float(os.getenv("PAPER_INITIAL_CAPITAL", "10000"))
    taker_fee_rate: float = float(os.getenv("PAPER_TAKER_FEE_RATE", "0.0004"))
    slippage_bps: float = float(os.getenv("PAPER_SLIPPAGE_BPS", "1.0"))
    tick_interval_seconds: int = int(os.getenv("PAPER_TICK_INTERVAL_SECONDS", "5"))


@dataclass
class OrchestratorSettings:
    """Intervalos dos jobs periódicos do processo único (main.py).
    Todos compartilham a mesma conexão DuckDB (evita conflito de lock multi-processo)."""
    features_interval_seconds: int = int(os.getenv("FEATURES_INTERVAL_SECONDS", "15"))
    pattern_mining_interval_seconds: int = int(os.getenv("PATTERN_MINING_INTERVAL_SECONDS", "3600"))
    ranking_interval_seconds: int = int(os.getenv("RANKING_INTERVAL_SECONDS", "300"))
    strategy_interval_seconds: int = int(os.getenv("STRATEGY_INTERVAL_SECONDS", "3600"))
    purge_interval_seconds: int = int(os.getenv("PURGE_INTERVAL_SECONDS", "86400"))
    purge_days: int = int(os.getenv("PURGE_DAYS", "30"))


@dataclass
class APISettings:
    host: str = os.getenv("API_HOST", "127.0.0.1")
    port: int = int(os.getenv("API_PORT", "8000"))


@dataclass
class AISettings:
    enabled: bool = os.getenv("AI_ENABLED", "true").lower() in ("true", "1", "yes")
    api_key: str = os.getenv("NVIDIA_API_KEY", "")
    base_url: str = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
    model: str = os.getenv("AI_MODEL", "meta/llama-3.3-70b-instruct")
    temperature: float = float(os.getenv("AI_TEMPERATURE", "0.2"))
    max_tokens: int = int(os.getenv("AI_MAX_TOKENS", "2048"))
    interval_seconds: int = int(os.getenv("AI_INTERVAL_SECONDS", "30"))


@dataclass
class Settings:
    env: str = os.getenv("ENV", "research")
    duckdb: DuckDBSettings = field(default_factory=DuckDBSettings)
    collector: CollectorSettings = field(default_factory=CollectorSettings)
    paper: PaperTradingSettings = field(default_factory=PaperTradingSettings)
    orchestrator: OrchestratorSettings = field(default_factory=OrchestratorSettings)
    api: APISettings = field(default_factory=APISettings)
    ai: AISettings = field(default_factory=AISettings)


settings = Settings()
