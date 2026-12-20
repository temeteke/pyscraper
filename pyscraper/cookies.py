"""Cookie model and conversion helpers used across pyscraper backends.

The rest of the library keeps a :class:`CookieJar` as the canonical cookie
store and converts to/from the formats used by ``requests``, Selenium and
Playwright at the edges. A cookie created from a plain mapping has no domain
scope and keeps the historical "send everywhere" behaviour.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from http.cookiejar import Cookie as HttpCookie
from http.cookiejar import CookieJar as HttpCookieJar
from http.cookiejar import DefaultCookiePolicy
from ipaddress import ip_address
from typing import Any, Literal
from urllib.parse import quote, urlsplit

SameSite = Literal["lax", "strict", "none"]

_SAME_SITE_TO_BROWSER = {"lax": "Lax", "strict": "Strict", "none": "None"}


def _normalize_host(host: Any) -> str:
    if not host:
        return ""
    normalized = str(host).strip().lower().rstrip(".")
    if normalized.startswith("[") and normalized.endswith("]"):
        normalized = normalized[1:-1]
    return normalized


def _is_ip_domain(value: str | None) -> bool:
    if not value:
        return False
    try:
        ip_address(value)
    except ValueError:
        return False
    return True


def _host_matches(domain: str | None, host: str | None, host_only: bool) -> bool:
    if domain is None:
        return True
    normalized_host = _normalize_host(host)
    if not normalized_host:
        return False
    if host_only or _is_ip_domain(domain):
        return normalized_host == domain
    return normalized_host == domain or normalized_host.endswith("." + domain)


class HostOnlyCookiePolicy(DefaultCookiePolicy):
    """Apply RFC 6265 host/domain matching to stdlib/requests cookie jars.

    The stdlib default policy treats a domain without a leading dot as a
    suffix match and mishandles IPv6/IP hosts and ``localhost``. Domain
    cookies are represented with a leading dot; every other explicit domain
    is host-only and must match the request host exactly.
    """

    @staticmethod
    def _request_host(request) -> str:
        url = request.get_full_url()
        return _normalize_host(urlsplit(url).hostname)

    def domain_return_ok(self, domain, request):
        return not (self.is_blocked(domain) or self.is_not_allowed(domain))

    def return_ok_domain(self, cookie, request):
        domain = cookie.domain or ""
        if not domain:
            return True
        host = self._request_host(request)
        if not host:
            return False
        host_only = not (
            cookie.domain_specified or cookie.domain_initial_dot or domain.startswith(".")
        )
        normalized_domain = _normalize_host(domain.lstrip("."))
        return _host_matches(normalized_domain, host, host_only)


def _normalize_same_site(value: Any) -> SameSite | None:
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in ("lax", "strict", "none"):
        return normalized  # type: ignore[return-value]
    return None


def _normalize_domain(domain: Any, host_only: bool) -> tuple[str | None, bool]:
    if domain is None:
        return None, host_only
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
    if isinstance(value, datetime):
        return value.timestamp()
    return float(value)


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

    ``domain=None`` represents an unscoped cookie created from a plain mapping:
    it matches every host and keeps the historical fixed-cookie behaviour.
    ``host_only=True`` limits an explicit ``domain`` to that exact host;
    ``host_only=False`` also matches subdomains.
    """

    name: str
    value: str
    domain: str | None = None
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

    def matches(self, url: str, now: float | None = None) -> bool:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        if self.secure and scheme != "https":
            return False
        if self.is_expired(now):
            return False
        if not self.matches_host(parsed.hostname):
            return False
        return self.matches_path(parsed.path or "/")


def _cookie_from_http_cookie(
    cookie: HttpCookie, *, zero_expiry_is_session: bool = False
) -> Cookie:
    raw_domain = cookie.domain or ""
    if not raw_domain:
        domain = None
        host_only = True
    else:
        host_only = not (
            cookie.domain_specified or cookie.domain_initial_dot or raw_domain.startswith(".")
        )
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
        if normalized_key == "httponly":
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


def _cookie_to_http_cookie(cookie: Cookie) -> HttpCookie:
    domain = ""
    domain_specified = False
    domain_initial_dot = False
    if cookie.domain is not None:
        if cookie.host_only or _is_ip_domain(cookie.domain):
            domain = cookie.domain
        else:
            domain = "." + cookie.domain
            domain_specified = True
            domain_initial_dot = True

    rest: dict[str, Any] = {}
    if cookie.http_only:
        rest["HttpOnly"] = True
    if cookie.same_site is not None:
        rest["SameSite"] = _SAME_SITE_TO_BROWSER[cookie.same_site]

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


def _default_cookie_path(path: str) -> str:
    if not path or not path.startswith("/"):
        return "/"
    if path.count("/") <= 1:
        return "/"
    return path.rsplit("/", 1)[0] or "/"


def _selenium_host_matches(host: str | None, cookie: Cookie) -> bool:
    if cookie.domain is None:
        return True
    return cookie.matches_host(host)


def _playwright_cookie_url(scheme: str, host: str, cookie_path: str) -> str:
    host = _normalize_host(host)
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


class CookieJar:
    """A mutable, ordered collection of :class:`Cookie` objects.

    Cookies are keyed by ``(name, domain, path, host_only)``; adding a cookie
    with the same key replaces it while keeping its original insertion
    position. Instances are not thread-safe.
    """

    def __init__(self, cookies: CookieJar | Iterable[Cookie] | Mapping[str, str] | None = None):
        self._cookies: dict[tuple[str, str, str, bool], Cookie] = {}
        if isinstance(cookies, Mapping):
            self.update(self.from_mapping(cookies))
        elif cookies is not None:
            self.update(cookies)

    def _key(self, cookie: Cookie) -> tuple[str, str, str, bool]:
        return (cookie.name, cookie.domain or "", cookie.path, cookie.host_only)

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

    def bind_unscoped(self, host: str) -> CookieJar:
        """Return a copy with unscoped cookies bound to ``host`` as host-only."""
        result = CookieJar()
        for cookie in self:
            if cookie.domain is None:
                cookie = replace(cookie, domain=host, host_only=True)
            result.add(cookie)
        return result

    def remove_for_host(self, host: str | None) -> None:
        """Remove cookies that apply to ``host`` (used before browser harvest)."""
        if not host:
            return
        for key in [
            key
            for key, cookie in self._cookies.items()
            if cookie.domain is None or cookie.matches_host(host)
        ]:
            del self._cookies[key]

    def remove_for_url(self, url: str, now: float | None = None) -> None:
        """Remove scoped cookies applicable to ``url`` (including expired ones).

        Unscoped cookies and cookies for other paths/schemes/hosts are kept,
        matching what a browser exposes for the current page URL.
        """
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        request_path = parsed.path or "/"
        for key in [
            key
            for key, cookie in self._cookies.items()
            if cookie.domain is not None
            and not (cookie.secure and scheme != "https")
            and cookie.matches_host(host)
            and cookie.matches_path(request_path)
        ]:
            del self._cookies[key]

    def remove_unscoped(self, name: str | None = None, path: str | None = None) -> None:
        for key in [
            key
            for key, cookie in self._cookies.items()
            if cookie.domain is None
            and (name is None or cookie.name == name)
            and (path is None or cookie.path == path)
        ]:
            del self._cookies[key]

    def set_unscoped_value(self, name: str, value: Any, path: str | None = None) -> None:
        keys = [
            key
            for key, cookie in self._cookies.items()
            if cookie.name == name
            and cookie.domain is None
            and (path is None or cookie.path == path)
        ]
        for key in keys:
            self._cookies[key] = replace(self._cookies[key], value=value)

    def set_name_value(self, name: str, value: Any) -> None:
        """Update all cookies with ``name``; add an unscoped one when absent."""
        keys = [key for key, cookie in self._cookies.items() if cookie.name == name]
        if not keys:
            self.add(Cookie(name=name, value=value))
            return
        for key in keys:
            self._cookies[key] = replace(self._cookies[key], value=value)

    def delete_name(self, name: str) -> bool:
        keys = [key for key, cookie in self._cookies.items() if cookie.name == name]
        for key in keys:
            del self._cookies[key]
        return bool(keys)

    @classmethod
    def from_mapping(cls, cookies: Mapping[str, Any] | None) -> CookieJar:
        jar = cls()
        if not cookies:
            return jar
        for name, value in cookies.items():
            jar.add(Cookie(name=name, value=value))
        return jar

    @classmethod
    def from_http_cookiejar(
        cls, jar: HttpCookieJar | Iterable[HttpCookie], *, zero_expiry_is_session: bool = False
    ) -> CookieJar:
        result = cls()
        for cookie in jar:
            if isinstance(cookie, HttpCookie):
                try:
                    result.add(
                        _cookie_from_http_cookie(
                            cookie, zero_expiry_is_session=zero_expiry_is_session
                        )
                    )
                except ValueError:
                    continue
        return result

    @classmethod
    def from_requests(cls, jar: HttpCookieJar | Iterable[HttpCookie]) -> CookieJar:
        return cls.from_http_cookiejar(jar)

    def to_http_cookiejar(self) -> HttpCookieJar:
        jar = HttpCookieJar()
        jar.set_policy(HostOnlyCookiePolicy())
        for cookie in self:
            jar.set_cookie(_cookie_to_http_cookie(cookie))
        return jar

    def to_requests_jar(self):
        """Compatibility wrapper for the requests cookie adapter."""
        from pyscraper.requests_cookies import to_requests_jar

        return to_requests_jar(self)

    @classmethod
    def from_selenium(cls, cookies: Iterable[Mapping[str, Any]] | None) -> CookieJar:
        result = cls()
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

    def to_selenium_cookies(
        self, url: str | None = None, now: float | None = None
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
        host = _normalize_host(parsed.hostname) if parsed else None
        scheme = parsed.scheme.lower() if parsed else None
        result: list[dict[str, Any]] = []
        for cookie in self:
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
                    host_only = cookie.host_only or _is_ip_domain(cookie.domain)
            else:
                if cookie.domain is None:
                    raise ValueError("url is required to convert unscoped cookies for Selenium")
                domain = cookie.domain
                host_only = cookie.host_only or _is_ip_domain(cookie.domain)

            entry: dict[str, Any] = {
                "name": cookie.name,
                "value": cookie.value,
                "path": cookie.path,
                "domain": domain if host_only else "." + domain,
                "secure": cookie.secure,
            }
            if cookie.http_only:
                entry["httpOnly"] = True
            if cookie.same_site is not None:
                entry["sameSite"] = _SAME_SITE_TO_BROWSER[cookie.same_site]
            if cookie.expires is not None:
                entry["expiry"] = int(cookie.expires)
            result.append(entry)
        return result

    @classmethod
    def from_playwright(cls, cookies: Iterable[Mapping[str, Any]] | None) -> CookieJar:
        result = cls()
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
                    path = _default_cookie_path(parsed.path)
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

    def to_playwright_cookies(
        self, url: str | None = None, now: float | None = None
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
        result: list[dict[str, Any]] = []
        for cookie in self:
            if cookie.is_expired(now):
                continue
            entry: dict[str, Any] = {"name": cookie.name, "value": cookie.value}
            if cookie.domain is None:
                if not url or target is None:
                    raise ValueError("url is required to convert unscoped cookies for Playwright")
                if not target.hostname:
                    # No host to bind to (for example about:blank); leave the
                    # unscoped cookie in the jar until a real URL is opened.
                    continue
                scheme = _playwright_scheme(cookie.secure, target_scheme)
                entry["url"] = _playwright_cookie_url(
                    scheme, _normalize_host(target.hostname), cookie.path
                )
            elif cookie.host_only or _is_ip_domain(cookie.domain):
                scheme = _playwright_scheme(cookie.secure, target_scheme)
                entry["url"] = _playwright_cookie_url(scheme, cookie.domain, cookie.path)
            else:
                entry["domain"] = "." + cookie.domain
                entry["path"] = cookie.path

            entry["secure"] = cookie.secure
            entry["httpOnly"] = cookie.http_only
            if cookie.same_site is not None:
                entry["sameSite"] = _SAME_SITE_TO_BROWSER[cookie.same_site]
            if cookie.expires is not None:
                entry["expires"] = cookie.expires
            result.append(entry)
        return result


class CookieDict(dict):
    """Live ``dict`` compatibility view over a :class:`CookieJar`.

    Reads refresh from the jar and writes update the jar by cookie name, so
    legacy in-place mutations such as ``obj.request_cookies["a"] = "b"`` keep
    working without exposing the jar object itself.
    """

    def __init__(self, jar: CookieJar, on_change=None):
        self._jar = jar
        self._on_change = on_change
        super().__init__(jar.get_dict())

    def _refresh(self) -> None:
        super().clear()
        super().update(self._jar.get_dict())

    def _changed(self, names=None) -> None:
        self._refresh()
        if self._on_change is not None:
            self._on_change(names)

    def __getitem__(self, key):
        self._refresh()
        return super().__getitem__(key)

    def __setitem__(self, key, value) -> None:
        self._jar.set_name_value(key, value)
        self._changed({key})

    def __delitem__(self, key) -> None:
        if not self._jar.delete_name(key):
            raise KeyError(key)
        self._changed({key})

    def __iter__(self):
        self._refresh()
        return super().__iter__()

    def __len__(self) -> int:
        self._refresh()
        return super().__len__()

    def __contains__(self, key) -> bool:
        self._refresh()
        return super().__contains__(key)

    def get(self, key, default=None):
        self._refresh()
        return super().get(key, default)

    def keys(self):
        self._refresh()
        return super().keys()

    def items(self):
        self._refresh()
        return super().items()

    def values(self):
        self._refresh()
        return super().values()

    def update(self, *args, **kwargs) -> None:
        changes = dict(*args, **kwargs)
        for key, value in changes.items():
            self._jar.set_name_value(key, value)
        self._changed(set(changes))

    def __ior__(self, other):
        self.update(other)
        return self

    def __or__(self, other):
        self._refresh()
        return super().__or__(other)

    def __ror__(self, other):
        self._refresh()
        return super().__ror__(other)

    def __reversed__(self):
        self._refresh()
        return super().__reversed__()

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        self[key] = default
        return default

    def pop(self, key, *args):
        if len(args) > 1:
            raise TypeError(f"pop expected at most 2 arguments, got {len(args) + 1}")
        if key in self:
            value = self[key]
            del self[key]
            return value
        if args:
            return args[0]
        raise KeyError(key)

    def popitem(self):
        items = list(self.items())
        if not items:
            raise KeyError("popitem(): dictionary is empty")
        key, value = items[-1]
        del self[key]
        return key, value

    def clear(self) -> None:
        names = set(self.keys())
        for key in list(names):
            self._jar.delete_name(key)
        self._changed(names)

    def copy(self) -> dict:
        return dict(self.items())

    def __eq__(self, other):
        self._refresh()
        if isinstance(other, CookieDict):
            other._refresh()
        return super().__eq__(other)

    def __ne__(self, other):
        result = self.__eq__(other)
        if result is NotImplemented:
            return NotImplemented
        return not result

    def __repr__(self) -> str:
        self._refresh()
        return super().__repr__()


CookieInput = CookieJar | Mapping[str, str] | HttpCookieJar | Iterable[Cookie] | None


def coerce_cookie_jar(cookies: Any) -> CookieJar:
    """Normalize any supported cookie container into a new :class:`CookieJar`."""
    if cookies is None:
        return CookieJar()
    if isinstance(cookies, CookieJar):
        return cookies.copy()
    if isinstance(cookies, HttpCookieJar):
        return CookieJar.from_http_cookiejar(cookies)
    if isinstance(cookies, Mapping):
        return CookieJar.from_mapping(cookies)
    if isinstance(cookies, Cookie):
        jar = CookieJar()
        jar.add(cookies)
        return jar
    try:
        return CookieJar(cookies)
    except TypeError as e:
        raise TypeError(f"Unsupported cookies type: {type(cookies).__name__}") from e


def __getattr__(name):
    """Lazily expose compatibility names moved to backend adapters."""
    if name == "ScopedRequestsCookieJar":
        from pyscraper.requests_cookies import ScopedRequestsCookieJar

        return ScopedRequestsCookieJar
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
