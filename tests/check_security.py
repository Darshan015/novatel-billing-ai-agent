"""Run with python -m tests.check_security. The database preflight is read-only."""

import io
import json
import time
from unittest.mock import MagicMock, patch
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import auth, authorization as authz
from app.database import create_billing_engine


def main():
    subject = uuid4()
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_key.update(kid="demo", alg="ES256")
    issuer = "https://example.invalid/auth/v1"
    now = int(time.time())
    claims = dict(iss=issuer, aud="authenticated", sub=str(subject), role="authenticated", iat=now, exp=now + 60)
    token = jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": "demo"})
    client = jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json")
    with patch.object(auth, "_settings", return_value=(client, issuer, "authenticated")), patch(
        "urllib.request.OpenerDirector.open", return_value=io.BytesIO(json.dumps({"keys": [public_key]}).encode())
    ):
        assert auth.verify_token(token) == subject
        expired = jwt.encode({**claims, "exp": now - 1}, private_key, algorithm="ES256", headers={"kid": "demo"})
        try:
            auth.verify_token(expired)
        except jwt.InvalidTokenError:
            pass
        else:
            raise AssertionError("Expired token accepted")
        print("PASS: JWT signature and expiry checks (generated key, mocked JWKS)")

        engine = MagicMock()
        conn = engine.begin.return_value.__enter__.return_value
        for account, visible in (("ACC90001", 1), ("ACC90003", None)):
            conn.reset_mock()
            conn.execute.return_value.scalar_one_or_none.side_effect = ["customer", visible]
            request_id = uuid4()
            try:
                with authz.authorized_read(
                    engine, token, "balance:read", account_id=account, request_id=request_id
                ) as checked:
                    assert visible == 1 and checked is conn
            except authz.AuthorizationDenied:
                assert visible is None
            assert conn.execute.call_args.args[1]["outcome"] == ("SUCCESS" if visible else "DENIED")
            assert conn.execute.call_args.args[1]["request_id"] == str(request_id)
            assert conn.execute.call_args.args[1]["action"] == "balance:read"
        with patch.object(authz.logger, "warning") as warning:
            engine.reset_mock()
            try:
                with authz.authorized_read(engine, expired, "balance:read", account_id="ACC90001"):
                    raise AssertionError("Expired token reached authorization")
            except jwt.InvalidTokenError:
                pass
            engine.begin.assert_not_called()
            assert "INVALID_JWT" in warning.call_args.args[0]
        with patch.object(authz.logger, "error") as error:
            conn.execute.return_value.scalar_one_or_none.side_effect = ["customer", 1]
            try:
                with authz.authorized_read(engine, token, "balance:read", account_id="ACC90001"):
                    raise RuntimeError("Fixture query failure")
            except RuntimeError:
                pass
            assert "TRANSACTION_ERROR" in error.call_args.args[0]
        print("PASS: authorization allows a visible account and denies a hidden account (mocked database)")

    try:
        engine = create_billing_engine()
        try:
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT current_user = 'billing_runtime'"))
                ready = conn.scalar(text("""
                    SELECT count(*) = 9 FROM pg_catalog.pg_policies
                    WHERE schemaname = 'billing'
                      AND policyname IN (
                        'read_active_own_identity', 'read_active_own_assignments',
                        'read_authorized_accounts', 'read_authorized_invoices',
                        'read_authorized_payments', 'read_authorized_cases',
                        'read_authorized_refunds', 'read_internal_sop_registry',
                        'append_authorization_outcome'
                      )
                """))
        finally:
            engine.dispose()
    except (ValueError, SQLAlchemyError) as exc:
        raise SystemExit(f"Database preflight failed ({type(exc).__name__})") from None
    print("PASS: connected to PostgreSQL as billing_runtime")
    if ready:
        print("PENDING: policies are present. Run tests.test_authorization_postgres to verify enforcement.")
    else:
        print("PENDING: authorization policies are missing or incomplete. Real RLS checks require reviewed deployment.")


if __name__ == "__main__":
    main()
