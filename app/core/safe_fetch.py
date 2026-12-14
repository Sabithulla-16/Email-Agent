"""SSRF-safe outbound HTTP fetcher for email-derived URLs."""

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
import structlog

logger = structlog.get_logger("app.core.safe_fetch")

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "instance-data",
    }
)


def resolve_safe_public_ip(url: str) -> tuple[bool, str | None, str | None, str | None]:
    """Validate HTTPS URL, reject private/loopback/metadata hosts, and pin IP.

    Returns (ok, ip_str, hostname, rejection_reason).
    """
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() != "https":
            return False, None, None, f"disallowed_scheme:{parsed.scheme}"
        if not parsed.hostname:
            return False, None, None, "missing_hostname"
        host_lower = parsed.hostname.lower().rstrip(".")
        if host_lower in _BLOCKED_HOSTNAMES or host_lower.endswith(".local"):
            return False, None, None, f"blocked_hostname:{host_lower}"

        infos = socket.getaddrinfo(parsed.hostname, None)
        first_ip: str | None = None
        for info in infos:
            ip_str = str(info[4][0])
            ip_obj = ipaddress.ip_address(ip_str)
            if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
                ip_obj = ip_obj.ipv4_mapped
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_reserved
                or ip_obj.is_multicast
                or ip_obj.is_unspecified
            ):
                return False, None, None, f"disallowed_ip:{ip_obj}"
            if first_ip is None:
                first_ip = str(ip_obj)
        if first_ip is None:
            return False, None, None, "no_dns_records"
        return True, first_ip, parsed.hostname, None
    except Exception as exc:
        return False, None, None, f"resolution_error:{exc}"


def is_safe_public_url(url: str) -> bool:
    """Validate that URL is HTTPS and resolves only to public IPs."""
    ok, _, _, _ = resolve_safe_public_ip(url)
    return ok


async def safe_fetch(
    url: str,
    *,
    method: str = "GET",
    data: dict[str, str] | None = None,
    timeout_seconds: float = 5.0,
    max_redirects: int = 3,
    client: httpx.AsyncClient | None = None,
) -> httpx.Response | None:
    """Fetch an email-derived HTTPS URL with DNS-rebinding pinning and per-hop SSRF checks.

    Returns None on SSRF rejection or network failure (never raises to caller).
    """
    ok, cur_ip, cur_host, reason = resolve_safe_public_ip(url)
    if not ok or not cur_ip or not cur_host:
        logger.warning("ssrf_fetch_blocked", url=url, reason=reason)
        return None

    async def _do_fetch(http_client: httpx.AsyncClient) -> httpx.Response | None:
        current_url = url
        ip_addr = cur_ip
        hostname = cur_host
        resp: httpx.Response | None = None

        for hop in range(max_redirects + 1):
            parsed_cur = urlparse(current_url)
            port_suffix = f":{parsed_cur.port}" if parsed_cur.port else ""
            ip_host = f"[{ip_addr}]" if ":" in ip_addr else ip_addr
            pinned_url = parsed_cur._replace(netloc=f"{ip_host}{port_suffix}").geturl()
            req_headers = {"Host": hostname}
            req_ext = {"sni_hostname": hostname}

            if method.upper() == "POST":
                resp = await http_client.post(
                    pinned_url,
                    data=data,
                    headers=req_headers,
                    extensions=req_ext,
                )
            else:
                resp = await http_client.get(
                    pinned_url,
                    headers=req_headers,
                    extensions=req_ext,
                )

            if resp.status_code in (301, 302, 303, 307, 308):
                if hop >= max_redirects:
                    logger.warning("ssrf_max_redirects_exceeded", url=current_url)
                    return None
                loc = resp.headers.get("location", "")
                next_url = urljoin(current_url, loc)
                n_ok, n_ip, n_host, n_reason = resolve_safe_public_ip(next_url)
                if not n_ok or not n_ip or not n_host:
                    logger.warning("ssrf_redirect_blocked", target=next_url, reason=n_reason)
                    return None
                current_url = next_url
                ip_addr = n_ip
                hostname = n_host
                continue
            return resp
        return resp

    try:
        if client is not None:
            return await _do_fetch(client)
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as http_cli:
            return await _do_fetch(http_cli)
    except Exception as exc:
        logger.warning("ssrf_safe_fetch_error", url=url, error=str(exc))
        return None
