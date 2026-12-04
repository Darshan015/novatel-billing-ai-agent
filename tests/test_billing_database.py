"""Run the Supabase probe with python -m tests.test_billing_database."""

from statistics import mean, median
from time import perf_counter

from sqlalchemy.exc import SQLAlchemyError

from app.database import check_billing_connection, create_billing_engine


def main() -> None:
    engine = create_billing_engine()
    try:
        started = perf_counter()
        with engine.connect():
            initial_ms = (perf_counter() - started) * 1000

        pooled_ms = []
        for _ in range(10):
            started = perf_counter()
            check_billing_connection(engine)
            pooled_ms.append((perf_counter() - started) * 1000)

        print(f"Initial connection (n=1): {initial_ms:.2f} ms")
        print(
            f"Pooled SELECT 1 (n={len(pooled_ms)}): mean {mean(pooled_ms):.2f} ms, "
            f"median {median(pooled_ms):.2f} ms"
        )
    except SQLAlchemyError as exc:
        message = str(getattr(exc, "orig", "")).lower()
        if any(marker in message for marker in (
            "sslrootcert", "root certificate file", "certificate verify failed",
            "certificate verification failed",
        )):
            raise SystemExit(
                "Billing TLS verification failed. Download the Supabase database CA and "
                "set sslrootcert in BILLING_DATABASE_URL."
            ) from None
        if any(marker in message for marker in ("getaddrinfo", "failed to resolve", "could not translate host")):
            raise SystemExit(
                "Billing database hostname could not be resolved. "
                "Check the Session pooler hostname in BILLING_DATABASE_URL and local DNS."
            ) from None
        raise SystemExit(f"Billing connectivity failed ({type(exc).__name__})") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
