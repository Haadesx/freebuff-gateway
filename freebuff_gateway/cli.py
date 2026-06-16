"""
CLI entry point for FreeBuff Gateway.

Usage:
    freebuff-gateway start --port 8080
    freebuff-gateway setup
    freebuff-gateway status
    freebuff-gateway config show
"""

import argparse
import sys
import os
import logging
import shutil
from pathlib import Path

from freebuff_gateway import __version__
from freebuff_gateway.config import config, CONFIG_DIR, CONFIG_FILE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("freebuff-gateway")


def cmd_start(args: argparse.Namespace):
    """Start the gateway server."""
    # Override config from CLI args
    if args.port:
        config.port = args.port
    if args.host:
        config.host = args.host

    # Check if FreeBuff is configured
    if not config.is_freebuff_configured():
        print()
        print("⚠  FreeBuff token not configured!")
        print()
        print("  The gateway will start, but requests will fail until you configure")
        print("  your FreeBuff auth token. Run:")
        print()
        print("      freebuff-gateway setup")
        print()
        print("  Or set the FREEBUFF_TOKEN environment variable.")
        print()

    # Print startup banner
    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║          FreeBuff Gateway v" + __version__.ljust(39) + "║")
    print("║  Free OpenAI-compatible API gateway                     ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()
    print(f"  Listening on http://{config.host}:{config.port}")
    print(f"  Dashboard: http://localhost:{config.port}/v1/dashboard")
    print(f"  API:       POST http://localhost:{config.port}/v1/chat/completions")
    print(f"  Models:    GET  http://localhost:{config.port}/v1/models")
    print()
    print(f"  FreeBuff:  {'✓' if config.is_freebuff_configured() else '✗'} {config.freebuff_base_url}")
    print(f"  OpenRouter: {'✓' if config.is_openrouter_configured() else '✗'} {config.openrouter_base_url}")
    print(f"  Ollama:    {config.ollama_base_url}")
    print(f"  Rate limit: {config.rate_limit_per_ip}/min per IP, {config.rate_limit_per_key}/min per key")
    print(f"  DB:        {config.db_path}")
    print()
    print("  Press Ctrl+C to stop.")
    print()

    # Import and run uvicorn
    import uvicorn
    from freebuff_gateway.app import app

    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        log_level="info",
        access_log=True,
    )


def cmd_setup(args: argparse.Namespace):
    """Run the interactive setup wizard."""
    from freebuff_gateway.setup import run_setup_wizard
    run_setup_wizard()


def cmd_config_show(args: argparse.Namespace):
    """Show current configuration."""
    print(config.display_summary())


def cmd_config_set(args: argparse.Namespace):
    """Set a configuration value."""
    key = args.key
    value = args.value

    if key == "freebuff_token":
        config.freebuff_token = value
    elif key == "freebuff_base_url":
        config.freebuff_base_url = value
    elif key == "openrouter_api_key":
        config.openrouter_api_key = value
    elif key == "ollama_base_url":
        config.ollama_base_url = value
    elif key == "port":
        config.port = int(value)
    elif key == "host":
        config.host = value
    elif key == "rate_limit_per_ip":
        config.rate_limit_per_ip = int(value)
    elif key == "rate_limit_per_key":
        config.rate_limit_per_key = int(value)
    else:
        print(f"Unknown config key: {key}")
        print("Known keys: freebuff_token, freebuff_base_url, openrouter_api_key,")
        print("            ollama_base_url, port, host, rate_limit_per_ip, rate_limit_per_key")
        sys.exit(1)

    config.save()
    print(f"✅ {key} saved to {CONFIG_FILE}")


def cmd_status(args: argparse.Namespace):
    """Show gateway status and usage stats."""
    from freebuff_gateway.db import db

    print()
    print("FreeBuff Gateway Status")
    print("========================")
    print()
    print("Configuration:")
    print(f"  FreeBuff:     {'✓ configured' if config.is_freebuff_configured() else '✗ not configured'}")
    print(f"  OpenRouter:   {'✓ configured' if config.is_openrouter_configured() else '✗ not configured'}")
    print(f"  Ollama:       {config.ollama_base_url}")
    print(f"  Listen:       {config.host}:{config.port}")
    print()

    totals = db.get_totals()
    print("Usage:")
    print(f"  Total requests:    {totals['total_requests']:,}")
    print(f"  Total tokens:      {totals['total_tokens']:,}")
    print(f"  Cost avoided:      ${totals['cost_avoided']:.4f}")
    print(f"  Success rate:      {totals['successful_requests']}/{totals['total_requests']} ({((totals['successful_requests']/max(totals['total_requests'],1))*100):.1f}%)")
    print(f"  Avg response time: {totals['avg_response_time']:.0f}ms")
    print()

    # Provider breakdown
    provider_data = db.get_provider_breakdown()
    if provider_data:
        print("Provider Breakdown:")
        for p in provider_data:
            print(f"  {p['provider']:15s}  {p['count']:6d} requests  {p['tokens']:8,d} tokens")
        print()

    print(f"Config file: {CONFIG_FILE}")
    print(f"Database:    {config.db_path}")
    print()


def cmd_version(args: argparse.Namespace):
    """Print version."""
    print(f"freebuff-gateway v{__version__}")


def cli():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="freebuff-gateway",
        description="Free OpenAI-compatible API gateway — route requests to free LLM providers",
    )
    parser.add_argument("--version", action="version", version=f"freebuff-gateway v{__version__}")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # start
    start_parser = subparsers.add_parser("start", help="Start the gateway server")
    start_parser.add_argument("--port", "-p", type=int, default=None, help="Port to listen on (default: 8080)")
    start_parser.add_argument("--host", "-H", type=str, default=None, help="Host to bind to (default: 0.0.0.0)")

    # setup
    setup_parser = subparsers.add_parser("setup", help="Run the interactive setup wizard")
    setup_parser.add_argument("--force", "-f", action="store_true", help="Force re-setup even if already configured")

    # config
    config_parser = subparsers.add_parser("config", help="Manage configuration")
    config_sub = config_parser.add_subparsers(dest="config_command")
    config_show = config_sub.add_parser("show", help="Show current configuration")
    config_set = config_sub.add_parser("set", help="Set a configuration value")
    config_set.add_argument("key", help="Configuration key")
    config_set.add_argument("value", help="Configuration value")

    # status
    status_parser = subparsers.add_parser("status", help="Show gateway status and usage stats")

    # version
    version_parser = subparsers.add_parser("version", help="Show version")

    args = parser.parse_args()

    if args.command == "start":
        cmd_start(args)
    elif args.command == "setup":
        cmd_setup(args)
    elif args.command == "config":
        if args.config_command == "show":
            cmd_config_show(args)
        elif args.config_command == "set":
            cmd_config_set(args)
        else:
            config_parser.print_help()
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "version":
        cmd_version(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    cli()
