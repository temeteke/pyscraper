import requests

from pyscraper.cookies.requests_adapter import _scope_prepared_cookies
from pyscraper.http_session import HTTPSessionMixin


class _PyscraperRequestsSession(requests.Session):
    """requests session owned by pyscraper with scoped cookie preparation."""

    def prepare_request(self, request):
        keep_header = any(
            str(key).lower() == "cookie" for key in getattr(request, "headers", ())
        ) or any(str(key).lower() == "cookie" for key in self.headers)
        prepared = super().prepare_request(request)
        _scope_prepared_cookies(prepared, keep_existing_header=keep_header)
        return prepared


def _create_requests_session():
    return _PyscraperRequestsSession()


class RequestsMixin(HTTPSessionMixin):
    """requests-backed HTTP session mixin with scoped cookie preparation."""

    def _create_session(self):
        return _create_requests_session()
