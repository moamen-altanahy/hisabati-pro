"""Server-side response times, so the p95 on the status page is measured where the work happens.

The load test measures from a client outside the deployment: it includes the network, and it only
exists inside a CI run. This records every /api request the app itself serves, keeps the last few
hundred in a ring buffer, and publishes p50 and p95 from them at /api/status. A stranger can fetch
that number; nobody has to trust a CI log to see it.

The window is per instance: on a serverless plan each instance keeps its own samples and starts
empty, which is why the status page says how many requests the number is based on.
"""
from __future__ import annotations

import threading
import time
from collections import deque

WINDOW = 500
_samples: deque = deque(maxlen=WINDOW)
_first: dict = {}
_lock = threading.Lock()


def record(path: str, ms: float, status: int | None = None) -> None:
    """Keep the sample, except the very first one: it opens the pooled database connection.

    A fresh instance answers its first /api request only after opening the connection, and that setup
    shows up in the timing as a second or two of latency no later request pays. Counting it in the p50
    and p95 would make the app's own number look like the load test's worst case. So the first request
    is recorded on its own and reported separately, and the percentiles are over the requests after it.
    """
    with _lock:
        if not _samples and "ms" not in _first:
            _first.update({"ms": round(float(ms), 1), "path": path, "at": time.time()})
            return
        _samples.append((time.time(), path, float(ms), status))


def reset() -> None:
    with _lock:
        _samples.clear()
        _first.clear()


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = int(round((pct / 100.0) * (len(ordered) - 1)))
    return round(ordered[max(0, min(len(ordered) - 1, index))], 1)


def report() -> dict:
    """What the status page shows: how many requests, and the p50/p95 over them."""
    with _lock:
        items = list(_samples)
        first = dict(_first)
    timings = [item[2] for item in items]
    return {
        "requests": len(items),
        "firstRequestMs": first.get("ms"),
        "firstRequestPath": first.get("path"),
        "window": WINDOW,
        "p50Ms": _percentile(timings, 50),
        "p95Ms": _percentile(timings, 95),
        "maxMs": round(max(timings), 1) if timings else None,
        "errors": sum(1 for item in items if (item[3] or 200) >= 500),
        "measuredBy": "the app itself, per instance",
    }


class TimingMiddleware:
    """ASGI middleware: time every /api request the app answers and keep the sample."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not str(scope.get("path", "")).startswith("/api"):
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        holder: dict = {}

        async def send_wrapper(message):
            if message.get("type") == "http.response.start":
                holder["status"] = message.get("status")
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            record(scope.get("path", ""), (time.perf_counter() - started) * 1000.0, holder.get("status"))
