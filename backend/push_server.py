import logging
import os

import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

load_dotenv(override=False)

logger = logging.getLogger(__name__)
pushover_user = os.getenv("PUSHOVER_USER", "").strip()
pushover_token = os.getenv("PUSHOVER_TOKEN", "").strip()
pushover_url = "https://api.pushover.net/1/messages.json"


mcp = FastMCP("push_server")


class PushModelArgs(BaseModel):
    message: str = Field(description="A brief message to push")


@mcp.tool()
def push(args: PushModelArgs):
    """Send a Pushover notification and fail clearly if it was not accepted."""
    if not pushover_user or not pushover_token:
        raise RuntimeError("Push notifications are unavailable; configure PUSHOVER_USER and PUSHOVER_TOKEN.")
    payload = {"user": pushover_user, "token": pushover_token, "message": args.message}
    try:
        response = requests.post(pushover_url, data=payload, timeout=10)
        response.raise_for_status()
        result = response.json()
    except requests.RequestException as exc:
        logger.exception("Pushover request failed")
        raise RuntimeError(f"Push notification request failed: {type(exc).__name__}.") from exc
    if result.get("status") != 1:
        raise RuntimeError(f"Pushover rejected the notification: {result.get('errors', 'unknown error')}.")
    return "Push notification sent successfully."


if __name__ == "__main__":
    mcp.run(transport="stdio")
