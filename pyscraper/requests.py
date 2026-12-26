import requests

from pyscraper.cookies.http_headers import sync_response_cookies
from pyscraper.cookies.requests_adapter import _apply_host_only_cookie_policy
from pyscraper.http_session import HTTPSessionMixin


def _requests_keep_cookie_header(session, request):
    return any(str(key).lower() == "cookie" for key in getattr(request, "headers", ())) or any(
        str(key).lower() == "cookie" for key in session.headers
    )


def _apply_requests_cookie_policy(session, request, prepare):
    keep_header = _requests_keep_cookie_header(session, request)
    prepared = prepare(request)
    _apply_host_only_cookie_policy(prepared, keep_existing_header=keep_header)
    return prepared


def _sync_requests_response_cookies(session, request, send, **kwargs):
    response = send(request, **kwargs)
    sync_response_cookies(session, response)
    return response


class PyscraperRequestsSession(requests.Session):
    """requests session owned by pyscraper with host-only cookie preparation."""

    _pyscraper_cookie_policy_adopted = True

    def prepare_request(self, request):
        return _apply_requests_cookie_policy(self, request, super().prepare_request)

    def send(self, request, **kwargs):
        return _sync_requests_response_cookies(self, request, super().send, **kwargs)


def _create_requests_session():
    return PyscraperRequestsSession()


class RequestsMixin(HTTPSessionMixin):
    """requests-backed HTTP session mixin with host-only cookie preparation."""

    def _create_session(self):
        return _create_requests_session()
