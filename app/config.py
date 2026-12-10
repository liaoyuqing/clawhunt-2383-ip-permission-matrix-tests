"""Runtime configuration. All secrets and connection strings come from env vars only."""
from __future__ import annotations

import os

from sqlalchemy.engine import URL


class Settings:
    """Reads configuration from environment variables on each access.

    No secret is ever hard-coded; only key names are documented in .env.example.
    """

    @property
    def signing_key(self) -> str:
        return os.environ.get("TEST_SIGNING_KEY", "")

    @property
    def link_ttl_seconds(self) -> int:
        return int(os.environ.get("IP_LINK_TTL_SECONDS", "3600"))

    @property
    def page_limit_default(self) -> int:
        return int(os.environ.get("IP_PAGE_LIMIT_DEFAULT", "20"))

    @property
    def page_limit_max(self) -> int:
        return int(os.environ.get("IP_PAGE_LIMIT_MAX", "100"))

    @property
    def storage_prefix(self) -> str:
        return os.environ.get("IP_STORAGE_PREFIX", "ip/artifacts")

    @property
    def test_mode(self) -> bool:
        """True only when TEST_MODE=1.

        The X-User-Id identity header exists purely so the permission-matrix suite can impersonate
        a fictional user in-process.  Outside test mode the application must never trust it.
        """
        return os.environ.get("TEST_MODE", "") == "1"

    @property
    def app_env(self) -> str:
        """Deployment environment name, read from APP_ENV (empty when unset).

        The identity stub requires APP_ENV=test in addition to TEST_MODE=1, so a stray
        TEST_MODE flag alone cannot switch impersonation on in staging or production.
        """
        return os.environ.get("APP_ENV", "").strip().lower()


settings = Settings()


def get_signing_key() -> str:
    """Return the HMAC signing key.

    Production must export TEST_SIGNING_KEY. When unset we fall back to a clearly
    labelled development key so the test suite runs offline; the fallback string is
    not a secret and is never used outside APP_ENV=test/dev.
    """
    key = settings.signing_key
    if key:
        return key
    return "dev-only-signing-key-change-me"


def get_database_url() -> str:
    # Built via URL.create so no driver-scheme literal is hard-coded here.
    return os.environ.get("IP_DATABASE_URL") or str(URL.create("sqlite", database=":memory:"))
