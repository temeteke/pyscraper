"""Compatibility re-exports for the split cookie store modules."""

import warnings

from . import legacy_containers as _legacy
from . import store as _store

warnings.warn(
    "pyscraper.cookies.session_store is deprecated; use "
    "pyscraper.cookies.store and pyscraper.cookies.legacy_containers instead",
    DeprecationWarning,
    stacklevel=2,
)

CookieStore = _store.CookieStore
UnsupportedCookieSessionError = _store.UnsupportedCookieSessionError
apply_cookie_jar = _store.apply_cookie_jar
resolve_http_cookie_jar = _store.resolve_http_cookie_jar
write_session_cookie_jar = _store.write_session_cookie_jar
_http_cookie_store = _store.http_cookie_store
_cookie_lock = _store.cookie_lock
_replace_http_cookie_jar = _store.replace_http_cookie_jar
_prepared_http_cookies = _store.prepare_http_cookies
_read_session_cookie_jar = _legacy.read_legacy_cookie_jar
_transform_session_cookie_jar = _legacy.transform_legacy_cookie_jar
