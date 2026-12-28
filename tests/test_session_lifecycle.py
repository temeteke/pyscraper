import io

import pytest
import requests
from requests.adapters import BaseAdapter

from pyscraper import WebFile
from pyscraper.webpage.requests import WebPage as WebPageRequests

pytestmark = pytest.mark.no_mock_http


class RecordingAdapter(BaseAdapter):
    def __init__(
        self,
        *,
        response_class=requests.Response,
        set_cookie=None,
        error=None,
        response_headers=None,
        status_code=200,
    ):
        self.calls = []
        self.requests = []
        self.session = None
        self.response_class = response_class
        self.set_cookie = set_cookie
        self.error = error
        self.response_headers = response_headers or {}
        self.status_code = status_code

    def send(self, request, **kwargs):
        self.calls.append((request.url, request.headers.get("Cookie")))
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        if self.set_cookie is not None:
            self.set_cookie(self.session, request)
        response = self.response_class()
        response.status_code = self.status_code
        response.url = request.url
        response.request = request
        response.headers["Content-Length"] = "0"
        response.headers.update(self.response_headers)
        response.raw = io.BytesIO(b"")
        response.raw.decode_content = True
        return response

    def close(self):
        pass


def _mount(session, adapter):
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    adapter.session = session
    return session


def test_borrowed_session_survives_close_and_is_reused():
    adapter = RecordingAdapter()
    session = _mount(requests.Session(), adapter)
    wf = WebFile("https://example.com/file", session=session)
    with wf:
        pass
    assert wf.session is session
    with wf:
        pass
    assert wf.session is session
    assert len(adapter.calls) == 2


def test_open_session_merges_request_headers_case_insensitively_for_external_session():
    class CloudScraperLike(requests.Session):
        pass

    session = CloudScraperLike()
    original = {"user-agent": "old", "X-Keep": "1"}
    session.headers = original
    page = WebPageRequests(
        "https://example.com/",
        session=session,
        headers={"User-Agent": "new"},
    )

    page.open_session()
    page.close_session()

    assert session.headers is original
    assert [key for key in original if key.lower() == "user-agent"] == ["User-Agent"]
    assert original["User-Agent"] == "new"
    assert original["X-Keep"] == "1"


def test_standard_requests_headers_identity_and_update_remain_usable():
    session = requests.Session()
    original = session.headers
    page = WebPageRequests(
        "https://example.com/",
        session=session,
        headers={"User-Agent": "Custom/1.0"},
    )

    page.open_session()
    assert session.headers is original
    session.headers.update({"X-Extra": "1"})
    assert page.headers["X-Extra"] == "1"
    assert page.headers["User-Agent"] == "Custom/1.0"
    assert session.headers["User-Agent"] == "Custom/1.0"
    page.close_session()


def test_headers_setter_and_getter_merge_case_insensitively():
    session = requests.Session()
    original = {"user-agent": "old", "X-Session": "keep"}
    session.headers = original
    page = WebPageRequests("https://example.com/", session=session)
    page.open_session()
    page.headers = {"x-request": "1", "User-Agent": "new"}

    assert session.headers is original
    assert page.headers["x-request"] == "1"
    assert page.headers["User-Agent"] == "new"
    assert page.user_agent == "new"
    assert original["X-Session"] == "keep"
    assert [key for key in original if key.lower() == "user-agent"] == ["User-Agent"]

    page.headers = {"user-agent": "next"}

    assert page.headers["user-agent"] == "next"
    assert page.user_agent == "next"
    assert "x-request" not in original
    assert original["X-Session"] == "keep"
    assert [key for key in original if key.lower() == "user-agent"] == ["user-agent"]
    page.close_session()


def test_default_user_agent_detection_is_case_insensitive():
    session = requests.Session()
    session.headers = {"user-agent": "custom"}
    page = WebPageRequests("https://example.com/", session=session)

    page.open_session()

    assert session.headers == {"user-agent": "custom"}
    page.close_session()

    session.headers = {"user-agent": ""}
    page = WebPageRequests("https://example.com/", session=session)
    page.open_session()
    assert session.headers == {"user-agent": ""}
    page.close_session()

    session.headers = {}
    page = WebPageRequests("https://example.com/", session=session)
    page.open_session()
    assert [key for key in session.headers if key.lower() == "user-agent"] == ["User-Agent"]
    assert session.headers["User-Agent"]
    page.close_session()


def test_external_curl_cffi_session_headers_normalized_with_identity():
    curl_requests = pytest.importorskip("curl_cffi.requests")
    from pyscraper.webpage.curl_cffi import WebPage as WebPageCurlCffi

    session = curl_requests.Session()
    original = session.headers
    session.headers["user-agent"] = "old"
    session.headers["X-Keep"] = "1"
    page = WebPageCurlCffi(
        "https://example.com/",
        session=session,
        headers={"User-Agent": "new"},
    )

    page.open_session()
    page.close_session()

    assert session.headers is original
    matches = [
        (key, value) for key, value in session.headers.items() if str(key).lower() == "user-agent"
    ]
    assert len(matches) == 1
    assert matches[0][1] == "new"
    assert session.headers["X-Keep"] == "1"


def test_webfile_custom_status_cleanup_keeps_owned_session():
    class CustomStatusError(Exception):
        pass

    class CustomStatusResponse(requests.Response):
        def raise_for_status(self):
            raise CustomStatusError("custom status")

    adapter = RecordingAdapter(response_class=CustomStatusResponse, status_code=418)
    session = requests.Session()
    _mount(session, adapter)
    closed = []
    original_close = session.close
    session.close = lambda: (closed.append(True), original_close())
    wf = WebFile("https://example.com/", session=session)
    wf.open_session()
    wf._owned_session = session
    try:
        with pytest.raises(CustomStatusError):
            wf.open_response()
        assert wf.session is session
        assert closed == []
    finally:
        wf.close_session()


def test_webfile_open_custom_status_propagates_and_closes_response_for_borrowed_session():
    class CustomStatusError(Exception):
        pass

    class CustomStatusResponse(requests.Response):
        closed = False

        def raise_for_status(self):
            raise CustomStatusError("custom status")

        def close(self):
            self.closed = True
            super().close()

    class RecordingResponseAdapter(RecordingAdapter):
        response = None

        def send(self, request, **kwargs):
            response = super().send(request, **kwargs)
            self.response = response
            return response

    adapter = RecordingResponseAdapter(response_class=CustomStatusResponse, status_code=418)
    session = requests.Session()
    _mount(session, adapter)
    wf = WebFile("https://example.com/", session=session)

    with pytest.raises(CustomStatusError, match="custom status"):
        wf.open()

    assert adapter.response.closed is True
    assert wf.response is None
    assert wf.session is session
    assert session.adapters["https://"] is adapter


def test_webfile_open_custom_status_propagates_and_closes_owned_session():
    class CustomStatusError(Exception):
        pass

    class CustomStatusResponse(requests.Response):
        def raise_for_status(self):
            raise CustomStatusError("custom status")

    adapter = RecordingAdapter(response_class=CustomStatusResponse, status_code=418)
    session = requests.Session()
    _mount(session, adapter)
    closed = []
    original_close = session.close
    session.close = lambda: (closed.append(True), original_close())
    wf = WebFile("https://example.com/")
    wf._create_session = lambda: session

    with pytest.raises(CustomStatusError, match="custom status"):
        wf.open()

    assert closed == [True]
    assert wf.session is None
    assert wf.response is None


def test_session_package_modules_are_documented():
    from pathlib import Path

    import pyscraper.session

    package_dir = Path(pyscraper.session.__file__).parent
    architecture = Path("docs/development/architecture.md").read_text()
    for module in package_dir.glob("*.py"):
        assert module.name in architecture


def test_requests_session_does_not_send_python_requests_user_agent():
    from pyscraper.session.requests import Session

    adapter = RecordingAdapter()
    session = _mount(Session(), adapter)
    try:
        session.get("https://example.com/")
        sent_user_agent = adapter.requests[0].headers["User-Agent"]
        assert sent_user_agent == session.headers["User-Agent"]
        assert sent_user_agent
        assert "python-requests" not in sent_user_agent.lower()
        assert "requests" not in sent_user_agent.lower()

        session.headers["User-Agent"] = "Custom/1.0"
        session.get("https://example.com/")
        assert adapter.requests[-1].headers["User-Agent"] == "Custom/1.0"
    finally:
        session.close()


def test_explicit_user_agent_is_not_overwritten_by_session_lifecycle():
    page = WebPageRequests(
        "https://example.com/",
        headers={"user-agent": "Custom/1.0"},
    )
    page.open_session()
    try:
        assert page.user_agent == "Custom/1.0"
        assert page.session.headers["user-agent"] == "Custom/1.0"
        assert [key for key in page.session.headers if key.lower() == "user-agent"] == [
            "user-agent"
        ]
    finally:
        page.close_session()

    wf = WebFile("https://example.com/", headers={"User-Agent": "Custom/2.0"})
    wf.open_session()
    try:
        assert wf.user_agent == "Custom/2.0"
        assert wf.session.headers["User-Agent"] == "Custom/2.0"
        assert [key for key in wf.session.headers if key.lower() == "user-agent"] == ["User-Agent"]
    finally:
        wf.close_session()


def test_explicit_session_user_agent_is_kept_for_borrowed_requests_session():
    from pyscraper.session.requests import Session

    session = Session()
    session.headers["User-Agent"] = "Custom/1.0"
    page = WebPageRequests("https://example.com/", session=session)

    page.open_session()
    try:
        assert session.headers["User-Agent"] == "Custom/1.0"
        assert page.user_agent == "Custom/1.0"
    finally:
        page.close_session()


def test_explicit_empty_user_agent_is_preserved():
    session = requests.Session()
    session.headers = {"user-agent": ""}
    page = WebPageRequests("https://example.com/", session=session)

    page.open_session()
    try:
        assert session.headers == {"user-agent": ""}
        assert page.user_agent == ""
    finally:
        page.close_session()


def test_curl_cffi_session_user_agent_handles_impersonate_and_explicit_headers():
    pytest.importorskip("curl_cffi.requests")
    from pyscraper.session.curl_cffi import Session as CurlCffiSession

    def user_agent_headers(session):
        return [
            (key, value)
            for key, value in session.headers.items()
            if str(key).lower() == "user-agent"
        ]

    impersonated = CurlCffiSession(impersonate="chrome124")
    try:
        assert user_agent_headers(impersonated) == []
    finally:
        impersonated.close()

    explicit_with_impersonate = CurlCffiSession(
        impersonate="chrome124",
        headers={"User-Agent": "Custom/1.0"},
    )
    try:
        [(key, user_agent)] = user_agent_headers(explicit_with_impersonate)
        assert key.lower() == "user-agent"
        assert user_agent == "Custom/1.0"
    finally:
        explicit_with_impersonate.close()

    plain = CurlCffiSession()
    try:
        [(_, user_agent)] = user_agent_headers(plain)
        assert user_agent
        assert "requests" not in user_agent.lower()
    finally:
        plain.close()

    explicit = CurlCffiSession(headers={"user-agent": "Custom/2.0"})
    try:
        [(key, user_agent)] = user_agent_headers(explicit)
        assert key.lower() == "user-agent"
        assert user_agent == "Custom/2.0"
    finally:
        explicit.close()

    explicit_empty = CurlCffiSession(headers={"User-Agent": ""})
    try:
        [(key, user_agent)] = user_agent_headers(explicit_empty)
        assert key.lower() == "user-agent"
        assert user_agent == ""
    finally:
        explicit_empty.close()


class _CountingUserAgentProvider:
    def __init__(self):
        self.calls = 0

    @property
    def random(self):
        self.calls += 1
        return f"Desktop/{self.calls}"


def test_owned_webpage_and_webfile_do_not_double_inject_user_agent(mocker):
    provider = _CountingUserAgentProvider()
    mocker.patch("pyscraper.session.user_agent._user_agent_provider", return_value=provider)

    page = WebPageRequests("https://example.com/")
    page.open_session()
    try:
        assert page.user_agent == "Desktop/1"
        assert provider.calls == 1
    finally:
        page.close_session()

    provider = _CountingUserAgentProvider()
    mocker.patch("pyscraper.session.user_agent._user_agent_provider", return_value=provider)
    wf = WebFile("https://example.com/")
    wf.open_session()
    try:
        assert wf.user_agent == "Desktop/1"
        assert provider.calls == 1
    finally:
        wf.close_session()


def test_external_session_without_user_agent_gets_single_injection(mocker):
    provider = _CountingUserAgentProvider()
    mocker.patch("pyscraper.session.user_agent._user_agent_provider", return_value=provider)

    session = requests.Session()
    session.headers.pop("User-Agent", None)
    page = WebPageRequests("https://example.com/", session=session)
    page.open_session()
    try:
        assert session.headers["User-Agent"] == "Desktop/1"
        assert provider.calls == 1
        page.open_session()
        assert session.headers["User-Agent"] == "Desktop/1"
        assert provider.calls == 1
    finally:
        page.close_session()


def test_curl_cffi_webpage_does_not_double_inject_user_agent(mocker):
    pytest.importorskip("curl_cffi.requests")
    from pyscraper.webpage.curl_cffi import WebPage as WebPageCurlCffi

    provider = _CountingUserAgentProvider()
    mocker.patch("pyscraper.session.user_agent._user_agent_provider", return_value=provider)
    page = WebPageCurlCffi("https://example.com/")
    page.open_session()
    try:
        assert page.user_agent == "Desktop/1"
        assert provider.calls == 1
    finally:
        page.close_session()

    provider = _CountingUserAgentProvider()
    mocker.patch("pyscraper.session.user_agent._user_agent_provider", return_value=provider)
    page = WebPageCurlCffi("https://example.com/", impersonate="chrome124")
    page.open_session()
    try:
        assert page.user_agent is None
        assert provider.calls == 0
    finally:
        page.close_session()


def test_external_session_with_user_agent_is_not_injected(mocker):
    provider = _CountingUserAgentProvider()
    mocker.patch("pyscraper.session.user_agent._user_agent_provider", return_value=provider)

    session = requests.Session()
    session.headers["User-Agent"] = "Custom/1.0"
    page = WebPageRequests("https://example.com/", session=session)
    page.open_session()
    try:
        assert session.headers["User-Agent"] == "Custom/1.0"
        assert provider.calls == 0
    finally:
        page.close_session()


def test_requests_mixin_is_public_extension_point():
    import pyscraper.session.requests as session_requests
    from pyscraper.session.lifecycle import HTTPSessionLifecycleMixin
    from pyscraper.session.requests import RequestsMixin, Session

    assert session_requests.__all__ == ["Session", "RequestsMixin"]
    assert issubclass(RequestsMixin, HTTPSessionLifecycleMixin)

    class CustomRequestsMixin(RequestsMixin):
        pass

    mixin = CustomRequestsMixin()
    assert isinstance(mixin._create_session(), Session)
