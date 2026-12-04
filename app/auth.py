"""Verify Supabase access tokens before entering any traced application flow."""

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from dotenv import load_dotenv
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWTError


class IdentityProviderError(RuntimeError):
    """The configured identity provider could not supply usable signing keys."""


@lru_cache(maxsize=1)
def _settings() -> tuple[PyJWKClient, str, str]:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    base_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    try:
        endpoint = urlsplit(base_url)
        valid_origin = (
            endpoint.scheme == "https"
            and endpoint.hostname
            and not (endpoint.username or endpoint.password or endpoint.path or endpoint.query or endpoint.fragment)
        )
    except ValueError:
        valid_origin = False
    if not valid_origin or os.getenv("JWT_ALGORITHM", "ES256") != "ES256":
        raise IdentityProviderError("Configure an HTTPS Supabase origin and ES256 signing")

    auth_url = f"{base_url}/auth/v1"
    issuer = os.getenv("JWT_ISSUER") or auth_url
    audience = os.getenv("JWT_AUDIENCE") or "authenticated"
    return PyJWKClient(f"{auth_url}/.well-known/jwks.json", lifespan=300, timeout=5), issuer, audience


def verify_token_details(token: str) -> tuple[UUID, int]:
    """Return the verified subject and signed expiry."""
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "ES256" or not isinstance(kid, str) or not kid:
            raise InvalidTokenError
    except (InvalidTokenError, TypeError, ValueError, RecursionError):
        raise InvalidTokenError("Invalid access token") from None

    client, issuer, audience = _settings()
    try:
        keys = [
            key for key in client.get_signing_keys()
            if key.algorithm_name == "ES256"
            and isinstance(key.key, ec.EllipticCurvePublicKey)
            and isinstance(key.key.curve, ec.SECP256R1)
        ]
    except (PyJWTError, OSError, TypeError, ValueError, RecursionError):
        raise IdentityProviderError("Supabase signing keys are unavailable") from None
    if not keys:
        raise IdentityProviderError("Supabase did not publish a usable ES256 signing key")
    signing_key = client.match_kid(keys, kid)
    if signing_key is None:
        raise InvalidTokenError("Unknown access-token signing key")

    try:
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["exp", "iss", "aud", "iat", "sub", "role"]},
        )
        if claims["role"] != "authenticated" or any(type(claims[key]) is not int for key in ("iat", "exp")):
            raise InvalidTokenError
        return UUID(claims["sub"]), claims["exp"]
    except (InvalidTokenError, TypeError, ValueError, OverflowError, RecursionError):
        raise InvalidTokenError("Invalid access token") from None


def verify_token(token: str) -> UUID:
    """Return only the verified subject. Billing authorization is a separate step."""
    return verify_token_details(token)[0]
