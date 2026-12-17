import argparse
import json
import time
import urllib.error
import urllib.request


def ping(url: str, timeout: float) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "stock-mcp-keepalive"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return response.status, body
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        return 0, str(exc.reason)


parser = argparse.ArgumentParser()
parser.add_argument("--url", required=True, help="Public health endpoint")
parser.add_argument("--interval", type=float, default=5.0)
parser.add_argument("--duration", type=float, default=285.0)
parser.add_argument("--timeout", type=float, default=10.0)
args = parser.parse_args()

started = time.monotonic()
while time.monotonic() - started < args.duration:
    status, body = ping(args.url, args.timeout)
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        parsed = {"response": body[:200]}
    print(
        json.dumps(
            {
                "status": status,
                "response": parsed,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
        ),
        flush=True,
    )
    time.sleep(args.interval)
