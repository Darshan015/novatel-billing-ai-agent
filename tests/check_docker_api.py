"""Smoke-test the running deployment with synthetic Supabase access tokens."""

import argparse
import os
import re
from getpass import GetPassWarning, getpass
from urllib.parse import urlsplit
from uuid import uuid4
from warnings import catch_warnings, simplefilter

import httpx
from dotenv import load_dotenv

TOKEN_NAMES = ("NOVATEL_CUSTOMER_TOKEN", "NOVATEL_SUPPORT_TOKEN")


def hosted_origin(value):
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Hosted tests require an HTTPS origin.")
    return f"https://{url.netloc}"


def masked(prompt):
    with catch_warnings():
        simplefilter("error", GetPassWarning)
        return getpass(prompt)


def sign_in():
    load_dotenv()
    project = urlsplit(os.getenv("SUPABASE_URL", ""))
    if project.scheme != "https" or not project.hostname or project.username or project.password or project.path not in ("", "/") or project.query or project.fragment:
        raise SystemExit("Set SUPABASE_URL to the HTTPS origin of the Supabase project.")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or masked("Supabase publishable or anon key: ").strip()
    if not key:
        raise SystemExit("A Supabase publishable or anon key is required.")
    with httpx.Client(timeout=20) as client:
        for name, label in zip(TOKEN_NAMES, ("Synthetic Asha", "Synthetic support employee")):
            email = input(f"{label} email: ").strip()
            password = masked(f"{label} password: ")
            result = client.post(
                f"{project.scheme}://{project.netloc}/auth/v1/token",
                params={"grant_type": "password"}, headers={"apikey": key},
                json={"email": email, "password": password},
            )
            if result.status_code != 200:
                raise SystemExit(f"{label} sign-in failed (HTTP {result.status_code}).")
            os.environ[name] = result.json()["access_token"]


def check(port: int, *, url=None, fresh_tokens: bool = False, health_only: bool = False) -> None:
    origin = hosted_origin(url) if url else f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=origin, timeout=60, trust_env=False) as client:
        assert client.get("/health").status_code == 200, "Health probe failed"
        print("PASS: container health (HTTP 200)")
        if health_only:
            return
        if fresh_tokens:
            sign_in()
        conversation = str(uuid4())
        customer = os.getenv(TOKEN_NAMES[0], "").strip() or masked("Synthetic Asha access token: ").strip()
        employee = os.getenv(TOKEN_NAMES[1], "").strip() or masked("Synthetic support employee access token: ").strip()
        if not customer or not employee:
            raise SystemExit("Both synthetic access tokens are required.")

        def chat(label, token, question, session, expected):
            response = client.post(
                "/chat", headers={"Authorization": f"Bearer {token}"},
                json={"message": question, "conversation_id": session},
            )
            assert response.status_code == expected, f"{label}: expected HTTP {expected}, received {response.status_code}"
            payload = response.json()
            print(f"{label}: HTTP {expected}, client_ms={response.elapsed.total_seconds() * 1000:.3f}, "
                  f"server_ms={payload.get('latency_ms')}, "
                  f"input_tokens={payload.get('input_tokens')}, output_tokens={payload.get('output_tokens')}")
            return payload

        balance = chat("Customer balance", customer, "What is the live outstanding balance on ACC90001?", conversation, 200)
        assert re.search(r"\b906\.82\b", balance["response"]), "Expected synthetic balance was absent"
        case = chat("Customer follow-up", customer, "Check the status of case CASE12345.", conversation, 200)
        assert re.search(r"\bin[ _-]progress\b", case["response"], re.IGNORECASE), "Expected case status was absent"
        denied = chat("Customer account denial", customer, "What is the live outstanding balance on ACC90003?", conversation, 403)
        assert denied == {"detail": "Access denied"}, "Denial was not sanitized"
        support_session = str(uuid4())
        assigned = chat("Support assigned account", employee, "What is the live outstanding balance on ACC90001?", support_session, 200)
        assert re.search(r"\b906\.82\b", assigned["response"]), "Expected support balance was absent"
        denied = chat("Support unassigned account", employee, "What is the live outstanding balance on ACC90003?", support_session, 403)
        assert denied == {"detail": "Access denied"}, "Support denial was not sanitized"
        policy = r"\b5\s*(?:to|[-–—])\s*7\s+business days\b"
        question = "How long does an approved refund take?"
        customer_knowledge = chat("Customer knowledge", customer, question, conversation, 200)
        assert not re.search(policy, customer_knowledge["response"], re.IGNORECASE) and not re.search(
            r"\[S[0-9]+\]", customer_knowledge["response"]
        ), "Customer response disclosed the internal policy or cited a source"
        knowledge = chat("Support knowledge", employee, question, support_session, 200)
        assert re.search(policy, knowledge["response"], re.IGNORECASE)
        assert re.search(r"\[S[0-9]+\]", knowledge["response"]), "Expected knowledge source citation was absent"
        print("PASS: health, real Supabase JWTs, billing balance, multi-turn case status, denial, employee knowledge")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--url", help="Hosted HTTPS origin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sign-in", action="store_true")
    mode.add_argument("--health-only", action="store_true")
    args = parser.parse_args()
    try:
        check(args.port, url=args.url, fresh_tokens=args.sign_in, health_only=args.health_only)
    except GetPassWarning:
        raise SystemExit("Run the smoke test from an interactive terminal.") from None
    except (httpx.HTTPError, ValueError, KeyError):
        raise SystemExit("Smoke test stopped because a service request or response was invalid.") from None
    finally:
        for name in TOKEN_NAMES:
            os.environ.pop(name, None)
