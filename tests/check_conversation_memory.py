"""Standalone conversation isolation checks. Use postgres for a provisioned store."""

import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import count
from statistics import mean, median, quantiles
from threading import Event
from time import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

from jwt import InvalidTokenError
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from app import authorization, billing_agent
from app.conversation_memory import conversation_config, open_checkpoint_store
from tests.check_billing_agent import ScriptedModel


class HintModel(ScriptedModel):
    def _generate(self, messages, **kwargs):
        if messages[-1].content.startswith("Use account"):
            if messages[-1].content.endswith("while paused"):
                _entered_model.set()
                assert _release_model.wait(5)
            content = "Old protected balance marker"
        else:
            assert not any("Old protected balance marker" in str(m.content) for m in messages)
            content = next(
                (m.content for m in messages if str(m.content).startswith("Previously supplied account reference")),
                "No previous account",
            )
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])


_entered_model, _release_model = Event(), Event()


def check(open_store):
    asha, cedar, conversation = uuid4(), uuid4(), uuid4()
    tokens = {"synthetic-asha-token": asha, "synthetic-cedar-token": cedar}
    visible = {asha: {"ACC90001"}, cedar: {"ACC90003"}}
    config = conversation_config(asha, conversation)
    requests = count()
    samples = []

    def verify(token):
        if token not in tokens:
            raise InvalidTokenError
        return tokens[token], int(time()) + 60

    class Engine:
        @contextmanager
        def begin(self):
            subject = None

            def execute(statement, params):
                nonlocal subject
                if statement is authorization._SET_SUBJECT:
                    subject = UUID(params["subject"])
                elif statement is authorization._LOOKUP_IDENTITY:
                    assert subject == params["subject"]
                    return SimpleNamespace(scalar_one_or_none=lambda: "customer")
                else:
                    assert statement is authorization._VISIBLE_ACCOUNT
                    return SimpleNamespace(scalar_one_or_none=lambda: 1 if params["account_id"] in visible[subject] else None)

            yield SimpleNamespace(execute=execute)

    @contextmanager
    def start():
        with open_store() as saver:
            run = billing_agent.create_billing_agent(
                Engine(), model=HintModel(responses=[]), knowledge_pipeline=Mock(), checkpointer=saver,
            )
            try:
                yield saver, run
            finally:
                run.close()

    def ask(run, token, question):
        next(requests)
        timings = {}
        result = run(question, token=token, conversation_id=conversation, timings=timings)
        samples.append(timings["checkpoint_ms"])
        return result["messages"][-1].content

    with patch.object(billing_agent, "verify_token_details", side_effect=verify) as verified:
        with start() as (saver, run):
            assert ask(run, "synthetic-asha-token", "Use account ACC90001") == "Old protected balance marker"
            assert saver.get(config)["channel_values"] == {"account_id": "ACC90001"}
            assert all(marker not in repr(saver.get(config)) for marker in (
                "synthetic-asha-token", "Use account", "Old protected balance marker",
            ))
            assert "ACC90001" in ask(run, "synthetic-asha-token", "And the balance?")

        # Start a new agent. In PostgreSQL mode this opens a fresh saver and connection.
        with start() as (saver, run):
            try:
                assert "ACC90001" in ask(run, "synthetic-asha-token", "And the balance?")
                with ThreadPoolExecutor(max_workers=2) as workers:
                    owner = workers.submit(ask, run, "synthetic-asha-token", "And the balance?")
                    other = workers.submit(ask, run, "synthetic-cedar-token", "And the balance?")
                    assert "ACC90001" in owner.result()
                    assert other.result() == "No previous account"

                for replacement in ("ACC90003", "ACC-90003", "ACC90O03", "XYZ90003", "invalid"):
                    ask(run, "synthetic-asha-token", "Use account ACC90001")
                    assert ask(run, "synthetic-asha-token", f"Check account ID {replacement}") == "No previous account"
                    assert ask(run, "synthetic-asha-token", "And the balance?") == "No previous account"
                    assert saver.get(config) is None

                _entered_model.clear()
                _release_model.clear()
                with ThreadPoolExecutor(max_workers=2) as workers:
                    earlier = workers.submit(ask, run, "synthetic-asha-token", "Use account ACC90001 while paused")
                    try:
                        assert _entered_model.wait(5)
                        assert ask(run, "synthetic-asha-token", "Check account ACC90003") == "No previous account"
                    finally:
                        _release_model.set()
                    earlier.result()
                assert ask(run, "synthetic-asha-token", "And the balance?") == "No previous account"
                assert saver.get(config) is None

                ask(run, "synthetic-asha-token", "Use account ACC90001")
                visible[asha].clear()
                assert ask(run, "synthetic-asha-token", "And the balance?") == "No previous account"
                assert saver.get(config) is None
                try:
                    ask(run, "invalid", "And the balance?")
                except InvalidTokenError:
                    pass
                else:
                    raise AssertionError("Conversation request bypassed JWT verification")
                assert verified.call_count == next(requests)
            finally:
                saver.delete_thread(config["configurable"]["thread_id"])
    p95 = quantiles(samples, n=100, method="inclusive")[94]
    print(
        f"Checkpoint phase (n={len(samples)}): mean {mean(samples):.3f} ms; "
        f"median {median(samples):.3f} ms; P95 {p95:.3f} ms"
    )
    print("PASS: new agent, multi-turn context, concurrent isolation, revoked and stale reference purge, safe checkpoint payload.")


if __name__ == "__main__":
    if sys.argv[1:] == ["postgres"]:
        @contextmanager
        def open_verified_postgres():
            with open_checkpoint_store() as saver:
                access = saver.conn.execute("""
                    SELECT NOT has_database_privilege(current_user, current_database(), 'CREATE')
                       AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.pg_namespace
                           WHERE nspname !~ '^pg_(temp|toast_temp)_[0-9]+$'
                             AND has_schema_privilege(current_user, oid, 'CREATE')
                       )
                       AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.pg_class
                           WHERE oid IN ('public.langchain_pg_embedding'::regclass,
                                         'public.langchain_pg_collection'::regclass)
                             AND (
                                 has_any_column_privilege(current_user, oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                                 OR has_table_privilege(current_user, oid, 'DELETE,TRUNCATE,TRIGGER')
                             )
                       ) AS restricted
                """).fetchone()
                assert access["restricted"], "Checkpoint login can create permanent objects or access retrieval tables"
                rows = saver.conn.execute("""
                    SELECT c.relname, v.operation
                    FROM pg_catalog.pg_class AS c
                    CROSS JOIN (VALUES ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'),
                                       ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')) AS v(operation)
                    WHERE c.relnamespace = 'billing_memory'::regnamespace AND c.relkind = 'r'
                      AND pg_catalog.has_table_privilege(current_user, c.oid, v.operation)
                """).fetchall()
                assert { (row["relname"], row["operation"]) for row in rows } == {
                    ("checkpoints", "SELECT"), ("checkpoints", "INSERT"),
                    ("checkpoints", "UPDATE"), ("checkpoints", "DELETE"),
                    ("checkpoint_blobs", "SELECT"), ("checkpoint_blobs", "DELETE"),
                    ("checkpoint_writes", "SELECT"), ("checkpoint_writes", "DELETE"),
                }, "Checkpoint runtime grants differ from the reviewed permissions"
                yield saver

        try:
            check(open_verified_postgres)
        except (ValueError, RuntimeError) as exc:
            raise SystemExit(str(exc)) from None
        print("PASS: checkpoint survived opening a fresh PostgreSQL saver and connection.")
    elif not sys.argv[1:]:
        saver = InMemorySaver()

        @contextmanager
        def open_memory():
            yield saver

        check(open_memory)
    else:
        raise SystemExit("Usage: python -m tests.check_conversation_memory [postgres]")
