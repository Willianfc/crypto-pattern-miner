"""LLM Decision Engine — usa um LLM (via NVIDIA API) para analisar o estado do mercado
e recomendar operação (LONG / SHORT / NEUTRAL) com justificativa.

O LLM recebe:
  - Features atuais (mid_price, spread, book_imb, vwap, delta, rolling stats)
  - Padrões ativos (direction, win_rate, score)
  - Posições abertas e P&L
  - Estatísticas de paper trading (wins, losses, win_rate)
  - **Feedback dos próprios erros e acertos** (track record da IA)
  - **Últimas decisões erradas** com explicação do que aconteceu

E retorna JSON estruturado:
  {
    "action": "OPERATE" | "NO_OPERATE",
    "direction": 1 | -1 | 0,
    "confidence": 0-100,
    "reasoning": "explicação..."
  }

A decisão do LLM é salva na tabela ai_decisions e pode ser usada como segunda opinião
pelo Decision Engine (confirmação ou veto).

LOOP DE APRENDIZADO:
  A cada nova análise, a IA recebe seu próprio track record:
  - Quantas vezes acertou vs errou a direção
  - Quais foram seus últimos erros (direção prevista vs resultado real)
  - Quais features/padrões estavam presentes quando errou
  Isso permite que a IA ajuste sua confiança e evite repetir erros.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from loguru import logger

from config.settings import settings
from storage.client import duckdb_client


@dataclass
class AIDecision:
    symbol: str
    action: str          # "OPERATE" | "NO_OPERATE"
    direction: int       # 1, -1, 0
    confidence: float    # 0-100
    reasoning: str
    pattern_agree: int   # 1 if pattern engine agrees, 0 otherwise
    pattern_dir: int     # direction from pattern engine (0 if none)
    model: str
    mid_price: float
    book_imb: float
    spread: float


def _safe_float(v) -> float:
    try:
        f = float(v)
        return 0.0 if math.isnan(f) else f
    except (TypeError, ValueError):
        return 0.0


def _gather_market_context(symbol: str) -> dict:
    """Coleta o contexto COMPLETO de mercado para enviar ao LLM, incluindo
    dados brutos (order book, trades, liquidações, funding, OI, candles)."""
    # Features recentes
    feat_df = duckdb_client.query_df(
        "SELECT * FROM features_1s WHERE symbol = ? ORDER BY ts DESC LIMIT 10",
        [symbol],
    )
    features_recent = []
    if not feat_df.empty:
        for _, row in feat_df.iterrows():
            features_recent.append({
                "ts": str(row["ts"]),
                "mid_price": _safe_float(row["mid_price"]),
                "spread": _safe_float(row["spread"]),
                "book_imb": _safe_float(row["book_imb"]),
                "vwap_1s": _safe_float(row["vwap_1s"]),
                "delta_1s": _safe_float(row["delta_1s"]),
                "rolling_delta_30s": _safe_float(row["rolling_delta_30s"]),
                "rolling_volume_30s": _safe_float(row["rolling_volume_30s"]),
            })

    # Padrões ativos
    pat_df = duckdb_client.query_df(
        "SELECT id, features, direction, win_rate_test, avg_return_test, score "
        "FROM patterns WHERE symbol = ? AND status = 'ACTIVE' ORDER BY score DESC LIMIT 10",
        [symbol],
    )
    patterns_active = []
    if not pat_df.empty:
        for _, row in pat_df.iterrows():
            try:
                feats = json.loads(row["features"]) if row["features"] else []
            except Exception:
                feats = []
            patterns_active.append({
                "id": int(row["id"]),
                "features": feats,
                "direction": "LONG" if int(row["direction"]) == 1 else "SHORT",
                "win_rate": round(_safe_float(row["win_rate_test"]) * 100, 1),
                "avg_return": round(_safe_float(row["avg_return_test"]), 6),
                "score": round(_safe_float(row["score"]), 1),
            })

    # Labels recentes (tendência)
    lab_df = duckdb_client.query_df(
        "SELECT fwd_return_30s, label FROM labels_1s WHERE symbol = ? ORDER BY ts DESC LIMIT 5",
        [symbol],
    )
    recent_labels = []
    if not lab_df.empty:
        for _, row in lab_df.iterrows():
            recent_labels.append({
                "fwd_return_30s": round(_safe_float(row["fwd_return_30s"]), 6),
                "label": int(row["label"]) if not pd.isna(row["label"]) else 0,
            })

    # Posições abertas
    pos_df = duckdb_client.query_df(
        "SELECT symbol, direction, entry_price, pnl_pct, status "
        "FROM paper_positions WHERE symbol = ? AND status = 'OPEN'",
        [symbol],
    )
    open_positions = []
    if not pos_df.empty:
        for _, row in pos_df.iterrows():
            open_positions.append({
                "direction": "LONG" if int(row["direction"]) == 1 else "SHORT",
                "entry_price": _safe_float(row["entry_price"]),
            })

    # Stats de paper trading
    stats_df = duckdb_client.query_df(
        """
        SELECT
            COUNT(*) FILTER (WHERE status != 'OPEN') AS total_closed,
            COUNT(*) FILTER (WHERE status != 'OPEN' AND pnl_usd > 0) AS wins,
            COUNT(*) FILTER (WHERE status != 'OPEN' AND pnl_usd <= 0) AS losses,
            COALESCE(SUM(pnl_usd) FILTER (WHERE status != 'OPEN'), 0) AS total_pnl
        FROM paper_positions
        """
    )
    stats = {}
    if not stats_df.empty:
        row = stats_df.iloc[0]
        total = int(row["total_closed"] or 0)
        wins = int(row["wins"] or 0)
        stats = {
            "total_trades": total,
            "wins": wins,
            "losses": int(row["losses"] or 0),
            "win_rate": round(wins / total * 100, 1) if total > 0 else 0,
            "total_pnl_usd": round(_safe_float(row["total_pnl"]), 2),
        }

    # ── DADOS BRUTOS: Order Book Depth (top 5 níveis) ──
    book_df = duckdb_client.query_df(
        "SELECT event_time, bids, asks FROM book_snapshot "
        "WHERE symbol = ? ORDER BY event_time DESC LIMIT 1",
        [symbol],
    )
    order_book = {}
    if not book_df.empty:
        row = book_df.iloc[0]
        try:
            bids = json.loads(row["bids"])[:5] if row["bids"] else []
            asks = json.loads(row["asks"])[:5] if row["asks"] else []
            total_bid_qty = sum(float(b[1]) for b in bids) if bids else 0
            total_ask_qty = sum(float(a[1]) for a in asks) if asks else 0
            order_book = {
                "ts": str(row["event_time"]),
                "top_bids": [{"price": float(b[0]), "qty": float(b[1])} for b in bids],
                "top_asks": [{"price": float(a[0]), "qty": float(a[1])} for a in asks],
                "total_bid_qty": round(total_bid_qty, 4),
                "total_ask_qty": round(total_ask_qty, 4),
                "depth_imbalance": round(
                    (total_bid_qty - total_ask_qty) / (total_bid_qty + total_ask_qty) if (total_bid_qty + total_ask_qty) > 0 else 0,
                    4,
                ),
            }
        except Exception:
            pass

    # ── DADOS BRUTOS: Trades recentes (pressão compradora/vendedora) ──
    trades_df = duckdb_client.query_df(
        "SELECT event_time, price, quantity, is_buyer_maker "
        "FROM trades WHERE symbol = ? ORDER BY event_time DESC LIMIT 30",
        [symbol],
    )
    recent_trades = []
    buy_volume = 0.0
    sell_volume = 0.0
    large_trades = []
    if not trades_df.empty:
        for _, row in trades_df.iterrows():
            qty = _safe_float(row["quantity"])
            is_maker = int(row["is_buyer_maker"]) if not pd.isna(row["is_buyer_maker"]) else 0
            # is_buyer_maker=True means the buyer is the maker → aggressive SELL
            side = "SELL" if is_maker == 1 else "BUY"
            if side == "BUY":
                buy_volume += qty
            else:
                sell_volume += qty
            # Detecta trades grandes (> 2x a média)
            if qty > 1.0:  # simplificado: qty > 1 unidade
                large_trades.append({
                    "price": _safe_float(row["price"]),
                    "qty": round(qty, 4),
                    "side": side,
                    "ts": str(row["event_time"])[11:19],
                })
        total_vol = buy_volume + sell_volume
        recent_trades = {
            "last_30_count": len(trades_df),
            "buy_volume": round(buy_volume, 4),
            "sell_volume": round(sell_volume, 4),
            "buy_sell_ratio": round(buy_volume / sell_volume, 3) if sell_volume > 0 else 0,
            "pressure": "BUY" if buy_volume > sell_volume else "SELL",
            "large_trades": large_trades[:5],
        }

    # ── DADOS BRUTOS: Liquidações recentes ──
    liq_df = duckdb_client.query_df(
        "SELECT event_time, side, price, quantity "
        "FROM liquidations WHERE symbol = ? ORDER BY event_time DESC LIMIT 10",
        [symbol],
    )
    liquidations = []
    if not liq_df.empty:
        for _, row in liq_df.iterrows():
            liquidations.append({
                "side": str(row["side"]),
                "price": _safe_float(row["price"]),
                "qty": round(_safe_float(row["quantity"]), 4),
                "ts": str(row["event_time"])[11:19],
            })

    # ── DADOS BRUTOS: Funding Rate + Open Interest ──
    funding_df = duckdb_client.query_df(
        "SELECT event_time, mark_price, funding_rate, next_funding_time "
        "FROM mark_price WHERE symbol = ? ORDER BY event_time DESC LIMIT 1",
        [symbol],
    )
    funding = {}
    if not funding_df.empty:
        row = funding_df.iloc[0]
        funding = {
            "mark_price": _safe_float(row["mark_price"]),
            "funding_rate": _safe_float(row["funding_rate"]),
            "ts": str(row["event_time"])[11:19],
        }

    oi_df = duckdb_client.query_df(
        "SELECT event_time, oi FROM open_interest "
        "WHERE symbol = ? ORDER BY event_time DESC LIMIT 5",
        [symbol],
    )
    open_interest = []
    if not oi_df.empty:
        for _, row in oi_df.iterrows():
            open_interest.append({
                "oi": _safe_float(row["oi"]),
                "ts": str(row["event_time"])[11:19],
            })

    # ── DADOS BRUTOS: Candles 1s recentes (OHLCV) ──
    candle_df = duckdb_client.query_df(
        "SELECT open_time, open, high, low, close, volume, trades "
        "FROM candles_1s WHERE symbol = ? ORDER BY open_time DESC LIMIT 10",
        [symbol],
    )
    candles = []
    if not candle_df.empty:
        for _, row in candle_df.iterrows():
            o = _safe_float(row["open"])
            c = _safe_float(row["close"])
            h = _safe_float(row["high"])
            l = _safe_float(row["low"])
            candles.append({
                "ts": str(row["open_time"])[11:19],
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "body": round(c - o, 2),
                "wick_upper": round(h - max(o, c), 2),
                "wick_lower": round(min(o, c) - l, 2),
                "volume": round(_safe_float(row["volume"]), 4),
                "n_trades": int(row["trades"]) if not pd.isna(row["trades"]) else 0,
                "direction": "BULL" if c > o else "BEAR" if c < o else "DOJI",
            })

    # ── FEEDBACK LOOP: histórico de acertos/erros da própria IA ──
    ai_feedback = _gather_ai_feedback(symbol)

    return {
        "symbol": symbol,
        "features_recent": features_recent,
        "patterns_active": patterns_active,
        "recent_labels": recent_labels,
        "open_positions": open_positions,
        "paper_trading_stats": stats,
        "ai_feedback": ai_feedback,
        # Dados brutos de microestrutura
        "order_book": order_book,
        "trade_flow": recent_trades,
        "liquidations": liquidations,
        "funding_rate": funding,
        "open_interest": open_interest,
        "candles_1s": candles,
    }


def _gather_ai_feedback(symbol: str) -> dict:
    """Coleta o histórico de acertos e erros da IA para o símbolo, comparando
    cada decisão passada com o label real que ocorreu depois."""
    # Busca últimas 50 decisões da IA que já tenham label correspondente
    decisions_df = duckdb_client.query_df(
        """
        SELECT a.id, a.direction, a.confidence, a.action, a.reasoning,
               a.mid_price, a.book_imb, a.created_at,
               l.label AS actual_label, l.fwd_return_30s AS actual_return
        FROM ai_decisions a
        LEFT JOIN labels_1s l
          ON l.symbol = a.symbol
         AND l.ts = (
             SELECT MIN(ts) FROM labels_1s
             WHERE symbol = a.symbol AND ts > a.created_at
         )
        WHERE a.symbol = ?
        ORDER BY a.created_at DESC
        LIMIT 50
        """,
        [symbol],
    )

    if decisions_df.empty:
        return {
            "total_predictions": 0,
            "correct": 0,
            "wrong": 0,
            "accuracy": 0,
            "recent_errors": [],
            "recent_correct": [],
        }

    total = 0
    correct = 0
    wrong = 0
    errors = []
    correct_list = []

    for _, row in decisions_df.iterrows():
        ai_dir = int(row["direction"]) if not pd.isna(row["direction"]) else 0
        actual_label = int(row["actual_label"]) if not pd.isna(row.get("actual_label")) else None
        actual_return = _safe_float(row.get("actual_return"))

        if actual_label is None or ai_dir == 0:
            continue  # não dá para avaliar NEUTRAL ou sem label

        total += 1
        was_correct = (ai_dir == actual_label) or (ai_dir == 1 and actual_return > 0) or (ai_dir == -1 and actual_return < 0)

        if was_correct:
            correct += 1
            if len(correct_list) < 3:
                correct_list.append({
                    "predicted": "LONG" if ai_dir == 1 else "SHORT",
                    "actual_return": round(actual_return, 6),
                    "confidence": _safe_float(row["confidence"]),
                    "reasoning": str(row["reasoning"])[:100],
                })
        else:
            wrong += 1
            if len(errors) < 5:
                errors.append({
                    "predicted": "LONG" if ai_dir == 1 else "SHORT",
                    "actual": "LONG" if actual_label == 1 else "SHORT",
                    "actual_return": round(actual_return, 6),
                    "confidence": _safe_float(row["confidence"]),
                    "book_imb_at_time": _safe_float(row["book_imb"]),
                    "reasoning": str(row["reasoning"])[:100],
                })

    accuracy = round(correct / total * 100, 1) if total > 0 else 0

    return {
        "total_predictions": total,
        "correct": correct,
        "wrong": wrong,
        "accuracy": accuracy,
        "recent_errors": errors,
        "recent_correct": correct_list,
    }


def _build_prompt(context: dict) -> str:
    """Constrói o prompt do sistema + user para o LLM."""
    fb = context.get("ai_feedback", {})
    system_msg = (
        "You are a quantitative trading analyst AI that learns from past mistakes. "
        "You analyze crypto futures microstructure data and recommend trading decisions. "
        "You receive ALL raw market data collected by the system:\n"
        "  - Order book depth (top 5 bid/ask levels with quantities)\n"
        "  - Trade flow (buy/sell pressure, large trades, whale activity)\n"
        "  - Liquidation events (forced closures = cascading risk)\n"
        "  - Funding rate (sentiment indicator: positive = longs paying shorts)\n"
        "  - Open interest (position buildup/unwind)\n"
        "  - 1-second candles (OHLCV, candle patterns, momentum)\n"
        "  - Aggregated features (mid_price, spread, book_imb, vwap, delta)\n"
        "  - Validated statistical patterns from the pattern engine\n"
        "  - Your own track record (past predictions vs actual outcomes)\n\n"
        "Your job is to SYNTHESIZE all these data sources to identify patterns and "
        "opportunities that the statistical pattern engine alone might miss. "
        "Look for confluence: e.g., negative book_imb + sell pressure + large sell trade + "
        "high funding rate = strong SHORT signal.\n\n"
        "You must respond ONLY with valid JSON in this exact format:\n"
        '{\n'
        '  "action": "OPERATE" or "NO_OPERATE",\n'
        '  "direction": 1 (LONG) or -1 (SHORT) or 0 (NEUTRAL),\n'
        '  "confidence": 0-100,\n'
        '  "reasoning": "brief explanation in Portuguese"\n'
        '}\n'
        "Rules:\n"
        "- Only recommend OPERATE if there is clear evidence from MULTIPLE data sources.\n"
        "- Look for CONFLUENCE: book imbalance + trade pressure + candle direction + patterns.\n"
        "- Large liquidations can signal cascading moves — factor them in.\n"
        "- High funding rate + rising OI = crowded position, potential squeeze.\n"
        "- If already have an open position for this symbol, recommend NO_OPERATE.\n"
        "- Confidence should reflect how many data sources agree.\n"
        "- LEARN FROM YOUR MISTAKES: review your recent errors in the feedback section.\n"
        "  If you repeatedly predicted LONG when book_imb was negative and lost, be more cautious.\n"
        "  If certain feature combinations led to wrong predictions, lower confidence for similar setups.\n"
        "- If your recent accuracy is below 50%, be more conservative (prefer NO_OPERATE unless signal is very strong).\n"
        "- If your recent accuracy is above 60%, you can be more confident.\n"
        "- Reasoning should be concise (1-2 sentences) in Portuguese and mention which data sources drove the decision."
    )

    user_msg = (
        f"Analise o contexto COMPLETO de mercado para {context['symbol']} e recomende uma decisão:\n\n"
        f"=== ORDER BOOK (top 5 níveis) ===\n{json.dumps(context.get('order_book', {}), indent=2)}\n\n"
        f"=== TRADE FLOW (pressão compradora/vendedora) ===\n{json.dumps(context.get('trade_flow', {}), indent=2)}\n\n"
        f"=== LIQUIDAÇÕES RECENTES ===\n{json.dumps(context.get('liquidations', []), indent=2)}\n\n"
        f"=== FUNDING RATE ===\n{json.dumps(context.get('funding_rate', {}), indent=2)}\n\n"
        f"=== OPEN INTEREST ===\n{json.dumps(context.get('open_interest', []), indent=2)}\n\n"
        f"=== CANDLES 1s (OHLCV) ===\n{json.dumps(context.get('candles_1s', []), indent=2)}\n\n"
        f"=== FEATURES AGREGADAS ===\n{json.dumps(context['features_recent'][:3], indent=2)}\n\n"
        f"=== PADRÕES ATIVOS (engine estatístico) ===\n{json.dumps(context['patterns_active'][:5], indent=2)}\n\n"
        f"=== LABELS RECENTES (tendência) ===\n{json.dumps(context['recent_labels'], indent=2)}\n\n"
        f"=== POSIÇÕES ABERTAS ===\n{json.dumps(context['open_positions'], indent=2)}\n\n"
        f"=== ESTATÍSTICAS PAPER TRADING ===\n{json.dumps(context['paper_trading_stats'], indent=2)}\n\n"
        f"=== SEU HISTÓRICO DE ACERTOS/ERROS (FEEDBACK DE APRENDIZADO) ===\n"
        f"Total de previsões avaliadas: {fb.get('total_predictions', 0)}\n"
        f"Acertos: {fb.get('correct', 0)} | Erros: {fb.get('wrong', 0)} | Acurácia: {fb.get('accuracy', 0)}%\n\n"
        f"Seus últimos ERROS (aprenda com eles):\n{json.dumps(fb.get('recent_errors', []), indent=2)}\n\n"
        f"Seus últimos ACERTOS (repita o que funciona):\n{json.dumps(fb.get('recent_correct', []), indent=2)}\n\n"
        "Analise TODOS os dados acima, identifique confluências entre as fontes e responda APENAS com o JSON."
    )

    return system_msg, user_msg


def _call_llm(system_msg: str, user_msg: str) -> Optional[dict]:
    """Chama o LLM via NVIDIA API (compatível com OpenAI SDK)."""
    try:
        from openai import OpenAI
    except ImportError:
        logger.warning("[AI] openai package não instalado. Instale: pip install openai")
        return None

    try:
        client = OpenAI(
            base_url=settings.ai.base_url,
            api_key=settings.ai.api_key,
        )
        completion = client.chat.completions.create(
            model=settings.ai.model,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=settings.ai.temperature,
            top_p=0.7,
            max_tokens=settings.ai.max_tokens,
            stream=False,
        )
        content = completion.choices[0].message.content
        if not content:
            return None

        # Tenta extrair JSON da resposta (LLM pode envolver em markdown)
        content = content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()

        return json.loads(content)
    except json.JSONDecodeError:
        logger.warning(f"[AI] Resposta não é JSON válido: {content[:200]}")
        return None
    except Exception as exc:
        logger.warning(f"[AI] Erro ao chamar LLM: {exc}")
        return None


def _get_pattern_decision(symbol: str) -> tuple[int, int]:
    """Retorna (direction, agree) do pattern engine para comparar com a IA."""
    try:
        from decision_engine.engine import decide
        pat_decision = decide(symbol)
        if pat_decision.action == "OPERATE":
            return int(pat_decision.direction or 0), 1
        return 0, 0
    except Exception:
        return 0, 0


def ai_decide(symbol: str) -> Optional[AIDecision]:
    """Executa análise de IA para um símbolo e salva no DuckDB."""
    if not settings.ai.enabled or not settings.ai.api_key:
        return None

    context = _gather_market_context(symbol)
    if not context["features_recent"]:
        return None

    system_msg, user_msg = _build_prompt(context)
    result = _call_llm(system_msg, user_msg)
    if result is None:
        return None

    action = result.get("action", "NO_OPERATE")
    direction = int(result.get("direction", 0))
    confidence = float(result.get("confidence", 0))
    reasoning = str(result.get("reasoning", ""))

    # Compara com pattern engine
    pat_dir, pat_agree = _get_pattern_decision(symbol)

    # Dados atuais
    latest = context["features_recent"][0] if context["features_recent"] else {}
    mid_price = latest.get("mid_price", 0.0)
    book_imb = latest.get("book_imb", 0.0)
    spread = latest.get("spread", 0.0)

    decision = AIDecision(
        symbol=symbol,
        action=action,
        direction=direction,
        confidence=confidence,
        reasoning=reasoning,
        pattern_agree=pat_agree,
        pattern_dir=pat_dir,
        model=settings.ai.model,
        mid_price=mid_price,
        book_imb=book_imb,
        spread=spread,
    )

    # Salva no DuckDB
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duckdb_client.insert(
        "ai_decisions",
        [
            "symbol", "action", "direction", "confidence", "reasoning",
            "pattern_agree", "pattern_dir", "model",
            "mid_price", "book_imb", "spread", "created_at",
        ],
        [(
            symbol, action, direction, confidence, reasoning,
            pat_agree, pat_dir, settings.ai.model,
            mid_price, book_imb, spread, now,
        )],
    )

    logger.info(
        f"[AI] {symbol}: {action} dir={direction} conf={confidence:.0f} "
        f"pat_agree={pat_agree} — {reasoning[:80]}"
    )

    return decision


def ai_decide_all(symbols: list[str]) -> None:
    """Executa análise de IA para todos os símbolos."""
    for sym in symbols:
        try:
            ai_decide(sym)
        except Exception as exc:
            logger.exception(f"[AI] Erro analisando {sym}: {exc}")
