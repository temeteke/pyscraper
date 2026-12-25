import requests

from pyscraper.cookies.http_headers import sync_response_cookies
from pyscraper.cookies.requests_adapter import _apply_host_only_cookie_policy
from pyscraper.http_session import HTTPSessionMixin


class PyscraperRequestsSession(requests.Session):
    """requests session owned by pyscraper with host-only cookie preparation."""

    _pyscraper_cookie_policy_adopted = True

    def prepare_request(self, request):
        keep_header = any(
            str(key).lower() == "cookie" for key in getattr(request, "headers", ())
        ) or any(str(key).lower() == "cookie" for key in self.headers)
        prepared = super().prepare_request(request)
        _apply_host_only_cookie_policy(prepared, keep_existing_header=keep_header)
        return prepared

    def send(self, request, **kwargs):
        response = super().send(request, **kwargs)
        sync_response_cookies(self, response)
        return response


def _create_requests_session():
    return PyscraperRequestsSession()


class RequestsMixin(HTTPSessionMixin):
    """requests-backed HTTP session mixin with host-only cookie preparation."""

    def _create_session(self):
        return _create_requests_session()
