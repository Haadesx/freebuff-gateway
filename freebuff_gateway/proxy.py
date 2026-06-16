"""
Multi-provider proxy engine.

Routes requests to FreeBuff (primary), OpenRouter (fallback 1),
and Ollama (fallback 2) with automatic failover.
"""

import json
import time
import hashlib
import asyncio
import logging
from typing import AsyncGenerator, Optional, Dict, Any, Tuple

import httpx

from freebuff_gateway.config import config as cfg
from freebuff_gateway.db import db

logger = logging.getLogger("freebuff-gateway.proxy")

# Default timeout per provider
TIMEOUT = 120


async def _count_tokens(text: str) -> int:
    """Rough token count estimate (4 chars per token)."""
    return len(text) // 4


async def _stream_chat_openai(
    client: httpx.AsyncClient,
    base_url: str,
    api_key: str,
    model: str,
    messages: list,
    **kwargs,
) -> AsyncGenerator[bytes, None]:
    """
    Stream chat completions from an OpenAI-compatible API.

    Yields raw SSE bytes as received from the upstream.
    """
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        **kwargs,
    }

    async with client.stream(
        "POST", url, headers=headers, json=payload, timeout=TIMEOUT
    ) as response:
        response.raise_for_status()
        async for chunk in response.aiter_bytes():
            yield chunk


async def _chat_completion_openai(
    client: httpx.AsyncClient,
    base_url: str,
    api_key: str,
    model: str,
    messages: list,
    **kwargs,
) -> dict:
    """Non-streaming chat completion from an OpenAI-compatible API."""
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        **kwargs,
    }

    response = await client.post(
        url, headers=headers, json=payload, timeout=TIMEOUT
    )
    response.raise_for_status()
    return response.json()


async def _call_freebuff(
    model: str,
    messages: list,
    stream: bool = False,
    **kwargs,
) -> AsyncGenerator[bytes, None] | dict:
    """
    Call FreeBuff (freebuff.llm.pm) via its OpenAI-compatible endpoint.
    """
    if not cfg.freebuff_token:
        raise RuntimeError("FreeBuff token not configured")

    async with httpx.AsyncClient() as client:
        if stream:
            return _stream_chat_openai(
                client, cfg.freebuff_base_url, cfg.freebuff_token,
                model, messages, **kwargs,
            )
        else:
            return await _chat_completion_openai(
                client, cfg.freebuff_base_url, cfg.freebuff_token,
                model, messages, **kwargs,
            )


async def _call_openrouter(
    model: str,
    messages: list,
    stream: bool = False,
    **kwargs,
) -> AsyncGenerator[bytes, None] | dict:
    """
    Call OpenRouter free tier.
    """
    if not cfg.openrouter_api_key:
        raise RuntimeError("OpenRouter API key not configured")

    async with httpx.AsyncClient() as client:
        if stream:
            return _stream_chat_openai(
                client, cfg.openrouter_base_url, cfg.openrouter_api_key,
                model, messages, **kwargs,
            )
        else:
            return await _chat_completion_openai(
                client, cfg.openrouter_base_url, cfg.openrouter_api_key,
                model, messages, **kwargs,
            )


async def _call_ollama(
    model: str,
    messages: list,
    stream: bool = False,
    **kwargs,
) -> AsyncGenerator[bytes, None] | dict:
    """
    Call local Ollama instance.
    """
    async with httpx.AsyncClient() as client:
        if stream:
            return _stream_chat_openai(
                client, cfg.ollama_base_url, "",
                model, messages, **kwargs,
            )
        else:
            return await _chat_completion_openai(
                client, cfg.ollama_base_url, "",
                model, messages, **kwargs,
            )


async def route_request(
    model: str,
    messages: list,
    stream: bool = False,
    api_key_hash: str = "",
    ip_address: str = "",
    **kwargs,
) -> Dict[str, Any]:
    """
    Route a chat completion request to the best available provider.

    Primary: FreeBuff
    Fallback 1: OpenRouter (if configured)
    Fallback 2: Ollama (if running locally)

    Returns a dict with:
        - output: the response dict (or None if error)
        - provider: which provider served it
        - model: the actual model used
        - response_time_ms: latency
        - success: bool
        - error: error message if failed
    """
    # Resolve model to provider and actual model name
    provider_name, actual_model = cfg.resolve_model(model)

    # Determine provider call order
    providers_to_try = []
    if provider_name == "freebuff":
        providers_to_try = ["freebuff"]
        if cfg.is_openrouter_configured():
            providers_to_try.append("openrouter")
        providers_to_try.append("ollama")
    elif provider_name == "openrouter":
        providers_to_try = ["openrouter"]
        if cfg.is_freebuff_configured():
            providers_to_try.insert(0, "freebuff")
        providers_to_try.append("ollama")
    elif provider_name == "ollama":
        providers_to_try = ["ollama"]
    else:
        providers_to_try = ["freebuff", "openrouter", "ollama"]

    last_error = ""
    for provider in providers_to_try:
        try:
            start_time = time.time()
            logger.info("Routing to %s with model %s (original: %s)", provider, actual_model, model)

            if provider == "freebuff":
                # For FreeBuff, use the resolved model as-is
                result = await _call_freebuff(actual_model, messages, stream=stream, **kwargs)
            elif provider == "openrouter":
                # For OpenRouter, strip prefix if present
                or_model = actual_model.replace("openrouter/", "", 1)
                result = await _call_openrouter(or_model, messages, stream=stream, **kwargs)
            elif provider == "ollama":
                # For Ollama, strip prefix
                ol_model = actual_model.replace("ollama/", "", 1)
                result = await _call_ollama(ol_model, messages, stream=stream, **kwargs)
            else:
                continue

            response_time_ms = (time.time() - start_time) * 1000

            if stream:
                # For streaming, wrap the async generator with recording
                return {
                    "stream": result,
                    "provider": provider,
                    "model": actual_model,
                    "response_time_ms": response_time_ms,
                    "success": True,
                    "recorded": False,
                }
            else:
                # Parse tokens from response
                usage = result.get("usage", {})
                input_tokens = usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0)
                output_tokens = usage.get("completion_tokens", 0) or usage.get("output_tokens", 0)

                # Estimate if not provided
                if not input_tokens:
                    input_tokens = await _count_tokens(str(messages))
                if not output_tokens:
                    output_tokens = await _count_tokens(
                        result.get("choices", [{}])[0].get("message", {}).get("content", "")
                    )

                # Record in DB
                db.record_request(
                    model=actual_model,
                    provider=provider,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    response_time_ms=response_time_ms,
                    streamed=False,
                    success=True,
                    api_key_hash=api_key_hash,
                    ip_address=ip_address,
                )

                return {
                    "output": result,
                    "provider": provider,
                    "model": actual_model,
                    "response_time_ms": response_time_ms,
                    "success": True,
                    "error": "",
                }

        except Exception as e:
            last_error = str(e)
            logger.warning("Provider %s failed: %s. Trying next provider...", provider, last_error)
            continue

    # All providers failed
    return {
        "output": None,
        "provider": "none",
        "model": model,
        "response_time_ms": 0,
        "success": False,
        "error": f"All providers failed. Last error: {last_error}",
    }


async def record_stream_result(
    provider: str,
    model: str,
    api_key_hash: str,
    ip_address: str,
    response_time_ms: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
):
    """Record a completed streaming request in the database."""
    db.record_request(
        model=model,
        provider=provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        response_time_ms=response_time_ms,
        streamed=True,
        success=True,
        api_key_hash=api_key_hash,
        ip_address=ip_address,
    )


async def list_models() -> list:
    """
    List available models from FreeBuff endpoint.
    Falls back to OpenRouter if FreeBuff is unavailable.
    """
    models = []

    # Try FreeBuff
    if cfg.freebuff_token:
        try:
            async with httpx.AsyncClient() as client:
                url = cfg.freebuff_base_url.rstrip("/") + "/models"
                headers = {"Authorization": f"Bearer {cfg.freebuff_token}"}
                resp = await client.get(url, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    models.extend(data.get("data", []))
        except Exception:
            pass

    # Add known FreeBuff models as fallback
    known_freebuff = [
        {"id": "minimax/minimax-m2.7", "object": "model", "created": 1700000000, "owned_by": "freebuff"},
        {"id": "minimax/minimax-m2", "object": "model", "created": 1700000000, "owned_by": "freebuff"},
        {"id": "google/gemini-2.5-flash-lite", "object": "model", "created": 1700000000, "owned_by": "freebuff"},
        {"id": "google/gemini-3.1-flash-lite-preview", "object": "model", "created": 1700000000, "owned_by": "freebuff"},
        {"id": "z-ai/glm-5.1", "object": "model", "created": 1700000000, "owned_by": "freebuff"},
    ]

    existing_ids = {m["id"] for m in models}
    for m in known_freebuff:
        if m["id"] not in existing_ids:
            models.append(m)

    return models
