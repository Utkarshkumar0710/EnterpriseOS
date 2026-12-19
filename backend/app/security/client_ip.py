"""Trusted-proxy-aware client IP resolution without blind header trust."""

import ipaddress
from collections.abc import Sequence

IPAddr = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNet = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse_ip(raw: str | None) -> IPAddr | None:
    if not raw:
        return None
    candidate = raw.strip()
    if not candidate:
        return None
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def _parse_trusted_networks(cidrs: Sequence[str]) -> list[IPNet]:
    networks: list[IPNet] = []
    for cidr in cidrs:
        cleaned = cidr.strip()
        if cleaned:
            networks.append(ipaddress.ip_network(cleaned, strict=False))
    return networks


def _is_trusted(addr: IPAddr, trusted_nets: Sequence[IPNet]) -> bool:
    return any(addr in net for net in trusted_nets)


def resolve_client_ip(
    peer_ip: str | None,
    *,
    x_forwarded_for: str | None = None,
    x_real_ip: str | None = None,
    trusted_proxy_cidrs: Sequence[str] = (),
) -> str:
    """Resolve client IP safely, trusting forwarded headers only from trusted proxies."""
    peer_addr = _parse_ip(peer_ip)
    if peer_addr is None:
        return "unknown"

    trusted_nets = _parse_trusted_networks(trusted_proxy_cidrs)
    if not trusted_nets or not _is_trusted(peer_addr, trusted_nets):
        return str(peer_addr)

    if x_forwarded_for:
        hops = [part.strip() for part in x_forwarded_for.split(",")]
        parsed_hops: list[IPAddr] = []
        for hop in hops:
            parsed = _parse_ip(hop)
            if parsed is None:
                # Reject malformed X-Forwarded-For chains safely.
                return str(peer_addr)
            parsed_hops.append(parsed)

        for addr in reversed(parsed_hops):
            if not _is_trusted(addr, trusted_nets):
                return str(addr)
        return str(parsed_hops[0])

    if x_real_ip:
        real_addr = _parse_ip(x_real_ip)
        if real_addr is not None:
            return str(real_addr)

    return str(peer_addr)
