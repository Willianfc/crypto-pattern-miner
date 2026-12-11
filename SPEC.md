# Projeto: Plataforma de Market Pattern Mining (Cripto)

## Objetivo
Construir um sistema que **coleta dados de mercado em tempo real, extrai features quantitativas do fluxo de ordens e descobre automaticamente padrões estatísticos** que antecedem movimentos de preço.

**NÃO é um bot de trading baseado em indicadores tradicionais (RSI, MACD, etc).** Todas as decisões devem ser baseadas em evidências estatísticas extraídas dos dados históricos, atualizadas continuamente. O sistema deve rodar 24/7, nunca parar de aprender e reavaliar seus próprios padrões (padrões que perdem acerto perdem peso/score; novos padrões descobertos ganham peso).

## Stack obrigatória
- Python 3.12+
- AsyncIO + WebSockets (WSS apenas — nunca REST para dados de mercado)
- DuckDB (armazenamento embutido, columnar, sem servidor/Docker — trocado de ClickHouse para simplificar setup local; ver nota abaixo)
- SQLAlchemy (quando aplicável)
- Pandas, NumPy, Polars
- Scikit-Learn
- FastAPI

> **Nota de decisão**: o projeto originalmente previa ClickHouse + Docker. Para reduzir complexidade de setup local (sem Docker, sem servidor de banco) optou-se por **DuckDB**, que é columnar/OLAP como o ClickHouse, mas roda embutido no processo Python (arquivo local). Trade-off: perde-se escalabilidade multi-máquina/bilhões de linhas do ClickHouse, mas ganha-se simplicidade — adequado para uso em uma única máquina. Se o volume de dados exigir escalar além disso no futuro, reavaliar migração para ClickHouse (real) ou TimescaleDB.

## Visão geral
O robô **NUNCA decide**. Quem decide é o conhecimento acumulado no banco de padrões (Pattern Database). O Trading/Execution Engine é apenas um executor que pergunta ao Decision Engine "existe padrão ativo? qual a confiança? o mercado atual é parecido com o histórico? qual risco permitido?" e só então age.

## Arquitetura (fluxo completo)
```
EXCHANGE
   │ WebSocket (WSS)
DATA COLLECTOR
   │
DUCKDB (storage embutido)
   │
FEATURE FACTORY           -> features/
   │
EVENT ENGINE               -> detecta eventos de interesse (ex: movimento > X%)
   │
LABEL GENERATOR            -> rotula janelas passadas (subiu/caiu/lateral, magnitude, tempo)
   │
PATTERN DISCOVERY          -> pattern_engine/
   │
STATISTICAL VALIDATION     -> out-of-sample, walk-forward, monte carlo, stress test
   │
PATTERN DATABASE (Knowledge Base)
   │
PATTERN RANKING ENGINE     -> ranking/
   │
SIMILARITY ENGINE          -> compara mercado atual com histórico (k-NN sobre features)
   │
STRATEGY BUILDER           -> combina padrões complementares em estratégias compostas
   │
DECISION ENGINE (IA)       -> escolhe o(s) melhor(es) padrão/estratégia p/ o momento atual
   │
RISK MANAGEMENT ENGINE     -> define alavancagem, capital, stop/take por padrão (Kelly fracionário)
   │
EXECUTION & PORTFOLIO MANAGEMENT -> execution/
   │
EXCHANGE (ordens reais)
```

## Módulos de código
```
collector/       -> só coleta via WSS, sem processamento pesado
storage/         -> DuckDB (arquivo local), nunca apaga dados automaticamente (purge manual/periódico)
features/        -> transforma dados brutos em features (plugins extensíveis)
event_engine/    -> detecta eventos relevantes de mercado (gatilhos para labeling)
label_generator/ -> gera labels supervisionados a partir de janelas históricas
pattern_engine/  -> minera e valida padrões estatísticos (discovery + validation)
similarity_engine/ -> busca de similaridade (k-NN) entre estado atual e histórico
strategy_builder/-> combina padrões em estratégias compostas
ranking/         -> ranking dinâmico dos padrões/estratégias por score/consistência
decision_engine/ -> escolhe qual padrão/estratégia operar dado o contexto atual
risk_engine/     -> calcula alavancagem, capital por trade (Kelly fracionário), stop/take
execution/       -> order_manager, position_manager, leverage_manager, stop_manager,
                     take_profit_manager, trailing_stop, portfolio_manager,
                     risk_manager, exchange_gateway (abstrai Binance/Bybit/OKX)
backtest/        -> executa qualquer padrão/estratégia contra qualquer período histórico,
                     simulando alavancagem, funding, slippage e liquidação
api/             -> FastAPI para consulta de padrões, features, backtests, decisões
dashboard/       -> UI web para visualização em tempo real
utils/
config/
```

## Modos de operação (obrigatório separar rigidamente)
1. **Research** — apenas coleta e descobre padrões. Nunca envia ordens.
2. **Paper Trading** — recebe sinais do laboratório e simula execução real de futuros alavancados (alavancagem, taxas, funding, slippage, liquidação). Gera métricas de desempenho.
3. **Live Trading** — só executa padrões/estratégias que passaram nos critérios mínimos de validação estatística. Toda decisão é registrada para auditoria (log imutável de: padrão usado, confiança, contexto de mercado, ordem enviada, resultado).

Um padrão só pode subir de modo (Research → Paper → Live) se sobreviver aos testes estatísticos e de simulação. Nunca pular etapa.

## 1. Collector
Conectar via WebSocket (ex: Binance Futures) e coletar simultaneamente, continuamente:
- `bookTicker`
- `depth20` / `depth50` (order book)
- `aggTrade`
- `markPrice`
- `forceOrder` (liquidações)
- `openInterest`
- `funding rate`
- `kline_1s`

Regras:
- Timestamp em **microssegundos** em todo dado.
- Sem lógica de negócio aqui — apenas coletar e enviar para storage.

## 2. Storage (DuckDB)
Banco embutido (arquivo local, sem servidor/Docker), columnar/OLAP. Tabelas:
- `book_snapshot`
- `trades`
- `candles`
- `liquidity`
- `open_interest`
- `funding`

Nunca deletar dados automaticamente.

## 3. Feature Engine
Pipeline que transforma dados brutos em features quantitativas, extensível via plugins. Implementar no mínimo:
- Book Imbalance, Bid/Ask Ratio, Spread, Mid Price, Micro Price
- VWAP, Cumulative Delta, Rolling Delta, Rolling Volume, Volume Imbalance
- Liquidity Ratio, Price Velocity, Price Acceleration
- Cancel Rate, New Order Rate, Trade Aggression, Order Flow Imbalance
- ATR, Volatilidade, Momentum, Retorno percentual
- Rolling Mean, Rolling Std

## 4. Pattern Mining Engine (núcleo do sistema)
Percorre milhões de registros históricos e encontra **combinações de features** que antecedem movimentos relevantes de alta/baixa, sem depender de indicadores tradicionais. Técnicas a suportar:
- Janela temporal
- Similaridade
- Clustering
- Regras de associação
- Frequência
- Correlação
- Sequências

Cada padrão salvo deve conter:
- ID, features envolvidas, frequência, win rate, drawdown médio, movimento médio, tempo médio até o movimento, score, última ocorrência, status de validação

### Validação
- Validar cada padrão em períodos diferentes (out-of-sample).
- Eliminar padrões que não generalizam.
- Calcular: Precision, Recall, Accuracy, Sharpe, Profit Factor, Expectancy.

### Módulo de "Descoberta" (background job)
Roda periodicamente (ex: madrugada) sobre os últimos N milhões de ticks buscando novas sequências/padrões ainda não catalogados.

## 5. Ranking
Ranking automático e **dinâmico** dos melhores padrões — score sobe/desce conforme desempenho recente nos novos dados (sistema vivo, sem reprogramação manual).

## 6. Similarity Engine
Responde: "o mercado agora é parecido com algum momento do passado?". Implementação sugerida: k-NN (ou índice vetorial) sobre o vetor de features atual vs. histórico armazenado. Retorna: quantidade de situações parecidas encontradas, % que subiu/caiu depois, e o grau de similaridade.

## 7. Strategy Builder
Combina automaticamente padrões complementares (que juntos elevam o win rate) em estratégias compostas. Cada estratégia composta deve ser validada com os mesmos critérios estatísticos de um padrão individual (não pode pular a validação por ser "combinação").

## 8. Decision Engine (IA)
Dado o contexto atual de mercado, escolhe o(s) melhor(es) padrão(ões)/estratégia(s) ativos e retorna: padrão escolhido, confiança, similaridade com histórico. **Não prevê preço** — apenas seleciona entre o conhecimento já validado no Pattern Database. Só libera sinal se todos os critérios mínimos (confiança, amostra histórica, validação) forem atendidos; caso contrário, retorna "não operar".

## 9. Risk Management Engine
Recebe a confiança/score do padrão escolhido e decide, por padrão/estratégia individualmente:
- Alavancagem
- % de capital (Kelly **fracionário**, ex: 0.25–0.5x do Kelly cheio — nunca Kelly puro em futuros alavancados)
- Stop loss / take profit ideais (derivados do drawdown médio e movimento médio histórico do padrão)

Deve ser um módulo independente do Decision Engine — ele só recebe o sinal e traduz em parâmetros de risco.

## 10. Execution & Portfolio Management (`execution/`)
Ponte entre pesquisa e operação real. Submódulos, cada um com responsabilidade única:
- `order_manager` — envia/cancela ordens, garante idempotência (evita ordens duplicadas em caso de retry)
- `position_manager` — acompanha posições abertas e seu estado
- `leverage_manager` — aplica a alavancagem definida pelo Risk Engine
- `stop_manager` / `take_profit_manager` / `trailing_stop` — gestão de saída
- `portfolio_manager` — visão consolidada de exposição total, PnL, margem
- `risk_manager` — enforça limites máximos (circuit breaker) independente do Risk Engine de padrões
- `exchange_gateway` — abstrai a exchange (Binance, Bybit, OKX etc.), reconciliando estado local com estado real da conta (ordens parciais, falhas, etc.)

## 11. Backtest
Executar qualquer padrão/estratégia minerada contra qualquer período histórico, simulando **realisticamente** mercado futuro alavancado:
- Preço de liquidação
- Funding rate acumulado
- Slippage e taxas de execução
- Stop/take conforme definidos pelo Risk Engine

Executar também: walk-forward, Monte Carlo, stress test, mercado lateral vs. tendência. Um padrão só é promovido de Research → Paper → Live se sobreviver a todas essas etapas.

## 12. API (FastAPI)
Endpoints para:
- padrões ativos e estratégias compostas
- estatísticas e score
- features em tempo real
- backtests (incluindo walk-forward/monte carlo)
- decisões tomadas (auditoria) e ordens executadas
- histórico

## 13. Dashboard
Interface web para visualizar:
- Features em tempo real
- Ranking dos padrões
- Evolução do score
- Frequência
- Histórico
- Backtests

## Output esperado de um padrão (exemplo de formato)
```
Pattern #14
Mercado: ICPUSDT
Timeframe: 1s
Score: 92
Confiança: 87%
Ocorrências: 38.291
Win Rate: 81.2%
Payoff: 2.11
Resultado esperado: +0.63%
Stop ideal: 0.18%
Take ideal: 0.61%
Drawdown médio: 0.14%
Melhor horário: 08:00–12:00 UTC
Alavancagem ideal: 5x
Capital recomendado: 3% (Kelly fracionário)
Status: ATIVO
```

## Ordem de implementação recomendada
1. `collector/` + `storage/` (pipeline de coleta funcionando e gravando em DuckDB) — **modo Research**
2. `features/`, `event_engine/`, `label_generator/`
3. `pattern_engine/` (discovery + validação estatística)
4. `ranking/` + `similarity_engine/`
5. `backtest/` (incluindo simulação de futuros alavancados, liquidação, funding, slippage)
6. `decision_engine/` + `risk_engine/` + `strategy_builder/`
7. `execution/` — primeiro em **modo Paper Trading**
8. Promoção seletiva para **modo Live Trading** (só padrões validados)
9. `api/` + `dashboard/`

## Restrições
- Sem regras fixas de compra/venda.
- Sem indicadores tradicionais como base de decisão.
- Tudo deve ser modular, escalável e orientado a evidência estatística.
- Nenhum padrão vai para Live sem passar por Research → validação estatística → Paper Trading.
- Toda decisão em modo Live deve ser auditável (padrão usado, confiança, contexto, ordem, resultado).
