"""Check the forwarding-header trust boundary used by the Docker entry point."""

from starlette.responses import JSONResponse
from starlette.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.serve import trusted_proxies


async def show_client(scope, receive, send):
    await JSONResponse({"ip": scope["client"][0]})(scope, receive, send)


def check():
    trusted = trusted_proxies("10.0.0.8, 10.1.0.0/24")
    app = ProxyHeadersMiddleware(show_client, trusted_hosts=trusted)
    headers = {"X-Forwarded-For": "192.0.2.123, 198.51.100.42, 10.1.0.8"}
    direct = TestClient(app, client=("203.0.113.70", 1234))
    assert direct.get("/", headers=headers).json() == {"ip": "203.0.113.70"}
    proxy = TestClient(app, client=("10.0.0.8", 1234))
    assert proxy.get("/", headers=headers).json() == {"ip": "198.51.100.42"}
    assert proxy.get("/", headers={"CF-Connecting-IP": "192.0.2.123"}).json() == {"ip": "10.0.0.8"}
    for value in ("*", "0.0.0.0/0", "::/0", "render-proxy"):
        try:
            trusted_proxies(value)
        except ValueError:
            continue
        raise AssertionError("An unrestricted or invalid proxy value was accepted")
    print("PASS: direct spoofing ignored, trusted chain resolved right-to-left, wildcard trust rejected")


if __name__ == "__main__":
    check()
