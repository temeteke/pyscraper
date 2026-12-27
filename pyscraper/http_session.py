"""Deprecated compatibility shim for ``pyscraper.session.lifecycle``."""

import logging
import warnings

from pyscraper.session import lifecycle as _lifecycle

warnings.warn(
    "pyscraper.http_session is deprecated; use "
    "pyscraper.session.lifecycle.HTTPSessionLifecycleMixin instead",
    DeprecationWarning,
    stacklevel=2,
)

HTTPSessionMixin = _lifecycle.HTTPSessionLifecycleMixin
_make_user_agent = _lifecycle._make_user_agent
_get_user_agent = _lifecycle._get_user_agent
logger = logging.getLogger("pyscraper.http_session")
__all__ = ["HTTPSessionMixin"]
