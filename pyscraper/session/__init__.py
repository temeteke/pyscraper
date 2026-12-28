"""Session APIs: owned transports and session cookie helpers.

Owned transport classes live in ``pyscraper.session.requests.Session`` and
``pyscraper.session.curl_cffi.Session``.
"""

from __future__ import annotations

from .cookies import (
    UnsupportedCookieSessionError,
    apply_cookie_jar,
    read_session_cookie_jar,
)

__all__ = [
    "UnsupportedCookieSessionError",
    "apply_cookie_jar",
    "read_session_cookie_jar",
]
