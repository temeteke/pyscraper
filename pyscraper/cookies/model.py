"""Cookie model and conversion helpers used across pyscraper backends.

The rest of the library keeps a :class:`CookieJar` as the canonical cookie
store and converts to/from the formats used by ``requests``, Selenium and
Playwright at the edges. Every cookie has a domain scope; plain mappings are
accepted at the API boundary and bound to the request URL as host-only cookies.
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from http.cookiejar import Cookie as HttpCookie
from http.cookiejar import CookieJar as HttpCookieJar
from http.cookiejar import DefaultCookiePolicy
from ipaddress import ip_address
from typing import Any, Literal
from urllib.parse import urlsplit

SameSite = Literal["lax", "strict", "none"]

SAME_SITE_TO_BROWSER = {"lax": "Lax", "strict": "Strict", "none": "None"}


def normalize_host(host: Any) -> str:
    if not host:
        return ""
    normalized = str(host).strip().lower().rstrip(".")
    if normalized.startswith("[") and normalized.endswith("]"):
        normalized = normalized[1:-1]
    return normalized


def is_ip_domain(value: str | None) -> bool:
    if not value:
        return False
    try:
        ip_address(value)
    except ValueError:
        return False
    return True


def _host_matches(domain: str, host: str | None, host_only: bool) -> bool:
    normalized_host = normalize_host(host)
    if not normalized_host:
        return False
    if host_only or is_ip_domain(domain):
        return normalized_host == domain
    return normalized_host == domain or normalized_host.endswith("." + domain)


def _is_http_domain_cookie(cookie: HttpCookie) -> bool:
    """Return whether a stdlib/requests cookie is domain-scoped."""
    return bool(
        getattr(cookie, "domain_specified", False)
        or getattr(cookie, "domain_initial_dot", False)
        or (cookie.domain or "").startswith(".")
    )


class HostOnlyCookiePolicy(DefaultCookiePolicy):
    """Apply RFC 6265 host/domain matching to stdlib/requests cookie jars.

    The stdlib default policy treats a domain without a leading dot as a
    suffix match and mishandles IPv6/IP hosts and ``localhost``. Domain
    cookies are identified by the stdlib markers (``domain_specified`` /
    ``domain_initial_dot``) or a leading dot in ``domain``; every other
    cookie is host-only and must match the request host exactly.
    """

    @staticmethod
    def _request_host(request) -> str:
        url = request.get_full_url()
        return normalize_host(urlsplit(url).hostname)

    def domain_return_ok(self, domain, request):
        return not (self.is_blocked(domain) or self.is_not_allowed(domain))

    def return_ok_domain(self, cookie, request):
        domain = cookie.domain or ""
        if not domain:
            return False
        host = self._request_host(request)
        if not host:
            return False
        host_only = not _is_http_domain_cookie(cookie)
        normalized_domain = normalize_host(domain.lstrip("."))
        return _host_matches(normalized_domain, host, host_only)


def _normalize_same_site(value: Any) -> SameSite | None:
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in ("lax", "strict", "none"):
        return normalized  # type: ignore[return-value]
    return None


def _normalize_domain(domain: Any, host_only: bool) -> tuple[str, bool]:
    if domain is None:
        raise ValueError("Cookie domain is required")
    raw = str(domain).strip().lower()
    if raw.startswith("."):
        host_only = False
        raw = raw.lstrip(".")
    normalized = raw.rstrip(".")
    if normalized.startswith("[") and normalized.endswith("]"):
        normalized = normalized[1:-1]
    if not normalized:
        raise ValueError("Cookie domain must not be empty")
    return normalized, host_only


def _normalize_expires(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, datetime):
            value = value.timestamp()
        expires = float(value)
    except (TypeError, ValueError, OverflowError, OSError) as e:
        raise ValueError(f"Invalid cookie expiry: {value!r}") from e
    if not math.isfinite(expires):
        raise ValueError(f"Invalid cookie expiry: {value!r}")
    return expires


def _normalize_path(path: Any) -> str:
    if not path:
        return "/"
    normalized = str(path)
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    return normalized


@dataclass(frozen=True)
class Cookie:
    """A single HTTP cookie with RFC 6265 attributes.

    ``domain`` is required. ``host_only=True`` limits it to that exact host;
    ``host_only=False`` also matches subdomains.
    """

    name: str
    value: str
    domain: str
    path: str = "/"
    secure: bool = False
    http_only: bool = False
    same_site: SameSite | None = None
    expires: float | None = None
    host_only: bool = True

    def __post_init__(self):
        domain, host_only = _normalize_domain(self.domain, bool(self.host_only))
        object.__setattr__(self, "name", str(self.name))
        object.__setattr__(self, "value", str(self.value))
        object.__setattr__(self, "domain", domain)
        object.__setattr__(self, "path", _normalize_path(self.path))
        object.__setattr__(self, "secure", bool(self.secure))
        object.__setattr__(self, "http_only", bool(self.http_only))
        object.__setattr__(self, "same_site", _normalize_same_site(self.same_site))
        object.__setattr__(self, "expires", _normalize_expires(self.expires))
        object.__setattr__(self, "host_only", host_only)

    def is_expired(self, now: float | None = None) -> bool:
        if self.expires is None:
            return False
        if now is None:
            now = time.time()
        return self.expires <= now

    def matches_host(self, host: str | None) -> bool:
        return _host_matches(self.domain, host, self.host_only)

    def matches_path(self, request_path: str) -> bool:
        if not request_path:
            request_path = "/"
        cookie_path = self.path
        if request_path == cookie_path:
            return True
        if not request_path.startswith(cookie_path):
            return False
        if cookie_path.endswith("/"):
            return True
        return request_path[len(cookie_path) :].startswith("/")


def _cookie_from_http_cookie(
    cookie: HttpCookie,
    *,
    zero_expiry_is_session: bool = False,
    fallback_domain: str | None = None,
) -> Cookie:
    raw_domain = cookie.domain or ""
    if not raw_domain:
        if fallback_domain:
            domain = fallback_domain
            host_only = True
        else:
            raise ValueError("Cookie domain is required")
    else:
        host_only = not _is_http_domain_cookie(cookie)
        domain = raw_domain
    expires = cookie.expires
    if zero_expiry_is_session and expires == 0:
        expires = None

    rest = getattr(cookie, "_rest", {}) or {}
    # requests uses ``{"HttpOnly": None}`` both for parsed HttpOnly cookies and
    # for programmatically created cookies, so only explicit truthy flags are
    # treated as HttpOnly here. Our own adapter writes ``True``.
    http_only = False
    same_site = None
    for key, value in rest.items():
        normalized_key = str(key).lower()
        if normalized_key in ("httponly", "http_only"):
            http_only = value is True or str(value).strip().lower() in ("true", "1", "yes")
        elif normalized_key == "samesite":
            same_site = value

    return Cookie(
        name=cookie.name,
        value=cookie.value,
        domain=domain,
        path=cookie.path or "/",
        secure=cookie.secure,
        http_only=http_only,
        same_site=same_site,
        expires=expires,
        host_only=host_only,
    )


def cookie_to_http_cookie(cookie: Cookie) -> HttpCookie:
    domain_specified = False
    domain_initial_dot = False
    if cookie.host_only or is_ip_domain(cookie.domain):
        domain = cookie.domain
    else:
        domain = "." + cookie.domain
        domain_specified = True
        domain_initial_dot = True

    rest: dict[str, Any] = {}
    if cookie.http_only:
        rest["HttpOnly"] = True
    if cookie.same_site is not None:
        rest["SameSite"] = SAME_SITE_TO_BROWSER[cookie.same_site]

    return HttpCookie(
        version=0,
        name=cookie.name,
        value=cookie.value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=domain_specified,
        domain_initial_dot=domain_initial_dot,
        path=cookie.path,
        path_specified=True,
        secure=cookie.secure,
        expires=cookie.expires,
        discard=cookie.expires is None,
        comment=None,
        comment_url=None,
        rest=rest,
        rfc2109=False,
    )


def default_cookie_path(path: str) -> str:
    if not path or not path.startswith("/"):
        return "/"
    if path.count("/") <= 1:
        return "/"
    return path.rsplit("/", 1)[0] or "/"


class CookieJar:
    """A mutable, ordered collection of :class:`Cookie` objects.

    Cookies are keyed by ``(name, domain, path)``; adding a cookie with the
    same key replaces it (and updates its host-only flag and other attributes)
    while keeping its original insertion position. Instances are not
    thread-safe.
    """

    def __init__(self, cookies: CookieJar | Iterable[Cookie] | None = None):
        self._cookies: dict[tuple[str, str, str], Cookie] = {}
        if cookies is not None:
            self.update(cookies)

    def _key(self, cookie: Cookie) -> tuple[str, str, str]:
        return (cookie.name, cookie.domain, cookie.path)

    def add(self, cookie: Cookie) -> None:
        if not isinstance(cookie, Cookie):
            raise TypeError(f"Expected Cookie, got {type(cookie).__name__}")
        self._cookies[self._key(cookie)] = cookie

    def remove(self, cookie: Cookie) -> bool:
        return self._cookies.pop(self._key(cookie), None) is not None

    def update(self, cookies: CookieJar | Iterable[Cookie]) -> None:
        for cookie in cookies:
            self.add(cookie)

    def __iter__(self) -> Iterator[Cookie]:
        return iter(self._cookies.values())

    def __len__(self) -> int:
        return len(self._cookies)

    def __bool__(self) -> bool:
        return bool(self._cookies)

    def copy(self) -> CookieJar:
        copied = CookieJar()
        for cookie in self:
            copied.add(cookie)
        return copied

    def replace(self, cookies: CookieJar | Iterable[Cookie]) -> None:
        """Replace all cookies in place, keeping this jar object identity."""
        replacement = CookieJar(cookies)
        self._cookies.clear()
        self._cookies.update(replacement._cookies)

    def remove_expired(self, now: float | None = None) -> None:
        if now is None:
            now = time.time()
        for key in [key for key, cookie in self._cookies.items() if cookie.is_expired(now)]:
            del self._cookies[key]

    def for_url(self, url: str, now: float | None = None) -> CookieJar:
        """Return a new jar with cookies matching ``url`` (RFC 6265 rules)."""
        if now is None:
            now = time.time()
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        request_path = parsed.path or "/"
        matched: list[tuple[int, Cookie]] = []
        for index, cookie in enumerate(self):
            if cookie.secure and scheme != "https":
                continue
            if cookie.is_expired(now):
                continue
            if not cookie.matches_host(host):
                continue
            if not cookie.matches_path(request_path):
                continue
            matched.append((index, cookie))
        matched.sort(key=lambda item: (-len(item[1].path), item[0]))
        result = CookieJar()
        for _, cookie in matched:
            result.add(cookie)
        return result

    def get_dict(self) -> dict[str, str]:
        """Return a name/value mapping; for duplicates the first match wins."""
        result: dict[str, str] = {}
        for cookie in self:
            result.setdefault(cookie.name, cookie.value)
        return result

    def remove_for_url(self, url: str, now: float | None = None) -> None:
        """Remove cookies applicable to ``url`` (including expired ones)."""
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        request_path = parsed.path or "/"
        for key in [
            key
            for key, cookie in self._cookies.items()
            if not (cookie.secure and scheme != "https")
            and cookie.matches_host(host)
            and cookie.matches_path(request_path)
        ]:
            del self._cookies[key]

    @classmethod
    def from_mapping(
        cls,
        cookies: Mapping[str, Any] | None,
        *,
        url: str | None = None,
        domain: str | None = None,
        path: str = "/",
        host_only: bool = True,
    ) -> CookieJar:
        """Build a host-only jar from a plain mapping.

        A non-empty mapping has no scope information of its own, so either
        ``domain`` or the host of ``url`` is required. An empty mapping
        produces an empty jar without requiring either.
        """
        jar = cls()
        if not cookies:
            return jar
        if domain is None:
            parsed = urlsplit(url or "")
            if parsed.scheme.lower() not in ("http", "https"):
                raise ValueError(
                    "A domain or HTTP(S) URL with a host is required for mapping cookies"
                )
            domain = normalize_host(parsed.hostname)
        if not domain:
            raise ValueError("A domain or HTTP(S) URL with a host is required for mapping cookies")
        for name, value in cookies.items():
            jar.add(
                Cookie(
                    name=name,
                    value=value,
                    domain=domain,
                    path=path,
                    host_only=host_only,
                )
            )
        return jar

    @classmethod
    def from_http_cookiejar(
        cls,
        jar: HttpCookieJar | Iterable[HttpCookie],
        *,
        zero_expiry_is_session: bool = False,
        url: str | None = None,
        domain: str | None = None,
    ) -> CookieJar:
        fallback_domain = domain
        if fallback_domain is None and url:
            fallback_domain = normalize_host(urlsplit(url).hostname) or None
        result = cls()
        for cookie in jar:
            if isinstance(cookie, HttpCookie):
                raw_domain = getattr(cookie, "domain", "") or ""
                if not raw_domain and not fallback_domain:
                    raise ValueError(
                        "A domain or URL with a host is required for cookies without a domain"
                    )
                try:
                    result.add(
                        _cookie_from_http_cookie(
                            cookie,
                            zero_expiry_is_session=zero_expiry_is_session,
                            fallback_domain=fallback_domain,
                        )
                    )
                except ValueError:
                    continue
        return result

    def to_http_cookiejar(self) -> HttpCookieJar:
        jar = HttpCookieJar()
        jar.set_policy(HostOnlyCookiePolicy())
        for cookie in self:
            jar.set_cookie(cookie_to_http_cookie(cookie))
        return jar

    def to_requests_jar(self):
        """Compatibility wrapper for the requests cookie adapter."""
        from .requests_adapter import to_requests_jar

        return to_requests_jar(self)

    @classmethod
    def from_selenium(cls, cookies: Iterable[Mapping[str, Any]] | None) -> CookieJar:
        """Create a jar from Selenium cookie dictionaries."""
        from .selenium import load_selenium_cookies

        return load_selenium_cookies(cookies, jar_cls=cls)

    def to_selenium_cookies(
        self, url: str | None = None, now: float | None = None
    ) -> list[dict[str, Any]]:
        """Compatibility wrapper for Selenium cookie conversion."""
        from .selenium import dump_selenium_cookies

        return dump_selenium_cookies(self, url=url, now=now)

    @classmethod
    def from_playwright(cls, cookies: Iterable[Mapping[str, Any]] | None) -> CookieJar:
        """Create a jar from Playwright cookie dictionaries."""
        from .playwright import load_playwright_cookies

        return load_playwright_cookies(cookies, jar_cls=cls)

    def to_playwright_cookies(
        self, url: str | None = None, now: float | None = None
    ) -> list[dict[str, Any]]:
        """Compatibility wrapper for Playwright cookie conversion."""
        from .playwright import dump_playwright_cookies

        return dump_playwright_cookies(self, url=url, now=now)


CookieInput = CookieJar | Cookie | Mapping[str, str] | HttpCookieJar | Iterable[Cookie] | None


def is_http_cookie_jar(value) -> bool:
    """Return whether ``value`` provides the stdlib cookie-jar operations."""
    if isinstance(value, HttpCookieJar):
        return True
    return all(
        callable(getattr(value, name, None)) for name in ("__iter__", "clear", "set_cookie")
    )


def coerce_cookie_jar(
    cookies: Any,
    *,
    url: str | None = None,
    domain: str | None = None,
) -> CookieJar:
    """Normalize any supported cookie container into a new :class:`CookieJar`.

    Non-empty plain mappings require a ``url`` or ``domain`` so they can be
    bound as host-only cookies instead of being sent to every host. An empty
    mapping produces an empty jar. Containers such as curl_cffi ``Cookies``
    that expose a stdlib-compatible ``.jar`` are read from that jar so cookie
    attributes are preserved even when the container is also a mapping.
    """
    if cookies is None:
        return CookieJar()
    if isinstance(cookies, CookieJar):
        return cookies.copy()
    if isinstance(cookies, HttpCookieJar):
        return CookieJar.from_http_cookiejar(cookies, url=url, domain=domain)
    store = getattr(cookies, "jar", None)
    if store is not None and is_http_cookie_jar(store):
        return CookieJar.from_http_cookiejar(store, url=url, domain=domain)
    if isinstance(cookies, Mapping):
        return CookieJar.from_mapping(cookies, url=url, domain=domain)
    if isinstance(cookies, Cookie):
        jar = CookieJar()
        jar.add(cookies)
        return jar
    try:
        return CookieJar(cookies)
    except TypeError as e:
        raise TypeError(f"Unsupported cookies type: {type(cookies).__name__}") from e
