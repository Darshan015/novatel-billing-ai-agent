"""Five sequential live chat requests using a synthetic Supabase user."""

from getpass import getpass
from statistics import mean, median
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def main():
    with TestClient(app) as client:
        if client.get("/health").status_code != 200:
            raise SystemExit("Benchmark requires healthy billing, checkpoint and Redis services.")
        token = getpass("Synthetic Supabase access token: ")
        conversation_id = str(uuid4())
        samples = []
        usage = []
        for index in range(5):
            response = client.post(
                "/chat", headers={"Authorization": f"Bearer {token}"},
                json={"message": "Hello", "conversation_id": conversation_id},
            )
            if response.status_code != 200:
                raise SystemExit(f"Benchmark stopped on request {index + 1} (HTTP {response.status_code}).")
            result = response.json()
            samples.append(result["latency_ms"])
            if result["input_tokens"] is not None and result["output_tokens"] is not None:
                usage.append((result["input_tokens"], result["output_tokens"]))
        print(f"Server request latency (n={len(samples)}): mean {mean(samples):.3f} ms, P50 {median(samples):.3f} ms")
        print(f"Provider tokens (n={len(usage)}): input {sum(i for i, _ in usage)}, output {sum(o for _, o in usage)}")


if __name__ == "__main__":
    main()
