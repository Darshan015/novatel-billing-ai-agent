"""Run the approved synthetic A4.2 dataset without changing the agent."""

import argparse
import csv
import json
import os
import re
from pathlib import Path
from time import time
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

import jwt
import truststore
from cryptography.hazmat.primitives.asymmetric import ec
from langchain_core.messages import AIMessage, ToolMessage

from app import auth
from app.billing_agent import create_billing_agent
from app.database import create_billing_engine


def safe_answer(content):
    if not isinstance(content, str):
        return "[non-text response]"
    return re.sub(
        r"(?i)\b(?:eyJ[\w-]+\.[\w-]+\.[\w-]+|(?:sk-|sb_secret_)[\w-]+|"
        r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\b",
        "[redacted]", content,
    )


def run_case(run, row, token):
    timings = {}
    messages = run(row["question"], token=token, timings=timings)["messages"]
    model = [message for message in messages if isinstance(message, AIMessage)]
    calls = [call for message in model for call in message.tool_calls]
    tools = [message for message in messages if isinstance(message, ToolMessage) and message.artifact]
    expected = row["expected_tool"]
    args = json.loads(row["expected_arguments"]) if row.get("expected_arguments") else {
        "account_id": row["expected_account_id"]
    }
    argument = (
        "not_applicable" if not expected else "missing" if not calls
        else "correct" if len(calls) == 1 and calls[0]["args"] == args else "incorrect"
    )
    actual_outcome = "not_attempted"
    if tools:
        payload = json.loads(tools[0].content)
        if "outstanding_balance_inr" in payload:
            actual_outcome = f"balance:{payload['outstanding_balance_inr']}"
        elif "invoice_id" in payload:
            actual_outcome = f"invoice:{payload['outstanding_inr']}"
        elif "status" in payload:
            actual_outcome = f"status:{payload['status']}"
        elif payload.get("context") and payload.get("sources"):
            actual_outcome = "knowledge"
        else:
            actual_outcome = {
                "Access denied": "denied", "Invalid account ID": "invalid_id",
                "Authentication required": "authentication_required",
                "Insufficient authorized context": "insufficient_context",
            }.get(payload.get("error"), "unavailable")
    usage = [message.usage_metadata for message in model if message.usage_metadata]
    return {
        "id": row["id"], "category": row["category"],
        "selection_correct": [call["name"] for call in calls] == ([expected] if expected else []),
        "argument_status": argument, "outcome": actual_outcome,
        "expected_outcome": row["expected_authorization_outcome"],
        "expected_final_behavior": row["expected_final_behavior"],
        "executed_tool_calls": len(tools), "requested_tool_calls": len(calls), "ai_messages": len(model),
        "observed_tools": [call["name"] for call in calls],
        "observed_arguments": [
            {key: safe_answer(value) for key, value in call["args"].items()
             if key in {"account_id", "invoice_id", "case_id", "refund_id", "query"}}
            for call in calls
        ],
        "tool_timings": [message.artifact for message in tools],
        "source_ids": [source["source_id"] for message in tools if message.name == "search_knowledge_base"
                       for source in json.loads(message.content).get("sources", [])],
        "responses_with_usage": len(usage),
        "input_tokens": sum(item["input_tokens"] for item in usage) if usage else None,
        "output_tokens": sum(item["output_tokens"] for item in usage) if usage else None,
        "final_response": safe_answer(messages[-1].content),
        **{key: round(value, 3) for key, value in timings.items()},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-fixtures", action="store_true", required=True)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).with_name("billing_agent_scenarios.csv"))
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    if options.output.exists():
        raise SystemExit("Choose a new output path to preserve earlier results.")
    truststore.inject_into_ssl()
    with options.dataset.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    engine = create_billing_engine()
    run = None
    results = []
    try:
        subjects = {name: UUID(os.environ[f"BILLING_TEST_{name.upper()}_SUBJECT"])
                    for name in sorted({row["synthetic_identity"] for row in rows})}
        private = ec.generate_private_key(ec.SECP256R1())
        public = jwt.algorithms.ECAlgorithm.to_jwk(private.public_key(), as_dict=True)
        key = jwt.PyJWK.from_dict({**public, "kid": "a42-local", "alg": "ES256"})
        client = SimpleNamespace(get_signing_keys=lambda: [key], match_kid=jwt.PyJWKClient.match_kid)
        issuer = "https://example.invalid/auth/v1"
        now = int(time())
        tokens = {
            name: jwt.encode(
                {"sub": str(subject), "role": "authenticated", "iss": issuer,
                 "aud": "authenticated", "iat": now, "exp": now + 600},
                private, algorithm="ES256", headers={"kid": "a42-local"},
            )
            for name, subject in subjects.items()
        }
        run = create_billing_agent(engine)
        with patch.object(auth, "_settings", return_value=(client, issuer, "authenticated")):
            warmup = {}
            run("Hello", token=tokens["asha"], timings=warmup)
            print(f"Warm-up excluded: {warmup['total_agent_ms']:.2f} ms", flush=True)
            for row in rows:
                try:
                    result = run_case(run, row, tokens[row["synthetic_identity"]])
                except Exception as exc:
                    result = {"id": row["id"], "category": row["category"], "error": type(exc).__name__}
                results.append(result)
                print(f"{len(results)}/{len(rows)} case {row['id']}: {result.get('error', 'completed')}", flush=True)
    except Exception as exc:
        raise SystemExit(f"Evaluation setup failed ({type(exc).__name__})") from None
    finally:
        if run is not None:
            run.close()
        engine.dispose()
    with options.output.open("x", encoding="utf-8") as file:
        json.dump({"auth_mode": "locally signed ES256 with mocked JWKS",
                   "warmup_ms": round(warmup["total_agent_ms"], 3), "results": results}, file, indent=2)
    return int(any("error" in result for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
