"""Validation for user-configured endpoints that must stay on the local network."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit, urlunsplit


def validate_local_endpoint(value: str | None) -> str:
    endpoint = (value or "").strip()
    if not endpoint:
        return ""
    parsed = urlsplit(endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Informe uma URL HTTP(S) local válida, sem usuário ou senha.")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("A porta do endpoint local é inválida.") from exc
    host = parsed.hostname.lower().rstrip(".")
    is_local_name = host == "localhost" or host.endswith(".localhost") or host.endswith(".local")
    try:
        address = ipaddress.ip_address(host)
        is_local_ip = address.is_loopback or address.is_private or address.is_link_local
    except ValueError:
        is_local_ip = False
    if not (is_local_name or is_local_ip):
        raise ValueError("Use um endpoint local (localhost, IP privado ou domínio .local).")
    return urlunsplit(parsed)
