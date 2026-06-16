"""
Configuration management for FreeBuff Gateway.
Loads settings from environment variables and config files.
"""

import os
import json
from pathlib import Path
from typing import Dict, Optional

# Default paths
CONFIG_DIR = Path.home() / ".config" / "freebuff-gateway"
CONFIG_FILE = CONFIG_DIR / "config.json"
DB_PATH = CONFIG_DIR / "usage.db"
ENV_FILE = CONFIG_DIR / ".env"


class Config:
    """Gateway configuration, loaded from env vars + config file."""

    def __init__(self):
        self.config_dir = CONFIG_DIR
        self.config_file = CONFIG_FILE
        self.db_path = DB_PATH

        # Provider credentials
        self.freebuff_token: str = ""
        self.freebuff_base_url: str = "https://freebuff.llm.pm/v1"
        self.openrouter_api_key: str = ""
        self.openrouter_base_url: str = "https://openrouter.ai/api/v1"
        self.ollama_base_url: str = "http://localhost:11434/v1"

        # Server settings
        self.host: str = "0.0.0.0"
        self.port: int = 8080

        # Rate limiting
        self.rate_limit_per_ip: int = 60  # requests per minute
        self.rate_limit_per_key: int = 120  # requests per minute

        # Model mapping
        self.model_mapping: Dict[str, str] = {}
        self._load_default_model_mapping()

        # Load from env and config file
        self._load_from_env()
        self._load_from_file()

    def _load_default_model_mapping(self):
        """Load default model name mappings."""
        self.model_mapping = {
            # Common model names -> FreeBuff models
            "gpt-4": "minimax/minimax-m2.7",
            "gpt-4-turbo": "minimax/minimax-m2.7",
            "gpt-3.5-turbo": "minimax/minimax-m2",
            "claude-3-opus": "minimax/minimax-m2.7",
            "claude-3-sonnet": "minimax/minimax-m2",
            "claude-3-haiku": "google/gemini-2.5-flash-lite",
            "gemini-pro": "google/gemini-2.5-flash-lite",
            "gemini-2.0-flash": "google/gemini-2.5-flash-lite",
            "mistral-large": "minimax/minimax-m2.7",
            "mistral-medium": "minimax/minimax-m2",
            "llama-3-70b": "z-ai/glm-5.1",
            "llama-3-8b": "z-ai/glm-5.1",
            # Direct model IDs (passthrough)
            "minimax/minimax-m2.7": "minimax/minimax-m2.7",
            "minimax/minimax-m2": "minimax/minimax-m2",
            "google/gemini-2.5-flash-lite": "google/gemini-2.5-flash-lite",
            "google/gemini-3.1-flash-lite-preview": "google/gemini-3.1-flash-lite-preview",
            "z-ai/glm-5.1": "z-ai/glm-5.1",
            # OpenRouter fallback model names
            "openrouter/auto": "openrouter/auto",
        }

    def _load_from_env(self):
        """Load configuration from environment variables."""
        self.freebuff_token = os.environ.get(
            "FREEBUFF_TOKEN",
            os.environ.get("FREEBUFF_API_KEY", ""),
        )
        self.freebuff_base_url = os.environ.get(
            "FREEBUFF_BASE_URL",
            os.environ.get("FREEBUFF_API_BASE", "https://freebuff.llm.pm/v1"),
        )
        self.openrouter_api_key = os.environ.get("OPENROUTER_API_KEY", "")
        self.openrouter_base_url = os.environ.get(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        )
        self.ollama_base_url = os.environ.get(
            "OLLAMA_BASE_URL", "http://localhost:11434/v1"
        )
        self.host = os.environ.get("HOST", "0.0.0.0")
        port_str = os.environ.get("PORT", "")
        if port_str:
            self.port = int(port_str)

        # Rate limits from env
        rl_ip = os.environ.get("RATE_LIMIT_PER_IP", "")
        if rl_ip:
            self.rate_limit_per_ip = int(rl_ip)
        rl_key = os.environ.get("RATE_LIMIT_PER_KEY", "")
        if rl_key:
            self.rate_limit_per_key = int(rl_key)

        # Also check .env file in config dir
        self._load_dotenv(CONFIG_DIR / ".env")
        self._load_dotenv(Path.cwd() / ".env")

    def _load_dotenv(self, path: Path):
        """Load a .env file if it exists."""
        if not path.exists():
            return
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("'").strip('"')
                if key == "FREEBUFF_TOKEN":
                    self.freebuff_token = value
                elif key == "FREEBUFF_BASE_URL":
                    self.freebuff_base_url = value
                elif key == "OPENROUTER_API_KEY":
                    self.openrouter_api_key = value
                elif key == "OPENROUTER_BASE_URL":
                    self.openrouter_base_url = value
                elif key == "OLLAMA_BASE_URL":
                    self.ollama_base_url = value
                elif key == "PORT":
                    self.port = int(value)
                elif key == "HOST":
                    self.host = value

    def _load_from_file(self):
        """Load configuration from JSON config file."""
        if not CONFIG_FILE.exists():
            return
        try:
            with open(CONFIG_FILE) as f:
                data = json.load(f)
            if "freebuff_token" in data:
                self.freebuff_token = data["freebuff_token"]
            if "freebuff_base_url" in data:
                self.freebuff_base_url = data["freebuff_base_url"]
            if "openrouter_api_key" in data:
                self.openrouter_api_key = data["openrouter_api_key"]
            if "ollama_base_url" in data:
                self.ollama_base_url = data["ollama_base_url"]
            if "model_mapping" in data:
                self.model_mapping.update(data["model_mapping"])
            if "rate_limit_per_ip" in data:
                self.rate_limit_per_ip = data["rate_limit_per_ip"]
            if "rate_limit_per_key" in data:
                self.rate_limit_per_key = data["rate_limit_per_key"]
        except (json.JSONDecodeError, OSError):
            pass

    def save(self):
        """Save current configuration to config file."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "freebuff_token": self.freebuff_token,
            "freebuff_base_url": self.freebuff_base_url,
            "openrouter_api_key": self.openrouter_api_key,
            "ollama_base_url": self.ollama_base_url,
            "model_mapping": self.model_mapping,
            "rate_limit_per_ip": self.rate_limit_per_ip,
            "rate_limit_per_key": self.rate_limit_per_key,
        }
        with open(CONFIG_FILE, "w") as f:
            json.dump(data, f, indent=2)

    def is_freebuff_configured(self) -> bool:
        """Check if FreeBuff credentials are configured."""
        return bool(self.freebuff_token)

    def is_openrouter_configured(self) -> bool:
        """Check if OpenRouter credentials are configured."""
        return bool(self.openrouter_api_key)

    def resolve_model(self, requested_model: str) -> tuple:
        """
        Resolve a user-requested model name to a (provider, model_id) tuple.

        Returns:
            (provider_name, actual_model_id)
            provider_name is one of: 'freebuff', 'openrouter', 'ollama'
        """
        # Check if it's already mapped
        if requested_model in self.model_mapping:
            mapped = self.model_mapping[requested_model]
        else:
            mapped = requested_model

        # Determine provider based on model prefix
        if mapped.startswith("openrouter/"):
            # OpenRouter model
            return ("openrouter", mapped)
        elif mapped.startswith("ollama/"):
            return ("ollama", mapped.replace("ollama/", "", 1))
        else:
            # Default to FreeBuff
            return ("freebuff", mapped)

    def display_summary(self) -> str:
        """Return a human-readable config summary."""
        lines = [
            "FreeBuff Gateway Configuration",
            "============================",
            f"FreeBuff:     {'✓ configured' if self.freebuff_token else '✗ not configured'} ({self.freebuff_base_url})",
            f"OpenRouter:   {'✓ configured' if self.openrouter_api_key else '✗ not configured'}",
            f"Ollama:       {self.ollama_base_url}",
            f"Listen:       {self.host}:{self.port}",
            f"Rate limit:   {self.rate_limit_per_ip}/min per IP, {self.rate_limit_per_key}/min per key",
            f"DB path:      {self.db_path}",
            f"Config file:  {self.config_file}",
        ]
        return "\n".join(lines)


# Global singleton
config = Config()
