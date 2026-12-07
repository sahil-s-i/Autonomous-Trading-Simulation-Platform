"""Read-only HTTP API for the autonomous trading simulation dashboard."""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime

from fastapi import APIRouter, FastAPI, HTTPException, Query
from pydantic import BaseModel

from . import market
from .accounts import INITIAL_BALANCE, Account
from .database import check_database, list_accounts, read_log
from .runtime import get_agent_status
from .trading_floor import lastnames, names, short_model_names

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
LOG_COLORS = {
    "trace": "#87CEEB",
    "agent": "#00dddd",
    "function": "#00dd00",
    "generation": "#dddd00",
    "response": "#aa00dd",
    "account": "#dd0000",
    "error": "#ef5350",
}
ROSTER = [
    {"name": name, "lastname": lastname, "model_name": model_name}
    for name, lastname, model_name in zip(names, lastnames, short_model_names, strict=True)
]
ROSTER_BY_NAME = {trader["name"].lower(): trader for trader in ROSTER}


class TraderInfo(BaseModel):
    """A configured trader and whether its account has begun persisting data."""

    name: str
    lastname: str
    model_name: str
    account_exists: bool
    status: str


class HoldingResponse(BaseModel):
    symbol: str
    quantity: int
    price: float
    market_value: float
    average_cost: float | None
    cost_basis: float | None
    unrealized_pnl: float | None


class TransactionResponse(BaseModel):
    trader: str
    symbol: str
    side: str
    quantity: int
    price: float
    timestamp: str
    rationale: str
    status: str = "simulated_executed"


class TimePoint(BaseModel):
    datetime: str
    value: float


class TraderDetail(TraderInfo):
    balance: float
    strategy: str
    portfolio_value: float
    pnl: float
    return_pct: float
    holdings_count: int
    holdings: list[HoldingResponse]
    transactions: list[TransactionResponse]
    time_series: list[TimePoint]


class PortfolioSummary(BaseModel):
    trader_count: int
    accounts_with_data: int
    active_agents: int
    total_portfolio_value: float | None
    available_cash: float | None
    total_pnl: float | None
    total_return_pct: float | None
    data_source: str | None


class PerformanceSeries(BaseModel):
    trader: str
    points: list[TimePoint]


class ActivityResponse(BaseModel):
    trader: str
    datetime: str
    type: str
    message: str
    color: str


class MarketResponse(BaseModel):
    configured_provider: str
    active_provider: str | None
    fallback_reason: str | None
    is_market_open: bool | None
    execution_mode: str = "simulated_only"


class AgentStatusResponse(BaseModel):
    name: str
    status: str
    detail: str | None = None
    last_started_at: str | None = None
    last_completed_at: str | None = None
    last_error: str | None = None


class HealthResponse(BaseModel):
    status: str
    database: str
    timestamp: str


class ErrorResponse(BaseModel):
    detail: str


def _require_trader(name: str) -> dict[str, str]:
    """Return a configured roster entry or raise a consistent 404."""
    trader = ROSTER_BY_NAME.get(name.strip().lower())
    if trader is None:
        raise HTTPException(status_code=404, detail=f"Unknown trader '{name}'.")
    return trader


def _load_account(name: str) -> Account:
    """Load a persisted account without creating one from a read request."""
    try:
        account = Account.get(name, create=False)
    except Exception as exc:
        logger.exception("Could not read account for %s", name)
        raise HTTPException(status_code=500, detail="Account data could not be read.") from exc
    if account is None:
        raise HTTPException(status_code=404, detail=f"No persisted account exists for {name} yet.")
    return account


def _load_account_if_present(name: str) -> Account | None:
    """Load an optional record and translate malformed database data to HTTP 500."""
    try:
        return Account.get(name, create=False)
    except Exception as exc:
        logger.exception("Could not read optional account data for %s", name)
        raise HTTPException(status_code=500, detail="Account data could not be read.") from exc


def _holdings(account: Account) -> list[HoldingResponse]:
    """Create marked-to-market holdings with remaining-share average cost."""
    output: list[HoldingResponse] = []
    costs: dict[str, tuple[int, float]] = {}
    for transaction in account.transactions:
        held, average = costs.get(transaction.symbol, (0, 0.0))
        if transaction.quantity > 0:
            new_held = held + transaction.quantity
            average = ((average * held) + (transaction.price * transaction.quantity)) / new_held
            held = new_held
        elif transaction.quantity < 0:
            held = max(0, held + transaction.quantity)
            if held == 0:
                average = 0.0
        costs[transaction.symbol] = (held, average)

    for symbol, quantity in account.holdings.items():
        try:
            price = float(market.get_share_price(symbol))
        except Exception as exc:
            logger.exception("Quote unavailable for holding %s", symbol)
            raise HTTPException(
                status_code=503, detail=f"Could not retrieve a valid quote for {symbol}."
            ) from exc
        if not math.isfinite(price) or price <= 0:
            raise HTTPException(
                status_code=503, detail=f"Market provider returned an invalid quote for {symbol}."
            )
        shares_with_cost, average = costs.get(symbol, (0, 0.0))
        market_value = price * quantity
        has_cost_basis = shares_with_cost == quantity and shares_with_cost > 0
        average_cost = average if has_cost_basis else None
        cost_basis = average * quantity if has_cost_basis else None
        output.append(
            HoldingResponse(
                symbol=symbol,
                quantity=quantity,
                price=price,
                market_value=market_value,
                average_cost=average_cost,
                cost_basis=cost_basis,
                unrealized_pnl=market_value - cost_basis if cost_basis is not None else None,
            )
        )
    return output


def _detail(roster: dict[str, str], account: Account) -> TraderDetail:
    """Join configured trader, persisted account, quote, and status data."""
    holding_rows = _holdings(account)
    portfolio_value = account.balance + sum(item.market_value for item in holding_rows)
    pnl = account.calculate_profit_loss(portfolio_value)
    invested_basis = INITIAL_BALANCE + account.external_flows
    status_rows = get_agent_status(roster["name"])
    status = status_rows[0]["status"] if status_rows else "not_started"
    transactions = [
        TransactionResponse(
            trader=roster["name"],
            symbol=transaction.symbol,
            side="buy" if transaction.quantity > 0 else "sell",
            quantity=abs(transaction.quantity),
            price=transaction.price,
            timestamp=transaction.timestamp,
            rationale=transaction.rationale,
        )
        for transaction in account.transactions
    ]
    return TraderDetail(
        **roster,
        account_exists=True,
        status=status,
        balance=account.balance,
        strategy=account.strategy,
        portfolio_value=portfolio_value,
        pnl=pnl,
        return_pct=(pnl / invested_basis * 100) if invested_basis > 0 else 0.0,
        holdings_count=len(holding_rows),
        holdings=holding_rows,
        transactions=transactions,
        time_series=[
            TimePoint(datetime=stamp, value=value) for stamp, value in account.portfolio_value_time_series
        ],
    )


@router.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    """Report API liveness and whether the configured SQLite database is queryable."""
    database_ok = check_database()
    return HealthResponse(
        status="ok" if database_ok else "degraded",
        database="available" if database_ok else "unavailable",
        timestamp=datetime.now(UTC).isoformat(timespec="seconds"),
    )


@router.get(
    "/market",
    response_model=MarketResponse,
    tags=["Market"],
    responses={503: {"model": ErrorResponse, "description": "Market status unavailable"}},
)
def market_status() -> MarketResponse:
    """Report configured and recently observed quote providers separately."""
    try:
        return MarketResponse(**market.get_market_status())
    except Exception as exc:
        logger.exception("Market status request failed")
        raise HTTPException(status_code=503, detail="Market status is currently unavailable.") from exc


@router.get("/traders", response_model=list[TraderInfo], tags=["Traders"])
def get_traders() -> list[TraderInfo]:
    """List all configured traders without creating any accounts."""
    accounts = set(list_accounts())
    statuses = {row["name"].lower(): row["status"] for row in get_agent_status()}
    return [
        TraderInfo(
            **trader,
            account_exists=trader["name"].lower() in accounts,
            status=statuses.get(trader["name"].lower(), "not_started"),
        )
        for trader in ROSTER
    ]


@router.get("/portfolio", response_model=PortfolioSummary, tags=["Portfolio"])
def portfolio_overview() -> PortfolioSummary:
    """Summarize persisted accounts only; no accounts are fabricated on read."""
    accounts: list[tuple[str, Account]] = []
    for trader in ROSTER:
        account = _load_account_if_present(trader["name"])
        if account is not None:
            accounts.append((trader["name"], account))
    total_value = 0.0
    total_cash = 0.0
    total_pnl = 0.0
    total_basis = 0.0
    for _, account in accounts:
        rows = _holdings(account)
        value = account.balance + sum(item.market_value for item in rows)
        total_value += value
        total_cash += account.balance
        total_pnl += account.calculate_profit_loss(value)
        total_basis += INITIAL_BALANCE + account.external_flows
    running = sum(row["status"] == "running" for row in get_agent_status())
    source = market.get_quote_provider_status().get("active_provider")
    return PortfolioSummary(
        trader_count=len(ROSTER),
        accounts_with_data=len(accounts),
        active_agents=running,
        total_portfolio_value=total_value if accounts else None,
        available_cash=total_cash if accounts else None,
        total_pnl=total_pnl if accounts else None,
        total_return_pct=(total_pnl / total_basis * 100) if total_basis > 0 else None,
        data_source=source,
    )


@router.get("/portfolio/performance", response_model=list[PerformanceSeries], tags=["Portfolio"])
def portfolio_performance() -> list[PerformanceSeries]:
    """Return stored valuation points per account without adding polling points."""
    series = []
    for trader in ROSTER:
        account = _load_account_if_present(trader["name"])
        if account is not None:
            series.append(
                PerformanceSeries(
                    trader=trader["name"],
                    points=[
                        TimePoint(datetime=stamp, value=value)
                        for stamp, value in account.portfolio_value_time_series
                    ],
                )
            )
    return series


@router.get(
    "/traders/{name}",
    response_model=TraderDetail,
    tags=["Traders"],
    responses={404: {"model": ErrorResponse}, 500: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def get_trader(name: str) -> TraderDetail:
    """Return a trader's current, market-valued portfolio and stored history."""
    roster = _require_trader(name)
    return _detail(roster, _load_account(roster["name"]))


@router.get(
    "/traders/{name}/holdings",
    response_model=list[HoldingResponse],
    tags=["Portfolio"],
    responses={404: {"model": ErrorResponse}, 500: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def get_holdings(name: str) -> list[HoldingResponse]:
    """Return current positions and market values for one persisted account."""
    roster = _require_trader(name)
    return _holdings(_load_account(roster["name"]))


@router.get(
    "/traders/{name}/transactions",
    response_model=list[TransactionResponse],
    tags=["Trading"],
    responses={404: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
)
def get_transactions(name: str) -> list[TransactionResponse]:
    """Return confirmed simulated executions for one trader."""
    roster = _require_trader(name)
    account = _load_account(roster["name"])
    return [
        TransactionResponse(
            trader=roster["name"],
            symbol=item.symbol,
            side="buy" if item.quantity > 0 else "sell",
            quantity=abs(item.quantity),
            price=item.price,
            timestamp=item.timestamp,
            rationale=item.rationale,
        )
        for item in account.transactions
    ]


@router.get(
    "/traders/{name}/performance",
    response_model=PerformanceSeries,
    tags=["Portfolio"],
    responses={404: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
)
def get_trader_performance(name: str) -> PerformanceSeries:
    """Return actual saved portfolio snapshots for a trader."""
    roster = _require_trader(name)
    account = _load_account(roster["name"])
    return PerformanceSeries(
        trader=roster["name"],
        points=[
            TimePoint(datetime=stamp, value=value) for stamp, value in account.portfolio_value_time_series
        ],
    )


@router.get("/activity", response_model=list[ActivityResponse], tags=["Activity"])
def get_activity(last_n: int = Query(default=50, ge=1, le=500)) -> list[ActivityResponse]:
    """Return recent persisted agent, account, and failure activity."""
    events: list[ActivityResponse] = []
    for trader in ROSTER:
        events.extend(
            ActivityResponse(
                trader=trader["name"],
                datetime=stamp,
                type=kind,
                message=message,
                color=LOG_COLORS.get(kind, "#87CEEB"),
            )
            for stamp, kind, message in read_log(trader["name"], last_n)
        )
    events.sort(key=lambda item: item.datetime)
    return events[-last_n:]


@router.get("/traders/{name}/logs", response_model=list[ActivityResponse], tags=["Activity"])
def get_trader_logs(name: str, last_n: int = Query(default=50, ge=1, le=500)) -> list[ActivityResponse]:
    """Return chronological activity rows for a configured trader."""
    roster = _require_trader(name)
    return [
        ActivityResponse(
            trader=roster["name"],
            datetime=stamp,
            type=kind,
            message=message,
            color=LOG_COLORS.get(kind, "#87CEEB"),
        )
        for stamp, kind, message in read_log(roster["name"], last_n)
    ]


@router.get("/agents/status", response_model=list[AgentStatusResponse], tags=["Agents"])
def agents_status() -> list[AgentStatusResponse]:
    """Return in-process lifecycle state, distinguishing agents never started."""
    observed = {row["name"].lower(): row for row in get_agent_status()}
    return [
        AgentStatusResponse(
            **observed.get(trader["name"].lower(), {"name": trader["name"], "status": "not_started"})
        )
        for trader in ROSTER
    ]


app = FastAPI(
    title="Autonomous Trading Simulation API",
    description=(
        "Read-only portfolio and agent observability API for an educational simulation. "
        "All account executions are simulated and are never sent to a brokerage."
    ),
    version="1.0.0",
    contact={"name": "Autonomous Trading Simulator maintainers"},
)
app.include_router(router)
