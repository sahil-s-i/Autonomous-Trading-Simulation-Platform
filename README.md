<<<<<<< HEAD
# Autonomous Trading Simulator

**Research thoughtfully. Trade virtually. Learn from every cycle.**

An autonomous trading simulation with strategy-driven AI traders, market research, portfolio tools, and a TypeScript dashboard. The backend uses the OpenAI Agents SDK, MCP integrations, FastAPI, and SQLite to manage and monitor simulated portfolios.

> **Simulation only:** this project does not connect to a brokerage or place real orders. It is for software demonstration and educational use, not financial advice.

## Features

- Four distinct trader strategies focused on Indian markets: Aarav (value), Meera (macro), Vikram (systematic diversification), and Ananya (innovation and growth).
- OpenAI Agents SDK trader agents, each able to delegate research to a researcher agent exposed as a tool.
- MCP tools and resources for simulated account operations, market quotes, web research, persistent memory, page fetching, and optional notifications.
- Massive market quotes when available, with a deterministic simulated-price fallback.
- Validated simulated buys and sells, cash operations, transaction history, and SQLite persistence.
- FastAPI endpoints for trader accounts, portfolio performance, holdings, transactions, activity, market status, agent status, and health.
- TypeScript dashboard with portfolio and trader comparisons, performance charts, holdings, activity, provider status, and responsive layouts.

Indian-market personas use India-focused funds and Indian company ADRs when those symbols are supported by the configured quote provider. The current market integration is built around Massive's stock endpoints; it does not directly connect to the NSE or BSE.
The sample accounts start with 10,000 USD, and the dashboard reports USD values to match the quote provider's US-listed funds and ADRs.

## Architecture

```mermaid
flowchart LR
  Floor[Trading floor scheduler] --> Traders[Four strategy-driven Agents SDK traders]
  Traders --> Researcher[Researcher agent tool]
  Traders --> AccountMCP[Account MCP server]
  Traders --> MarketMCP[Market quote MCP server]
  Researcher --> ResearchMCP[Search, page fetch, and memory MCP servers]
  AccountMCP --> DB[(SQLite accounts, transactions, snapshots, and logs)]
  API[FastAPI read API] --> DB
  API --> Quotes[Massive or simulated quotes]
  UI[TypeScript and Vite dashboard] --> API
```

## How it works

### Agents and MCP

`backend/trading_floor.py` creates the configured trader roster and runs agent cycles on a schedule. Each trader is an OpenAI Agents SDK agent with its own instructions and account. A separate researcher agent is exposed as a tool, leaving trade decisions with the trader. MCP servers provide account operations, quotes, research, persistent memory, and optional notifications.

The researcher can use Tavily when configured and fetch pages through its MCP integration. Each trader's memory is stored separately. Agent tool results are reported to the agent; the agent instructions require it to acknowledge failures instead of claiming an unconfirmed trade or notification.

### Market data and simulated execution

The Massive integration is used when configured and available. If quote retrieval fails or no key is configured, the market service uses deterministic simulated prices and exposes the active provider through the API. A configured key alone does not mean live quotes are currently available.

Trades update only local simulated accounts. Purchases require a positive whole-share quantity and enough cash; sales require sufficient holdings. The account applies a simulated spread and persists confirmed transactions. No brokerage order is sent.

### Accounts and persistence

SQLite stores account balances, strategies, holdings, transactions, portfolio snapshots, and activity logs. Account mutations use database transactions to keep balances and records consistent when agents operate concurrently. The database defaults to the project `data/` directory, independent of the process working directory. Set `TRADER_SIMULATOR_DATA_DIR` to use another absolute directory. Runtime data is excluded from Git.

### API and dashboard

FastAPI serves read endpoints under `/api`; reads do not create missing accounts or append portfolio history. Portfolio snapshots are recorded after successful agent cycles. The frontend polls the API through the Vite `/api` proxy and reports loading, empty, provider fallback, and connection error states.

## Technology

- Python 3.11+, FastAPI, Pydantic, Uvicorn, SQLite
- OpenAI Agents SDK and MCP Python SDK
- Massive market data client and deterministic local quote simulator
- TypeScript, Vite, and uPlot

## Project structure

```text
Trader-Simulator/
├── backend/
│   ├── accounts.py          # Portfolio and simulated trade operations
│   ├── accounts_client.py   # MCP resource client
│   ├── accounts_server.py   # Account MCP tools and resources
│   ├── api.py               # FastAPI routes and response models
│   ├── config.py            # Environment and data-directory configuration
│   ├── database.py          # SQLite schema and transactional persistence
│   ├── market.py            # Massive quotes and simulator fallback
│   ├── market_server.py     # Market MCP tools
│   ├── market_simulator.py  # Deterministic simulated prices
│   ├── mcp_servers.py       # MCP process configuration
│   ├── push_server.py       # Optional Pushover MCP integration
│   ├── reset.py             # Initialize or reset sample trader accounts
│   ├── runtime.py           # In-process agent status
│   ├── templates.py         # Agent instructions
│   ├── tracers.py           # Agents SDK trace persistence
│   ├── traders.py           # Agents SDK orchestration
│   └── trading_floor.py     # Scheduled agent runtime
├── frontend/
│   ├── src/                 # Modular TypeScript dashboard
│   ├── package.json
│   └── vite.config.ts
├── .env.example
├── .gitignore
├── pyproject.toml
└── uv.lock
```

## Requirements

- Python 3.11 or newer
- Node.js 20.19+ or 22.12+, with npm
- [`uv`](https://docs.astral.sh/uv/) for Python dependency management
- `uvx` and `npx` for MCP server processes; these may download their packages at first use

## Install

From the repository root, install the Python dependencies using the committed lockfile:

```powershell
uv sync
Copy-Item .env.example .env
\.venv\Scripts\Activate.ps1
```

Edit `.env` with the credentials for the integrations you want to use. The API, dashboard, SQLite persistence, and simulated market prices can run without market-data, search, or notification credentials. AI trader cycles require an OpenAI API key when using the default model.

Install the frontend dependencies:

```powershell
cd frontend
npm ci
cd ..
```

## Run locally

Start each process in its own terminal from the repository root. The first command starts the API:

```powershell
uv run uvicorn backend.api:app --reload --port 8000
```

The health endpoint is `http://127.0.0.1:8000/api/health`; interactive API documentation is available at `http://127.0.0.1:8000/docs`.

Start the dashboard in another terminal:

```powershell
cd frontend
npm run dev
```

Open the Vite URL shown in the terminal, usually `http://localhost:5173`.

To run the autonomous traders, initialize their sample accounts once, then start the trading floor in a third terminal. This requires the AI credentials described in `.env.example`:

```powershell
uv run python -m backend.reset
uv run python -m backend.trading_floor
```

`backend.reset` resets the sample accounts to their initial balances and strategies. Running it again overwrites those accounts' local portfolio data. Agent cycles run on the interval set by `RUN_EVERY_N_MINUTES`; stop the process with Ctrl+C.

## Environment configuration

| Variable | Required when | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | Running default AI trader agents | OpenAI model access through the Agents SDK |
| `MASSIVE_API_KEY` | Requesting provider quotes | Enables Massive quote and market-hours requests; simulated prices remain the fallback |
| `TAVILY_API_KEY` | Using web search | Enables Tavily research search |
| `DEEPSEEK_API_KEY`, `GOOGLE_API_KEY`, `GROK_API_KEY` | `USE_MANY_MODELS=true` | Credentials for the configured alternative model providers |
| `OPENROUTER_API_KEY` | Selecting an OpenRouter model | OpenRouter-compatible model access |
| `PUSHOVER_USER`, `PUSHOVER_TOKEN` | Using push notifications | Enables Pushover; both values are needed |
| `RUN_EVERY_N_MINUTES` | Optional | Agent cycle interval; defaults to 60 minutes |
| `RUN_EVEN_WHEN_MARKET_IS_CLOSED` | Optional | Allows cycles outside reported market hours; defaults to `false` |
| `USE_MANY_MODELS` | Optional | Assigns provider-specific models; defaults to `false` |
| `AGENT_MAX_TURNS` | Optional | Maximum agent turns per cycle; defaults to 30 |
| `TRADER_SIMULATOR_DATA_DIR` | Optional | Absolute path for SQLite and persistent agent data; defaults to project `data/` |
| `LOG_LEVEL` | Optional | Trading-floor log level; defaults to `INFO` |

Copy `.env.example` to `.env` and replace placeholders locally. Never commit `.env`, API keys, or database files.

## API

All routes are prefixed with `/api` and documented in Swagger at `/docs`.

| Method and path | Purpose |
|---|---|
| `GET /api/health` | API and SQLite health |
| `GET /api/market` | Configured and active quote provider, fallback state, and market hours |
| `GET /api/traders` | Trader roster, saved account presence, and agent status |
| `GET /api/portfolio` | Aggregate portfolio value, cash, P&L, returns, and active agent count |
| `GET /api/portfolio/performance` | Saved portfolio history by trader |
| `GET /api/traders/{name}` | Trader account, holdings, transactions, and saved history |
| `GET /api/traders/{name}/holdings` | Positions, cost basis, quote, and unrealized P&L |
| `GET /api/traders/{name}/transactions` | Confirmed simulated trades |
| `GET /api/traders/{name}/performance` | Saved valuation history for one trader |
| `GET /api/traders/{name}/logs` | Trader activity and trace logs |
| `GET /api/activity` | Recent activity for the configured roster |
| `GET /api/agents/status` | Current in-process agent states |

Missing trader accounts return `404`; invalid request parameters return `422`. Valuation may return `503` if neither live nor simulated quote data can be obtained.

## Example workflow

1. Copy `.env.example` to `.env` and add an OpenAI key if you want autonomous AI cycles.
2. Start the API and dashboard, then check `/api/health` and the market status shown in the dashboard.
3. Run `uv run python -m backend.reset` once to create the four sample portfolios.
4. Start `uv run python -m backend.trading_floor` to let each trader research and manage its simulated account.
5. Review confirmed transactions, saved portfolio history, and agent activity in the dashboard or API.

Portfolio values and transactions persist in the local SQLite database between runs. Agent runtime status resets when the trading-floor process stops.

## Limitations

- This is a simulation and does not place real orders or connect to a brokerage.
- OpenAI, Massive, Tavily, and Pushover features depend on their provider credentials, network access, and provider availability.
- The Massive adapter targets its stock data API. Direct NSE/BSE market data is not implemented; India-focused ETF and ADR symbols should be checked with the selected provider.
- Simulated prices are deterministic generated quotes, not historical prices or forecasts.
- Agent status is in memory and resets when the trading-floor process restarts. Account records, logs, and snapshots persist in SQLite.
- The API has no authentication or multi-user isolation and is intended for local development and demonstration.

## Possible next steps

Possible extensions include a verified NSE/BSE quote provider with INR-denominated accounts, API authentication for multi-user use, and additional benchmark sources backed by documented historical data. These are not part of the current implementation.

## Screenshots

Screenshots can be added here after capturing the dashboard, for example under `docs/images/`.

## GitHub repository metadata

- **Repository name:** `autonomous-trading-simulator`
- **Description:** An autonomous AI-powered trading simulation platform featuring multi-agent trading strategies, OpenAI Agents SDK, MCP tool integrations, FastAPI, SQLite persistence, and a real-time TypeScript dashboard.
- **Tagline:** Research thoughtfully. Trade virtually. Learn from every cycle.
- **Topics:** `ai-agents`, `algorithmic-trading`, `trading-simulator`, `openai-agents-sdk`, `model-context-protocol`, `mcp`, `fastapi`, `sqlite`, `typescript`, `vite`, `financial-education`
=======

>>>>>>> 34b344480223c2b975fed70f74eef75b3f74bdb0
