"""
SQLite-backed usage tracking for FreeBuff Gateway.

Tracks: requests, tokens, provider used, response time, costs avoided.
"""

import sqlite3
import time
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from freebuff_gateway.config import config as cfg

# Cost avoidance estimates (per 1M tokens)
# Based on OpenAI API pricing
COST_PER_1M_INPUT_TOKENS = {
    "gpt-4": 30.00,
    "gpt-4-turbo": 10.00,
    "gpt-3.5-turbo": 1.50,
    "claude-3-opus": 15.00,
    "claude-3-sonnet": 3.00,
    "default": 5.00,
}

COST_PER_1M_OUTPUT_TOKENS = {
    "gpt-4": 60.00,
    "gpt-4-turbo": 30.00,
    "gpt-3.5-turbo": 2.00,
    "claude-3-opus": 75.00,
    "claude-3-sonnet": 15.00,
    "default": 15.00,
}


class UsageDB:
    """Thread-safe SQLite database for usage tracking."""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, db_path: Optional[Path] = None):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, db_path: Optional[Path] = None):
        if self._initialized:
            return
        self._initialized = True
        self.db_path = db_path or cfg.db_path
        self._local = threading.local()
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        """Get thread-local database connection."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._local.conn = sqlite3.connect(str(self.db_path))
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA synchronous=NORMAL")
        return self._local.conn

    def _init_db(self):
        """Create tables if they don't exist."""
        conn = self._get_conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                model TEXT NOT NULL,
                provider TEXT NOT NULL,
                api_key_hash TEXT,
                ip_address TEXT,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                response_time_ms REAL DEFAULT 0,
                streamed INTEGER DEFAULT 0,
                success INTEGER DEFAULT 1,
                error_message TEXT
            );

            CREATE TABLE IF NOT EXISTS daily_stats (
                date TEXT PRIMARY KEY,
                total_requests INTEGER DEFAULT 0,
                total_input_tokens INTEGER DEFAULT 0,
                total_output_tokens INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                cost_avoided REAL DEFAULT 0.0,
                requests_by_provider TEXT DEFAULT '{}'
            );

            CREATE INDEX IF NOT EXISTS idx_requests_timestamp ON requests(timestamp);
            CREATE INDEX IF NOT EXISTS idx_requests_provider ON requests(provider);
        """)
        conn.commit()

    def record_request(
        self,
        model: str,
        provider: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        response_time_ms: float = 0.0,
        streamed: bool = False,
        success: bool = True,
        error_message: str = "",
        api_key_hash: str = "",
        ip_address: str = "",
    ):
        """Record a completed request in the database."""
        total_tokens = input_tokens + output_tokens
        timestamp = time.time()
        try:
            conn = self._get_conn()
            conn.execute(
                """INSERT INTO requests
                   (timestamp, model, provider, api_key_hash, ip_address,
                    input_tokens, output_tokens, total_tokens,
                    response_time_ms, streamed, success, error_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    timestamp,
                    model,
                    provider,
                    api_key_hash[:16] if api_key_hash else "",
                    ip_address,
                    input_tokens,
                    output_tokens,
                    total_tokens,
                    response_time_ms,
                    1 if streamed else 0,
                    1 if success else 0,
                    error_message[:500] if error_message else "",
                ),
            )
            # Update daily stats
            self._update_daily_stats(timestamp, provider, input_tokens, output_tokens)
            conn.commit()
        except sqlite3.Error:
            pass  # Don't let DB errors break the gateway

    def _update_daily_stats(self, timestamp: float, provider: str, input_tokens: int, output_tokens: int):
        """Update the daily aggregation row."""
        date_str = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d")
        conn = self._get_conn()
        total_tokens = input_tokens + output_tokens
        cost = self._estimate_cost(input_tokens, output_tokens)

        conn.execute(
            """INSERT INTO daily_stats (date, total_requests, total_input_tokens,
               total_output_tokens, total_tokens, cost_avoided)
               VALUES (?, 1, ?, ?, ?, ?)
               ON CONFLICT(date) DO UPDATE SET
               total_requests = total_requests + 1,
               total_input_tokens = total_input_tokens + ?,
               total_output_tokens = total_output_tokens + ?,
               total_tokens = total_tokens + ?,
               cost_avoided = cost_avoided + ?""",
            (date_str, input_tokens, output_tokens, total_tokens, cost,
             input_tokens, output_tokens, total_tokens, cost),
        )

    def _estimate_cost(self, input_tokens: int, output_tokens: int, model: str = "default") -> float:
        """Estimate cost that would have been incurred on OpenAI."""
        input_rate = COST_PER_1M_INPUT_TOKENS.get(model, COST_PER_1M_INPUT_TOKENS["default"])
        output_rate = COST_PER_1M_OUTPUT_TOKENS.get(model, COST_PER_1M_OUTPUT_TOKENS["default"])
        return (input_tokens / 1_000_000 * input_rate) + (output_tokens / 1_000_000 * output_rate)

    def get_totals(self) -> dict:
        """Get aggregate usage statistics."""
        conn = self._get_conn()
        try:
            row = conn.execute(
                """SELECT
                   COUNT(*) as total_requests,
                   COALESCE(SUM(input_tokens), 0) as total_input_tokens,
                   COALESCE(SUM(output_tokens), 0) as total_output_tokens,
                   COALESCE(SUM(total_tokens), 0) as total_tokens,
                   COALESCE(AVG(response_time_ms), 0) as avg_response_time,
                   COALESCE(SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END), 0) as successful_requests
                   FROM requests"""
            ).fetchone()
        except sqlite3.OperationalError:
            return {"total_requests": 0, "total_input_tokens": 0, "total_output_tokens": 0,
                    "total_tokens": 0, "avg_response_time": 0, "successful_requests": 0,
                    "cost_avoided": 0.0, "errors": 0}

        cost_row = conn.execute(
            "SELECT COALESCE(SUM(cost_avoided), 0) as cost_avoided FROM daily_stats"
        ).fetchone()

        return {
            "total_requests": row["total_requests"],
            "total_input_tokens": row["total_input_tokens"],
            "total_output_tokens": row["total_output_tokens"],
            "total_tokens": row["total_tokens"],
            "avg_response_time": round(row["avg_response_time"], 1),
            "successful_requests": row["successful_requests"],
            "errors": row["total_requests"] - row["successful_requests"],
            "cost_avoided": round(cost_row["cost_avoided"] if cost_row else 0.0, 4),
        }

    def get_provider_breakdown(self) -> list:
        """Get request count by provider."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                """SELECT provider, COUNT(*) as count,
                   COALESCE(SUM(total_tokens), 0) as tokens
                   FROM requests GROUP BY provider ORDER BY count DESC"""
            ).fetchall()
            return [{"provider": r["provider"], "count": r["count"], "tokens": r["tokens"]} for r in rows]
        except sqlite3.OperationalError:
            return []

    def get_recent_requests(self, limit: int = 20) -> list:
        """Get the most recent requests."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                """SELECT timestamp, model, provider, input_tokens, output_tokens,
                   response_time_ms, success, error_message
                   FROM requests ORDER BY timestamp DESC LIMIT ?""",
                (limit,),
            ).fetchall()
            return [
                {
                    "timestamp": r["timestamp"],
                    "datetime": datetime.fromtimestamp(r["timestamp"]).strftime("%Y-%m-%d %H:%M:%S"),
                    "model": r["model"],
                    "provider": r["provider"],
                    "input_tokens": r["input_tokens"],
                    "output_tokens": r["output_tokens"],
                    "response_time_ms": r["response_time_ms"],
                    "success": bool(r["success"]),
                    "error": r["error_message"] or "",
                }
                for r in rows
            ]
        except sqlite3.OperationalError:
            return []


# Global singleton
db = UsageDB()
