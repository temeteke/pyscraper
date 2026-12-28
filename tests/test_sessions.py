import io
import sys
from types import SimpleNamespace

import pytest
import requests
from requests.adapters import BaseAdapter

from pyscraper import (
    Cookie,
    CookieJar,
    WebFile,
    adopt_cookie_policy,
    create_curl_cffi_session,
    create_requests_session,
)
from pyscraper.webpage.requests import WebPage as WebPageRequests

pytestmark = pytest.mark.no_mock_http


def _cookie(name, value="v", **kwargs):
    kwargs.setdefault("domain", "example.com")
    return Cookie(name=name, value=value, **kwargs)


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


def test_adopt_cookie_policy_preserves_subclass_custom_prepare_and_identity():
    class CustomSession(requests.Session):
        def __init__(self):
            super().__init__()
            self.prepare_calls = 0

        def prepare_request(self, request):
            self.prepare_calls += 1
            return super().prepare_request(request)

    session = CustomSession()
    adapter = RecordingAdapter()
    _mount(session, adapter)
    session.cookies = CookieJar(
        [
            _cookie("host", domain="example.com", host_only=True),
            _cookie("domain", domain="example.com", host_only=False),
        ]
    ).to_requests_jar()

    result = adopt_cookie_policy(session)
    assert result is session
    assert isinstance(session, CustomSession)
    assert adopt_cookie_policy(session) is session

    session.get("https://sub.example.com/")
    assert session.prepare_calls == 1
    assert adapter.calls[0][1] == "domain=v"


def test_adopt_cookie_policy_rejects_non_requests_sessions():
    with pytest.raises(ValueError, match="requests.Session only"):
        adopt_cookie_policy(SimpleNamespace())
    with pytest.raises(ValueError, match="requests.Session only"):
        adopt_cookie_policy(object())


def test_create_requests_session_uses_adapter_factory_and_preserves_class():
    class CustomSession(requests.Session):
        pass

    adapter = RecordingAdapter()

    def adapter_factory(session):
        session.mount("https://", adapter)
        adapter.session = session
        return None

    session = create_requests_session(
        session_class=CustomSession,
        adapter_factory=adapter_factory,
    )

    assert isinstance(session, CustomSession)
    session.cookies = CookieJar([_cookie("host", host_only=True)]).to_requests_jar()
    session.get("https://example.com/")
    assert adapter.calls[0][1] == "host=v"


def test_create_requests_session_response_class():
    class CustomResponse(requests.Response):
        pass

    session = create_requests_session(response_class=CustomResponse)
    adapter = session.get_adapter("https://example.com/")
    response = adapter.build_response(
        requests.Request("GET", "https://example.com/").prepare(),
        SimpleNamespace(
            status=200,
            headers={},
            reason="OK",
            url="https://example.com/",
            raw=io.BytesIO(b""),
        ),
    )
    assert isinstance(response, CustomResponse)


def test_adopt_cookie_policy_is_idempotent_on_pyscraper_session():
    from pyscraper.session.requests import Session

    session = Session()
    assert session._pyscraper_cookie_policy_adopted is True
    session.cookies.set("domainless", "1")
    assert adopt_cookie_policy(session) is session


def test_adopted_external_session_scopes_cookies_after_redirect():
    class RedirectAdapter(RecordingAdapter):
        def send(self, request, **kwargs):
            self.calls.append((request.url, request.headers.get("Cookie")))
            response = self.response_class()
            response.url = request.url
            response.request = request
            if request.url.startswith("https://example.com/"):
                response.status_code = 302
                response.headers["Location"] = "https://sub.example.com/"
            else:
                response.status_code = 200
            response.headers["Content-Length"] = "0"
            response.raw = io.BytesIO(b"")
            response.raw.decode_content = True
            return response

    adapter = RedirectAdapter()
    session = requests.Session()
    _mount(session, adapter)
    adopt_cookie_policy(session)
    jar = CookieJar(
        [
            _cookie("host", domain="example.com", host_only=True),
            _cookie("domain", domain="example.com", host_only=False),
        ]
    )

    with WebFile("https://example.com/", cookies=jar, session=session) as wf:
        wf.read()

    assert adapter.calls[0][0] == "https://example.com/"
    assert sorted((adapter.calls[0][1] or "").split("; ")) == ["domain=v", "host=v"]
    assert adapter.calls[1] == ("https://sub.example.com/", "domain=v")


def test_create_requests_session_response_class_end_to_end():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class CustomResponse(requests.Response):
        pass

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        session = create_requests_session(response_class=CustomResponse)
        response = session.get(f"http://127.0.0.1:{server.server_address[1]}/")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert isinstance(response, CustomResponse)
    assert response.status_code == 200
    assert response.content == b"ok"


class _FakeCurlResponse:
    def __init__(self, status_code=200, url="https://example.com/", headers=None):
        self.status_code = status_code
        self.url = url
        self.headers = headers or {}
        self.history = []
        self.content = b""
        self.text = ""

    def close(self):
        pass


class _FakeCurlCookies:
    def __init__(self):
        from http.cookiejar import CookieJar as HttpCookieJar

        self.jar = HttpCookieJar()

    def __iter__(self):
        return iter(self.jar)


class _FakeCurlSession:
    def __init__(self, **kwargs):
        self.cookies = _FakeCurlCookies()
        self.headers = {}
        self.init_kwargs = kwargs
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def fake_curl(monkeypatch):
    import importlib

    module = SimpleNamespace()
    module.Session = _FakeCurlSession
    module.Cookies = _FakeCurlCookies
    module.exceptions = SimpleNamespace(
        RequestException=Exception,
        ConnectionError=ConnectionError,
        Timeout=TimeoutError,
        TooManyRedirects=RuntimeError,
    )
    module_name = "pyscraper.webpage.curl_cffi"
    had_module = module_name in sys.modules
    webpage_package = importlib.import_module("pyscraper.webpage")
    had_package_attr = "curl_cffi" in webpage_package.__dict__
    original_package_attr = webpage_package.__dict__.get("curl_cffi")
    session_curl_module_name = "pyscraper.session.curl_cffi"
    had_session_curl_module = session_curl_module_name in sys.modules
    session_package = importlib.import_module("pyscraper.session")
    had_session_curl_attr = "curl_cffi" in session_package.__dict__
    original_session_curl_attr = session_package.__dict__.get("curl_cffi")
    monkeypatch.setitem(sys.modules, "curl_cffi", SimpleNamespace(requests=module))
    monkeypatch.setitem(sys.modules, "curl_cffi.requests", module)
    webpage_module = importlib.import_module(module_name)
    from pyscraper.session.cookies import SessionCookieMixin

    class FakeOwnedCurlSession(SessionCookieMixin, _FakeCurlSession):
        pass

    fake_package = SimpleNamespace(requests=module)
    monkeypatch.setattr(webpage_module, "curl_cffi", fake_package, raising=False)
    monkeypatch.setattr(webpage_module, "CurlCffiSession", FakeOwnedCurlSession)
    session_curl_module = importlib.import_module(session_curl_module_name)

    monkeypatch.setattr(session_curl_module, "Session", FakeOwnedCurlSession)
    yield module
    if not had_module:
        sys.modules.pop(module_name, None)
    if not had_session_curl_module:
        sys.modules.pop(session_curl_module_name, None)
        if had_session_curl_attr:
            session_package.__dict__["curl_cffi"] = original_session_curl_attr
        else:
            session_package.__dict__.pop("curl_cffi", None)
    if had_package_attr:
        webpage_package.__dict__["curl_cffi"] = original_package_attr
    else:
        webpage_package.__dict__.pop("curl_cffi", None)


def test_adopt_cookie_policy_rejects_domainless_cookies():
    session = requests.Session()
    session.cookies.set("a", "1")
    with pytest.raises(ValueError, match="domainless"):
        adopt_cookie_policy(session)


def test_session_factories_apply_cookies_with_url(fake_curl):
    session = create_requests_session(cookies={"a": "1"}, url="https://example.com/")
    cookie = next(iter(session.cookies))
    assert cookie.domain == "example.com"

    curl_session = create_curl_cffi_session(cookies={"b": "2"}, url="http://example.org/")
    assert {cookie.name for cookie in curl_session.cookies} == {"b"}


def test_create_curl_cffi_session_uses_native_options_without_wrapping(fake_curl):
    class CustomResponse(_FakeCurlResponse):
        pass

    session = create_curl_cffi_session(response_class=CustomResponse, impersonate="chrome124")
    assert isinstance(session, _FakeCurlSession)
    assert session.init_kwargs["response_class"] is CustomResponse
    assert session.init_kwargs["impersonate"] == "chrome124"
    assert not hasattr(session, "_pyscraper_cookie_policy_adopted")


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


def test_create_requests_session_defaults_to_public_session_class():
    from pyscraper.session.requests import Session

    session = create_requests_session()
    assert isinstance(session, Session)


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
