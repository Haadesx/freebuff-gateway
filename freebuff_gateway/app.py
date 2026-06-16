"""
FastAPI application — implements the OpenAI-compatible API gateway.
"""

import json
import time
import logging
from typing import Optional, AsyncGenerator

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from freebuff_gateway.config import config as cfg
from freebuff_gateway.proxy import route_request, record_stream_result, list_models
from freebuff_gateway.rate_limiter import rate_limiter
from freebuff_gateway.dashboard import render_dashboard
from freebuff_gateway.db import db

logger = logging.getLogger("freebuff-gateway")

app = FastAPI(
    title="FreeBuff Gateway",
    description="Free OpenAI-compatible API gateway — route requests to free LLM providers",
    version="0.1.0",
)


def _extract_api_key(request: Request) -> str:
    """Extract API key from Authorization header."""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return auth


def _get_ip_address(request: Request) -> str:
    """Extract client IP address."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _make_openai_error(status_code: int, message: str, error_type: str = "api_error") -> JSONResponse:
    """Create an OpenAI-compatible error response."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "code": status_code,
            }
        },
    )


async def _stream_response(
    stream_generator: AsyncGenerator[bytes, None],
    provider: str,
    model: str,
    api_key_hash: str,
    ip_address: str,
    response_time_ms: float,
) -> AsyncGenerator[bytes, None]:
    """
    Wrap an upstream streaming response, counting tokens on the fly.
    """
    input_tokens = 0
    output_tokens = 0
    first_chunk = True

    try:
        async for chunk in stream_generator:
            if first_chunk:
                first_chunk = False
            yield chunk

            # Count tokens from SSE data lines
            try:
                text = chunk.decode("utf-8", errors="replace")
                for line in text.split("\n"):
                    if line.startswith("data: ") and line != "data: [DONE]":
                        data_str = line[6:]
                        data = json.loads(data_str)
                        usage = data.get("usage", {})
                        if usage:
                            input_tokens = usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0)
                            output_tokens = usage.get("completion_tokens", 0) or usage.get("output_tokens", 0)
                        else:
                            # Count output tokens incrementally from delta content
                            choices = data.get("choices", [])
                            if choices:
                                delta = choices[0].get("delta", {})
                                content = delta.get("content", "")
                                if content:
                                    output_tokens += max(1, len(content) // 4)
            except (json.JSONDecodeError, UnicodeDecodeError):
                pass

        # Record the completed stream
        await record_stream_result(
            provider=provider,
            model=model,
            api_key_hash=api_key_hash,
            ip_address=ip_address,
            response_time_ms=response_time_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    except Exception as e:
        logger.error("Stream error: %s", e)
        yield f"data: {json.dumps({'error': str(e)})}\n\n".encode()
        yield b"data: [DONE]\n\n"


@app.get("/healthz")
async def healthz():
    """Health check endpoint."""
    return {
        "status": "ok",
        "freebuff_configured": cfg.is_freebuff_configured(),
        "openrouter_configured": cfg.is_openrouter_configured(),
        "uptime": time.time(),
    }


@app.get("/v1/models")
async def get_models():
    """List available models (OpenAI-compatible)."""
    models = await list_models()
    return {"object": "list", "data": models}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """
    OpenAI-compatible chat completions endpoint.

    Supports both streaming and non-streaming modes.
    Routes to FreeBuff as primary, with automatic failover.
    """
    # Parse request body
    try:
        body = await request.json()
    except Exception:
        return _make_openai_error(400, "Invalid JSON body", "invalid_request")

    model = body.get("model", "gpt-4")
    messages = body.get("messages", [])
    stream = body.get("stream", False)
    api_key = _extract_api_key(request)
    ip_address = _get_ip_address(request)

    # Validate messages
    if not messages:
        return _make_openai_error(400, "Messages is required", "invalid_request")

    # Rate limiting check
    allowed, reason = rate_limiter.check(ip_address=ip_address, api_key=api_key)
    if not allowed:
        logger.warning("Rate limit exceeded: %s (IP: %s)", reason, ip_address)
        return _make_openai_error(429, reason, "rate_limit_exceeded")

    # Validate the API key (if provided) matches configured token
    if api_key and api_key != cfg.freebuff_token and cfg.is_freebuff_configured():
        # Allow if it matches any configured key
        if api_key != cfg.openrouter_api_key:
            # Still accept unknown keys for flexibility, but log warning
            logger.warning("Unknown API key used: %s...", api_key[:8] if len(api_key) > 8 else api_key)

    # Compute API key hash for tracking
    import hashlib
    api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16] if api_key else ""

    # Route the request
    result = await route_request(
        model=model,
        messages=messages,
        stream=stream,
        api_key_hash=api_key_hash,
        ip_address=ip_address,
        **{k: v for k, v in body.items() if k not in ("model", "messages", "stream")},
    )

    if not result["success"]:
        status_code = 502
        if "not configured" in result.get("error", ""):
            status_code = 503
        logger.error("Request failed: %s", result.get("error", ""))
        return _make_openai_error(status_code, result.get("error", "Upstream provider unavailable"), "provider_error")

    if stream:
        # Return streaming response
        stream_gen = result["stream"]
        return StreamingResponse(
            _stream_response(
                stream_gen,
                provider=result["provider"],
                model=result["model"],
                api_key_hash=api_key_hash,
                ip_address=ip_address,
                response_time_ms=result["response_time_ms"],
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    else:
        # Return standard JSON response
        output = result["output"]
        # Add provider info to response headers
        response = JSONResponse(content=output)
        response.headers["X-Provider"] = result["provider"]
        response.headers["X-Model"] = result["model"]
        response.headers["X-Response-Time-Ms"] = str(int(result["response_time_ms"]))
        return response


@app.get("/v1/dashboard", response_class=HTMLResponse)
async def dashboard():
    """Usage dashboard HTML page."""
    return render_dashboard()


@app.get("/v1/dashboard/data")
async def dashboard_data():
    """Usage dashboard JSON data."""
    totals = db.get_totals()
    provider_breakdown = db.get_provider_breakdown()
    recent = db.get_recent_requests(limit=20)
    return {
        "totals": totals,
        "provider_breakdown": provider_breakdown,
        "recent": recent,
    }
