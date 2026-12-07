"""Validated portfolio operations backed by transactional SQLite updates."""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .database import atomic_account, read_account, write_log
from .market import get_share_price

INITIAL_BALANCE = 10_000.0
SPREAD = 0.002
SYMBOL_PATTERN = re.compile(r"^[A-Z][A-Z0-9.\-]{0,14}$")
logger = logging.getLogger(__name__)


def _log_success(name: str, message: str) -> None:
    """Log an already committed operation without misreporting its result."""
    try:
        write_log(name, "account", message)
    except Exception:
        logger.exception("Account operation committed but its activity log could not be stored")


class Transaction(BaseModel):
    """A completed simulated trade. Sell quantities are stored as negative."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    quantity: int = Field(strict=True)
    price: float = Field(gt=0, allow_inf_nan=False)
    timestamp: str
    rationale: str = Field(default="", max_length=2_000)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        ticker = value.strip().upper()
        if not SYMBOL_PATTERN.fullmatch(ticker):
            raise ValueError("Transaction symbol is invalid.")
        return ticker

    @field_validator("quantity")
    @classmethod
    def require_nonzero_quantity(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Transaction quantity cannot be zero.")
        return value

    def total(self) -> float:
        """Return signed cash flow for this transaction."""
        return self.quantity * self.price

    def __repr__(self) -> str:
        side = "bought" if self.quantity > 0 else "sold"
        return f"{side} {abs(self.quantity)} shares of {self.symbol} at ${self.price:.2f}."


class Account(BaseModel):
    """A trader's cash, positions, strategy, and persisted performance history."""

    model_config = ConfigDict(extra="ignore")

    name: str
    balance: float = Field(ge=0, allow_inf_nan=False)
    strategy: str = Field(default="", max_length=4_000)
    holdings: dict[str, int] = Field(default_factory=dict)
    transactions: list[Transaction] = Field(default_factory=list)
    portfolio_value_time_series: list[tuple[str, float]] = Field(default_factory=list)
    external_flows: float = Field(default=0.0, allow_inf_nan=False)

    @field_validator("holdings")
    @classmethod
    def validate_holdings(cls, values: dict[str, int]) -> dict[str, int]:
        normalized: dict[str, int] = {}
        for symbol, quantity in values.items():
            ticker = symbol.strip().upper()
            if not SYMBOL_PATTERN.fullmatch(ticker):
                raise ValueError(f"Invalid holding symbol: {symbol!r}.")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
                raise ValueError(f"Holding quantity for {ticker} must be a positive whole number.")
            normalized[ticker] = quantity
        return normalized

    @classmethod
    def _new_fields(cls, name: str) -> dict[str, Any]:
        return {
            "name": name.strip().lower(),
            "balance": INITIAL_BALANCE,
            "strategy": "",
            "holdings": {},
            "transactions": [],
            "portfolio_value_time_series": [],
            "external_flows": 0.0,
        }

    @classmethod
    def get(cls, name: str, *, create: bool = True) -> Account | None:
        """Load an account; create its initial record only when requested."""
        key = name.strip().lower()
        if not key:
            raise ValueError("Account name cannot be empty.")
        fields = read_account(key)
        if fields is None and create:
            with atomic_account(key, initial=cls._new_fields(key)) as current:
                assert current is not None
                fields = current.copy()
        if fields is None:
            return None
        fields.setdefault("external_flows", 0.0)
        return cls(**fields)

    @staticmethod
    def _validate_trade(symbol: str, quantity: int) -> str:
        ticker = symbol.strip().upper()
        if not SYMBOL_PATTERN.fullmatch(ticker):
            raise ValueError(
                "Symbol must be a valid ticker containing 1–15 letters, digits, dots, or hyphens."
            )
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Trade quantity must be a positive whole number.")
        return ticker

    @staticmethod
    def _price(symbol: str) -> float:
        price = float(get_share_price(symbol))
        if not math.isfinite(price) or price <= 0:
            raise ValueError(f"Market data returned an invalid price for {symbol}.")
        return price

    def _apply(self, fields: dict[str, Any]) -> None:
        """Refresh this instance after an atomic database mutation."""
        fields.setdefault("external_flows", 0.0)
        refreshed = type(self)(**fields)
        self.__dict__.update(refreshed.__dict__)

    def reset(self, strategy: str = "") -> None:
        """Reset this account to its initial simulated balance and strategy."""
        fields = self._new_fields(self.name)
        fields["strategy"] = strategy
        with atomic_account(self.name, initial=fields) as stored:
            assert stored is not None
            stored.clear()
            stored.update(fields)
        self._apply(fields)

    def deposit(self, amount: float) -> None:
        """Add external cash and track the flow so return calculations stay valid."""
        amount = self._validate_amount(amount)
        with atomic_account(self.name, initial=self._new_fields(self.name)) as fields:
            assert fields is not None
            account = type(self)(**fields)
            account.balance += amount
            account.external_flows += amount
            fields.clear()
            fields.update(account.model_dump(mode="json"))
        self._apply(fields)
        _log_success(self.name, f"Deposited ${amount:.2f}")

    def withdraw(self, amount: float) -> None:
        """Withdraw available cash without permitting a negative balance."""
        amount = self._validate_amount(amount)
        with atomic_account(self.name, initial=self._new_fields(self.name)) as fields:
            assert fields is not None
            account = type(self)(**fields)
            if amount > account.balance:
                raise ValueError("Insufficient funds for withdrawal.")
            account.balance -= amount
            account.external_flows -= amount
            fields.clear()
            fields.update(account.model_dump(mode="json"))
        self._apply(fields)
        _log_success(self.name, f"Withdrew ${amount:.2f}")

    @staticmethod
    def _validate_amount(amount: float) -> float:
        if isinstance(amount, bool):
            raise ValueError("Amount must be a positive finite number.")
        value = float(amount)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Amount must be a positive finite number.")
        return value

    def buy_shares(self, symbol: str, quantity: int, rationale: str = "") -> str:
        """Execute an atomic simulated purchase, including the configured spread."""
        ticker = self._validate_trade(symbol, quantity)
        price = self._price(ticker)
        with atomic_account(self.name, initial=self._new_fields(self.name)) as fields:
            assert fields is not None
            account = type(self)(**fields)
            execution_price = price * (1 + SPREAD)
            total = execution_price * quantity
            if total > account.balance:
                raise ValueError("Insufficient funds to buy shares.")
            account.holdings[ticker] = account.holdings.get(ticker, 0) + quantity
            account.balance -= total
            account.transactions.append(
                Transaction(
                    symbol=ticker,
                    quantity=quantity,
                    price=execution_price,
                    timestamp=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    rationale=rationale.strip(),
                )
            )
            fields.clear()
            fields.update(account.model_dump(mode="json"))
        self._apply(fields)
        _log_success(
            self.name,
            f"Simulated buy: {quantity} {ticker} at ${execution_price:.2f}. "
            f"Rationale: {rationale.strip()[:300] or 'not provided'}",
        )
        return (
            f"Simulated buy executed: {quantity} {ticker} at ${execution_price:.2f}. "
            "No brokerage order was sent."
        )

    def sell_shares(self, symbol: str, quantity: int, rationale: str = "") -> str:
        """Execute a simulated sale, rejecting quantities above the position."""
        ticker = self._validate_trade(symbol, quantity)
        price = self._price(ticker)
        with atomic_account(self.name, initial=self._new_fields(self.name)) as fields:
            assert fields is not None
            account = type(self)(**fields)
            owned = account.holdings.get(ticker, 0)
            if quantity > owned:
                raise ValueError(f"Cannot sell {quantity} shares of {ticker}; only {owned} are held.")
            execution_price = price * (1 - SPREAD)
            account.holdings[ticker] = owned - quantity
            if account.holdings[ticker] == 0:
                del account.holdings[ticker]
            account.balance += execution_price * quantity
            account.transactions.append(
                Transaction(
                    symbol=ticker,
                    quantity=-quantity,
                    price=execution_price,
                    timestamp=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    rationale=rationale.strip(),
                )
            )
            fields.clear()
            fields.update(account.model_dump(mode="json"))
        self._apply(fields)
        _log_success(
            self.name,
            f"Simulated sell: {quantity} {ticker} at ${execution_price:.2f}. "
            f"Rationale: {rationale.strip()[:300] or 'not provided'}",
        )
        return (
            f"Simulated sell executed: {quantity} {ticker} at ${execution_price:.2f}. "
            "No brokerage order was sent."
        )

    def calculate_portfolio_value(self) -> float:
        """Return cash plus current marked-to-market value of all holdings."""
        return self.balance + sum(
            self._price(symbol) * quantity for symbol, quantity in self.holdings.items()
        )

    def calculate_profit_loss(self, portfolio_value: float | None = None) -> float:
        """Return net profit after adjusting for deposits and withdrawals."""
        value = self.calculate_portfolio_value() if portfolio_value is None else float(portfolio_value)
        if not math.isfinite(value):
            raise ValueError("Portfolio value must be finite.")
        return value - INITIAL_BALANCE - self.external_flows

    def get_holdings(self) -> dict[str, int]:
        """Return a copy of current share quantities by ticker."""
        return self.holdings.copy()

    def get_profit_loss(self) -> float:
        """Return current net profit/loss, including unrealized holdings value."""
        return self.calculate_profit_loss()

    def list_transactions(self) -> list[dict[str, Any]]:
        """Return transaction records in API-safe dictionary form."""
        return [transaction.model_dump(mode="json") for transaction in self.transactions]

    def report(self) -> str:
        """Serialize current account state without changing stored history."""
        value = self.calculate_portfolio_value()
        data = self.model_dump(mode="json")
        data["total_portfolio_value"] = value
        data["total_profit_loss"] = self.calculate_profit_loss(value)
        return json.dumps(data, allow_nan=False)

    def change_strategy(self, strategy: str) -> str:
        """Persist a non-empty strategy update without overwriting other changes."""
        normalized = strategy.strip()
        if not normalized:
            raise ValueError("Strategy cannot be empty.")
        if len(normalized) > 4_000:
            raise ValueError("Strategy must contain 4,000 characters or fewer.")
        with atomic_account(self.name, initial=self._new_fields(self.name)) as fields:
            assert fields is not None
            account = type(self)(**fields)
            account.strategy = normalized
            fields.clear()
            fields.update(account.model_dump(mode="json"))
        self._apply(fields)
        _log_success(self.name, "Changed strategy")
        return "Strategy updated."

    def record_portfolio_snapshot(self) -> None:
        """Append a performance point after an agent cycle, never during API reads."""
        current_fields = read_account(self.name)
        if current_fields is None:
            return
        current_account = type(self)(**current_fields)
        quotes = {symbol: self._price(symbol) for symbol in current_account.holdings}
        recorded = False
        with atomic_account(self.name, initial=self._new_fields(self.name)) as fields:
            assert fields is not None
            account = type(self)(**fields)
            # A concurrent trade may introduce a ticker after quotes were read.
            # Skip this snapshot rather than block a SQLite transaction on I/O.
            if not set(account.holdings).issubset(quotes):
                return
            value = account.balance + sum(
                quotes[symbol] * quantity for symbol, quantity in account.holdings.items()
            )
            account.portfolio_value_time_series.append(
                (datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"), value)
            )
            fields.clear()
            fields.update(account.model_dump(mode="json"))
            recorded = True
        self._apply(fields)
        if not recorded:
            return
