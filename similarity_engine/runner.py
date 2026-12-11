from __future__ import annotations

from loguru import logger

from config.settings import settings
from pattern_engine.binning import DEFAULT_FEATURES
from similarity_engine.engine import find_similar, load_history


def main() -> None:
    for sym in settings.collector.symbols:
        history = load_history(sym)
        if history.empty:
            logger.warning(f"{sym}: sem histórico suficiente para similarity engine")
            continue

        latest = history.iloc[-1]
        current_features = {c: float(latest[c]) for c in DEFAULT_FEATURES}

        result = find_similar(sym, current_features)
        if result:
            logger.info(
                f"{sym}: {result.similar_occurrences} situações parecidas | "
                f"subiu={result.pct_up:.1f}% caiu={result.pct_down:.1f}% neutro={result.pct_neutral:.1f}% "
                f"(dist_media={result.avg_distance:.3f})"
            )
        else:
            logger.warning(f"{sym}: histórico insuficiente para k-NN")


if __name__ == "__main__":
    main()
