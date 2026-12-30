"""Limit how many questions one visitor can ask, so nobody uses up the free Gemini quota.

Counts live in memory. On Vercel each server instance counts separately, so also add
the firewall rate limit rule described in README.md.
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

# People on one campus network can share an address, so keep these generous
LIMITS = [(60, 15), (24 * 60 * 60, 300)]  # (seconds, questions)
MAX_VISITORS = 10_000

_asked: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def check_rate_limit(request: Request) -> None:
    # Vercel sets this header itself, visitors cannot fake it there
    visitor = request.headers.get("x-vercel-forwarded-for") or (request.client.host if request.client else "")
    now = time.time()
    with _lock:
        if len(_asked) > MAX_VISITORS:
            _asked.clear()
        times = _asked[visitor]
        while times and times[0] < now - LIMITS[-1][0]:
            times.popleft()
        for seconds, questions in LIMITS:
            if sum(t > now - seconds for t in times) >= questions:
                raise HTTPException(429, "Too many questions. Please wait and try again.")
        times.append(now)
