"""Container entry point for one Uvicorn process."""

import os
from ipaddress import ip_network

import uvicorn


def trusted_proxies(value: str) -> str:
    peers = [peer.strip() for peer in value.split(",") if peer.strip()]
    for peer in peers:
        if ip_network(peer, strict=False).prefixlen == 0:
            raise ValueError("Use specific reverse-proxy IPs or CIDRs")
    return ",".join(peers)


def main() -> None:
    try:
        allowed = trusted_proxies(os.getenv("FORWARDED_ALLOW_IPS", ""))
    except ValueError:
        raise SystemExit("FORWARDED_ALLOW_IPS requires specific IPs or CIDRs.") from None
    uvicorn.run(
        "app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")),
        workers=1, proxy_headers=bool(allowed), forwarded_allow_ips=allowed, access_log=False,
    )


if __name__ == "__main__":
    main()
