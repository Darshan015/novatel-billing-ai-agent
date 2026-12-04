"""Checkpoint only an authorized, user-supplied account reference."""

import os
import re
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from app.authorization import account_visible


ACCOUNT_ID = re.compile(r"\bACC[0-9]{1,20}\b")
ACCOUNT_REFERENCE = re.compile(
    r"(?<![\w-])(ACC[A-Za-z0-9_-]*|(?i:acc)[A-Za-z0-9_-]*[0-9][A-Za-z0-9_-]*)(?![\w-])"
    r"|(?i:\baccount\s+id\s*(?:[:#=]\s*|\s+))([A-Za-z0-9_-]+)"
    r"|(?i:\baccount(?:\s+id)?\s*(?:[:#=]\s*|\s+))"
    r"([A-Z][A-Z0-9_-]*|(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]+)(?![\w-])"
)
_checkpoint_lock = Lock()


@contextmanager
def open_checkpoint_store():
    """Open one restricted saver at application startup and close it at shutdown."""
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    dsn = os.getenv("CHECKPOINT_DATABASE_URL")
    if not dsn:
        raise ValueError("CHECKPOINT_DATABASE_URL is required")
    tls = {"sslmode": "verify-full"}
    if certificate := os.getenv("POSTGRES_SSLROOTCERT"):
        tls["sslrootcert"] = certificate
    try:
        with psycopg.connect(
            dsn, autocommit=True, row_factory=dict_row, prepare_threshold=None,
            connect_timeout=10, **tls,
        ) as conn:
            row = conn.execute("""
                SELECT current_user AS login, NOT (rolsuper OR rolbypassrls OR rolcreaterole
                                                   OR rolcreatedb OR rolreplication)
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_roles AS parent
                        WHERE parent.oid <> r.oid AND pg_has_role(r.oid, parent.oid, 'MEMBER')
                    )
                    AND NOT has_schema_privilege(current_user, 'billing_memory', 'CREATE')
                    AND NOT has_schema_privilege(current_user, 'billing', 'USAGE')
                    AND NOT EXISTS (
                        SELECT 1 FROM pg_class AS c
                        WHERE c.relnamespace = 'billing_memory'::regnamespace AND c.relowner = r.oid
                    ) AS restricted
                FROM pg_roles AS r WHERE rolname = current_user
            """).fetchone()
            if row is None or row["login"] != "billing_checkpoint_runtime" or not row["restricted"]:
                raise ValueError("Checkpoint storage requires the restricted billing_checkpoint_runtime login")
            conn.execute("SET search_path TO billing_memory, pg_catalog, pg_temp")
            yield PostgresSaver(conn)
    except psycopg.Error:
        raise RuntimeError("Conversation storage is temporarily unavailable") from None


def check_checkpoint_connection(checkpointer: PostgresSaver) -> None:
    """Probe the checkpoint table outside any conversation transaction."""
    with _checkpoint_lock:
        checkpointer.conn.execute("SELECT 1 FROM billing_memory.checkpoints LIMIT 0")


def conversation_config(subject: UUID, conversation_id: UUID) -> dict:
    return {"configurable": {"thread_id": f"{subject.hex}:{conversation_id.hex}", "checkpoint_ns": ""}}


@contextmanager
def _locked_checkpoint(checkpointer, thread_id):
    with _checkpoint_lock:
        if isinstance(checkpointer, PostgresSaver):
            with checkpointer.conn.transaction():
                checkpointer.conn.execute(
                    "SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s, 0))",
                    (thread_id,),
                )
                yield
        else:
            yield


def prepare_account(checkpointer, config, connection, question, *, can_read_accounts):
    """Resolve or update one account reference before the agent starts."""
    thread_id = config["configurable"]["thread_id"]
    supplied = {value for match in ACCOUNT_REFERENCE.findall(question) for value in match if value}
    with _locked_checkpoint(checkpointer, thread_id):
        saved = checkpointer.get(config)
        values = saved["channel_values"] if saved else {}
        previous = values.get("account_id")
        if supplied:
            account_id = next(iter(supplied)) if len(supplied) == 1 else None
            if can_read_accounts and account_id and ACCOUNT_ID.fullmatch(account_id):
                if account_visible(connection, account_id):
                    if values != {"account_id": account_id}:
                        if saved:
                            checkpointer.delete_thread(thread_id)
                        _remember_account(checkpointer, config, account_id)
                    return None
            if saved:
                checkpointer.delete_thread(thread_id)
            return None
        if (
            can_read_accounts and isinstance(previous, str) and ACCOUNT_ID.fullmatch(previous)
            and values == {"account_id": previous} and account_visible(connection, previous)
        ):
            return previous
        if saved:
            checkpointer.delete_thread(thread_id)
        return None


def _remember_account(checkpointer, config, account_id):
    checkpoint = empty_checkpoint()
    version = checkpointer.get_next_version(None, None)
    checkpoint["channel_values"] = {"account_id": account_id}
    checkpoint["channel_versions"] = {"account_id": version}
    checkpointer.put(config, checkpoint, {"source": "update", "step": 0}, {"account_id": version})
