from __future__ import annotations

from loguru import logger

from config.settings import settings
from decision_engine.engine import decide
from risk_engine.engine import compute_risk


def main() -> None:
    for sym in settings.collector.symbols:
        decision = decide(sym)
        if decision.action != "OPERATE":
            logger.info(f"{sym}: {decision.reason} -> não operar")
            continue

        risk = compute_risk(decision.pattern_id)
        if risk is None:
            logger.warning(f"{sym}: padrão {decision.pattern_id} sem dados suficientes para risk engine")
            continue

        logger.info(
            f"{sym}: padrão={decision.pattern_id} direção={decision.direction} "
            f"confiança={decision.confidence:.1f} similaridade={decision.similarity_pct:.1f}% | {risk}"
        )


if __name__ == "__main__":
    main()
