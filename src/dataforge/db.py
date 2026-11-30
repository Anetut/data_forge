"""Postgres connection with the same settings docker-compose uses."""

import os
from pathlib import Path
from typing import Literal, NamedTuple

import psycopg

from dataforge.paths import PROJECT_ROOT

Role = Literal["owner", "app", "reader"]


class _Login(NamedTuple):
    """A role's user name, and which setting holds its password (with a local fallback).

    `user_setting` is None when the name is fixed: the migrations grant rights to that exact name.
    """

    user_setting: str | None
    default_user: str
    password_setting: str
    default_password: str


# owner: migrations, seeding and tests. app: the shop's writes. reader: the extraction.
_LOGINS: dict[Role, _Login] = {
    "owner": _Login("POSTGRES_USER", "dataforge", "POSTGRES_PASSWORD", "dataforge_local_only"),
    "app": _Login(None, "dataforge_app", "POSTGRES_APP_PASSWORD", "dataforge_app_local_only"),
    "reader": _Login(
        None, "dataforge_reader", "POSTGRES_READER_PASSWORD", "dataforge_reader_local_only"
    ),
}


def connect(dbname: str | None = None, role: Role = "owner") -> psycopg.Connection:
    """Connect with the settings docker-compose uses: environment, then `.env`, then defaults.

    `dbname` overrides POSTGRES_DB, e.g. for the tests' own database. `role` picks the login:
    each part of the system connects with only the rights it needs.
    """
    settings = _read_env_file(PROJECT_ROOT / ".env") | os.environ

    def setting(name: str, default: str) -> str:
        return settings.get(name, default)

    login = _LOGINS[role]
    user = (
        setting(login.user_setting, login.default_user)
        if login.user_setting
        else login.default_user
    )
    return psycopg.connect(
        host=setting("POSTGRES_HOST", "localhost"),
        port=int(setting("POSTGRES_PORT", "5432")),
        user=user,
        password=setting(login.password_setting, login.default_password),
        dbname=dbname or setting("POSTGRES_DB", "dataforge"),
        # Fail fast when Postgres isn't running instead of retrying for minutes.
        connect_timeout=5,
    )


def _read_env_file(path: Path) -> dict[str, str]:
    """KEY=value lines; comments and blank lines skipped. Enough for this project's .env."""
    if not path.exists():
        return {}
    pairs = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and not key.strip().startswith("#"):
            pairs[key.strip()] = value.strip()
    return pairs
