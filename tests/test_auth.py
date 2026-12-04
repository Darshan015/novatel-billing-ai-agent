import base64
import io
import json
import os
import time
from statistics import median
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import auth


@pytest.fixture
def tokens(monkeypatch):
    monkeypatch.setattr(auth, "load_dotenv", lambda *_: None)
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("JWT_ISSUER", "https://example.invalid/auth/v1")
    monkeypatch.setenv("JWT_AUDIENCE", "authenticated")
    monkeypatch.setenv("JWT_ALGORITHM", "ES256")
    auth._settings.cache_clear()
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update(kid="test-key", alg="ES256", use="sig")
    claims = {
        "iss": "https://example.invalid/auth/v1",
        "aud": "authenticated",
        "iat": int(time.time()) - 2,
        "exp": int(time.time()) + 60,
        "sub": str(uuid4()),
        "role": "authenticated",
        "user_metadata": {"role": "admin"},
    }

    def sign(payload=claims, kid="test-key"):
        return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": kid})

    try:
        yield claims, sign, json.dumps({"keys": [jwk]}).encode()
    finally:
        auth._settings.cache_clear()


@pytest.fixture
def jwks(tokens, monkeypatch):
    calls = []

    def retrieve(self, request, timeout):
        calls.append((request.full_url, timeout))
        return io.BytesIO(tokens[2])

    monkeypatch.setattr("urllib.request.OpenerDirector.open", retrieve)
    return calls


def test_valid_token_and_cached_jwks(tokens, jwks):
    claims, sign, _ = tokens
    token = sign()
    started = time.perf_counter()
    assert auth.verify_token(token) == UUID(claims["sub"])
    initial = (time.perf_counter() - started) * 1000
    cached = []
    for _ in range(30):
        started = time.perf_counter()
        assert auth.verify_token(token) == UUID(claims["sub"])
        cached.append((time.perf_counter() - started) * 1000)
    assert jwks == [("https://example.invalid/auth/v1/.well-known/jwks.json", 5)]
    print(f"Mock JWKS initial verification (n=1): {initial:.3f} ms")
    print(f"Mock JWKS cached verification median (n=30): {median(cached):.3f} ms")


@pytest.mark.parametrize(
    ("claim", "value"),
    [
        ("exp", 1), ("iss", "https://other.invalid/auth/v1"), ("aud", "other"),
        ("sub", "invalid"), ("role", "service_role"), ("iat", 2**40), ("iat", None),
    ],
)
def test_invalid_claim(tokens, jwks, claim, value):
    claims, sign, _ = tokens
    with pytest.raises(jwt.InvalidTokenError):
        auth.verify_token(sign({**claims, claim: value}))


@pytest.mark.parametrize("claim", ["exp", "iss", "aud", "iat", "sub", "role"])
def test_missing_claim(tokens, jwks, claim):
    claims, sign, _ = tokens
    with pytest.raises(jwt.InvalidTokenError):
        auth.verify_token(sign({key: value for key, value in claims.items() if key != claim}))


def test_tampered_token(tokens, jwks):
    claims, sign, _ = tokens
    header, _, signature = sign().split(".")
    payload = base64.urlsafe_b64encode(json.dumps({**claims, "sub": str(uuid4())}).encode()).decode().rstrip("=")
    with pytest.raises(jwt.InvalidTokenError):
        auth.verify_token(f"{header}.{payload}.{signature}")


def test_unknown_key(tokens, jwks):
    with pytest.raises(jwt.InvalidTokenError, match="Unknown"):
        auth.verify_token(tokens[1](kid="unknown"))


@pytest.mark.parametrize("algorithm", ["malformed", "HS256", "none"])
def test_rejected_before_key_lookup(tokens, jwks, algorithm):
    token = "malformed" if algorithm == "malformed" else jwt.encode(
        tokens[0], "x" * 32 if algorithm == "HS256" else None,
        algorithm=algorithm, headers={"kid": "test-key"},
    )
    with pytest.raises(jwt.InvalidTokenError):
        auth.verify_token(token)
    assert not jwks


@pytest.mark.parametrize("response", [None, b"invalid JSON", b'{"keys": []}'])
def test_key_provider_failure(tokens, monkeypatch, response):
    def retrieve(*args, **kwargs):
        if response is None:
            raise TimeoutError
        return io.BytesIO(response)

    monkeypatch.setattr("urllib.request.OpenerDirector.open", retrieve)
    with pytest.raises(auth.IdentityProviderError):
        auth.verify_token(tokens[1]())


@pytest.mark.skipif(os.getenv("RUN_SUPABASE_AUTH_TEST") != "1", reason="explicit live opt-in required")
def test_live_supabase_auth():
    import httpx

    auth._settings.cache_clear()
    try:
        client, _, _ = auth._settings()
        api_key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY")
        email = os.getenv("SUPABASE_TEST_EMAIL")
        password = os.getenv("SUPABASE_TEST_PASSWORD")
        if not all((api_key, email, password)):
            pytest.skip("synthetic user and public Supabase API key are required")
        auth_url = client.uri.removesuffix("/.well-known/jwks.json")
        try:
            response = httpx.post(
                f"{auth_url}/token",
                params={"grant_type": "password"},
                headers={"apikey": api_key},
                json={"email": email, "password": password},
                timeout=10,
            )
            response.raise_for_status()
            token = response.json()["access_token"]
            started = time.perf_counter()
            auth.verify_token(token)
            initial = (time.perf_counter() - started) * 1000
            cached = []
            for _ in range(30):
                started = time.perf_counter()
                auth.verify_token(token)
                cached.append((time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, KeyError, ValueError, jwt.InvalidTokenError, auth.IdentityProviderError):
            pytest.fail("Supabase sign-in or access-token verification failed", pytrace=False)
        print(f"Live initial verification (n=1): {initial:.3f} ms")
        print(f"Live cached verification median (n=30): {median(cached):.3f} ms")
    finally:
        auth._settings.cache_clear()
