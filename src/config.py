"""Loads Soonie AG constants and secrets for the invoice generator."""

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "soonie.yaml"


class ConfigError(RuntimeError):
    pass


def load_soonie_config() -> dict:
    if not CONFIG_PATH.exists():
        raise ConfigError(f"Missing config file: {CONFIG_PATH}")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_api_key() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ConfigError(
            "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
        )
    return api_key


def load_zefix_credentials() -> tuple[str, str] | None:
    """Returns (username, password) for the Zefix API, or None if not configured.

    Unlike the Anthropic key, this is optional — the app runs fine without it,
    just without the Swiss commercial-registry check (M6).
    """
    load_dotenv(PROJECT_ROOT / ".env")
    username = os.getenv("ZEFIX_USERNAME")
    password = os.getenv("ZEFIX_PASSWORD")
    if not username or not password:
        return None
    return username, password
