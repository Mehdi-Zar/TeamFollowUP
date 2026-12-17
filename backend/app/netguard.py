"""Outbound requests the admin configures (IdP discovery, JWKS, metadata): only
http(s), and never the link-local range where cloud metadata services answer
(169.254.169.254 hands out the instance's credentials). Checked on every
request, redirects included.

Loopback and private addresses stay allowed: a local or in-cluster IdP is a
normal setup (the SSO bench runs Keycloak on localhost). The same check guards
the SMTP, LDAP and syslog hosts. A host that does not resolve is refused.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

_BLOCKED = [ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("fe80::/10"),
            ipaddress.ip_network("0.0.0.0/32"), ipaddress.ip_network("::/128")]


class BlockedURL(ValueError):
    """The URL points somewhere the app must not fetch."""


def _resolve(host: str, port: int) -> set[str]:
    """Addresses ``host`` resolves to. Raises socket.gaierror when it does not."""
    return {i[4][0] for i in socket.getaddrinfo(host, port)}


def _blocked(addr: str) -> bool:
    """Whether ``addr`` falls in a blocked range. An IPv4-mapped IPv6 address
    (::ffff:169.254.169.254) is checked as the IPv4 address it reaches."""
    ip = ipaddress.ip_address(addr.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip.version == net.version and ip in net for net in _BLOCKED)


def _check(host: str, port: int, refused: str) -> None:
    """Resolve ``host`` and refuse it when any address is blocked. A name that
    does not resolve is refused too (fail closed): nothing proves where it
    would lead once the request resolves it again."""
    try:
        addrs = _resolve(host, port)
    except (socket.gaierror, UnicodeError, OSError):
        raise BlockedURL(f"{refused} (nom introuvable) : {host}")
    for a in addrs:
        if _blocked(a):
            raise BlockedURL(f"{refused} (adresse réservée) : {host}")


def check_outbound_url(url: str) -> None:
    """Raise BlockedURL unless ``url`` is http(s) to a host outside the blocked
    ranges (the host is resolved: a name pointing at the metadata IP is refused)."""
    parts = urlsplit(url or "")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedURL(f"URL refusée (http ou https attendu) : {url}")
    _check(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), "URL refusée")


def check_outbound_host(host: str, port: int) -> None:
    """The same rule for a bare host (an LDAP, SMTP or syslog server):
    BlockedURL when it resolves into the blocked ranges or does not resolve."""
    if not host:
        raise BlockedURL("Hôte manquant")
    _check(host, port, "Hôte refusé")


def guarded_client(**kwargs):
    """An httpx.Client that checks every outgoing request, redirects included."""
    import httpx

    def _hook(request):
        check_outbound_url(str(request.url))

    hooks = kwargs.pop("event_hooks", {}) or {}
    hooks.setdefault("request", []).append(_hook)
    return httpx.Client(event_hooks=hooks, **kwargs)
