"""Low-level HTTP cookie container access helpers."""

from collections.abc import Mapping
from contextlib import nullcontext

from .model import (
    CookieJar,
    cookie_to_http_cookie,
    is_http_cookie_jar,
    is_http_domain_cookie,
)


def resolve_http_cookie_jar(cookie_container):
    """Return the underlying stdlib jar for a cookie container, or None."""
    if is_http_cookie_jar(cookie_container):
        return cookie_container
    store = getattr(cookie_container, "jar", None)
    if is_http_cookie_jar(store):
        return store
    return None


def resolve_cookie_lock(jar, container):
    """Return the transport cookie lock for a jar-backed container, if any."""
    for candidate in (jar, container):
        lock = getattr(candidate, "_cookies_lock", None)
        if lock is not None and hasattr(lock, "__enter__") and hasattr(lock, "__exit__"):
            return lock
    return None


def _http_cookie_key(cookie):
    domain = (cookie.domain or "").lstrip(".").strip().lower()
    host_only = not is_http_domain_cookie(cookie)
    return (cookie.name, domain, cookie.path or "/", host_only)


def replace_http_cookies(jar, cookie_jar: CookieJar):
    """Replace cookies in an stdlib-compatible jar from a canonical CookieJar.

    Transport-specific metadata stored in existing cookies' ``_rest`` (such as
    HttpOnly or SameSite) is preserved for matching cookies.
    """
    existing_rest = {}
    for existing in jar:
        rest = getattr(existing, "_rest", None)
        if isinstance(rest, dict) and rest:
            existing_rest[_http_cookie_key(existing)] = dict(rest)
    prepared = []
    for cookie in cookie_jar:
        new_cookie = cookie_to_http_cookie(cookie)
        preserved_rest = existing_rest.get(_http_cookie_key(new_cookie))
        if preserved_rest:
            new_cookie._rest = dict(preserved_rest)
        prepared.append(new_cookie)
    old = list(jar)
    try:
        jar.clear()
        for cookie in prepared:
            jar.set_cookie(cookie)
    except Exception:
        jar.clear()
        for cookie in old:
            jar.set_cookie(cookie)
        raise


def write_cookie_container(container, jar: CookieJar) -> bool:
    """Replace cookies in a raw jar-backed or writable mapping container.

    Returns False when the container is not writable/supported.
    """
    store = resolve_http_cookie_jar(container)
    if store is not None:
        lock = resolve_cookie_lock(store, container)
        with lock if lock is not None else nullcontext():
            replace_http_cookies(store, jar)
        return True
    if isinstance(container, Mapping):
        if not (hasattr(container, "clear") and hasattr(container, "update")):
            return False
        old = dict(container)
        try:
            container.clear()
            container.update(jar.get_dict())
        except Exception:
            container.clear()
            container.update(old)
            raise
        return True
    return False
