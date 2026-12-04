"""Manually initialize LangGraph tables and provision the new checkpoint login."""

import os
from getpass import getpass

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row


def main():
    dsn = os.getenv("CHECKPOINT_SETUP_DATABASE_URL") or getpass("Migration owner PostgreSQL URL: ")
    if not dsn:
        raise SystemExit("Migration owner PostgreSQL URL is required.")
    try:
        with psycopg.connect(
            dsn, autocommit=True, row_factory=dict_row, prepare_threshold=None,
            sslmode="verify-full", connect_timeout=10,
        ) as connection:
            readiness = connection.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_namespace
                    WHERE nspname = 'billing_memory' AND nspowner = current_user::regrole
                ) AS owns_schema,
                EXISTS (
                    SELECT 1 FROM pg_catalog.pg_roles
                    WHERE rolname = 'billing_checkpoint_runtime' AND NOT rolcanlogin
                ) AS pending_role
            """).fetchone()
            if not readiness["owns_schema"] or not readiness["pending_role"]:
                raise SystemExit("Run checkpoint_access.sql first, then connect as its schema owner before enabling login.")
            password = getpass("New billing_checkpoint_runtime password: ")
            if not password or password != getpass("Confirm new checkpoint runtime password: "):
                raise SystemExit("The passwords were empty or did not match. No setup ran.")
            connection.execute("SET search_path TO billing_memory, pg_catalog, pg_temp")
            PostgresSaver(connection).setup()
            verifier = connection.pgconn.encrypt_password(
                password.encode(), b"billing_checkpoint_runtime", b"scram-sha-256"
            )
            connection.execute(
                sql.SQL("ALTER ROLE billing_checkpoint_runtime PASSWORD {}").format(sql.Literal(verifier.decode()))
            )
    except (psycopg.Error, ValueError) as exc:
        state = getattr(exc, "sqlstate", None)
        detail = f", SQLSTATE {state}" if state else ""
        raise SystemExit(f"Checkpoint setup failed ({type(exc).__name__}{detail}).") from None
    print("Checkpoint tables initialized and password provisioned. Login remains disabled until checkpoint_grants.sql passes.")


if __name__ == "__main__":
    main()
