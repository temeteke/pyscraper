import requests
from requests.sessions import merge_setting
from requests.structures import CaseInsensitiveDict

from pyscraper.cookies.model import HostOnlyCookiePolicy
from pyscraper.session.lifecycle import HTTPSessionLifecycleMixin
from pyscraper.session.user_agent import random_user_agent

from .cookies import SessionCookieMixin


def _has_explicit_cookie_header(request, session):
    merged_headers = merge_setting(
        getattr(request, "headers", {}),
        session.headers,
        dict_class=CaseInsensitiveDict,
    )
    return "Cookie" in merged_headers


class Session(SessionCookieMixin, requests.Session):
    """requests.Session owned by pyscraper with host-only cookie preparation."""

    def __init__(self):
        super().__init__()
        self.headers["User-Agent"] = random_user_agent()

    def prepare_request(self, request):
        # Check before super() because afterwards a generated Cookie header cannot be
        # distinguished from one explicitly supplied by the caller.
        has_explicit_cookie = _has_explicit_cookie_header(request, self)
        prepared = super().prepare_request(request)
        cookies = getattr(prepared, "_cookies", None)
        if cookies is None:
            return prepared
        cookies.set_policy(HostOnlyCookiePolicy())
        if not has_explicit_cookie:
            prepared.headers.pop("Cookie", None)
            prepared.prepare_cookies(cookies)
        return prepared


class RequestsMixin(HTTPSessionLifecycleMixin):
    """Public consumer-side requests lifecycle mixin.

    Subclasses use it to create owned pyscraper requests sessions with
    host-only cookie preparation, request-header/User-Agent handling, and
    canonical cookie state.
    """

    def _create_session(self):
        return Session()


__all__ = ["Session", "RequestsMixin"]
