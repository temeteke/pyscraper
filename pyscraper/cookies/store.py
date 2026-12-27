from collections.abc import Mapping
from contextlib import nullcontext
from typing import Protocol, runtime_checkable

from .model import CookieJar, coerce_cookie_jar, cookie_to_http_cookie, is_http_cookie_jar


@runtime_checkable
class CookieStore(Protocol):
    """Explicit hook for custom response-cookie attribute synchronization.

    Implementations convert a custom session's cookie storage to the canonical
    :class:`CookieJar` and write it back. Pass an implementation explicitly to
    :func:`pyscraper.sync_response_cookies`; it is never installed or discovered
    implicitly. This narrow metadata-sync hook is separate from pyscraper's
    session cookie adapters for known requests and curl_cffi sessions.
    """

    def read(self, session) -> CookieJar: ...

    def write(self, session, jar: CookieJar) -> None: ...


class UnsupportedCookieSessionError(TypeError):
    """Raised when a session has no supported cookie storage for the operation."""


def http_cookie_store(raw):
    """Return the underlying cookie jar for a session cookie container."""
    if is_http_cookie_jar(raw):
        return raw
    store = getattr(raw, "jar", None)
    if is_http_cookie_jar(store):
        return store
    return None


def cookie_lock(raw, store):
    """Return the transport cookie lock for a jar-backed container, if any."""
    for candidate in (store, raw):
        lock = getattr(candidate, "_cookies_lock", None)
        if lock is not None and hasattr(lock, "__enter__") and hasattr(lock, "__exit__"):
            return lock
    return None


def resolve_http_cookie_jar(cookie_container):
    """Return the underlying stdlib jar for a session cookie container."""
    return http_cookie_store(cookie_container)


def replace_http_cookie_jar(raw, cookies):
    old = list(raw)
    try:
        raw.clear()
        for cookie in cookies:
            raw.set_cookie(cookie)
    except Exception:
        raw.clear()
        for cookie in old:
            raw.set_cookie(cookie)
        raise


def prepare_http_cookies(jar: CookieJar):
    return [cookie_to_http_cookie(cookie) for cookie in jar]


def write_session_cookie_jar(session, jar: CookieJar) -> bool:
    """Replace session cookies without replacing supported cookie containers."""
    raw = getattr(session, "cookies", None)
    store = http_cookie_store(raw)
    if store is not None:
        lock = cookie_lock(raw, store)
        prepared = prepare_http_cookies(jar)
        with lock if lock is not None else nullcontext():
            replace_http_cookie_jar(store, prepared)
        return True
    if isinstance(raw, Mapping):
        if not (hasattr(raw, "clear") and hasattr(raw, "update")):
            return False
        old = dict(raw)
        try:
            raw.clear()
            raw.update(jar.get_dict())
        except Exception:
            raw.clear()
            raw.update(old)
            raise
        return True
    return False


def apply_cookie_jar(session, cookies, *, url=None, domain=None) -> CookieJar:
    """Replace a session's cookies while preserving cookie attributes.

    Jar-backed containers preserve attributes and same-name
    cookies from different domains or paths. Plain mappings store names and
    values only, so they cannot retain those attributes or separate scopes;
    mapping inputs are bound as host-only cookies using ``url`` or ``domain``.
    The session's cookie container object is kept whenever possible. The
    returned snapshot is detached from the session. This never installs a
    request-policy wrapper on the session.
    """
    jar = coerce_cookie_jar(cookies, url=url, domain=domain)
    try:
        written = write_session_cookie_jar(session, jar)
    except (AttributeError, TypeError) as e:
        raise UnsupportedCookieSessionError(
            f"Session {type(session).__name__} has no writable cookies container"
        ) from e
    if not written:
        raise UnsupportedCookieSessionError(
            f"Session {type(session).__name__} has no writable cookies container"
        )
    return jar.copy()
