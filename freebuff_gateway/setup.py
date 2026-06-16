"""
Interactive setup wizard for FreeBuff Gateway.

Guides the user through:
1. Getting their FreeBuff auth token
2. Testing the connection
3. Creating configuration files
"""

import sys
import json
import os
import shutil
from pathlib import Path
from typing import Optional

from freebuff_gateway.config import config, CONFIG_DIR, CONFIG_FILE


def _print_banner():
    """Print the setup banner."""
    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║          FreeBuff Gateway Setup Wizard                  ║")
    print("║  Let's get you connected to free LLM providers.         ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()


def _print_step(num: int, total: int, title: str):
    """Print a step header."""
    print(f"  Step {num}/{total}: {title}")
    print("  " + "-" * 40)


def _prompt(message: str, default: str = "", secret: bool = False) -> str:
    """Prompt the user for input."""
    if default:
        prompt_text = f"{message} [{default}]: "
    else:
        prompt_text = f"{message}: "

    if secret:
        # Use getpass for sensitive input
        import getpass
        try:
            value = getpass.getpass(prompt_text)
        except Exception:
            value = input(prompt_text)
    else:
        value = input(prompt_text)

    if not value and default:
        return default
    return value


def _test_connection_sync(base_url: str, token: str) -> tuple:
    """
    Test the connection to FreeBuff by listing models.

    Returns (success: bool, message: str)
    """
    import urllib.request
    import urllib.error

    try:
        url = base_url.rstrip("/") + "/models"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {token}"},
        )
        resp = urllib.request.urlopen(req, timeout=15)
        data = json.loads(resp.read().decode())
        models = [m.get("id") for m in data.get("data", [])]
        if models:
            return True, f"Connected! Available models: {', '.join(models[:5])}"
        else:
            return True, "Connected (no models returned)"
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "Authentication failed — check your token"
        elif e.code == 404:
            return False, "Endpoint not found — check the base URL"
        else:
            return False, f"HTTP {e.code}: {e.reason}"
    except Exception as e:
        return False, f"Connection failed: {str(e)}"


def run_setup_wizard():
    """Run the interactive setup wizard."""
    _print_banner()

    total_steps = 4
    step = 1

    # Step 1: FreeBuff token
    _print_step(step, total_steps, "FreeBuff Auth Token")
    step += 1

    print()
    print("  FreeBuff (freebuff.llm.pm) provides free access to models like")
    print("  MiniMax M2.7, Gemini Flash, and more.")
    print()
    print("  To get your auth token:")
    print()
    print("    1. Visit https://freebuff.llm.pm")
    print("    2. Log in or create an account")
    print("    3. Open your browser's Developer Tools (F12)")
    print("    4. Go to Application → Local Storage")
    print("    5. Find and copy your auth token")
    print()
    print("    6. OR check ~/.config/manicode/credentials.json if you use Manicode/CodeBuff")
    print()
    print("  (Press Enter to skip if you don't have a token yet)")
    print()

    # Try to auto-detect token from manicode
    auto_token = ""
    manicode_cred_path = Path.home() / ".config" / "manicode" / "credentials.json"
    if manicode_cred_path.exists():
        try:
            with open(manicode_cred_path) as f:
                creds = json.load(f)
            auto_token = creds.get("token", creds.get("freebuff_token", ""))
            if auto_token:
                print(f"  ✓ Found existing token in {manicode_cred_path}")
        except (json.JSONDecodeError, OSError):
            pass

    current_token = config.freebuff_token or auto_token
    if current_token:
        masked = current_token[:8] + "..." + current_token[-4:] if len(current_token) > 12 else "***"
        print(f"  Current token: {masked}")
        token = _prompt("  Enter FreeBuff token (or press Enter to keep current)", default="__keep__")
        if token == "__keep__":
            token = current_token
    else:
        token = _prompt("  Enter your FreeBuff auth token")

    if token:
        config.freebuff_token = token
        config.save()
        print("  ✓ Token saved!")
    else:
        print("  ⚠  No token provided. The gateway will start but FreeBuff requests will fail.")
        print("     You can run 'freebuff-gateway setup' again later, or set FREEBUFF_TOKEN env var.")
    print()

    # Step 2: Test connection
    _print_step(step, total_steps, "Test FreeBuff Connection")
    step += 1
    print()

    if config.freebuff_token:
        test_result = _test_connection_sync(config.freebuff_base_url, config.freebuff_token)
        if test_result[0]:
            print(f"  ✓ {test_result[1]}")
        else:
            print(f"  ✗ {test_result[1]}")
            print()
            print("  Don't worry — you can still use OpenRouter or Ollama as fallback.")
            print("  Run 'freebuff-gateway setup' again after getting a valid token.")
    else:
        print("  ⚠  Skipped (no token configured)")
    print()

    # Step 3: OpenRouter (optional)
    _print_step(step, total_steps, "OpenRouter Fallback (Optional)")
    step += 1
    print()
    print("  OpenRouter provides free tier access to many models.")
    print("  Get your API key from: https://openrouter.ai/keys")
    print()

    current_or = config.openrouter_api_key
    if current_or:
        masked = current_or[:8] + "..." + current_or[-4:] if len(current_or) > 12 else "***"
        print(f"  Current OpenRouter key: {masked}")
        or_key = _prompt("  Enter OpenRouter API key (or press Enter to keep current)", default="__keep__")
        if or_key == "__keep__":
            or_key = current_or
    else:
        or_key = _prompt("  Enter OpenRouter API key (or press Enter to skip)")

    if or_key:
        config.openrouter_api_key = or_key
        config.save()
        print("  ✓ OpenRouter key saved!")
    else:
        print("  ⚠  Skipped. OpenRouter will not be used as fallback.")
    print()

    # Step 4: Summary and finish
    _print_step(step, total_steps, "Configuration Summary")
    step += 1
    print()

    print("  Your configuration:")
    print(f"    FreeBuff:     {'✓ configured' if config.freebuff_token else '✗ not configured'}")
    print(f"    OpenRouter:   {'✓ configured' if config.openrouter_api_key else '✗ not configured'}")
    print(f"    Ollama:       {config.ollama_base_url}")
    print(f"    Listen port:  {config.port}")
    print(f"    Config file:  {CONFIG_FILE}")
    print()

    # Ask about creating a .env file
    env_path = Path.cwd() / ".env"
    if not env_path.exists():
        create_env = _prompt("  Create .env file in current directory? (y/n)", default="y")
        if create_env.lower() in ("y", "yes"):
            with open(env_path, "w") as f:
                f.write(f"# FreeBuff Gateway Configuration\n")
                f.write(f"# Generated by setup wizard\n\n")
                f.write(f"FREEBUFF_TOKEN={config.freebuff_token}\n")
                f.write(f"# FREEBUFF_BASE_URL={config.freebuff_base_url}\n")
                if config.openrouter_api_key:
                    f.write(f"OPENROUTER_API_KEY={config.openrouter_api_key}\n")
                f.write(f"# PORT={config.port}\n")
            print(f"  ✓ Created {env_path}")
            os.chmod(env_path, 0o600)
    print()

    # Done
    print("╔══════════════════════════════════════════════════════════╗")
    print("║          Setup Complete!                                ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()
    print("  Start the gateway:")
    print()
    print("      freebuff-gateway start --port 8080")
    print()
    print("  Test with curl:")
    print()
    print(f'      curl http://localhost:{config.port}/v1/models')
    print()
    print("  Send a chat:")
    print()
    print(f'      curl -X POST http://localhost:{config.port}/v1/chat/completions \\')
    print(f'        -H "Content-Type: application/json" \\')
    print(f'        -d \'{{"model": "gpt-4", "messages": [{{"role": "user", "content": "Hello!"}}]}}\'')
    print()
    print("  Open dashboard:")
    print()
    print(f"      http://localhost:{config.port}/v1/dashboard")
    print()
