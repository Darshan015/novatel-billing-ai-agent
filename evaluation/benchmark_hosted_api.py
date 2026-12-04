"""Measure hosted cold readiness separately from five warm chat requests."""

import argparse
from statistics import mean, median
from uuid import uuid4

import httpx

from tests.check_docker_api import hosted_origin, masked


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--cold", action="store_true", help="Probe readiness after confirmed suspension")
    args = parser.parse_args()
    try:
        with httpx.Client(base_url=hosted_origin(args.url), timeout=120, trust_env=False) as client:
            if args.cold:
                response = client.get("/health")
                print(f"Cold readiness probe: HTTP {response.status_code}, client_ms={response.elapsed.total_seconds() * 1000:.3f}")
                if response.status_code != 200:
                    raise SystemExit(1)
                return
            token = masked("Synthetic Supabase access token: ").strip()
            if not token:
                raise SystemExit("An access token is required.")
            if client.get("/health").status_code != 200:
                raise SystemExit("Hosted health check failed.")
            conversation = str(uuid4())
            client_ms, server_ms, usage = [], [], []
            for i in range(5):
                response = client.post("/chat", headers={"Authorization": f"Bearer {token}"},
                                       json={"message": "Hello", "conversation_id": conversation})
                if response.status_code != 200:
                    raise SystemExit(f"Warm request {i + 1} failed (HTTP {response.status_code}).")
                client_ms.append(response.elapsed.total_seconds() * 1000)
                result = response.json()
                if result.get("latency_ms") is not None:
                    server_ms.append(result["latency_ms"])
                if result.get("input_tokens") is not None and result.get("output_tokens") is not None:
                    usage.append((result["input_tokens"], result["output_tokens"]))
            for label, samples in (("Client", client_ms), ("Server", server_ms)):
                if samples:
                    print(f"{label} warm latency (n={len(samples)}): mean {mean(samples):.3f} ms, P50 {median(samples):.3f} ms")
            print(f"Provider tokens (n={len(usage)}): input {sum(i for i, _ in usage)}, output {sum(o for _, o in usage)}"
                  if usage else "Provider tokens unavailable.")
    except (httpx.HTTPError, ValueError):
        raise SystemExit("Benchmark request or input could not be processed.") from None


if __name__ == "__main__":
    main()
