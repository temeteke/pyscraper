import re
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

from .core import (
    SAME_SITE_TO_BROWSER,
    CookieJar,
    _normalize_same_site,
    default_cookie_path,
    is_ip_domain,
    normalize_host,
)
from .session_store import resolve_http_cookie_jar


@dataclass(frozen=True)
class ResponseCookie:
    """Cookie metadata parsed from a response's Set-Cookie headers."""

    name: str
    value: str
    domain: str
    path: str
    host_only: bool = True
    http_only: bool = False
    same_site: str | None = None
    attributes: dict = field(default_factory=dict)


def _get_set_cookie_headers(response):
    raw_headers = getattr(getattr(response, "raw", None), "headers", None)
    if raw_headers is not None and hasattr(raw_headers, "getlist"):
        try:
            values = raw_headers.getlist("Set-Cookie")
        except Exception:
            values = None
        if isinstance(values, (list, tuple)) and all(isinstance(v, str) for v in values):
            if values:
                return list(values)
    headers = getattr(response, "headers", None)
    if headers is not None:
        get_list = getattr(headers, "get_list", None)
        if callable(get_list):
            try:
                values = get_list("set-cookie")
            except Exception:
                values = None
            if (
                isinstance(values, (list, tuple))
                and values
                and all(isinstance(v, str) for v in values)
            ):
                return list(values)
        if hasattr(headers, "get"):
            value = headers.get("Set-Cookie")
            if isinstance(value, str) and value:
                return re.split(r",\s*(?=[^;,=]+=)", value)
            if isinstance(value, (list, tuple)):
                return [v for v in value if isinstance(v, str)]
    return []


def _strip_quotes(value):
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return value


def _parse_set_cookie_header(header):
    parts = str(header).split(";")
    if not parts:
        return None
    first = parts[0]
    if "=" not in first:
        return None
    name, value = first.split("=", 1)
    name = name.strip()
    if not name:
        return None
    attributes = {}
    for part in parts[1:]:
        if "=" in part:
            key, attr_value = part.split("=", 1)
            attributes[key.strip().lower()] = _strip_quotes(attr_value)
        else:
            attributes[part.strip().lower()] = True
    return name, value.strip(), attributes


def _cookie_values_equal(left, right):
    def normalize(value):
        value = str(value).strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        return value

    return normalize(left) == normalize(right)


def _response_list(response):
    if response is None:
        return []
    history = getattr(response, "history", None)
    if not isinstance(history, (list, tuple)):
        history = []
    return list(history) + [response]


def _domain_attribute_scope(host, domain_attr):
    """Return ``(domain, host_only)`` for a validated Domain attribute.

    No Domain attribute means a host-only cookie for the response host.
    Cross-host, single-label (except exact host such as localhost), and
    mismatched IP domains are rejected.
    """
    if domain_attr is None or not str(domain_attr).strip():
        return (host, True) if host else None
    domain = normalize_host(str(domain_attr).lstrip("."))
    if not domain or not host:
        return None
    if is_ip_domain(domain):
        return (domain, True) if domain == host else None
    if "." not in domain:
        return (domain, False) if host == domain else None
    if host == domain or host.endswith("." + domain):
        return domain, False
    return None


def parse_response_cookies(response) -> list[ResponseCookie]:
    """Parse Set-Cookie metadata from ``response`` and its redirect history.

    This extracts attributes for marking existing cookies; it does not decide
    cookie storage, expiry, or deletion policy.
    """
    result = []
    for resp in _response_list(response):
        resp_url = getattr(resp, "url", "") or ""
        parsed_url = urlsplit(resp_url)
        host = normalize_host(parsed_url.hostname)
        for header in _get_set_cookie_headers(resp):
            parsed = _parse_set_cookie_header(header)
            if parsed is None:
                continue
            name, value, attributes = parsed
            scope = _domain_attribute_scope(host, attributes.get("domain"))
            if scope is None:
                continue
            domain, host_only = scope
            path_attr = attributes.get("path")
            if isinstance(path_attr, str) and path_attr.startswith("/"):
                path = path_attr
            else:
                path = default_cookie_path(parsed_url.path or "/")
            same_site = attributes.get("samesite")
            result.append(
                ResponseCookie(
                    name=name,
                    value=value,
                    domain=domain,
                    path=path,
                    host_only=host_only,
                    http_only="httponly" in attributes,
                    same_site=(
                        _normalize_same_site(same_site) if isinstance(same_site, str) else None
                    ),
                    attributes=dict(attributes),
                )
            )
    return result


def _canonical_mark_attributes(jar, response):
    for parsed in parse_response_cookies(response):
        for existing in list(jar):
            if (
                existing.name != parsed.name
                or existing.domain != parsed.domain
                or existing.path != parsed.path
                or existing.host_only != parsed.host_only
                or not _cookie_values_equal(existing.value, parsed.value)
            ):
                continue
            jar.add(
                replace(
                    existing,
                    http_only=parsed.http_only,
                    same_site=parsed.same_site,
                )
            )


def mark_cookie_attributes(response, jar):
    """Preserve Set-Cookie attributes on cookies already stored in ``jar``.

    ``jar`` may be a canonical :class:`CookieJar`, a stdlib/requests cookie
    jar, or a curl_cffi-style wrapper exposing the underlying jar. Only
    attributes of matching existing cookies are updated; cookie storage and
    expiry remain the transport's responsibility.
    """
    if response is None:
        return
    if isinstance(jar, CookieJar):
        _canonical_mark_attributes(jar, response)
        return
    jar = resolve_http_cookie_jar(jar)
    if jar is None:
        return
    parsed_cookies = parse_response_cookies(response)
    lock = getattr(jar, "_cookies_lock", None)
    with lock if lock is not None else nullcontext():
        for parsed in parsed_cookies:
            for cookie in jar:
                if cookie.name != parsed.name or cookie.path != parsed.path:
                    continue
                if not _cookie_values_equal(cookie.value, parsed.value):
                    continue
                cookie_domain = normalize_host((cookie.domain or "").lstrip("."))
                if cookie_domain != parsed.domain:
                    continue
                is_domain_cookie = bool(
                    (cookie.domain or "").startswith(".")
                    or getattr(cookie, "domain_specified", False)
                    or getattr(cookie, "domain_initial_dot", False)
                )
                if parsed.host_only:
                    if is_domain_cookie:
                        continue
                elif not is_domain_cookie:
                    continue
                rest = getattr(cookie, "_rest", None)
                if not isinstance(rest, dict):
                    continue
                if parsed.http_only:
                    rest["HttpOnly"] = True
                    if "http_only" in rest:
                        rest["http_only"] = "True"
                else:
                    rest.pop("HttpOnly", None)
                    rest.pop("http_only", None)
                if parsed.same_site is not None:
                    rest["SameSite"] = SAME_SITE_TO_BROWSER[parsed.same_site]
                else:
                    rest.pop("SameSite", None)


def _mark_cookie_attributes_from_response(response, jar):
    """Deprecated private alias for :func:`mark_cookie_attributes`."""
    return mark_cookie_attributes(response, jar)


def sync_response_cookies(session, response, *, store=None) -> CookieJar | None:
    """Mark response cookie attributes on cookies already stored in ``session``.

    Cookie creation, expiry, and deletion stay with the session's transport.
    Pass a ``CookieStore`` explicitly for custom session wrappers; it is never
    installed or discovered implicitly from the session.
    """
    if response is None:
        return None
    if store is not None:
        jar = store.read(session)
        if jar is None:
            return None
        mark_cookie_attributes(response, jar)
        store.write(session, jar)
        return jar
    raw = getattr(session, "cookies", None)
    native = resolve_http_cookie_jar(raw)
    if native is None:
        return None
    mark_cookie_attributes(response, native)
    response_url = getattr(response, "url", None)
    if not response_url:
        return None
    try:
        return CookieJar.from_http_cookiejar(native, url=response_url)
    except ValueError:
        return None
