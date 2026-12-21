"""Web search service for the WideSearch `search_global` tool.

The search is a model-run web search through an OpenAI-compatible gateway (the
Responses API with the `web_search` tool), not a raw search engine. The service
holds the gateway key, so that the agent never gets it: the agent's tool calls
this service, which answers only search requests.

    POST /search   {"query": "...", "count": 10}
    Authorization: Bearer <SEARCH_SERVICE_TOKEN>
    -> {"sources": [{"title": "...", "url": "..."}, ...]}

The sources are those of the `web_search_call` items of the reply
(`include: ["web_search_call.action.sources"]`), in order, without duplicates.

Environment: OPENAI_API_KEY and OPENAI_BASE_URL (the gateway), SEARCH_SERVICE_TOKEN
(the token that callers send), SEARCH_MODEL (default gpt-5.4-mini), PORT
(default 8080), SEARCH_LOG (default search_log.jsonl: one line per search with
the query, the number of sources, the attempts and the token usage).

Standard library only:  python3 service.py
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = os.environ.get("SEARCH_MODEL", "gpt-5.4-mini")
BASE_URL = os.environ.get("OPENAI_BASE_URL", "").rstrip("/")
PORT = int(os.environ.get("PORT", "8080"))
LOG_PATH = os.environ.get("SEARCH_LOG", "search_log.jsonl")
MAX_ATTEMPTS = 6
REQUEST_TIMEOUT_SEC = 90
DEADLINE_SEC = 110
MAX_QUERY_CHARS = 2000

_log_lock = threading.Lock()


def _log(record: dict) -> None:
    with _log_lock:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def gateway_search(query: str) -> tuple[list[dict], dict]:
    body = {
        "model": MODEL,
        "input": query,
        "tools": [{"type": "web_search"}],
        "include": ["web_search_call.action.sources"],
    }
    start = time.time()
    errors = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = urllib.request.Request(
            f"{BASE_URL}/responses",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SEC) as resp:
                reply = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            errors.append(e.code)
            # 401 "Token not provided" is a transient gateway error.
            retry = e.code in (401, 408, 409, 429) or e.code >= 500
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            errors.append(type(e).__name__)
            retry = True
        if not retry or attempt == MAX_ATTEMPTS or time.time() - start > DEADLINE_SEC:
            raise RuntimeError(f"web search failed after {attempt} attempts: {errors}")
        time.sleep(min(2 * attempt, 8))

    sources, seen = [], set()
    for item in reply.get("output") or []:
        if item.get("type") != "web_search_call":
            continue
        for source in (item.get("action") or {}).get("sources") or []:
            url = source.get("url")
            if not url or url in seen:
                continue
            seen.add(url)
            sources.append({"title": source.get("title") or "", "url": url})
    meta = {
        "attempts": len(errors) + 1,
        "errors": errors,
        "usage": reply.get("usage"),
        "model": reply.get("model"),
        "seconds": round(time.time() - start, 2),
    }
    return sources, meta


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        self._send(404, {"error": "only POST /search"})

    def do_POST(self):  # noqa: N802
        if self.path.rstrip("/") != "/search":
            return self._send(404, {"error": "only POST /search"})
        token = os.environ.get("SEARCH_SERVICE_TOKEN", "")
        if not token or self.headers.get("Authorization", "") != f"Bearer {token}":
            return self._send(401, {"error": "unauthorized"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            request = json.loads(self.rfile.read(length) or b"{}")
            query = str(request.get("query", ""))[:MAX_QUERY_CHARS]
            count = int(request.get("count", 10))
        except Exception:
            return self._send(400, {"error": "bad request"})
        if not query.strip():
            return self._send(400, {"error": "empty query"})
        try:
            sources, meta = gateway_search(query)
        except Exception as e:
            _log({"time": time.time(), "query": query, "error": str(e)})
            return self._send(502, {"error": str(e)})
        _log({"time": time.time(), "query": query, "n_sources": len(sources), **meta})
        self._send(200, {"sources": sources[: max(count, 0)]})

    def log_message(self, format, *args):  # quiet access log
        return


def main() -> None:
    if not os.environ.get("OPENAI_API_KEY") or not BASE_URL:
        raise SystemExit("OPENAI_API_KEY and OPENAI_BASE_URL must be set")
    if not os.environ.get("SEARCH_SERVICE_TOKEN"):
        raise SystemExit("SEARCH_SERVICE_TOKEN must be set")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
