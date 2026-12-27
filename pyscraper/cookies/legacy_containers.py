"""Compatibility helpers for legacy structural cookie containers."""

from collections.abc import Mapping
from contextlib import nullcontext

from .model import CookieJar
from .store import (
    cookie_lock,
    http_cookie_store,
    prepare_http_cookies,
    replace_http_cookie_jar,
    write_session_cookie_jar,
)


def read_legacy_cookie_jar(session, *, url=None, domain=None):
    """Read cookies from a legacy structural session cookie container."""
    raw = getattr(session, "cookies", None)
    store = http_cookie_store(raw)
    if store is not None:
        lock = cookie_lock(raw, store)
        with lock if lock is not None else nullcontext():
            return CookieJar.from_http_cookiejar(store, url=url, domain=domain)
    if isinstance(raw, Mapping):
        return CookieJar.from_mapping(raw, url=url, domain=domain)
    return None


def transform_legacy_cookie_jar(session, transform, *, url=None, domain=None):
    """Atomically update a legacy structural session cookie container."""
    raw = getattr(session, "cookies", None)
    native = http_cookie_store(raw)
    if native is not None:
        lock = cookie_lock(raw, native)
        with lock if lock is not None else nullcontext():
            updated = transform(CookieJar.from_http_cookiejar(native, url=url, domain=domain))
            if not isinstance(updated, CookieJar):
                raise TypeError(
                    f"Cookie transform must return CookieJar, got {type(updated).__name__}"
                )
            replace_http_cookie_jar(native, prepare_http_cookies(updated))
        return updated
    if isinstance(raw, Mapping):
        updated = transform(CookieJar.from_mapping(raw, url=url, domain=domain))
        if not isinstance(updated, CookieJar):
            raise TypeError(
                f"Cookie transform must return CookieJar, got {type(updated).__name__}"
            )
        if not write_session_cookie_jar(session, updated):
            return None
        return updated
    return None
