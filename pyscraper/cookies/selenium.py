from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit

from .core import (
    SAME_SITE_TO_BROWSER,
    Cookie,
    CookieJar,
    is_ip_domain,
    normalize_host,
)


def _selenium_host_matches(host: str | None, cookie: Cookie) -> bool:
    if cookie.domain is None:
        return True
    return cookie.matches_host(host)


def load_selenium_cookies(
    cookies: Iterable[Mapping[str, Any]] | None,
    *,
    jar_cls: type[CookieJar] = CookieJar,
) -> CookieJar:
    result = jar_cls()
    for raw in cookies or ():
        domain = raw.get("domain")
        host_only = True
        if domain is not None:
            raw_domain = str(domain).strip()
            if not raw_domain.strip("."):
                continue
            host_only = not raw_domain.startswith(".")
        expires = raw.get("expiry", raw.get("expires"))
        try:
            result.add(
                Cookie(
                    name=raw.get("name", ""),
                    value=raw.get("value", ""),
                    domain=domain,
                    path=raw.get("path", "/"),
                    secure=raw.get("secure", False),
                    http_only=raw.get("httpOnly", False),
                    same_site=raw.get("sameSite"),
                    expires=expires,
                    host_only=host_only,
                )
            )
        except ValueError:
            continue
    return result


def dump_selenium_cookies(
    jar: CookieJar, url: str | None = None, now: float | None = None
) -> list[dict[str, Any]]:
    """Convert to Selenium ``add_cookie`` dictionaries.

    When ``url`` is supplied, only cookies assignable to that host (and
    usable on its scheme) are returned. Unscoped cookies are bound to that
    host as host-only cookies. Path restrictions are preserved in the
    dictionary rather than filtering by the current URL path.
    """
    if now is None:
        now = time.time()
    parsed = urlsplit(url) if url else None
    host = normalize_host(parsed.hostname) if parsed else None
    scheme = parsed.scheme.lower() if parsed else None
    result = []
    for cookie in jar:
        if cookie.is_expired(now):
            continue
        if url is not None:
            if not _selenium_host_matches(host, cookie):
                continue
            if cookie.secure and scheme != "https":
                continue
            if cookie.domain is None:
                if not host:
                    continue
                domain = host
                host_only = True
            else:
                domain = cookie.domain
                host_only = cookie.host_only or is_ip_domain(cookie.domain)
        else:
            if cookie.domain is None:
                raise ValueError("url is required to convert unscoped cookies for Selenium")
            domain = cookie.domain
            host_only = cookie.host_only or is_ip_domain(cookie.domain)

        entry = {
            "name": cookie.name,
            "value": cookie.value,
            "path": cookie.path,
            "domain": domain if host_only else "." + domain,
            "secure": cookie.secure,
        }
        if cookie.http_only:
            entry["httpOnly"] = True
        if cookie.same_site is not None:
            entry["sameSite"] = SAME_SITE_TO_BROWSER[cookie.same_site]
        if cookie.expires is not None:
            entry["expiry"] = int(cookie.expires)
        result.append(entry)
    return result
