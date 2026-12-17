import argparse
import json
import os
import urllib.request


def request(url: str, api_key: str, payload: dict | None = None) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers.update(
            {
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "X-API-Key": api_key,
            }
        )
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as response:
        return response.status, json.loads(response.read())


parser = argparse.ArgumentParser()
parser.add_argument("base_url", help="Render base URL, without /mcp")
args = parser.parse_args()
api_key = os.environ.get("MCP_API_KEY")
if not api_key:
    parser.error("Set MCP_API_KEY in the environment")

health_status, health = request(f"{args.base_url.rstrip('/')}/health", api_key)
initialize_status, initialize = request(
    f"{args.base_url.rstrip('/')}/mcp",
    api_key,
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "deployment-verifier", "version": "1"},
        },
    },
)
print(
    json.dumps(
        {
            "health_status": health_status,
            "health": health,
            "initialize_status": initialize_status,
            "server": initialize.get("result", {}).get("serverInfo"),
        }
    )
)
