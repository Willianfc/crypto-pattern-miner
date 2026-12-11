# Crypto Market Pattern Mining Platform

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-williandev-blue)](https://ko-fi.com/williandev)

Real-time market data platform that collects order-flow via WebSocket,
extracts quantitative features, and **automatically mines statistical
patterns** that precede price moves — no traditional indicators. The bot
never "decides": a continuously evolving **Pattern Database** scores every
candidate pattern, and the execution engine only acts when an active pattern
meets confidence and similarity thresholds.

## Features

- **WSS data collector** — Binance streams into embedded **DuckDB**
  (columnar OLAP, no Docker/server needed)
- **Feature factory** — order-flow features recomputed on a schedule
- **Pattern engine** — statistical pattern discovery; patterns that lose
  accuracy lose weight, new discoveries gain score
- **Similarity & decision engines** — compares the live market state to
  historical pattern contexts before any action
- **Paper trading engine** — taker fees + slippage simulation in SQLite/DuckDB
- **NVIDIA AI integration** — optional LLM layer (build.nvidia.com free
  tier) for pattern analysis and strategy generation
- **FastAPI backend + dashboard** — live metrics and pattern ranking
- **Backtest module** — replay pattern strategies on stored data
- **Self-purging** — old data pruned on schedule (`PURGE_DAYS`)

## Stack

Python 3.12+, asyncio + WebSockets, DuckDB, Pandas/NumPy/Polars,
scikit-learn, FastAPI. Optional: NVIDIA NIM API (Llama/Gemma).

## Quickstart

```powershell
cd mineracaodedados
python -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # fill in your keys
python main.py
```

## Configuration

Copy `.env.example` to `.env` (never commit `.env`):

| Variable | Where to get it |
|---|---|
| `NVIDIA_API_KEY` | build.nvidia.com → API Keys (free tier) |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` |
| `AI_MODEL` | `meta/llama-3.3-70b-instruct` (best) or lighter variants |
| `AI_ENABLED` / `AI_INTERVAL_SECONDS` | toggle + cadence of AI calls |
| `DUCKDB_PATH` | local file, e.g. `data/market.duckdb` |
| `SYMBOLS` | e.g. `BTCUSDT,ETHUSDT` |
| `PAPER_*` | paper-trading capital, fee, slippage, tick |
| `*_INTERVAL_SECONDS`, `PURGE_DAYS` | orchestrator cadence + retention |
| `API_HOST` / `API_PORT` | FastAPI bind |

## Project structure

```
mineracaodedados/
├── main.py              # orchestrator entry
├── collector/           # WSS market data collector
├── storage/             # DuckDB layer
├── features/            # feature factory
├── pattern_engine/      # pattern discovery + scoring
├── similarity_engine/   # live-vs-history matching
├── decision/ + decision_engine/
├── ranking/             # pattern ranking
├── strategy_builder/    # strategy assembly from patterns
├── risk_engine/         # position sizing / limits
├── execution/           # paper execution
├── event_engine/        # event bus
├── backtest/            # replay engine
├── api/                 # FastAPI endpoints
├── dashboard/           # frontend
└── utils/               # shared helpers
```

## Known limitations

- Paper-trading only — no live order execution wired
- DuckDB single-file — fine for one machine; for billions of rows migrate
  to ClickHouse/TimescaleDB
- AI layer requires a free NVIDIA API key; pattern mining works without it
- Legacy `.data/clickhouse` artifacts exist locally — they're gitignored

## ⚠️ Risk disclaimer

Research/educational tool — not financial advice. Pattern statistics can
decay; nothing guarantees future performance.

---

## ☕ Support this project

This project is open-source and free. If it helped you, consider supporting —
it keeps development going and new bots coming.

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/williandev)

**Crypto donations**

| Coin | Address |
|-------|----------|
| Solana (SOL) | `G72iZdL88jHPgU3N2nPACVea9vrXJnMPBEwFp7MKg1S3` |
| Ethereum (ETH) | `0x9B61b863a3B88feCb98F7530e6Caf7D620a35E6f` |
| Bitcoin (BTC) | `bc1qc7ds7jtypuc9tu09x8txvx5pfxaap8qtae7at7` |

**Contact:** willianfcamara.dev@gmail.com

---

---

# Plataforma de Mineração de Padrões de Mercado (Cripto)

Plataforma de dados de mercado em tempo real que coleta fluxo de ordens via
WebSocket, extrai features quantitativas e **descobre automaticamente
padrões estatísticos** que antecedem movimentos de preço — sem indicadores
tradicionais. O bot **nunca decide**: um **Banco de Padrões** em evolução
contínua pontua cada candidato, e o engine de execução só age quando um
padrão ativo atinge limiares de confiança e similaridade.

## Features

- **Collector WSS** — streams da Binance para **DuckDB** embutido
  (OLAP columnar, sem Docker/servidor)
- **Feature factory** — features de order-flow recomputadas em ciclo
- **Pattern engine** — descoberta estatística de padrões; padrões que
  perdem acerto perdem peso, novos ganham score
- **Similarity & decision engines** — compara o estado ao vivo com os
  contextos históricos dos padrões antes de agir
- **Engine de paper trading** — simula taker fee + slippage
- **Integração NVIDIA AI** — camada LLM opcional (free tier
  build.nvidia.com) para análise de padrões e geração de estratégias
- **FastAPI + dashboard** — métricas ao vivo e ranking de padrões
- **Backtest** — replay de estratégias nos dados armazenados
- **Auto-purge** — dados antigos removidos por agenda (`PURGE_DAYS`)

## Stack

Python 3.12+, asyncio + WebSockets, DuckDB, Pandas/NumPy/Polars,
scikit-learn, FastAPI. Opcional: API NVIDIA NIM (Llama/Gemma).

## Como rodar

```powershell
cd mineracaodedados
python -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # preencha suas chaves
python main.py
```

## Configuração

Copie `.env.example` para `.env` (nunca commite `.env`):

| Variável | Onde obter |
|---|---|
| `NVIDIA_API_KEY` | build.nvidia.com → API Keys (free tier) |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` |
| `AI_MODEL` | `meta/llama-3.3-70b-instruct` (melhor) ou variantes leves |
| `AI_ENABLED` / `AI_INTERVAL_SECONDS` | liga/desliga + cadência |
| `DUCKDB_PATH` | arquivo local, ex.: `data/market.duckdb` |
| `SYMBOLS` | ex.: `BTCUSDT,ETHUSDT` |
| `PAPER_*` | capital, taxa, slippage e tick do paper trading |
| `*_INTERVAL_SECONDS`, `PURGE_DAYS` | cadência do orquestrador + retenção |
| `API_HOST` / `API_PORT` | bind do FastAPI |

## Limitações conhecidas

- Apenas paper trading — execução real não está plugada
- DuckDB single-file — ok em uma máquina; para bilhões de linhas migrar
  para ClickHouse/TimescaleDB
- Camada de IA requer chave gratuita NVIDIA; a mineração funciona sem ela
- Artefatos legados `.data/clickhouse` existem localmente — gitignored

## ⚠️ Aviso de risco

Ferramenta de pesquisa/educacional — não é recomendação financeira.
Estatísticas de padrões decaem; nada garante desempenho futuro.

## ☕ Apoie o projeto

Este projeto é open-source e gratuito. Se ele te ajudou, considere apoiar —
ajuda a manter o desenvolvimento e novos bots chegando.

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/williandev)

**Doações em cripto**

| Moeda | Endereço |
|-------|----------|
| Solana (SOL) | `G72iZdL88jHPgU3N2nPACVea9vrXJnMPBEwFp7MKg1S3` |
| Ethereum (ETH) | `0x9B61b863a3B88feCb98F7530e6Caf7D620a35E6f` |
| Bitcoin (BTC) | `bc1qc7ds7jtypuc9tu09x8txvx5pfxaap8qtae7at7` |

**Contato:** willianfcamara.dev@gmail.com
