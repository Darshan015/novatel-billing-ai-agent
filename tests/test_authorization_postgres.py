"""Opt-in tests against a reviewed deployment and synthetic billing identities."""

import os
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import event, text

from app import authorization as authz
from app.database import create_billing_engine


def check_runtime_policies_and_pool_reuse():
    from unittest.mock import patch

    engine = create_billing_engine()
    try:
        subjects = {
            name: UUID(os.environ[f"BILLING_TEST_{name.upper()}_SUBJECT"])
            for name in ("asha", "cedar", "support")
        }
        accounts = text("SELECT account_id FROM billing.accounts ORDER BY account_id")
        balances = text(
            "SELECT invoice_id, outstanding_inr, credit_inr "
            "FROM billing.invoice_balances ORDER BY invoice_id"
        )
        asha_balances = [
            ("INV90001", Decimal("356.82"), Decimal("0.00")),
            ("INV90002", Decimal("550.00"), Decimal("0.00")),
        ]
        children = (
            ("invoices", "INV90003", "invoice_id"),
            ("invoice_balances", "INV90003", "invoice_id"),
            ("payments", "INV90003", "invoice_id"),
            ("cases", "CASE90004", "case_id"),
            ("refunds", "REF90002", "refund_id"),
        )
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT current_user")) == "billing_runtime"
            if not conn.scalar(text(
                "SELECT has_column_privilege(current_user, 'billing.accounts', 'account_id', 'SELECT')"
            )):
                raise SystemExit(
                    "PostgreSQL RLS check is blocked: billing_runtime lacks SELECT on "
                    "billing.accounts.account_id. Verify that the reviewed authorization.sql "
                    "migration was applied to the same Supabase database."
                )
            assert not conn.scalar(text(
                "SELECT has_any_column_privilege(current_user, 'billing.audit_logs', 'SELECT,UPDATE') "
                "OR has_table_privilege(current_user, 'billing.audit_logs', 'DELETE,TRUNCATE,TRIGGER')"
            ))
            assert not conn.scalar(text(
                "SELECT has_any_column_privilege(current_user, 'billing.refunds', 'INSERT,UPDATE') "
                "OR has_table_privilege(current_user, 'billing.refunds', 'DELETE,TRUNCATE')"
            ))
            backend = conn.scalar(text("SELECT pg_backend_pid()"))
            assert conn.execute(accounts).all() == []
            assert conn.execute(balances).all() == []
            conn.rollback()
            for name, expected in (
                ("asha", ["ACC90001", "ACC90002"]),
                ("cedar", ["ACC90003", "ACC90005"]),
                ("support", ["ACC90001"]),
                ("missing", []),
            ):
                tx = conn.begin()
                conn.execute(authz._SET_SUBJECT, {"subject": str(subjects.get(name) or uuid4())})
                assert conn.execute(accounts).scalars().all() == expected
                expected_balances = {
                    "asha": asha_balances,
                    "support": asha_balances,
                    "cedar": [("INV90003", Decimal("0.00"), Decimal("0.00"))],
                }
                assert conn.execute(balances).all() == expected_balances.get(name, [])
                for table, ref, column in children:
                    query = text(f"SELECT 1 FROM billing.{table} WHERE {column} = :ref LIMIT 1")
                    assert (conn.scalar(query, {"ref": ref}) == 1) is (name == "cedar")
                sop = conn.scalar(text("SELECT 1 FROM billing.knowledge_documents LIMIT 1"))
                assert (sop == 1) is (name == "support")
                if name == "cedar":
                    tx.rollback()
                else:
                    tx.commit()
                assert conn.execute(accounts).all() == []
                assert conn.execute(balances).all() == []
                conn.rollback()
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT pg_backend_pid()")) == backend
            assert conn.execute(accounts).all() == []

        inactive = os.getenv("BILLING_TEST_INACTIVE_SUBJECT")
        if inactive:
            with engine.begin() as conn:
                conn.execute(authz._SET_SUBJECT, {"subject": str(UUID(inactive))})
                assert conn.execute(accounts).all() == []
                assert conn.execute(text("SELECT auth_user_id FROM billing.identities")).all() == []

        # This measures real SQL and auditing. JWT verification is stubbed with a supplied test subject.
        lookup_ms = []

        @event.listens_for(engine, "before_cursor_execute")
        def start_lookup(conn, cursor, statement, parameters, context, executemany):
            if statement.startswith("SELECT role FROM billing.identities"):
                context.identity_started = perf_counter()

        @event.listens_for(engine, "after_cursor_execute")
        def finish_lookup(conn, cursor, statement, parameters, context, executemany):
            if hasattr(context, "identity_started"):
                lookup_ms.append((perf_counter() - context.identity_started) * 1000)

        with patch.object(authz, "verify_token", return_value=subjects["asha"]):
            authorization_ms = []
            for _ in range(10):
                started = perf_counter()
                with authz.authorized_read(engine, "fixture", "balance:read", account_id="ACC90001"):
                    pass
                authorization_ms.append((perf_counter() - started) * 1000)
            assert len(lookup_ms) == 10
            print(f"Identity lookup median (n=10): {median(lookup_ms):.2f} ms")
            print(f"Authorization and audit median (n=10): {median(authorization_ms):.2f} ms")
            for account in ("ACC90003", "ACC_MISSING"):
                try:
                    with authz.authorized_read(engine, "fixture", "balance:read", account_id=account):
                        raise AssertionError("Unauthorized request reached query")
                except authz.AuthorizationDenied as exc:
                    assert str(exc) == "Access denied"
        for denied_subject in [uuid4()] + ([UUID(inactive)] if inactive else []):
            with patch.object(authz, "verify_token", return_value=denied_subject):
                try:
                    with authz.authorized_read(engine, "fixture", "balance:read", account_id="ACC90001"):
                        raise AssertionError("Unknown or inactive identity reached query")
                except authz.AuthorizationDenied:
                    pass  # A failed audit INSERT would raise a database error instead.
    finally:
        engine.dispose()


if __name__ == "__main__":
    from dotenv import load_dotenv
    from sqlalchemy.exc import SQLAlchemyError

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    if os.getenv("RUN_BILLING_RLS_TEST") != "1":
        raise SystemExit("RLS test requires RUN_BILLING_RLS_TEST=1 after a reviewed deployment.")
    required = ("BILLING_TEST_ASHA_SUBJECT", "BILLING_TEST_CEDAR_SUBJECT", "BILLING_TEST_SUPPORT_SUBJECT")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise SystemExit(f"RLS test is missing synthetic Auth subject UUIDs: {', '.join(missing)}")
    try:
        check_runtime_policies_and_pool_reuse()
    except SQLAlchemyError as exc:
        state = getattr(getattr(exc, "orig", None), "sqlstate", None)
        detail = f", SQLSTATE {state}" if state and len(state) == 5 and state.isalnum() else ""
        raise SystemExit(f"PostgreSQL RLS check failed ({type(exc).__name__}{detail})") from None
    except (AssertionError, KeyError, ValueError) as exc:
        raise SystemExit(f"PostgreSQL RLS check failed ({type(exc).__name__})") from None
    print("PASS: PostgreSQL RLS, account scopes, audit appends, and pool reuse")
