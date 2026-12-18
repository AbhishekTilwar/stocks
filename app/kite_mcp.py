from __future__ import annotations

import json
import logging
from typing import Any

import httpx

LOGGER = logging.getLogger("stock_analysis_mcp.kite_mcp")


class KiteMcpError(RuntimeError):
    """Raised when the Kite MCP server cannot return live prices."""


def _parse_mcp_payload(response: httpx.Response) -> dict[str, Any]:
    content_type = response.headers.get("content-type", "")
    if "text/event-stream" in content_type:
        last_data: dict[str, Any] | None = None
        for line in response.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if not raw:
                    continue
                try:
                    last_data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
        if last_data is not None:
            return last_data
        raise KiteMcpError("Empty SSE response from Kite MCP server")
    return response.json()


def _extract_prices_from_tool_result(result: Any) -> dict[str, float]:
    """Extract {instrument: last_price} from a Kite MCP get_ltp/get_quotes result."""
    prices: dict[str, float] = {}

    def walk(node: Any) -> None:
        if isinstance(node, str):
            try:
                walk(json.loads(node))
            except json.JSONDecodeError:
                return
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if "content" in node and isinstance(node["content"], list):
                for block in node["content"]:
                    if isinstance(block, dict) and "text" in block:
                        walk(block["text"])
            if "structuredContent" in node:
                walk(node["structuredContent"])
            for key, value in node.items():
                if isinstance(value, dict):
                    price = value.get("last_price")
                    if price is None and isinstance(value.get("ohlc"), dict):
                        price = value["ohlc"].get("close")
                    if isinstance(price, (int, float)) and price > 0:
                        prices[key.upper()] = float(price)
                    else:
                        walk(value)

    walk(result)
    return prices


class KiteMcpClient:
    def __init__(self, url: str, token: str, timeout: float = 20.0) -> None:
        self.url = url.rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def _headers(self, session_id: str | None = None) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if session_id:
            headers["mcp-session-id"] = session_id
        return headers

    async def fetch_ltp(self, instruments: list[str]) -> dict[str, float]:
        if not instruments:
            return {}
        if not self.token:
            raise KiteMcpError(
                "KITE_MCP_TOKEN is not configured on the backend. "
                "Set KITE_MCP_TOKEN in your Render environment variables to fetch live prices from Kite MCP."
            )

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            init_resp = await client.post(
                self.url,
                headers=self._headers(),
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {
                            "name": "stock-analysis-mcp",
                            "version": "1.0.0",
                        },
                    },
                },
            )
            if init_resp.status_code == 401:
                raise KiteMcpError(
                    "Kite MCP rejected the bearer token (401 Unauthorized). "
                    "Please refresh KITE_MCP_TOKEN."
                )
            init_resp.raise_for_status()
            session_id = init_resp.headers.get("mcp-session-id")

            # Send initialized notification (best-effort)
            try:
                await client.post(
                    self.url,
                    headers=self._headers(session_id),
                    json={
                        "jsonrpc": "2.0",
                        "method": "notifications/initialized",
                    },
                )
            except httpx.HTTPError:
                pass

            last_error: str | None = None
            for tool_name in ("get_ltp", "get_quotes"):
                resp = await client.post(
                    self.url,
                    headers=self._headers(session_id),
                    json={
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {
                            "name": tool_name,
                            "arguments": {"instruments": instruments},
                        },
                    },
                )
                if resp.status_code == 401:
                    raise KiteMcpError(
                        "Kite MCP session unauthorized (401). Please refresh KITE_MCP_TOKEN."
                    )
                resp.raise_for_status()
                payload = _parse_mcp_payload(resp)
                if "error" in payload:
                    last_error = payload["error"].get("message", str(payload["error"]))
                    LOGGER.warning("Kite MCP %s error: %s", tool_name, last_error)
                    continue
                prices = _extract_prices_from_tool_result(payload.get("result"))
                if prices:
                    return prices

            raise KiteMcpError(
                last_error or "Kite MCP did not return price data for the requested instruments."
            )
