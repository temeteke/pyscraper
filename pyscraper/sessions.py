"""Deprecated compatibility shim; use :mod:`pyscraper.session`."""

import warnings

warnings.warn(
    "pyscraper.sessions is deprecated; use pyscraper.session instead",
    DeprecationWarning,
    stacklevel=2,
)

from .session import (  # noqa: E402
    adopt_cookie_policy,
    create_curl_cffi_session,
    create_requests_session,
    read_session_cookie_jar,
    transform_session_cookie_jar,
)
from .session.cookies import SessionCookieMixin  # noqa: E402
from .session.requests import Session  # noqa: E402

PyscraperRequestsSession = Session

__all__ = [
    "PyscraperRequestsSession",
    "SessionCookieMixin",
    "adopt_cookie_policy",
    "create_curl_cffi_session",
    "create_requests_session",
    "read_session_cookie_jar",
    "transform_session_cookie_jar",
]
