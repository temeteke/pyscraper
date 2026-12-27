"""Session APIs: owned transports, known external adapters, and factories.

Optional curl_cffi exports and factory/adoption translators are loaded lazily.
Owned transport classes live in ``pyscraper.session.requests.Session`` and
``pyscraper.session.curl_cffi.Session``; the old ``Pyscraper*`` names are
deprecated compatibility aliases.
"""

from __future__ import annotations

import importlib
import warnings
from importlib.util import find_spec

from .cookies import (
    SessionCookieMixin,
    read_session_cookie_jar,
    transform_session_cookie_jar,
)

_LAZY_EXPORTS = {
    "adopt_cookie_policy": ("._api", "adopt_cookie_policy"),
    "adopt_exception_translator": (".translation", "adopt_exception_translator"),
    "create_curl_cffi_session": ("._api", "create_curl_cffi_session"),
    "create_requests_session": ("._api", "create_requests_session"),
}

_DEPRECATED_EXPORTS = {
    "PyscraperRequestsSession": (
        ".requests",
        "Session",
        "PyscraperRequestsSession is deprecated; use pyscraper.session.requests.Session instead",
    ),
    "PyscraperCurlCffiSession": (
        ".curl_cffi",
        "Session",
        "PyscraperCurlCffiSession is deprecated; use pyscraper.session.curl_cffi.Session instead",
    ),
}

__all__ = [
    "PyscraperRequestsSession",
    "SessionCookieMixin",
    "adopt_cookie_policy",
    "adopt_exception_translator",
    "create_curl_cffi_session",
    "create_requests_session",
    "read_session_cookie_jar",
    "transform_session_cookie_jar",
]

try:
    _curl_cffi_available = find_spec("curl_cffi") is not None
except (ImportError, AttributeError, ValueError):
    _curl_cffi_available = False
if _curl_cffi_available:
    __all__.append("PyscraperCurlCffiSession")


def __getattr__(name):
    deprecated = _DEPRECATED_EXPORTS.get(name)
    if deprecated is not None:
        module_name, attr_name, message = deprecated
        module = importlib.import_module(module_name, __name__)
        value = getattr(module, attr_name)
        warnings.warn(message, DeprecationWarning, stacklevel=2)
        return value
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
