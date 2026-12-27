"""Deprecated compatibility shim; use :mod:`pyscraper.session.requests`."""

import warnings

warnings.warn(
    "pyscraper.requests is deprecated; use pyscraper.session.requests instead",
    DeprecationWarning,
    stacklevel=2,
)

from .session.requests import (  # noqa: E402
    RequestsMixin,
    Session,
)

PyscraperRequestsSession = Session

__all__ = ["PyscraperRequestsSession", "RequestsMixin"]
