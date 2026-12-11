from __future__ import annotations

from loguru import logger

from config.settings import settings
from decision_engine.engine import decide


def main() -> None:
    for sym in settings.collector.symbols:
        decision = decide(sym)
        logger.info(f"{sym}: {decision}")


if __name__ == "__main__":
    main()
