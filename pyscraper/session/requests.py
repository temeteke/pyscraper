import warnings

import requests

from pyscraper.cookies.http_headers import sync_response_cookies
from pyscraper.cookies.requests_adapter import _apply_host_only_cookie_policy
from pyscraper.errors import ExceptionTranslator
from pyscraper.session.lifecycle import HTTPSessionLifecycleMixin
from pyscraper.session.translation import (
    _adopt_exception_translator,
    _warn_deprecated_exception_translator_option,
)

from .cookies import SessionCookieMixin


def _requests_keep_cookie_header(session, request):
    return any(str(key).lower() == "cookie" for key in getattr(request, "headers", ())) or any(
        str(key).lower() == "cookie" for key in session.headers
    )


def apply_requests_cookie_policy(session, request, prepare):
    keep_header = _requests_keep_cookie_header(session, request)
    prepared = prepare(request)
    _apply_host_only_cookie_policy(prepared, keep_existing_header=keep_header)
    return prepared


def sync_requests_response_cookies(session, request, send, **kwargs):
    response = send(request, **kwargs)
    sync_response_cookies(session, response)
    return response


class Session(SessionCookieMixin, requests.Session):
    """requests.Session owned by pyscraper with host-only cookie preparation."""

    _pyscraper_cookie_policy_adopted = True

    def __init__(self, *args, exception_translator: ExceptionTranslator | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if exception_translator is not None:
            _warn_deprecated_exception_translator_option()
            _adopt_exception_translator(self, exception_translator)

    def prepare_request(self, request):
        return apply_requests_cookie_policy(self, request, super().prepare_request)

    def send(self, request, **kwargs):
        return sync_requests_response_cookies(self, request, super().send, **kwargs)


def _create_requests_session():
    return Session()


class RequestsMixin(HTTPSessionLifecycleMixin):
    """Public consumer-side requests lifecycle mixin.

    Subclasses use it to create owned pyscraper requests sessions with
    host-only cookie preparation, request-header/User-Agent handling, and
    canonical cookie state.
    """

    def _create_session(self):
        return _create_requests_session()


__all__ = ["Session", "RequestsMixin"]


def __getattr__(name):
    if name == "PyscraperRequestsSession":
        warnings.warn(
            "PyscraperRequestsSession is deprecated; "
            "use pyscraper.session.requests.Session instead",
            DeprecationWarning,
            stacklevel=2,
        )
        return Session
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
