from collections.abc import Mapping
from contextlib import nullcontext
from http.cookiejar import CookieJar as HttpCookieJar
from typing import Protocol, runtime_checkable

from .model import CookieJar, coerce_cookie_jar, cookie_to_http_cookie


@runtime_checkable
class CookieStore(Protocol):
    """Storage adapter for explicit response-cookie attribute synchronization.

    Implementations convert a custom session's cookie storage to the canonical
    :class:`CookieJar` and write it back. Pass an implementation explicitly to
    :func:`pyscraper.sync_response_cookies`; it is never installed implicitly
    on a session.
    """

    def read(self, session) -> CookieJar: ...

    def write(self, session, jar: CookieJar) -> None: ...


class UnsupportedCookieSessionError(TypeError):
    """Raised when a session has no supported writable cookie storage."""


def is_http_cookie_jar(value):
    """Return whether ``value`` provides the stdlib cookie-jar operations."""
    if isinstance(value, HttpCookieJar):
        return True
    return all(
        callable(getattr(value, name, None)) for name in ("__iter__", "clear", "set_cookie")
    )


def _http_cookie_store(raw):
    """Return the underlying cookie jar for a session cookie container."""
    if is_http_cookie_jar(raw):
        return raw
    store = getattr(raw, "jar", None)
    if is_http_cookie_jar(store):
        return store
    return None


def resolve_http_cookie_jar(cookie_container):
    """Return the underlying stdlib jar for a session cookie container."""
    return _http_cookie_store(cookie_container)


def _replace_http_cookie_jar(raw, cookies):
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


def _write_http_cookie_jar(store, jar: CookieJar):
    prepared = [cookie_to_http_cookie(cookie) for cookie in jar]
    lock = getattr(store, "_cookies_lock", None)
    with lock if lock is not None else nullcontext():
        _replace_http_cookie_jar(store, prepared)


def read_session_cookie_jar(session, *, url=None, domain=None):
    """Return a detached :class:`CookieJar` read from ``session.cookies``.

    Plain mapping containers and domainless stdlib/requests cookies need
    ``url`` or ``domain`` to bind their entries as host-only cookies.
    """
    raw = getattr(session, "cookies", None)
    store = _http_cookie_store(raw)
    if store is not None:
        return CookieJar.from_http_cookiejar(store, url=url, domain=domain)
    if isinstance(raw, Mapping):
        return CookieJar.from_mapping(raw, url=url, domain=domain)
    return None


def write_session_cookie_jar(session, jar: CookieJar) -> bool:
    """Replace session cookies without replacing supported cookie containers."""
    raw = getattr(session, "cookies", None)
    store = _http_cookie_store(raw)
    if store is not None:
        _write_http_cookie_jar(store, jar)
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


def transform_session_cookie_jar(session, transform, *, url=None, domain=None):
    """Atomically update a session's cookies and return the resulting jar.

    ``transform`` receives a detached snapshot and returns its replacement.
    The update is performed while holding the underlying jar lock when one is
    available. Returns ``None`` when the session has no supported store.
    """
    raw = getattr(session, "cookies", None)
    native = _http_cookie_store(raw)
    if native is not None:
        lock = getattr(native, "_cookies_lock", None)
        with lock if lock is not None else nullcontext():
            updated = transform(CookieJar.from_http_cookiejar(native, url=url, domain=domain))
            _write_http_cookie_jar(native, updated)
        return updated
    if isinstance(raw, Mapping):
        updated = transform(CookieJar.from_mapping(raw, url=url, domain=domain))
        if not write_session_cookie_jar(session, updated):
            return None
        return updated
    return None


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
