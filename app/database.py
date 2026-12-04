"""SQLAlchemy connectivity for the dedicated billing database login."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError


def create_billing_engine() -> Engine:
    """Create a lazy engine. Reuse it until shutdown, then call dispose()."""
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    dsn = os.getenv("BILLING_DATABASE_URL")
    if not dsn:
        raise ValueError("BILLING_DATABASE_URL is required")
    try:
        url = make_url(dsn)
    except (ArgumentError, ValueError):
        raise ValueError("BILLING_DATABASE_URL is not a valid SQLAlchemy URL") from None

    if (
        url.drivername != "postgresql+psycopg"
        or (url.username or "").split(".", 1)[0] != "billing_runtime"
        or {"user", "service"} & url.query.keys()
    ):
        raise ValueError("BILLING_DATABASE_URL must use postgresql+psycopg and billing_runtime")

    pre_ping = os.getenv("BILLING_DB_POOL_PRE_PING", "true").strip().lower()
    if pre_ping not in {"true", "false"}:
        raise ValueError("BILLING_DB_POOL_PRE_PING must be true or false")

    connect_args = {"connect_timeout": 10, "sslmode": "verify-full"}
    if certificate := os.getenv("POSTGRES_SSLROOTCERT"):
        connect_args["sslrootcert"] = certificate
    return create_engine(
        url,
        pool_size=int(os.getenv("BILLING_DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("BILLING_DB_MAX_OVERFLOW", "5")),
        pool_timeout=float(os.getenv("BILLING_DB_POOL_TIMEOUT", "10")),
        pool_pre_ping=pre_ping == "true",
        pool_recycle=int(os.getenv("BILLING_DB_POOL_RECYCLE", "1800")),
        connect_args=connect_args,
        hide_parameters=True,
    )


def check_billing_connection(engine: Engine) -> None:
    """Check connectivity and return the connection to the pool."""
    with engine.connect() as connection:
        if connection.execute(text("SELECT 1")).scalar_one() != 1:
            raise RuntimeError("Billing database connectivity check returned an unexpected result")
