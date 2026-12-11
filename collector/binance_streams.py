from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import AsyncIterator

import websockets
from loguru import logger

from config.settings import settings

BINANCE_FUTURES_WS = "wss://fstream.binance.com/stream"


def _build_stream_query(symbols: tuple[str, ...], streams: tuple[str, ...]) -> str:
    # Binance exige lower case para símbolos no stream
    combos = [f"{sym.lower()}@{stream}" for sym in symbols for stream in streams]
    return "/".join(combos)


async def stream() -> AsyncIterator[dict]:
    query = _build_stream_query(settings.collector.symbols, settings.collector.streams)
    url = f"{BINANCE_FUTURES_WS}?streams={query}"
    logger.info("Conectando WSS Binance Futures", url=url)

    while True:
        try:
            # ping_interval=None: a Binance já gerencia seu próprio keep-alive
            # (servidor envia ping a cada ~3min; a lib websockets responde pong
            # automaticamente a pings recebidos, independente desta config).
            # Deixar o cliente também enviar pings próprios (ping_interval curto)
            # causava desconexões frequentes por timeout.
            async with websockets.connect(
                url,
                ping_interval=None,
                close_timeout=10,
                max_queue=None,
            ) as ws:
                logger.info("WSS conectado")
                async for message in ws:
                    try:
                        yield json.loads(message)
                    except json.JSONDecodeError:
                        logger.warning("Mensagem não parseada", message=message)
        except websockets.ConnectionClosed as exc:
            code = getattr(exc, "code", None)
            reason = getattr(exc, "reason", None) or str(exc)
            logger.warning(
                f"WSS desconectado, tentando reconectar (code={code}, reason={reason})"
            )
            await asyncio.sleep(2)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Erro no stream", error=exc)
            await asyncio.sleep(2)


def parse_event(payload: dict) -> dict | None:
    """Normaliza eventos relevantes para storage; demais retornam None."""
    stream_name = payload.get("stream", "")
    data = payload.get("data", {})
    if not stream_name or not data:
        return None

    # Detecta tipo pelo campo unique
    if "e" in data:
        etype = data["e"]
    elif "stream" in payload and "depth" in stream_name:
        etype = "depth"
    else:
        etype = "unknown"

    try:
        if etype == "bookTicker":
            return {
                "table": "book_snapshot",
                "columns": ["event_time", "symbol", "bids", "asks"],
                "values": [
                    datetime.fromtimestamp(data["E"] / 1000, tz=timezone.utc),
                    data["s"],
                    json.dumps([[float(data["b"]), float(data["B"])]]),
                    json.dumps([[float(data["a"]), float(data["A"])]]),
                ],
            }
        if etype == "depthUpdate" or "depth" in stream_name:
            # Partial depth streams (ex.: depth20@100ms) às vezes não têm 'E'/'s'.
            ts_ms = data.get("E")
            if ts_ms is not None:
                ts = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
            else:
                ts = datetime.now(tz=timezone.utc)
            sym = data.get("s")
            if not sym:
                try:
                    sym = stream_name.split("@", 1)[0].upper()
                except Exception:
                    sym = ""
            bids = data.get("b", data.get("bids", []))
            asks = data.get("a", data.get("asks", []))
            return {
                "table": "book_snapshot",
                "columns": ["event_time", "symbol", "bids", "asks"],
                "values": [
                    ts,
                    sym,
                    json.dumps([[float(p), float(q)] for p, q in bids]),
                    json.dumps([[float(p), float(q)] for p, q in asks]),
                ],
            }
        if etype == "aggTrade":
            return {
                "table": "trades",
                "columns": ["event_time", "symbol", "price", "quantity", "is_buyer_maker", "trade_id"],
                "values": [
                    datetime.fromtimestamp(data["E"] / 1000, tz=timezone.utc),
                    data["s"],
                    float(data["p"]),
                    float(data["q"]),
                    1 if data.get("m") else 0,
                    int(data.get("a", 0)),
                ],
            }
        if etype == "markPriceUpdate":
            return {
                "table": "mark_price",
                "columns": ["event_time", "symbol", "mark_price", "funding_rate", "next_funding_time"],
                "values": [
                    datetime.fromtimestamp(data["E"] / 1000, tz=timezone.utc),
                    data["s"],
                    float(data["p"]),
                    float(data.get("r", 0.0)),
                    datetime.fromtimestamp(data.get("T", 0) / 1000, tz=timezone.utc),
                ],
            }
        if etype == "forceOrder":
            o = data.get("o", {})
            return {
                "table": "liquidations",
                "columns": ["event_time", "symbol", "side", "price", "quantity"],
                "values": [
                    datetime.fromtimestamp(data["E"] / 1000, tz=timezone.utc),
                    o.get("s"),
                    o.get("S"),
                    float(o.get("p", 0.0)),
                    float(o.get("q", 0.0)),
                ],
            }
        if etype == "kline":
            k = data.get("k", {})
            return {
                "table": "candles_1s",
                "columns": [
                    "open_time",
                    "close_time",
                    "symbol",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "trades",
                ],
                "values": [
                    datetime.fromtimestamp(k.get("t", 0) / 1000, tz=timezone.utc),
                    datetime.fromtimestamp(k.get("T", 0) / 1000, tz=timezone.utc),
                    k.get("s"),
                    float(k.get("o", 0.0)),
                    float(k.get("h", 0.0)),
                    float(k.get("l", 0.0)),
                    float(k.get("c", 0.0)),
                    float(k.get("v", 0.0)),
                    int(k.get("n", 0)),
                ],
            }
        if etype == "openInterest":
            return {
                "table": "open_interest",
                "columns": ["event_time", "symbol", "oi"],
                "values": [
                    datetime.fromtimestamp(data["E"] / 1000, tz=timezone.utc),
                    data["s"],
                    float(data.get("i", 0.0)),
                ],
            }
    except Exception as exc:  # noqa: BLE001
        logger.exception("Erro ao parsear evento", error=exc, payload=payload)
        return None

    return None
