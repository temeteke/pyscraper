import io
import sys
from types import SimpleNamespace

import pytest
import requests
from requests.adapters import BaseAdapter
from requests.cookies import create_cookie

from pyscraper import (
    Cookie,
    CookieJar,
    WebFile,
    adopt_cookie_policy,
    create_curl_cffi_session,
    create_requests_session,
    mark_cookie_attributes,
    parse_response_cookies,
    sync_response_cookies,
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


def test_pyscraper_requests_session_preserves_response_cookie_attributes():
    def add_cookie(session, request):
        cookie = create_cookie("sid", "abc", domain="example.com", path="/")
        cookie.domain_specified = False
        session.cookies.set_cookie(cookie)

    session = requests.Session()
    adapter = RecordingAdapter(
        set_cookie=add_cookie,
        response_headers={"Set-Cookie": "sid=abc; Path=/; HttpOnly; SameSite=Lax"},
    )
    _mount(session, adapter)
    adopt_cookie_policy(session)

    session.get("https://example.com/")

    cookie = next(c for c in CookieJar.from_http_cookiejar(session.cookies) if c.name == "sid")
    assert cookie.http_only is True
    assert cookie.same_site == "lax"


def test_parse_response_cookies_collects_history_metadata():
    history = SimpleNamespace(
        url="https://example.com/start",
        headers={"Set-Cookie": "old=1; Path=/; HttpOnly"},
    )
    response = SimpleNamespace(
        url="https://example.com/app/page",
        headers={"Set-Cookie": "sid=2; Path=/app; HttpOnly; SameSite=Strict"},
        history=[history],
    )

    parsed = parse_response_cookies(response)
    assert [
        (item.name, item.domain, item.path, item.http_only, item.same_site) for item in parsed
    ] == [
        ("old", "example.com", "/", True, None),
        ("sid", "example.com", "/app", True, "strict"),
    ]


def test_parse_response_cookies_validates_domain_and_relative_path():
    response = SimpleNamespace(
        url="https://example.com/app/page",
        headers={
            "Set-Cookie": (
                "relative=1; Path=relative",
                "cross=1; Domain=victim.example; Path=/",
                "label=1; Domain=com; Path=/",
            )
        },
        history=[],
    )
    parsed = parse_response_cookies(response)
    assert [(item.name, item.path) for item in parsed] == [("relative", "/app")]

    localhost = SimpleNamespace(
        url="http://localhost/",
        headers={"Set-Cookie": "a=1; Domain=localhost; Path=/"},
        history=[],
    )
    assert parse_response_cookies(localhost)[0].domain == "localhost"

    ip = SimpleNamespace(
        url="http://127.0.0.1/",
        headers={"Set-Cookie": "a=1; Domain=127.0.0.1; Path=/"},
        history=[],
    )
    ip_cookie = parse_response_cookies(ip)[0]
    assert ip_cookie.domain == "127.0.0.1"
    assert ip_cookie.host_only is True


def test_sync_response_cookies_preserves_existing_and_domainless_cookies():
    session = requests.Session()
    session.cookies.set("keep", "1", domain="example.com", path="/")
    for cookie in session.cookies:
        if cookie.name == "keep":
            cookie._rest["HttpOnly"] = True
    session.cookies.set("plain", "1")
    sid = create_cookie("sid", "2", domain="example.com", path="/")
    sid.domain_specified = False
    session.cookies.set_cookie(sid)
    response = SimpleNamespace(
        url="https://example.com/",
        headers={"Set-Cookie": "sid=2; Path=/; HttpOnly; SameSite=Lax"},
        history=[],
    )

    sync_response_cookies(session, response)

    by_name = {cookie.name: cookie for cookie in session.cookies}
    assert by_name["keep"].value == "1"
    assert by_name["keep"]._rest.get("HttpOnly") is True
    assert by_name["plain"].value == "1"
    assert by_name["sid"].value == "2"
    assert by_name["sid"]._rest.get("HttpOnly") is True
    assert by_name["sid"]._rest.get("SameSite") == "Lax"


def test_custom_cookie_store_marks_existing_attributes_only():
    class WrapperSession:
        def __init__(self):
            self.storage = CookieJar([_cookie("sid", "1")])

    class Store:
        def read(self, session):
            return session.storage.copy()

        def write(self, session, jar):
            session.storage = jar.copy()

    session = WrapperSession()
    store = Store()
    response = SimpleNamespace(
        url="https://example.com/",
        headers={"Set-Cookie": ("sid=1; Path=/; HttpOnly; SameSite=Lax", "new=2; Path=/")},
        history=[],
    )

    synced = sync_response_cookies(session, response, store=store)

    by_name = {cookie.name: cookie for cookie in synced}
    assert set(by_name) == {"sid"}
    assert by_name["sid"].http_only is True
    assert by_name["sid"].same_site == "lax"
    stored = next(iter(session.storage))
    assert stored.http_only is True
    assert stored.same_site == "lax"


def test_public_mark_cookie_attributes_updates_requests_jar():
    jar = requests.cookies.RequestsCookieJar()
    cookie = create_cookie("sid", "1", domain="example.com", path="/")
    cookie.domain_specified = False
    jar.set_cookie(cookie)
    response = SimpleNamespace(
        url="https://example.com/",
        headers={"Set-Cookie": "sid=1; Path=/; HttpOnly; SameSite=Lax"},
        history=[],
    )

    mark_cookie_attributes(response, jar)

    assert cookie._rest["HttpOnly"] is True
    assert cookie._rest["SameSite"] == "Lax"


def test_mark_cookie_attributes_canonical_is_attribute_only():
    jar = CookieJar([_cookie("a", "v", http_only=False)])
    response = SimpleNamespace(
        url="https://example.com/",
        headers={"Set-Cookie": "a=v; Path=/; HttpOnly; SameSite=Lax"},
        history=[],
    )
    mark_cookie_attributes(response, jar)
    cookie = next(iter(jar))
    assert cookie.http_only is True
    assert cookie.same_site == "lax"

    response.headers = {"Set-Cookie": "new=1; Path=/; HttpOnly"}
    mark_cookie_attributes(response, jar)
    assert {cookie.name for cookie in jar} == {"a"}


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


def test_mark_cookie_attributes_preserves_jar_order():
    jar = CookieJar(
        [
            _cookie("sid", "first", domain="example.com", path="/"),
            _cookie("sid", "second", domain="sub.example.com", path="/"),
        ]
    )
    response = SimpleNamespace(
        url="https://example.com/",
        headers={"Set-Cookie": "sid=first; Path=/; HttpOnly"},
        history=[],
    )
    mark_cookie_attributes(response, jar)
    assert [(cookie.domain, cookie.value) for cookie in jar] == [
        ("example.com", "first"),
        ("sub.example.com", "second"),
    ]
    assert jar.get_dict() == {"sid": "first"}


def test_mark_cookie_attributes_normalizes_curl_http_only_key():
    jar = requests.cookies.RequestsCookieJar()
    cookie = create_cookie("sid", "1", domain="example.com", path="/")
    cookie.domain_specified = False
    cookie._rest = {"http_only": "True"}
    jar.set_cookie(cookie)
    response = SimpleNamespace(
        url="https://example.com/",
        headers={"Set-Cookie": "sid=1; Path=/"},
        history=[],
    )
    mark_cookie_attributes(response, jar)
    assert "HttpOnly" not in cookie._rest
    assert "http_only" not in cookie._rest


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


class _FakeCurlSession:
    def __init__(self, **kwargs):
        from http.cookiejar import CookieJar as HttpCookieJar

        self.cookies = HttpCookieJar()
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


def test_legacy_session_modules_warn_and_reexport_public_objects():
    import importlib
    import sys

    from pyscraper.session.requests import Session

    pairs = [
        (
            "pyscraper.requests",
            "pyscraper.session.requests",
            (("PyscraperRequestsSession", "Session"), ("RequestsMixin", "RequestsMixin")),
        ),
        (
            "pyscraper.sessions",
            "pyscraper.session",
            (
                ("adopt_cookie_policy", "adopt_cookie_policy"),
                ("create_curl_cffi_session", "create_curl_cffi_session"),
                ("create_requests_session", "create_requests_session"),
                ("read_session_cookie_jar", "read_session_cookie_jar"),
                ("transform_session_cookie_jar", "transform_session_cookie_jar"),
            ),
        ),
    ]
    for old_name, new_name, attributes in pairs:
        sys.modules.pop(old_name, None)
        try:
            with pytest.warns(DeprecationWarning, match="deprecated"):
                old_module = importlib.import_module(old_name)
        finally:
            sys.modules.pop(old_name, None)
        new_module = importlib.import_module(new_name)
        for old_attribute, new_attribute in attributes:
            assert getattr(old_module, old_attribute) is getattr(new_module, new_attribute)
        if old_name == "pyscraper.sessions":
            from pyscraper.session.cookies import SessionCookieMixin

            assert old_module.SessionCookieMixin is SessionCookieMixin
        assert old_module.PyscraperRequestsSession is Session


def test_new_session_imports_do_not_emit_deprecation_warnings():
    import subprocess
    import sys

    code = """
import warnings

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    import pyscraper
    from pyscraper import create_requests_session
    from pyscraper.session.cookies import SessionCookieMixin
    from pyscraper.session.requests import Session
messages = [
    str(item.message)
    for item in caught
    if "pyscraper.requests" in str(item.message)
    or "pyscraper.sessions" in str(item.message)
]
assert not messages, messages
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_deprecated_class_aliases_warn_and_return_canonical_classes():
    import importlib

    import pyscraper
    import pyscraper.session
    from pyscraper.session.requests import Session

    requests_module = importlib.import_module("pyscraper.session.requests")
    for getter in (
        lambda: pyscraper.PyscraperRequestsSession,
        lambda: pyscraper.session.PyscraperRequestsSession,
        lambda: requests_module.PyscraperRequestsSession,
    ):
        with pytest.warns(DeprecationWarning, match="PyscraperRequestsSession"):
            assert getter() is Session

    curl_requests = pytest.importorskip("curl_cffi.requests")
    curl_module = importlib.import_module("pyscraper.session.curl_cffi")
    for getter in (
        lambda: pyscraper.PyscraperCurlCffiSession,
        lambda: pyscraper.session.PyscraperCurlCffiSession,
        lambda: curl_module.PyscraperCurlCffiSession,
    ):
        with pytest.warns(DeprecationWarning, match="PyscraperCurlCffiSession"):
            assert getter() is curl_module.Session
    assert issubclass(curl_module.Session, curl_requests.Session)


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


def test_session_package_exports_optional_deprecated_alias_consistently():

    import pyscraper
    import pyscraper.session

    assert "PyscraperRequestsSession" not in pyscraper.session.__all__
    assert "PyscraperRequestsSession" in pyscraper.__all__
    assert "PyscraperCurlCffiSession" not in pyscraper.session.__all__
    assert "PyscraperCurlCffiSession" not in pyscraper.__all__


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
