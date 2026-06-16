"""
Per-IP and per-key rate limiting using a sliding window approach.
"""

import time
import hashlib
import threading
from collections import defaultdict
from typing import Dict, Tuple

from freebuff_gateway.config import config as cfg


class SlidingWindowRateLimiter:
    """
    Sliding window rate limiter with per-IP and per-key buckets.

    Uses a simple timestamp list approach for each key.
    """

    def __init__(self):
        self._buckets: Dict[str, list] = defaultdict(list)
        self._lock = threading.Lock()
        self._cleanup_interval = 300  # Clean up old entries every 5 minutes
        self._last_cleanup = time.time()

    def _cleanup(self):
        """Remove expired entries to prevent memory bloat."""
        now = time.time()
        if now - self._last_cleanup < self._cleanup_interval:
            return
        self._last_cleanup = now
        cutoff = now - 60  # 1 minute window
        with self._lock:
            expired_keys = []
            for key, timestamps in self._buckets.items():
                # Keep only timestamps within the window
                self._buckets[key] = [t for t in timestamps if t > cutoff]
                if not self._buckets[key]:
                    expired_keys.append(key)
            for key in expired_keys:
                del self._buckets[key]

    def _check(self, key: str, max_requests: int, window_seconds: int = 60) -> Tuple[bool, int]:
        """
        Check if a request is allowed for the given key.

        Returns:
            (allowed: bool, current_count: int)
        """
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            # Prune old timestamps
            timestamps = self._buckets[key]
            self._buckets[key] = [t for t in timestamps if t > cutoff]
            count = len(self._buckets[key])

            if count >= max_requests:
                return False, count

            # Add current timestamp
            self._buckets[key].append(now)
            return True, count + 1

    def check_ip(self, ip_address: str) -> Tuple[bool, int]:
        """Check rate limit for an IP address."""
        self._cleanup()
        return self._check(f"ip:{ip_address}", cfg.rate_limit_per_ip)

    def check_key(self, api_key: str) -> Tuple[bool, int]:
        """Check rate limit for an API key."""
        self._cleanup()
        key_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16]
        return self._check(f"key:{key_hash}", cfg.rate_limit_per_key)

    def check(self, ip_address: str = "", api_key: str = "") -> Tuple[bool, str]:
        """
        Combined check. Returns (allowed, reason) where reason is empty if allowed.

        Returns:
            (True, "") if allowed
            (False, "rate_limit_exceeded: <detail>") if denied
        """
        if api_key:
            allowed, count = self.check_key(api_key)
            if not allowed:
                return False, f"rate_limit_exceeded: API key limit ({count}/{cfg.rate_limit_per_key} per minute)"

        if ip_address:
            allowed, count = self.check_ip(ip_address)
            if not allowed:
                return False, f"rate_limit_exceeded: IP limit ({count}/{cfg.rate_limit_per_ip} per minute)"

        return True, ""


# Global singleton
rate_limiter = SlidingWindowRateLimiter()
