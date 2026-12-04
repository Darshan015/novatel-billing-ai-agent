"""Standalone API checks with mocked providers. Pass redis to use Redis for counters."""

import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from time import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from jwt import InvalidTokenError
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from redis.exceptions import ConnectionError
from sqlalchemy.exc import SQLAlchemyError

from app import authorization, billing_agent, main
from tests.check_conversation_memory import HintModel


class ApiModel(HintModel):
    def _generate(self, messages, **kwargs):
        if isinstance(messages[-1], ToolMessage):
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Balance request finished."))])
        if messages[-1].content in {"Read own account", "Read other account"}:
            account = "ACC90001" if messages[-1].content == "Read own account" else "ACC90003"
            call = {"name": "get_outstanding_balance", "args": {"account_id": account}, "id": "balance"}
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[call]))])
        result = super()._generate(messages, **kwargs)
        result.generations[0].message.usage_metadata = {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16}
        return result


def check(use_redis):
    asha, cedar, unmapped, conversation = (uuid4() for _ in range(4))
    subjects = {"asha-fixture": asha, "cedar-fixture": cedar, "unmapped-fixture": unmapped}
    visible = {asha: "ACC90001", cedar: "ACC90003"}
    verify = Mock(side_effect=lambda token: (subjects[token], int(time()) + 60) if token in subjects else reject())
    lifecycle = []
    audit = []
    saver = InMemorySaver()
    saver.conn = Mock()
    prefix = f"novatel-api-check-{uuid4().hex}"
    begin_count = 0
    tool_failure = False

    @contextmanager
    def begin():
        nonlocal begin_count
        begin_count += 1
        subject = None

        def execute(statement, params):
            nonlocal subject
            if statement is authorization._SET_SUBJECT:
                subject = UUID(params["subject"])
            elif statement is authorization._LOOKUP_IDENTITY:
                assert subject == params["subject"]
                return SimpleNamespace(scalar_one_or_none=lambda: "customer" if subject in visible else None)
            elif statement is authorization._VISIBLE_ACCOUNT:
                return SimpleNamespace(scalar_one_or_none=lambda: int(params["account_id"] == visible[subject]) or None)
            elif statement is authorization._AUDIT:
                audit.append(params["outcome"])
            else:
                assert statement is billing_agent.BALANCE_SQL
                if tool_failure:
                    raise SQLAlchemyError("private failure")
                return SimpleNamespace(scalar_one=lambda: Decimal("24.50"))

        yield SimpleNamespace(execute=execute)

    @contextmanager
    def store():
        lifecycle.append("open store")
        try:
            yield saver
        finally:
            lifecycle.append("close store")

    def create_agent(engine, checkpointer):
        lifecycle.append("open agent")
        pipeline = Mock()
        pipeline.close.side_effect = lambda: lifecycle.append("close agent")
        return billing_agent.create_billing_agent(
            engine, model=ApiModel(responses=[]), knowledge_pipeline=pipeline, checkpointer=checkpointer,
        )

    def limiter(**kwargs):
        if not use_redis:
            kwargs.update(storage_uri="memory://", storage_options={})
        kwargs["key_prefix"] = prefix
        return real_limiter(**kwargs)

    def reject():
        raise InvalidTokenError

    engine = SimpleNamespace(begin=begin, dispose=lambda: lifecycle.append("dispose engine"))
    real_limiter = main.Limiter
    with (
        patch.dict("os.environ", {"CHAT_IP_RATE_LIMIT": "15/minute", "CHAT_USER_RATE_LIMIT": "4/minute"}),
        patch.object(main, "Limiter", side_effect=limiter),
        patch.object(main, "create_billing_engine", return_value=engine) as open_engine,
        patch.object(main, "check_billing_connection"),
        patch.object(main, "open_checkpoint_store", side_effect=store),
        patch.object(main, "create_billing_agent", side_effect=create_agent),
        patch.object(billing_agent, "verify_token_details", verify),
        TestClient(main.app) as client,
    ):
        def chat(token=None, question="And the balance?", *, caller=client, **body):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            return caller.post("/chat", headers=headers, json={"message": question, "conversation_id": str(conversation), **body})

        ping = Mock(return_value=True) if not use_redis else main.app.state.redis.ping
        with patch.object(main.app.state.redis, "ping", ping):
            if client.get("/health").status_code != 200:
                raise SystemExit("API check requires reachable Redis. Verify REDIS_URL and start Redis.")
            saver.conn.execute.assert_called_once_with("SELECT 1 FROM billing_memory.checkpoints LIMIT 0")
            with patch.object(saver.conn, "execute", side_effect=RuntimeError("private failure")):
                assert client.get("/health").json() == {"status": "unavailable"}
        with patch.object(main.app.state, "limit_user", wraps=main.app.state.limit_user) as user_gate:
            assert chat().status_code == chat("invalid").status_code == 401
            user_gate.assert_not_called()
            assert begin_count == 0
        assert chat("asha-fixture", conversation_id="invalid").json() == {"detail": "Invalid request"}
        assert chat("unmapped-fixture").status_code == 403
        before = verify.call_count
        original = chat("asha-fixture", "Use account ACC90001")
        assert original.status_code == 200, original.json()
        assert original.json()["input_tokens"] == 12
        assert original.json()["output_tokens"] == 4
        assert original.json()["latency_ms"] > 0
        assert verify.call_count == before + 1
        with ThreadPoolExecutor(max_workers=2) as workers:
            owner = workers.submit(chat, "asha-fixture")
            other = workers.submit(chat, "cedar-fixture")
            assert "ACC90001" in owner.result().json()["response"]
            assert other.result().json()["response"] == "No previous account"
        denied = chat("asha-fixture", "Read other account")
        assert denied.status_code == 403 and denied.json() == {"detail": "Access denied"}
        assert audit == ["DENIED"]
        assert chat("asha-fixture", "Read own account").json()["response"] == "Balance request finished."
        assert audit == ["DENIED", "SUCCESS"]
        assert chat("asha-fixture").status_code == 429
        assert chat("cedar-fixture").status_code == 200
        with patch.object(main.app.state.limiter.limiter, "hit", side_effect=ConnectionError("private failure")):
            with patch.object(main.app.state.redis, "ping", side_effect=ConnectionError("private failure")):
                assert client.get("/health").status_code == 503
            before = verify.call_count
            assert chat("cedar-fixture").json() == {"detail": "Service temporarily unavailable"}
            assert verify.call_count == before
        with patch.object(main.app.state.limiter.limiter, "hit", side_effect=[True, ConnectionError("private failure")]):
            database_calls = begin_count
            assert chat("cedar-fixture").status_code == 503
            assert verify.call_count == before + 1
            assert begin_count == database_calls
        for _ in range(4):
            assert chat("invalid").status_code == 401
        before = verify.call_count
        assert chat("invalid").status_code == 429
        assert verify.call_count == before
        open_engine.assert_called_once()
        tool_failure = True
        with TestClient(main.create_app(), client=("198.51.100.10", 50000)) as alternate:
            assert alternate.app.state.limiter is not main.app.state.limiter
            if use_redis:
                assert chat("asha-fixture", caller=alternate).status_code == 429
                assert chat("cedar-fixture", "Read own account", caller=alternate).status_code == 403
            else:
                assert chat("asha-fixture", "Read own account", caller=alternate).json() == {
                    "detail": "Service temporarily unavailable"
                }
        if use_redis:
            with TestClient(main.create_app()) as same_ip:
                assert chat("cedar-fixture", caller=same_ip).status_code == 429
                assert verify.call_count == before + 2
    assert lifecycle.count("open store") == lifecycle.count("close store") == (3 if use_redis else 2)
    assert lifecycle[-3:] == ["close agent", "close store", "dispose engine"]
    print(f"PASS: API lifecycle, single JWT check, HTTP errors, conversation isolation, token usage and both limits ({'Redis' if use_redis else 'in-memory counters'}).")


if __name__ == "__main__":
    check(sys.argv[1:] == ["redis"])
