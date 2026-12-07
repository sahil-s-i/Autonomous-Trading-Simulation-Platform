import os

from mcp.server.fastmcp import FastMCP

from .accounts import Account

mcp = FastMCP("accounts_server")


def _account_for(name: str) -> Account:
    """Resolve an account while enforcing per-agent identity when configured."""
    requested = name.strip().lower()
    allowed = os.getenv("TRADER_ACCOUNT_NAME", "").strip().lower()
    if allowed and requested != allowed:
        raise ValueError("This MCP session can access only its assigned trader account.")
    account = Account.get(requested)
    assert account is not None
    return account


@mcp.tool()
async def get_balance(name: str) -> float:
    """Get the cash balance of the given account name.

    Args:
        name: The name of the account holder
    """
    account = _account_for(name)
    return account.balance


@mcp.tool()
async def get_holdings(name: str) -> dict[str, int]:
    """Get the holdings of the given account name.

    Args:
        name: The name of the account holder
    """
    account = _account_for(name)
    return account.get_holdings()


@mcp.tool()
async def buy_shares(name: str, symbol: str, quantity: int, rationale: str) -> str:
    """Simulate a share purchase after validating quantity, cash, and price.

    Args:
        name: The name of the account holder
        symbol: The symbol of the stock
        quantity: The quantity of shares to buy
        rationale: The rationale for the purchase and fit with the account's strategy
    """
    account = _account_for(name)
    return account.buy_shares(symbol, quantity, rationale)


@mcp.tool()
async def sell_shares(name: str, symbol: str, quantity: int, rationale: str) -> str:
    """Simulate a share sale after validating the held position.

    Args:
        name: The name of the account holder
        symbol: The symbol of the stock
        quantity: The quantity of shares to sell
        rationale: The rationale for the sale and fit with the account's strategy
    """
    account = _account_for(name)
    return account.sell_shares(symbol, quantity, rationale)


@mcp.tool()
async def change_strategy(name: str, strategy: str) -> str:
    """At your discretion, if you choose to, call this to change your investment strategy for the future.

    Args:
        name: The name of the account holder
        strategy: The new strategy for the account
    """
    account = _account_for(name)
    return account.change_strategy(strategy)


@mcp.resource("accounts://accounts_server/{name}")
async def read_account_resource(name: str) -> str:
    """Read the account snapshot resource without appending performance history."""
    account = _account_for(name)
    return account.report()


@mcp.resource("accounts://strategy/{name}")
async def read_strategy_resource(name: str) -> str:
    """Read the strategy currently stored for the requested trader."""
    account = _account_for(name)
    return account.get_strategy()


if __name__ == "__main__":
    mcp.run(transport="stdio")
