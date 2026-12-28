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
        self.session = None
        self.response_class = response_class
        self.set_cookie = set_cookie
        self.error = error
        self.response_headers = response_headers or {}
        self.status_code = status_code

    def send(self, request, **kwargs):
        self.calls.append((request.url, request.headers.get("Cookie")))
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


def test_session_package_exports_remove_legacy_aliases():
    import pyscraper
    import pyscraper.session

    assert "PyscraperRequestsSession" not in pyscraper.session.__all__
    assert "PyscraperRequestsSession" not in pyscraper.__all__
    assert not hasattr(pyscraper, "PyscraperRequestsSession")
    assert not hasattr(pyscraper.session, "PyscraperRequestsSession")
    assert "PyscraperCurlCffiSession" not in pyscraper.session.__all__
    assert "PyscraperCurlCffiSession" not in pyscraper.__all__
    assert not hasattr(pyscraper, "PyscraperCurlCffiSession")
    assert not hasattr(pyscraper.session, "PyscraperCurlCffiSession")


def test_session_package_modules_are_documented():
    from pathlib import Path

    import pyscraper.session

    package_dir = Path(pyscraper.session.__file__).parent
    architecture = Path("docs/development/architecture.md").read_text()
    for module in package_dir.glob("*.py"):
        assert module.name in architecture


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
