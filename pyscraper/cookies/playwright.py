from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote, urlsplit

from .core import (
    SAME_SITE_TO_BROWSER,
    Cookie,
    CookieJar,
    default_cookie_path,
    is_ip_domain,
    normalize_host,
)


def _playwright_cookie_url(scheme: str, host: str, cookie_path: str) -> str:
    host = normalize_host(host)
    netloc = f"[{host}]" if ":" in host else host
    if cookie_path == "/":
        url_path = "/"
    elif cookie_path.endswith("/"):
        url_path = cookie_path + "/placeholder"
    else:
        url_path = cookie_path + "/placeholder"
    path = quote(url_path, safe="/%:@!$&'()*+,;=-._~")
    return f"{scheme}://{netloc}{path}"


def _playwright_scheme(secure: bool, target_scheme: str | None) -> str:
    if secure:
        return "https"
    if target_scheme in ("http", "https"):
        return target_scheme
    return "http"


def load_playwright_cookies(
    cookies: Iterable[Mapping[str, Any]] | None,
    *,
    jar_cls: type[CookieJar] = CookieJar,
) -> CookieJar:
    result = jar_cls()
    for raw in cookies or ():
        domain = raw.get("domain")
        host_only = True
        path = raw.get("path")
        if domain is not None:
            if not str(domain).strip().strip("."):
                continue
            host_only = not str(domain).strip().startswith(".")
        elif raw.get("url"):
            parsed = urlsplit(raw["url"])
            if not parsed.hostname:
                continue
            domain = parsed.hostname
            if path is None:
                path = default_cookie_path(parsed.path)
        expires = raw.get("expires")
        if expires is not None and float(expires) < 0:
            expires = None
        try:
            result.add(
                Cookie(
                    name=raw.get("name", ""),
                    value=raw.get("value", ""),
                    domain=domain,
                    path=path or "/",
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


def dump_playwright_cookies(
    jar: CookieJar, url: str | None = None, now: float | None = None
) -> list[dict[str, Any]]:
    """Convert to Playwright ``context.add_cookies`` dictionaries.

    Domain cookies use ``domain`` + ``path``. Host-only cookies use a URL
    so the browser does not widen them to subdomains; the URL path is
    chosen so the browser derives the original cookie path. Unscoped
    cookies are bound to the origin of ``url`` at path ``/``.
    """
    if now is None:
        now = time.time()
    target = urlsplit(url) if url else None
    target_scheme = target.scheme.lower() if target and target.scheme else None
    result = []
    for cookie in jar:
        if cookie.is_expired(now):
            continue
        entry = {"name": cookie.name, "value": cookie.value}
        if cookie.domain is None:
            if not url or target is None:
                raise ValueError("url is required to convert unscoped cookies for Playwright")
            if not target.hostname:
                # No host to bind to (for example about:blank); leave the
                # unscoped cookie in the jar until a real URL is opened.
                continue
            scheme = _playwright_scheme(cookie.secure, target_scheme)
            entry["url"] = _playwright_cookie_url(
                scheme, normalize_host(target.hostname), cookie.path
            )
        elif cookie.host_only or is_ip_domain(cookie.domain):
            scheme = _playwright_scheme(cookie.secure, target_scheme)
            entry["url"] = _playwright_cookie_url(scheme, cookie.domain, cookie.path)
        else:
            entry["domain"] = "." + cookie.domain
            entry["path"] = cookie.path

        entry["secure"] = cookie.secure
        entry["httpOnly"] = cookie.http_only
        if cookie.same_site is not None:
            entry["sameSite"] = SAME_SITE_TO_BROWSER[cookie.same_site]
        if cookie.expires is not None:
            entry["expires"] = cookie.expires
        result.append(entry)
    return result
