"""Guards that stop one visitor, or a flood of them, from tying up the CPU.

All limits can be changed with environment variables; RATE_LIMIT_PER_MINUTE=0 turns the rate limit off.
"""
import os
import threading
import time
from collections import defaultdict, deque

RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))  # /ask requests per visitor
MAX_IN_FLIGHT = int(os.getenv("MAX_IN_FLIGHT", "12"))                  # requests running or waiting for the model
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024
MAX_IMAGE_PIXELS = int(os.getenv("MAX_IMAGE_PIXELS", "20000000"))      # 20 megapixels
MAX_QUESTION_CHARS = int(os.getenv("MAX_QUESTION_CHARS", "300"))


class RateLimiter:
    """Sliding window: at most `per_minute` requests per key in any 60 seconds."""

    def __init__(self, per_minute):
        self.per_minute = per_minute
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key, now=None):
        if self.per_minute <= 0:
            return True
        now = time.monotonic() if now is None else now
        with self.lock:
            if len(self.hits) > 10_000:  # forget visitors with nothing in the window, so memory stays bounded
                for k in [k for k, q in self.hits.items() if not q or now - q[-1] > 60]:
                    del self.hits[k]
            window = self.hits[key]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= self.per_minute:
                return False
            window.append(now)
            return True


rate_limiter = RateLimiter(RATE_LIMIT_PER_MINUTE)
in_flight = threading.BoundedSemaphore(MAX_IN_FLIGHT)


def client_key(request):
    """The visitor's address. Behind a proxy (as on Hugging Face) it arrives in X-Forwarded-For.

    That header can be faked, so this limit is best-effort; MAX_IN_FLIGHT is the
    guard that holds no matter what a client sends.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
