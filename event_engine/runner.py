from __future__ import annotations

from loguru import logger

from config.settings import settings
from event_engine.processor import compute_and_store_features, compute_and_store_labels


def main() -> None:
    for sym in settings.collector.symbols:
        logger.info(f"Processando features/labels para {sym}")
        fcount = compute_and_store_features(sym) or 0
        lcount = compute_and_store_labels(sym) or 0
        logger.info(f"{sym}: features inseridas={fcount}, labels inseridas={lcount}")


if __name__ == "__main__":
    main()
