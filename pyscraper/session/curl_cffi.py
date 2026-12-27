"""Optional pyscraper-owned curl_cffi session."""

import warnings

from pyscraper.errors import ExceptionTranslator

from .cookies import SessionCookieMixin
from .translation import (
    _adopt_exception_translator,
    _warn_deprecated_exception_translator_option,
)

try:
    import curl_cffi.requests
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "curl_cffi":
        raise
    raise ImportError(
        "curl_cffi support requires the optional 'curl-cffi' extra. "
        'Install it with: pip install "pyscraper[curl-cffi]"'
    ) from exc


class Session(SessionCookieMixin, curl_cffi.requests.Session):
    """curl_cffi.requests.Session owned by pyscraper with session cookie methods."""

    def __init__(self, *args, exception_translator: ExceptionTranslator | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if exception_translator is not None:
            _warn_deprecated_exception_translator_option()
            _adopt_exception_translator(self, exception_translator)


__all__ = ["Session"]


def __getattr__(name):
    if name == "PyscraperCurlCffiSession":
        warnings.warn(
            "PyscraperCurlCffiSession is deprecated; "
            "use pyscraper.session.curl_cffi.Session instead",
            DeprecationWarning,
            stacklevel=2,
        )
        return Session
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
