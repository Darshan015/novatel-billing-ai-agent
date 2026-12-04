"""Authorize reads on a transaction bound to a verified Supabase subject."""

from collections.abc import Iterator
from contextlib import contextmanager
import logging
from uuid import UUID, uuid4

from jwt import InvalidTokenError
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.auth import IdentityProviderError, verify_token

logger = logging.getLogger(__name__)

ACCOUNT_READS = frozenset({"balance:read", "invoice:read", "case:read", "refund:read"})
KNOWLEDGE_READ = "knowledge:read"
ROLE_PERMISSIONS = {
    "customer": ACCOUNT_READS | {KNOWLEDGE_READ},
    "support_agent": ACCOUNT_READS | {KNOWLEDGE_READ, "internal_sop:read"},
    "supervisor": ACCOUNT_READS | {KNOWLEDGE_READ, "internal_sop:read"},
    "admin": ACCOUNT_READS | {KNOWLEDGE_READ, "internal_sop:read"},
    "finance_approver": frozenset({KNOWLEDGE_READ, "internal_sop:read"}),
}

_SET_SUBJECT = text("SELECT pg_catalog.set_config('billing.verified_subject', :subject, true)")
_LOOKUP_IDENTITY = text(
    "SELECT role FROM billing.identities WHERE auth_user_id = :subject AND active"
)
_VISIBLE_ACCOUNT = text("SELECT 1 FROM billing.accounts WHERE account_id = :account_id")
_AUDIT = text("""
    INSERT INTO billing.audit_logs (request_reference, actor_subject, action, outcome, reason_code)
    VALUES (:request_id, :subject, :action, :outcome, :reason)
""")


class AuthorizationDenied(PermissionError):
    """A uniform denial for missing or unauthorized resources."""

    def __init__(self) -> None:
        super().__init__("Access denied")


@contextmanager
def verified_transaction(engine: Engine, subject: UUID) -> Iterator[Connection]:
    """Bind a server-verified subject on a new transaction and connection."""
    with engine.begin() as connection:
        connection.execute(_SET_SUBJECT, {"subject": str(subject)})
        yield connection


def active_role(connection: Connection, subject: UUID) -> str | None:
    return connection.execute(_LOOKUP_IDENTITY, {"subject": subject}).scalar_one_or_none()


def account_visible(connection: Connection, account_id: str) -> bool:
    return connection.execute(_VISIBLE_ACCOUNT, {"account_id": account_id}).scalar_one_or_none() is not None


@contextmanager
def authorized_read(
    engine: Engine, token: str, permission: str, *,
    account_id: str | None = None, request_id: UUID | None = None,
) -> Iterator[Connection]:
    """Yield a trusted connection subject to user-level RLS in the same transaction.

    Call outside traced flows. Server code selects the permission and request ID.
    Every account query must filter by the authorized account ID. Raise
    AuthorizationDenied for an absent or invisible resource.
    """
    request_id = request_id or uuid4()
    action = permission if permission in ACCOUNT_READS or permission == "internal_sop:read" else "authorization:unknown"
    try:
        subject = verify_token(token)
    except InvalidTokenError:
        logger.warning("authorization outcome=DENIED reason=INVALID_JWT request_id=%s operation=%s", request_id, action)
        raise
    except IdentityProviderError:
        logger.error("authorization outcome=FAILED reason=IDENTITY_PROVIDER request_id=%s operation=%s", request_id, action)
        raise

    with _authorized_read_for_subject(engine, subject, permission, account_id=account_id, request_id=request_id) as connection:
        yield connection


@contextmanager
def _authorized_read_for_subject(
    engine: Engine, subject: UUID, permission: str, *,
    account_id: str | None = None, request_id: UUID | None = None,
) -> Iterator[Connection]:
    """Internal entry point for a subject already verified by trusted application code."""
    request_id = request_id or uuid4()
    action = permission if permission in ACCOUNT_READS or permission == "internal_sop:read" else "authorization:unknown"
    denied = False
    try:
        with verified_transaction(engine, subject) as connection:
            role = active_role(connection, subject)
            try:
                if permission not in ROLE_PERMISSIONS.get(role, ()):
                    raise AuthorizationDenied
                if permission in ACCOUNT_READS:
                    if account_id is None or not account_visible(connection, account_id):
                        raise AuthorizationDenied
                elif account_id is not None:
                    raise AuthorizationDenied
                yield connection
            except AuthorizationDenied:
                denied = True
            connection.execute(
                _AUDIT,
                {
                    "request_id": str(request_id),
                    "subject": subject,
                    "action": action,
                    "outcome": "DENIED" if denied else "SUCCESS",
                    "reason": "ACCESS_DENIED" if denied else None,
                },
            )
    except Exception:
        logger.error("authorization outcome=FAILED reason=TRANSACTION_ERROR request_id=%s operation=%s", request_id, action)
        raise
    if denied:
        raise AuthorizationDenied
