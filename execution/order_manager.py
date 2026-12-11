from __future__ import annotations

from loguru import logger

from decision_engine.engine import decide
from execution.portfolio_manager import get_equity, has_open_position, record_equity_snapshot
from execution.position_manager import manage_open_positions, open_position
from risk_engine.engine import compute_risk


def process_symbol(symbol: str) -> None:
    # 1. Gerencia posições já abertas (stop/take/liquidação) antes de qualquer coisa
    manage_open_positions(symbol)

    # 2. Só considera novo sinal se não houver posição aberta nesse símbolo
    if has_open_position(symbol):
        return

    decision = decide(symbol)
    if decision.action != "OPERATE":
        return

    risk = compute_risk(decision.pattern_id)
    if risk is None:
        logger.warning(f"{symbol}: padrão {decision.pattern_id} sem risco calculável, sinal ignorado")
        return

    equity = get_equity()
    open_position(
        symbol=symbol,
        pattern_id=decision.pattern_id,
        direction=decision.direction,
        capital_pct=risk.capital_pct,
        leverage=risk.leverage,
        stop_pct=risk.stop_pct,
        take_pct=risk.take_pct,
        equity=equity,
    )


def tick_all(symbols: list[str]) -> None:
    for sym in symbols:
        try:
            process_symbol(sym)
        except Exception as exc:  # noqa: BLE001
            logger.exception(f"Erro processando {sym} no Execution Engine", error=exc)
    record_equity_snapshot()
