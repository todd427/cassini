"""Environment-driven configuration for the RSS-to-PostGIS Gateway."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_TABLE_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _parse_csv(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_reviewer_tokens(raw: str | None) -> dict[str, str]:
    """Parse REVIEWER_TOKENS from JSON object or `token:identity` comma-separated pairs."""
    if not raw or not raw.strip():
        return {}
    stripped = raw.strip()
    if stripped.startswith("{"):
        parsed = json.loads(stripped)
        if not isinstance(parsed, dict):
            raise ValueError("REVIEWER_TOKENS JSON must be an object mapping token -> reviewer identity")
        result: dict[str, str] = {}
        for token, identity in parsed.items():
            tok = str(token).strip()
            ident = str(identity).strip()
            if tok and ident:
                result[tok] = ident
        return result

    result = {}
    for pair in stripped.split(","):
        pair = pair.strip()
        if not pair:
            continue
        if ":" not in pair:
            raise ValueError("Each REVIEWER_TOKENS entry must use 'token:reviewer_identity' format")
        tok, ident = pair.split(":", 1)
        tok = tok.strip()
        ident = ident.strip()
        if tok and ident:
            result[tok] = ident
    return result


@dataclass(frozen=True)
class GatewaySettings:
    """Immutable runtime settings loaded from environment variables."""

    database_url: str | None = None
    observations_table: str = "rss_observations"
    allowed_feed_domains: tuple[str, ...] = ()
    allowed_feed_urls: tuple[str, ...] = ()
    allow_http_feeds: bool = False
    reviewer_tokens: dict[str, str] = field(default_factory=dict)
    require_auth_for_fetch: bool = False
    fetch_timeout_seconds: float = 10.0
    max_feed_bytes: int = 2_097_152
    max_redirects: int = 3
    max_pending_entries: int = 500
    db_connect_timeout_seconds: int = 5
    user_agent: str = "CriticalLink-RSS-Gateway/0.1"

    def __post_init__(self) -> None:
        if not _TABLE_NAME_RE.match(self.observations_table):
            raise ValueError(
                f"Invalid OBSERVATIONS_TABLE identifier: {self.observations_table!r}. "
                "Use lowercase letters, digits, and underscores starting with a letter or underscore."
            )
        if self.fetch_timeout_seconds <= 0:
            raise ValueError("FETCH_TIMEOUT_SECONDS must be positive")
        if self.max_feed_bytes <= 0:
            raise ValueError("MAX_FEED_BYTES must be positive")
        if self.max_redirects < 0 or self.max_redirects > 10:
            raise ValueError("MAX_REDIRECTS must be between 0 and 10")
        if self.max_pending_entries <= 0:
            raise ValueError("MAX_PENDING_ENTRIES must be positive")
        if self.db_connect_timeout_seconds <= 0:
            raise ValueError("DB_CONNECT_TIMEOUT_SECONDS must be positive")

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "GatewaySettings":
        """Load configuration from environment variables (optionally reading a .env file)."""
        if env_file is not None and env_file.is_file():
            load_dotenv(env_file, override=False)
        else:
            default_env = Path(__file__).resolve().parent.parent / ".env"
            if default_env.is_file():
                load_dotenv(default_env, override=False)

        raw_domains = tuple(d.lower().lstrip(".") for d in _parse_csv(os.getenv("ALLOWED_FEED_DOMAINS")))
        raw_urls = _parse_csv(os.getenv("ALLOWED_FEED_URLS"))

        return cls(
            database_url=(os.getenv("DATABASE_URL") or "").strip() or None,
            observations_table=(os.getenv("OBSERVATIONS_TABLE") or "rss_observations").strip(),
            allowed_feed_domains=raw_domains,
            allowed_feed_urls=raw_urls,
            allow_http_feeds=_parse_bool(os.getenv("ALLOW_HTTP_FEEDS"), default=False),
            reviewer_tokens=_parse_reviewer_tokens(os.getenv("REVIEWER_TOKENS")),
            require_auth_for_fetch=_parse_bool(os.getenv("REQUIRE_AUTH_FOR_FETCH"), default=False),
            fetch_timeout_seconds=float(os.getenv("FETCH_TIMEOUT_SECONDS", "10.0")),
            max_feed_bytes=int(os.getenv("MAX_FEED_BYTES", "2097152")),
            max_redirects=int(os.getenv("MAX_REDIRECTS", "3")),
            max_pending_entries=int(os.getenv("MAX_PENDING_ENTRIES", "500")),
            db_connect_timeout_seconds=int(os.getenv("DB_CONNECT_TIMEOUT_SECONDS", "5")),
            user_agent=(os.getenv("FEED_USER_AGENT") or "CriticalLink-RSS-Gateway/0.1").strip(),
        )
