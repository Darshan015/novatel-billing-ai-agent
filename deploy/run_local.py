"""Pass only runtime settings from the local environment to Docker."""

import os
import subprocess
from pathlib import Path

from dotenv import dotenv_values


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    file_settings = dotenv_values(root / ".env")
    keys = (
        "BILLING_DATABASE_URL", "CHECKPOINT_DATABASE_URL", "SUPABASE_URL",
        "JWT_ISSUER", "JWT_AUDIENCE", "JWT_ALGORITHM", "OPENAI_API_KEY",
        "OPENAI_LLM_MODEL", "COHERE_API_KEY", "RERANK_RELEVANCE_THRESHOLD",
        "BILLING_DB_POOL_SIZE", "BILLING_DB_MAX_OVERFLOW", "BILLING_DB_POOL_TIMEOUT",
        "BILLING_DB_POOL_PRE_PING", "BILLING_DB_POOL_RECYCLE",
        "CHAT_IP_RATE_LIMIT", "CHAT_USER_RATE_LIMIT",
    )
    settings = {key: value for key in keys if (value := os.getenv(key, file_settings.get(key)))}
    settings.update(
        REDIS_URL=os.getenv("NOVATEL_DOCKER_REDIS_URL", "redis://novatel-redis:6379/0"),
        NOVATEL_LOCAL_DOCKER_REDIS="1",
        PORT="8000",
    )
    args = [
        "docker", "run", "--rm", "-d", "--name", "novatel-billing", "--network", "novatel-local",
        "-p", "127.0.0.1:8000:8000",
    ]
    for key in settings:
        args.extend(["--env", key])
    subprocess.run([*args, "novatel-billing:d1"], env={**os.environ, **settings}, check=True, cwd=root)


if __name__ == "__main__":
    main()
