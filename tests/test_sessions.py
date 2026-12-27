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


def _adopt_deprecated(session, translator):
    from pyscraper import adopt_exception_translator

    with pytest.warns(DeprecationWarning, match="adopt_exception_translator"):
        return adopt_exception_translator(session, translator)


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


def test_webfile_status_and_read_exception_translator():
    class CustomError(Exception):
        pass

    def translator(exc, default):
        return CustomError(str(exc))

    adapter = RecordingAdapter(status_code=404)
    session = requests.Session()
    _mount(session, adapter)
    with pytest.raises(CustomError):
        WebFile(
            "https://example.com/missing",
            session=session,
            exception_translator=translator,
        ).open()

    class FailingRaw:
        def read(self, size=None):
            import urllib3

            raise urllib3.exceptions.ProtocolError("broken")

    adapter2 = RecordingAdapter()
    session2 = requests.Session()
    _mount(session2, adapter2)
    wf = WebFile(
        "https://example.com/file",
        session=session2,
        exception_translator=translator,
    )
    wf.session = session2
    wf.open_session = lambda: None
    wf.response = SimpleNamespace(raw=FailingRaw())
    with pytest.raises(CustomError):
        wf.read()


def test_exception_translator_none_falls_back_to_default():
    from pyscraper import WebPageConnectionError

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = create_requests_session(adapter_factory=lambda s: adapter)
    _mount(session, adapter)
    with pytest.raises(WebPageConnectionError):
        WebPageRequests(
            "https://example.com/",
            session=session,
            exception_translator=lambda exc, default: None,
        ).open()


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


def test_exception_translator_is_explicit_on_page_and_file():
    class CustomError(Exception):
        pass

    def translator(exc, default):
        return CustomError(str(exc))

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = create_requests_session(adapter_factory=lambda s: adapter)
    _mount(session, adapter)

    with pytest.raises(CustomError):
        WebPageRequests(
            "https://example.com/", session=session, exception_translator=translator
        ).open()

    with pytest.raises(CustomError):
        WebFile("https://example.com/", session=session, exception_translator=translator).open()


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


def test_session_exception_translator_on_requests_factory_and_raw_adoption():
    class CustomError(Exception):
        pass

    def translator(exc, default):
        return CustomError("translated")

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    with pytest.warns(DeprecationWarning, match="exception_translator"):
        session = create_requests_session(
            adapter_factory=lambda item: adapter,
            exception_translator=translator,
        )
    _mount(session, adapter)
    with pytest.raises(CustomError, match="translated") as exc:
        session.get("https://example.com/")
    assert isinstance(exc.value.__cause__, requests.exceptions.ConnectionError)

    raw = requests.Session()
    _mount(raw, adapter)
    assert _adopt_deprecated(raw, translator) is raw
    with pytest.raises(CustomError, match="translated") as exc:
        raw.get("https://example.com/")
    assert isinstance(exc.value.__cause__, requests.exceptions.ConnectionError)


def test_session_exception_translator_default_none_and_none_return_fallback():
    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = requests.Session()
    _mount(session, adapter)
    calls = []

    def translator(exc, default):
        calls.append((exc, default))
        return None

    _adopt_deprecated(session, translator)
    with pytest.raises(requests.exceptions.ConnectionError):
        session.get("https://example.com/")

    assert len(calls) == 1
    assert calls[0][0] is adapter.error
    assert calls[0][1] is None


def test_adopt_exception_translator_is_idempotent_and_preserves_custom_request():
    class FirstError(Exception):
        pass

    class SecondError(Exception):
        pass

    class CustomRequestSession(requests.Session):
        def __init__(self):
            super().__init__()
            self.request_calls = 0

        def request(self, *args, **kwargs):
            self.request_calls += 1
            return super().request(*args, **kwargs)

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = CustomRequestSession()
    _mount(session, adapter)
    calls = []

    _adopt_deprecated(session, lambda exc, default: calls.append("first") or FirstError("first"))
    _adopt_deprecated(
        session, lambda exc, default: calls.append("second") or SecondError("second")
    )

    with pytest.raises(SecondError, match="second"):
        session.get("https://example.com/")
    assert session.request_calls == 1
    assert calls == ["second"]


def test_owned_session_constructor_accepts_exception_translator():
    from pyscraper.session.requests import Session

    class CustomError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    with pytest.warns(DeprecationWarning, match="exception_translator"):
        session = Session(exception_translator=lambda exc, default: CustomError("owned"))
    _mount(session, adapter)
    with pytest.raises(CustomError, match="owned"):
        session.get("https://example.com/")


def test_page_and_file_exception_translators_are_not_deprecated():
    import warnings

    session = requests.Session()

    def translator(exc, default):
        return None

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        WebPageRequests("https://example.com/", session=session, exception_translator=translator)
        WebFile("https://example.com/", session=session, exception_translator=translator)

    assert [
        warning for warning in caught if issubclass(warning.category, DeprecationWarning)
    ] == []


def test_session_translator_deprecations_point_to_the_caller():
    import inspect

    from pyscraper import adopt_exception_translator
    from pyscraper.session.requests import Session

    def translator(exc, default):
        return None

    adopt_line = inspect.currentframe().f_lineno + 2
    with pytest.warns(DeprecationWarning, match="adopt_exception_translator") as caught:
        adopt_exception_translator(requests.Session(), translator)
    assert caught[0].filename == __file__
    assert caught[0].lineno == adopt_line

    constructor_line = inspect.currentframe().f_lineno + 2
    with pytest.warns(DeprecationWarning, match="exception_translator") as caught:
        Session(exception_translator=translator)
    assert caught[0].filename == __file__
    assert caught[0].lineno == constructor_line

    factory_line = inspect.currentframe().f_lineno + 2
    with pytest.warns(DeprecationWarning, match="exception_translator") as caught:
        create_requests_session(exception_translator=translator)
    assert caught[0].filename == __file__
    assert caught[0].lineno == factory_line


def test_session_translator_option_none_does_not_warn():
    import warnings

    from pyscraper.session.requests import Session

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Session(exception_translator=None)
        create_requests_session(exception_translator=None)

    assert [
        warning for warning in caught if issubclass(warning.category, DeprecationWarning)
    ] == []


def test_translated_session_wraps_without_mutating_the_session():
    from pyscraper import ExceptionTranslatedSession

    class CustomError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = requests.Session()
    _mount(raw, adapter)
    original_request = raw.request

    def translator(exc, default):
        return CustomError("wrapped")

    wrapped = ExceptionTranslatedSession(raw, translator)

    assert wrapped.session is raw
    assert wrapped.exception_translator is translator
    assert raw.request == original_request
    assert not hasattr(raw, "_pyscraper_exception_translator")
    assert "exception_translator" not in vars(raw)

    for method, args in (
        ("request", ("GET", "https://example.com/")),
        ("get", ("https://example.com/",)),
        ("post", ("https://example.com/",)),
        ("put", ("https://example.com/",)),
        ("patch", ("https://example.com/",)),
        ("delete", ("https://example.com/",)),
        ("head", ("https://example.com/",)),
        ("options", ("https://example.com/",)),
    ):
        with pytest.raises(CustomError, match="wrapped") as exc:
            getattr(wrapped, method)(*args)
        assert isinstance(exc.value.__cause__, requests.exceptions.ConnectionError)

    with pytest.raises(requests.exceptions.ConnectionError):
        raw.get("https://example.com/")
    assert raw.request == original_request


def test_translated_session_wraps_an_owned_session_the_same_way():
    from pyscraper import ExceptionTranslatedSession
    from pyscraper.session.requests import Session

    class CustomError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = Session()
    _mount(raw, adapter)
    original_request = raw.request
    wrapped = ExceptionTranslatedSession(raw, lambda exc, default: CustomError("owned view"))

    assert wrapped.session is raw
    assert not hasattr(raw, "_pyscraper_exception_translator")
    assert raw.request == original_request
    with pytest.raises(CustomError, match="owned view") as exc:
        wrapped.get("https://example.com/")
    assert isinstance(exc.value.__cause__, requests.exceptions.ConnectionError)
    assert raw.request == original_request


def test_translated_session_forwards_successful_calls_unchanged():
    from pyscraper import ExceptionTranslatedSession

    class SendRecordingAdapter(RecordingAdapter):
        def __init__(self):
            super().__init__()
            self.send_kwargs = []

        def send(self, request, **kwargs):
            self.send_kwargs.append(kwargs)
            return super().send(request, **kwargs)

    adapter = SendRecordingAdapter()
    raw = requests.Session()
    _mount(raw, adapter)
    translator_calls = []

    def translator(exc, default):
        translator_calls.append(exc)
        return RuntimeError("must not run")

    wrapped = ExceptionTranslatedSession(raw, translator)

    response = wrapped.get(
        "https://example.com/search",
        params={"q": "abc"},
        headers={"X-Test": "1"},
        timeout=5,
    )
    assert isinstance(response, requests.Response)
    assert adapter.calls == [("https://example.com/search?q=abc", None)]
    assert adapter.send_kwargs[-1]["timeout"] == 5
    assert response.request.headers["X-Test"] == "1"

    posted = wrapped.post("https://example.com/submit", data="payload")
    assert posted.request.body in ("payload", b"payload")
    assert translator_calls == []


def test_translated_session_is_not_accepted_by_cookie_helpers():
    from pyscraper import (
        ExceptionTranslatedSession,
        UnsupportedCookieSessionError,
        read_session_cookie_jar,
    )

    wrapped = ExceptionTranslatedSession(requests.Session(), lambda exc, default: None)
    with pytest.raises(UnsupportedCookieSessionError):
        read_session_cookie_jar(wrapped)


def test_translated_session_none_translator_and_fallback():
    from pyscraper import ExceptionTranslatedSession

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = requests.Session()
    _mount(raw, adapter)
    calls = []

    wrapped = ExceptionTranslatedSession(raw)
    assert wrapped.exception_translator is None
    with pytest.raises(requests.exceptions.ConnectionError):
        wrapped.get("https://example.com/")

    def translator(exc, default):
        calls.append((exc, default))
        return None

    wrapped = ExceptionTranslatedSession(raw, translator)
    with pytest.raises(requests.exceptions.ConnectionError):
        wrapped.get("https://example.com/")

    assert len(calls) == 1
    assert isinstance(calls[0][0], requests.exceptions.ConnectionError)
    assert calls[0][1] is None


def test_translated_session_preserves_original_and_propagates_translator_errors():
    from pyscraper import ExceptionTranslatedSession

    class TranslatorError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = requests.Session()
    _mount(raw, adapter)
    seen = []

    def preserve_original(exc, default):
        seen.append(exc)
        return exc

    wrapped = ExceptionTranslatedSession(raw, preserve_original)
    with pytest.raises(requests.exceptions.ConnectionError) as exc:
        wrapped.get("https://example.com/")
    assert len(seen) == 1
    assert exc.value is seen[0]
    assert exc.value.__cause__ is None

    def fail(exc, default):
        raise TranslatorError("translator failed")

    wrapped = ExceptionTranslatedSession(raw, fail)
    with pytest.raises(TranslatorError, match="translator failed"):
        wrapped.get("https://example.com/")


def test_in_place_and_wrapper_translators_run_as_ordered_layers():
    from pyscraper import ExceptionTranslatedSession

    class InnerError(Exception):
        pass

    class OuterError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = requests.Session()
    _mount(raw, adapter)
    order = []

    def inner(exc, default):
        order.append(("inner", exc, default))
        return InnerError("inner")

    def outer(exc, default):
        order.append(("outer", exc, default))
        return OuterError("outer")

    _adopt_deprecated(raw, inner)
    wrapped = ExceptionTranslatedSession(raw, outer)

    with pytest.raises(OuterError, match="outer") as exc:
        wrapped.get("https://example.com/")

    assert [entry[0] for entry in order] == ["inner", "outer"]
    assert isinstance(order[0][1], requests.exceptions.ConnectionError)
    assert order[0][2] is None
    assert isinstance(order[1][1], InnerError)
    assert order[1][2] is None
    assert isinstance(exc.value.__cause__, InnerError)
    assert isinstance(exc.value.__cause__.__cause__, requests.exceptions.ConnectionError)


def test_translated_session_validates_inputs():
    from pyscraper import ExceptionTranslatedSession

    class RequestOnlySession:
        def request(self, method, url):
            return None

    with pytest.raises(
        TypeError,
        match="request, get, post, put, patch, delete, head, and options",
    ):
        ExceptionTranslatedSession(RequestOnlySession())
    with pytest.raises(TypeError, match="callable"):
        ExceptionTranslatedSession(requests.Session(), "not callable")


def test_translated_session_does_not_forward_state_or_lifecycle():
    from pyscraper import ExceptionTranslatedSession

    closed = []
    raw = requests.Session()
    raw.close = lambda: closed.append(True)

    def translator(exc, default):
        return None

    wrapped = ExceptionTranslatedSession(raw, translator)

    assert wrapped.session is raw
    assert wrapped.exception_translator is translator
    assert not hasattr(wrapped, "__dict__")

    with pytest.raises(AttributeError):
        _ = wrapped.headers
    with pytest.raises(AttributeError):
        _ = wrapped.close
    with pytest.raises(AttributeError):
        _ = wrapped.__enter__
    with pytest.raises(AttributeError):
        wrapped.session = requests.Session()
    with pytest.raises(AttributeError):
        wrapped.exception_translator = lambda exc, default: None

    wrapped.session.headers["X-Test"] = "1"
    assert raw.headers["X-Test"] == "1"
    assert closed == []
    assert wrapped.session is raw
    assert wrapped.exception_translator is translator


def test_translated_session_does_not_expose_custom_methods():
    from pyscraper import ExceptionTranslatedSession

    class CustomSession(requests.Session):
        def custom_fetch(self):
            return self.get("https://example.com/")

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = CustomSession()
    _mount(raw, adapter)
    calls = []

    def translator(exc, default):
        calls.append(exc)
        return RuntimeError("translated")

    wrapped = ExceptionTranslatedSession(raw, translator)
    with pytest.raises(AttributeError):
        wrapped.custom_fetch()

    with pytest.raises(requests.exceptions.ConnectionError):
        raw.custom_fetch()
    assert calls == []

    with pytest.raises(RuntimeError, match="translated"):
        wrapped.get("https://example.com/")
    assert len(calls) == 1


def test_compose_exception_translators_uses_first_match():
    from pyscraper import compose_exception_translators

    class FirstError(Exception):
        pass

    class SecondError(Exception):
        pass

    calls = []

    def first(exc, default):
        calls.append(("first", exc, default))
        return None

    def second(exc, default):
        calls.append(("second", exc, default))
        return SecondError("second")

    original = ValueError("boom")
    default = RuntimeError("default")
    composed = compose_exception_translators(None, first, second)

    translated = composed(original, default)
    assert isinstance(translated, SecondError)
    assert calls == [
        ("first", original, default),
        ("second", original, default),
    ]

    calls.clear()
    composed = compose_exception_translators(
        lambda exc, default: calls.append("first") or FirstError("first"),
        second,
    )
    assert isinstance(composed(original, default), FirstError)
    assert calls == ["first"]

    assert compose_exception_translators()(original, default) is None
    assert compose_exception_translators(None)(original, default) is None

    class CallbackError(Exception):
        pass

    calls.clear()

    def fail(exc, default):
        raise CallbackError("callback failed")

    composed = compose_exception_translators(fail, second)
    with pytest.raises(CallbackError, match="callback failed"):
        composed(original, default)
    assert calls == []

    with pytest.raises(TypeError, match="callable"):
        compose_exception_translators("not callable")


def test_composed_translator_executes_at_the_session_boundary():
    from pyscraper import ExceptionTranslatedSession, compose_exception_translators

    class CustomError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    raw = requests.Session()
    _mount(raw, adapter)
    calls = []

    def defer(exc, default):
        calls.append(("defer", exc))
        return None

    def translate(exc, default):
        calls.append(("translate", exc))
        return CustomError("composed")

    wrapped = ExceptionTranslatedSession(raw, compose_exception_translators(defer, translate))
    with pytest.raises(CustomError, match="composed") as exc:
        wrapped.get("https://example.com/")

    assert [entry[0] for entry in calls] == ["defer", "translate"]
    assert all(isinstance(entry[1], requests.exceptions.ConnectionError) for entry in calls)
    assert isinstance(exc.value.__cause__, requests.exceptions.ConnectionError)


def test_translator_apis_are_public_exports():
    import pyscraper
    import pyscraper.session
    from pyscraper import (
        ExceptionTranslatedSession,
        compose_exception_translators,
    )
    from pyscraper.session import (
        ExceptionTranslatedSession as PackageExceptionTranslatedSession,
    )
    from pyscraper.session import (
        compose_exception_translators as session_compose_exception_translators,
    )

    assert ExceptionTranslatedSession is PackageExceptionTranslatedSession
    assert compose_exception_translators is session_compose_exception_translators
    for name in ("ExceptionTranslatedSession", "compose_exception_translators"):
        assert name in pyscraper.__all__
        assert name in pyscraper.session.__all__


def test_session_exception_translator_on_external_and_owned_curl_sessions():
    curl_requests = pytest.importorskip("curl_cffi.requests")
    from pyscraper import ExceptionTranslatedSession
    from pyscraper.session.curl_cffi import Session as CurlCffiSession

    class CustomError(Exception):
        pass

    class FailingCurlSession(curl_requests.Session):
        def request(self, *args, **kwargs):
            raise curl_requests.exceptions.ConnectionError("boom")

    def translator(exc, default):
        return CustomError("curl translated")

    external = FailingCurlSession()
    assert _adopt_deprecated(external, translator) is external
    with pytest.raises(CustomError, match="curl translated") as exc:
        external.get("https://example.com/")
    assert isinstance(exc.value.__cause__, curl_requests.exceptions.ConnectionError)

    wrapped = ExceptionTranslatedSession(FailingCurlSession(), translator)
    raw = wrapped.session
    original_request = raw.request
    with pytest.raises(CustomError, match="curl translated") as exc:
        wrapped.get("https://example.com/")
    assert isinstance(exc.value.__cause__, curl_requests.exceptions.ConnectionError)
    assert raw.request == original_request
    assert wrapped.exception_translator is translator
    assert not hasattr(raw, "_pyscraper_exception_translator")

    class FailingOwnedCurlSession(CurlCffiSession):
        def request(self, *args, **kwargs):
            raise curl_requests.exceptions.ConnectionError("owned boom")

    with pytest.warns(DeprecationWarning, match="exception_translator"):
        owned = FailingOwnedCurlSession(exception_translator=translator)
    with pytest.raises(CustomError, match="curl translated") as exc:
        owned.get("https://example.com/")
    assert isinstance(exc.value.__cause__, curl_requests.exceptions.ConnectionError)

    with pytest.warns(DeprecationWarning, match="exception_translator"):
        created = create_curl_cffi_session(
            session_class=FailingCurlSession,
            exception_translator=translator,
        )
    with pytest.raises(CustomError, match="curl translated") as exc:
        created.get("https://example.com/")
    assert isinstance(exc.value.__cause__, curl_requests.exceptions.ConnectionError)


def test_webfile_custom_response_status_exception_uses_translator():
    class CustomStatusError(Exception):
        pass

    class CustomStatusResponse(requests.Response):
        def raise_for_status(self):
            raise CustomStatusError("custom status")

    class CustomError(Exception):
        pass

    adapter = RecordingAdapter(response_class=CustomStatusResponse, status_code=418)
    session = requests.Session()
    _mount(session, adapter)
    seen = []

    def translator(exc, default):
        seen.append((exc, default))
        return CustomError("custom status translated")

    with pytest.raises(CustomError, match="custom status translated") as exc:
        WebFile(
            "https://example.com/",
            session=session,
            exception_translator=translator,
        ).open()

    assert len(seen) == 1
    assert isinstance(seen[0][0], CustomStatusError)
    assert seen[0][1] is None
    assert isinstance(exc.value.__cause__, CustomStatusError)

    session = requests.Session()
    _mount(session, adapter)
    with pytest.raises(CustomStatusError, match="custom status"):
        WebFile(
            "https://example.com/",
            session=session,
            exception_translator=lambda exc, default: None,
        ).open()


def test_webfile_http_error_default_mapping_is_passed_to_translator():
    from pyscraper import WebFileClientError

    adapter = RecordingAdapter(status_code=404)
    session = requests.Session()
    _mount(session, adapter)
    seen = []

    def translator(exc, default):
        seen.append((exc, default))
        return None

    with pytest.raises(WebFileClientError) as exc:
        WebFile(
            "https://example.com/missing",
            session=session,
            exception_translator=translator,
        ).open()

    assert len(seen) == 1
    assert isinstance(seen[0][0], requests.exceptions.HTTPError)
    assert isinstance(seen[0][1], WebFileClientError)
    assert seen[0][1].status_code == 404
    assert exc.value.status_code == 404


def test_hlsfile_custom_response_status_exception_uses_translator():
    pytest.importorskip("m3u8")
    pytest.importorskip("ffmpy")
    from pyscraper.hlsfile import HlsFile

    class CustomStatusError(Exception):
        pass

    class CustomStatusResponse(requests.Response):
        def raise_for_status(self):
            raise CustomStatusError("custom hls status")

    class CustomError(Exception):
        pass

    adapter = RecordingAdapter(response_class=CustomStatusResponse, status_code=403)
    session = requests.Session()
    _mount(session, adapter)
    seen = []

    def translator(exc, default):
        seen.append((exc, default))
        return CustomError("hls translated")

    hls = HlsFile(
        "https://example.com/list.m3u8",
        session=session,
        exception_translator=translator,
    )
    with pytest.raises(CustomError, match="hls translated") as exc:
        _ = hls.m3u8_obj

    assert len(seen) == 1
    assert isinstance(seen[0][0], CustomStatusError)
    assert seen[0][1] is None
    assert isinstance(exc.value.__cause__, CustomStatusError)


def test_adopt_exception_translator_preserves_signature_and_deepcopy():
    import copy
    import inspect

    session = requests.Session()
    before = inspect.signature(session.request)
    _adopt_deprecated(session, lambda exc, default: None)
    assert inspect.signature(session.request) == before

    class DummySession:
        def __init__(self):
            self.calls = []

        def request(self, method, url):
            self.calls.append((method, url))
            raise ValueError("boom")

    class CustomError(Exception):
        pass

    original = DummySession()
    _adopt_deprecated(original, lambda exc, default: CustomError("copied"))
    copied = copy.deepcopy(original)
    with pytest.raises(CustomError, match="copied"):
        copied.request("GET", "https://example.com/")
    assert copied.calls == [("GET", "https://example.com/")]
    assert original.calls == []


def test_adopt_exception_translator_none_is_noop_or_removes_wrapper():
    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = requests.Session()
    _mount(session, adapter)
    original_request = session.request
    assert _adopt_deprecated(session, None) is session
    assert session.request == original_request

    def translator(exc, default):
        raise AssertionError("translator must not run")

    _adopt_deprecated(session, translator)
    assert _adopt_deprecated(session, None) is session
    with pytest.raises(requests.exceptions.ConnectionError):
        session.get("https://example.com/")


def test_adopt_exception_translator_wraps_replaced_request_and_validates():
    class CustomError(Exception):
        pass

    session = requests.Session()

    def replacement(*args, **kwargs):
        raise ValueError("replacement")

    session.request = replacement
    _adopt_deprecated(session, lambda exc, default: CustomError("rewrapped"))
    with pytest.raises(CustomError, match="rewrapped") as exc:
        session.request("GET", "https://example.com/")
    assert isinstance(exc.value.__cause__, ValueError)

    with pytest.raises(TypeError, match="callable"):
        _adopt_deprecated(requests.Session(), "not callable")
    with pytest.raises(TypeError, match="request"):
        _adopt_deprecated(SimpleNamespace(), lambda exc, default: None)


def test_session_and_page_or_file_translators_compose_in_order():
    class SessionError(Exception):
        pass

    class PageError(Exception):
        pass

    class FileError(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    with pytest.warns(DeprecationWarning, match="exception_translator"):
        session = create_requests_session(
            adapter_factory=lambda item: adapter,
            exception_translator=lambda exc, default: SessionError("session"),
        )
    _mount(session, adapter)
    seen = []

    def page_translator(exc, default):
        seen.append((exc, default))
        return PageError("page")

    with pytest.raises(PageError, match="page") as exc:
        WebPageRequests(
            "https://example.com/",
            session=session,
            exception_translator=page_translator,
        ).open()
    assert isinstance(seen[0][0], SessionError)
    assert seen[0][1] is None
    assert isinstance(exc.value.__cause__, SessionError)

    seen.clear()

    def file_translator(exc, default):
        seen.append((exc, default))
        return FileError("file")

    with pytest.raises(FileError, match="file") as exc:
        WebFile(
            "https://example.com/",
            session=session,
            exception_translator=file_translator,
        ).open()
    assert isinstance(seen[0][0], SessionError)
    assert seen[0][1] is None
    assert isinstance(exc.value.__cause__, SessionError)


def test_webfile_translator_exceptions_propagate():
    class TranslatorFailure(Exception):
        pass

    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = requests.Session()
    _mount(session, adapter)

    def translator(exc, default):
        raise TranslatorFailure("translator failed")

    with pytest.raises(TranslatorFailure, match="translator failed"):
        WebFile(
            "https://example.com/",
            session=session,
            exception_translator=translator,
        ).open()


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


def test_translators_returning_original_exception_do_not_create_self_cause():
    adapter = RecordingAdapter(error=requests.exceptions.ConnectionError("boom"))
    session = create_requests_session(adapter_factory=lambda item: adapter)
    _mount(session, adapter)
    with pytest.raises(requests.exceptions.ConnectionError) as exc:
        WebPageRequests(
            "https://example.com/",
            session=session,
            exception_translator=lambda exc, default: exc,
        ).open()
    assert exc.value.__cause__ is None

    adapter = RecordingAdapter(status_code=404)
    session = requests.Session()
    _mount(session, adapter)
    with pytest.raises(requests.exceptions.HTTPError) as exc:
        WebFile(
            "https://example.com/missing",
            session=session,
            exception_translator=lambda exc, default: exc,
        ).open()
    assert exc.value.__cause__ is None


def test_exception_translator_wrapper_copies_plain_request_callable():
    import copy

    class OriginalError(Exception):
        pass

    class CopyError(Exception):
        pass

    calls = []

    def request(method, url):
        calls.append((method, url))
        raise ValueError("boom")

    class PlainSession:
        pass

    session = PlainSession()
    session.request = request
    _adopt_deprecated(session, lambda exc, default: OriginalError("original"))
    copied = copy.deepcopy(session)
    _adopt_deprecated(copied, lambda exc, default: CopyError("copy"))

    with pytest.raises(CopyError, match="copy"):
        copied.request("GET", "https://example.com/")
    with pytest.raises(OriginalError, match="original"):
        session.request("GET", "https://example.com/")
    assert calls == [
        ("GET", "https://example.com/"),
        ("GET", "https://example.com/"),
    ]


def test_adopt_exception_translator_none_leaves_slotted_session_unchanged():
    class SlottedSession:
        __slots__ = ("request",)

        def __init__(self):
            self.request = lambda *args, **kwargs: "ok"

    session = SlottedSession()
    original = session.request
    assert _adopt_deprecated(session, None) is session
    assert session.request is original
    assert not hasattr(session, "_pyscraper_exception_translator")


def test_adopt_exception_translator_removal_restores_class_method():
    import inspect

    class SessionWithClassRequest:
        def request(self, *args, **kwargs):
            raise ValueError("first")

    session = SessionWithClassRequest()
    before = inspect.signature(session.request)
    _adopt_deprecated(session, lambda exc, default: RuntimeError("translated"))
    assert inspect.signature(session.request) == before

    def replacement(self, *args, **kwargs):
        raise ValueError("second")

    SessionWithClassRequest.request = replacement
    _adopt_deprecated(session, None)
    assert "request" not in session.__dict__
    assert not hasattr(session, "_pyscraper_exception_translator")
    assert inspect.signature(session.request) == inspect.signature(
        replacement.__get__(session, SessionWithClassRequest)
    )
    with pytest.raises(ValueError, match="second"):
        session.request()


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
