"""Authenticated API for the NovaTel billing assistant."""

import json
import logging
import os
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Annotated
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from langchain_core.messages import AIMessage, ToolMessage
from limits import parse
from redis import ConnectionPool, Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.concurrency import run_in_threadpool

from app.auth import IdentityProviderError
from app.authorization import AuthorizationDenied
from app.billing_agent import create_billing_agent
from app.conversation_memory import check_checkpoint_connection, open_checkpoint_store
from app.database import check_billing_connection, create_billing_engine
from app.models import ChatRequest, ChatResponse, HealthResponse

logger = logging.getLogger("uvicorn.error")
bearer = HTTPBearer(auto_error=False)


def _open_resources(app: FastAPI, stack: ExitStack) -> None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    redis_endpoint = urlsplit(redis_url)
    local_docker_redis = (
        os.getenv("NOVATEL_LOCAL_DOCKER_REDIS") == "1"
        and redis_endpoint.hostname == "novatel-redis"
        and redis_endpoint.username is None and redis_endpoint.password is None
    )
    if not redis_endpoint.hostname or (
        redis_endpoint.scheme != "rediss" and (
            redis_endpoint.scheme != "redis"
            or (redis_endpoint.hostname not in {"localhost", "127.0.0.1", "::1"} and not local_docker_redis)
        )
    ):
        raise ValueError("Use rediss:// for remote Redis")
    ip_limit = os.getenv("CHAT_IP_RATE_LIMIT", "120/minute")
    user_limit = os.getenv("CHAT_USER_RATE_LIMIT", "20/minute")
    for limit in (ip_limit, user_limit):
        if parse(limit).amount < 1:
            raise ValueError("Rate limit must be positive")

    pool = ConnectionPool.from_url(redis_url, retry=Retry(NoBackoff(), 0))
    stack.callback(pool.disconnect)
    pool.connection_kwargs.update(socket_connect_timeout=2, socket_timeout=2)
    if redis_endpoint.scheme == "rediss":
        pool.connection_kwargs.update(ssl_cert_reqs="required", ssl_check_hostname=True)
    redis = Redis(connection_pool=pool)
    stack.callback(redis.close)
    # The two gates run explicitly so the IP gate can run before JWT or body parsing.
    limiter = Limiter(
        key_func=get_remote_address,
        storage_uri=f"{redis_endpoint.scheme}://localhost",
        storage_options={"connection_pool": pool},
        key_style="endpoint",
        key_prefix="novatel",
    )

    @limiter.limit(ip_limit)
    def limit_ip(request: Request):
        pass

    @limiter.limit(user_limit, key_func=lambda request: request.state.verified_subject.hex)
    def limit_user(request: Request):
        pass

    app.state.limiter = limiter
    app.state.limit_ip = limit_ip
    app.state.limit_user = limit_user
    app.state.redis = redis
    engine = create_billing_engine()
    stack.callback(engine.dispose)
    app.state.engine = engine
    app.state.checkpointer = stack.enter_context(open_checkpoint_store())
    app.state.agent = create_billing_agent(engine, checkpointer=app.state.checkpointer)
    stack.callback(app.state.agent.close)


@asynccontextmanager
async def lifespan(app: FastAPI):
    stack = ExitStack()
    try:
        try:
            await run_in_threadpool(_open_resources, app, stack)
        except Exception:
            raise RuntimeError("NovaTel services could not initialize") from None
        yield
    finally:
        try:
            await run_in_threadpool(stack.close)
        except Exception:
            logger.error("novatel_shutdown outcome=FAILED")


async def protect_chat(request: Request, call_next):
    path = request.scope["path"]
    if request.method != "POST" or path not in {"/chat", request.scope.get("root_path", "") + "/chat"}:
        return await call_next(request)
    request.state.started = perf_counter()
    try:
        await run_in_threadpool(request.app.state.limit_ip, request)
    except RateLimitExceeded:
        result = JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
    except Exception:
        result = JSONResponse({"detail": "Service temporarily unavailable"}, status_code=503)
    else:
        # SlowAPI marks a request after a decorator check. The user gate is a separate check.
        request.state._rate_limiting_complete = False
        result = await call_next(request)
    logger.info(
        "novatel_chat status=%d latency_ms=%.3f input_tokens=%s output_tokens=%s",
        result.status_code, (perf_counter() - request.state.started) * 1000,
        getattr(request.state, "input_tokens", None), getattr(request.state, "output_tokens", None),
    )
    return result


async def invalid_request(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Invalid request"}, status_code=422)


def health(request: Request, response: Response):
    try:
        check_billing_connection(request.app.state.engine)
        check_checkpoint_connection(request.app.state.checkpointer)
        if not request.app.state.redis.ping():
            raise RuntimeError
    except Exception:
        response.status_code = 503
        return HealthResponse(status="unavailable")
    return HealthResponse(status="healthy")


def chat(
    request: Request,
    body: ChatRequest,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    def limit_verified_subject(subject):
        request.state.verified_subject = subject
        request.app.state.limit_user(request)

    try:
        messages = request.app.state.agent(
            body.message, token=credentials.credentials if credentials else None,
            conversation_id=body.conversation_id, _on_verified=limit_verified_subject,
        )["messages"]
        model_messages = [message for message in messages if isinstance(message, AIMessage)]
        usage = [message.usage_metadata for message in model_messages if message.usage_metadata]
        request.state.input_tokens = sum(item["input_tokens"] for item in usage) if usage else None
        request.state.output_tokens = sum(item["output_tokens"] for item in usage) if usage else None
        for message in messages:
            if isinstance(message, ToolMessage) and message.artifact:
                error = json.loads(message.content).get("error")
                if error == "Access denied":
                    raise AuthorizationDenied
                if error and error.endswith("temporarily unavailable"):
                    raise RuntimeError
        final = next((message.text for message in reversed(model_messages) if not message.tool_calls), "")
        if not final:
            final = "Please ask for one billing operation at a time."
        return ChatResponse(
            response=final, conversation_id=body.conversation_id,
            latency_ms=round((perf_counter() - request.state.started) * 1000, 3),
            input_tokens=request.state.input_tokens, output_tokens=request.state.output_tokens,
        )
    except InvalidTokenError:
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}) from None
    except AuthorizationDenied:
        raise HTTPException(403, "Access denied") from None
    except RateLimitExceeded:
        raise HTTPException(429, "Rate limit exceeded") from None
    except IdentityProviderError:
        raise HTTPException(503, "Service temporarily unavailable") from None
    except Exception:
        raise HTTPException(503, "Service temporarily unavailable") from None


def create_app() -> FastAPI:
    api = FastAPI(title="NovaTel Billing API", lifespan=lifespan, redirect_slashes=False)
    api.middleware("http")(protect_chat)
    api.add_exception_handler(RequestValidationError, invalid_request)
    api.add_api_route("/health", health, methods=["GET"], response_model=HealthResponse)
    api.add_api_route("/chat", chat, methods=["POST"], response_model=ChatResponse)
    return api


app = create_app()
