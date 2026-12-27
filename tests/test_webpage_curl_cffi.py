import importlib.util
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from pyscraper.cookies.model import cookie_to_http_cookie

try:
    from pyscraper import (
        Cookie,
        CookieJar,
        WebPageClientError,
        WebPageConnectionError,
        WebPageConnectTimeoutError,
        WebPageError,
        WebPageProxyError,
        WebPageReadTimeoutError,
        WebPageRedirectError,
        WebPageRequestError,
        WebPageRequestTimeoutError,
        WebPageServerError,
        WebPageSSLError,
    )
    from pyscraper.webpage.curl_cffi import WebPage as WebPageCurlCffi
except ImportError as exc:
    cause = exc.__cause__
    if (
        isinstance(cause, ModuleNotFoundError)
        and (cause.name or "").split(".")[0] == "curl_cffi"
        and importlib.util.find_spec("curl_cffi") is None
    ):
        pytest.skip(str(exc), allow_module_level=True)
    raise


def _cookie(name, value="v", **kwargs):
    return Cookie(name=name, value=value, **kwargs)


class FakeRequestException(Exception):
    pass


class FakeConnectionError(FakeRequestException):
    pass


class FakeTimeout(FakeRequestException):
    pass


class FakeConnectTimeout(FakeTimeout, FakeConnectionError):
    pass


class FakeReadTimeout(FakeTimeout):
    pass


class FakeSSLError(FakeConnectionError):
    pass


class FakeCertificateVerifyError(FakeSSLError):
    pass


class FakeDNSError(FakeConnectionError):
    pass


class FakeProxyError(FakeRequestException):
    pass


class FakeTooManyRedirects(FakeRequestException):
    pass


class FakeCurlError(Exception):
    pass


class FakeCookies:
    def __init__(self, cookies=None):
        if isinstance(cookies, FakeCookies):
            self.jar = cookies.jar
        elif hasattr(cookies, "set_cookie") and hasattr(cookies, "__iter__"):
            self.jar = cookies
        else:
            from http.cookiejar import CookieJar as HttpCookieJar

            self.jar = HttpCookieJar()


class FakeResponse:
    def __init__(
        self,
        status_code=200,
        body=b"<html><body><a id='link'>ok</a></body></html>",
        url="https://example.com/",
        headers=None,
        encoding="utf-8",
    ):
        self.status_code = status_code
        self.content = body
        self.text = body.decode(encoding)
        self.headers = headers or {}
        self.url = url
        self.encoding = encoding
        self.history = []
        self.closed = False

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, *, impersonate=None, responses=None, on_get=None, **kwargs):
        self.headers = {}
        self._cookies = FakeCookies()
        self.impersonate = impersonate
        self.responses = list(responses or [])
        self.on_get = on_get
        self.get_calls = []
        self.closed = False
        self.init_kwargs = kwargs

    @property
    def cookies(self):
        return self._cookies

    @cookies.setter
    def cookies(self, value):
        self._cookies = value if isinstance(value, FakeCookies) else FakeCookies(value)

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        if self.on_get is not None:
            self.on_get(self, url, kwargs)
        if not self.responses:
            return FakeResponse(200, url=url)
        outcome = self.responses.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def close(self):
        self.closed = True


class FakeCurlCffi:
    def __init__(self, monkeypatch):
        requests_module = SimpleNamespace()
        requests_module.exceptions = SimpleNamespace(
            RequestException=FakeRequestException,
            ConnectionError=FakeConnectionError,
            Timeout=FakeTimeout,
            ConnectTimeout=FakeConnectTimeout,
            ReadTimeout=FakeReadTimeout,
            SSLError=FakeSSLError,
            CertificateVerifyError=FakeCertificateVerifyError,
            DNSError=FakeDNSError,
            ProxyError=FakeProxyError,
            TooManyRedirects=FakeTooManyRedirects,
            CurlError=FakeCurlError,
        )
        requests_module.Cookies = FakeCookies
        self.responses = []
        self.on_get = None
        self.sessions = []

        state = self

        class Session(FakeSession):
            def __init__(self, **kwargs):
                super().__init__(
                    responses=state.responses,
                    on_get=state.on_get,
                    **kwargs,
                )
                state.sessions.append(self)

        requests_module.Session = Session
        self.requests = requests_module

        module = SimpleNamespace(requests=requests_module)
        monkeypatch.setitem(sys.modules, "curl_cffi", module)
        monkeypatch.setitem(sys.modules, "curl_cffi.requests", requests_module)
        from pyscraper.session.cookies import SessionCookieMixin

        fake_owned_session = type(
            "PyscraperCurlCffiSession",
            (SessionCookieMixin, Session),
            {},
        )
        monkeypatch.setattr(
            "pyscraper.webpage.curl_cffi.curl_cffi",
            module,
            raising=False,
        )
        monkeypatch.setattr(
            "pyscraper.webpage.curl_cffi.CurlCffiSession",
            fake_owned_session,
            raising=False,
        )


@pytest.fixture
def fake_curl_cffi(monkeypatch):
    return FakeCurlCffi(monkeypatch)


@pytest.mark.no_mock
def test_pyscraper_import_and_usage_without_extra():
    code = r"""
import sys

class BlockCurlCffi:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "curl_cffi" or fullname.startswith("curl_cffi."):
            raise ModuleNotFoundError("No module named 'curl_cffi'", name=fullname)
        return None

sys.meta_path.insert(0, BlockCurlCffi())
import pyscraper
from pyscraper.webpage.requests import WebPage as WebPageRequests

assert "curl_cffi" not in sys.modules
assert "WebPageCurlCffi" not in pyscraper.__all__
assert WebPageRequests("https://example.com/").url == "https://example.com/"
for accessor in (
    lambda: pyscraper.WebPageCurlCffi,
    lambda: __import__("pyscraper.webpage.curl_cffi"),
):
    try:
        accessor()
    except ImportError as exc:
        assert "pyscraper[curl-cffi]" in str(exc)
    else:
        raise AssertionError("WebPageCurlCffi should require the optional extra")
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_public_export():
    import pyscraper
    from pyscraper.webpage.base import WebPage as BaseWebPage
    from pyscraper.webpage.curl_cffi import WebPage

    assert WebPage.__name__ == "WebPage"
    assert WebPage.__module__ == "pyscraper.webpage.curl_cffi"
    assert issubclass(WebPage, BaseWebPage)
    assert pyscraper.WebPageCurlCffi is WebPage
    assert "WebPageCurlCffi" in pyscraper.__all__


def test_session_and_impersonate_are_mutually_exclusive():
    with pytest.raises(ValueError, match="session and impersonate"):
        WebPageCurlCffi("https://example.com/", session=object(), impersonate="chrome")


def test_impersonate_is_passed_and_skips_default_user_agent(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(200, url="https://example.com/")]

    page = WebPageCurlCffi("https://example.com/", impersonate="chrome124")
    page.open()

    session = fake_curl_cffi.sessions[0]
    assert session.impersonate == "chrome124"
    assert "User-Agent" not in session.headers
    page.close()
    assert session.closed


def test_explicit_user_agent_is_kept_with_impersonate(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(200, url="https://example.com/")]

    with WebPageCurlCffi(
        "https://example.com/",
        headers={"User-Agent": "Custom/1.0"},
        impersonate="chrome124",
    ) as page:
        assert page.headers["User-Agent"] == "Custom/1.0"

    assert fake_curl_cffi.sessions[0].headers["User-Agent"] == "Custom/1.0"


def test_exception_translator_custom_and_none_fallback(fake_curl_cffi):
    class CustomError(Exception):
        pass

    fake_curl_cffi.responses = [FakeConnectionError("boom")]
    page = WebPageCurlCffi(
        "https://example.com/",
        exception_translator=lambda exc, default: CustomError("custom"),
    )
    with pytest.raises(CustomError, match="custom"):
        page.open()

    fake_curl_cffi.responses = [FakeConnectionError("boom")]
    page = WebPageCurlCffi(
        "https://example.com/",
        exception_translator=lambda exc, default: None,
    )
    with pytest.raises(WebPageConnectionError) as exc:
        page.open()
    assert isinstance(exc.value.__cause__, FakeConnectionError)


def test_invalid_url_translates_to_webpage_error():
    from curl_cffi.curl import CurlError

    page = WebPageCurlCffi("not a url")
    with pytest.raises(WebPageError) as exc:
        page.open()
    assert isinstance(exc.value.__cause__, CurlError)


def test_encoding_change_after_text_access_with_real_response():
    from curl_cffi.requests import Response as CurlResponse

    page = WebPageCurlCffi("https://example.com/")
    response = CurlResponse()
    response.content = "café".encode()
    page.response = response

    assert response.text == "café"
    page.encoding = "latin-1"
    assert response.encoding == "latin-1"
    assert response.text == "cafÃ©"
    page.encoding = None
    assert response.encoding
    assert response.text == "café"


def test_default_user_agent_is_injected_without_impersonate(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(200, url="https://example.com/")]

    with WebPageCurlCffi("https://example.com/"):
        session = fake_curl_cffi.sessions[0]
        assert session.impersonate is None
        assert session.headers.get("User-Agent")


def test_external_session_is_borrowed_and_not_wrapped(fake_curl_cffi):
    external = FakeSession(responses=[FakeResponse(200, url="https://example.com/")])
    original_cookies = external.cookies
    page = WebPageCurlCffi("https://example.com/", session=external)

    page.open()
    page.close()

    assert page.session is external
    assert external.get_calls == [("https://example.com/", {"timeout": 10})]
    assert external.cookies is original_cookies
    assert not hasattr(external, "prepare_request")
    assert external.closed is False


def test_external_session_with_impersonate_skips_default_user_agent(fake_curl_cffi):
    external = FakeSession(
        impersonate="chrome124",
        responses=[FakeResponse(200, url="https://example.com/")],
    )

    with WebPageCurlCffi("https://example.com/", session=external):
        pass

    assert "User-Agent" not in external.headers


def test_external_session_response_cookies_keep_attributes(fake_curl_cffi):
    def apply_response(session, url, kwargs):
        jar = session._cookies.jar
        sid = cookie_to_http_cookie(
            _cookie(
                "sid",
                "abc",
                domain="example.com",
                host_only=False,
                path="/",
                http_only=True,
            )
        )
        sid._rest = {"http_only": "True"}
        jar.set_cookie(sid)

    external = FakeSession(
        responses=[
            FakeResponse(
                200,
                url="https://example.com/",
                headers={
                    "Set-Cookie": ("sid=abc; Domain=example.com; Path=/; HttpOnly; SameSite=Lax")
                },
            )
        ],
        on_get=apply_response,
    )

    with WebPageCurlCffi("https://example.com/", session=external) as page:
        cookie = next(cookie for cookie in page.cookies if cookie.name == "sid")
        assert cookie.http_only is True
        assert cookie.same_site == "lax"


def test_owned_session_passes_canonical_jar_to_curl_cffi(fake_curl_cffi):
    url = "https://example.com/"
    fake_curl_cffi.responses = [FakeResponse(200, url=url)]
    jar = CookieJar(
        [
            _cookie("host", domain="example.com", host_only=True),
            _cookie("domain", domain="example.com", host_only=False),
            _cookie("admin", domain="example.com", host_only=False, path="/admin"),
            _cookie("secure", domain="example.com", host_only=False, secure=True),
            _cookie("expired", domain="example.com", expires=1),
        ]
    )

    with WebPageCurlCffi(url, cookies=jar) as page:
        session = fake_curl_cffi.sessions[0]
        assert session.get_calls == [(url, {"timeout": 10})]
        raw = {cookie.name: cookie for cookie in session._cookies.jar}
        assert set(raw) == {"host", "domain", "admin", "secure", "expired"}
        assert raw["host"].domain == "example.com"
        assert raw["host"].domain_specified is False
        assert raw["domain"].domain == ".example.com"
        assert raw["domain"].domain_specified is True
        assert raw["secure"].secure is True
        assert {cookie.name for cookie in page.cookies} >= set(raw)


def test_owned_redirects_are_delegated_to_curl_cffi(fake_curl_cffi):
    start = "https://example.com/start"
    target = "http://sub.example.com/app/x"
    history = [FakeResponse(302, headers={"Location": target}, url=start)]
    final = FakeResponse(200, url=target)
    final.history = history
    fake_curl_cffi.responses = [final]

    with WebPageCurlCffi(start) as page:
        assert page.url == target
        assert page.response is final
        assert page.response.history == history

    session = fake_curl_cffi.sessions[0]
    assert session.get_calls == [(start, {"timeout": 10})]


def test_redirect_auth_handling_is_delegated_to_curl_cffi(fake_curl_cffi):
    start = "https://example.com/start"
    target = "https://other.example/next"
    final = FakeResponse(200, url=target)
    final.history = [FakeResponse(302, headers={"Location": target}, url=start)]
    fake_curl_cffi.responses = [final]
    headers = {
        "Authorization": "Bearer secret",
        "Proxy-Authorization": "Basic proxy",
    }

    with WebPageCurlCffi(start, headers=headers):
        pass

    session = fake_curl_cffi.sessions[0]
    assert session.get_calls == [(start, {"timeout": 10})]
    assert session.headers["Authorization"] == "Bearer secret"
    assert session.headers["Proxy-Authorization"] == "Basic proxy"


def test_response_cookies_capture_attributes_and_deletions(fake_curl_cffi):
    def apply_response(session, url, kwargs):
        jar = session._cookies.jar
        sid = cookie_to_http_cookie(
            _cookie(
                "sid",
                "abc",
                domain="example.com",
                host_only=False,
                path="/app",
                secure=True,
                http_only=True,
            )
        )
        sid._rest = {"http_only": "True"}
        jar.set_cookie(sid)
        for cookie in list(jar):
            if cookie.name == "gone":
                jar.clear(cookie.domain, cookie.path, cookie.name)

    fake_curl_cffi.on_get = apply_response
    fake_curl_cffi.responses = [
        FakeResponse(
            200,
            url="https://example.com/set",
            headers={
                "Set-Cookie": (
                    "sid=abc; Domain=example.com; Path=/app; Secure; HttpOnly; SameSite=Lax"
                )
            },
        )
    ]
    initial = CookieJar(
        [
            _cookie("old", "1", domain="example.com", host_only=False),
            _cookie("gone", "1", domain="example.com", host_only=False),
        ]
    )

    with WebPageCurlCffi("https://example.com/set", cookies=initial) as page:
        cookies = {cookie.name: cookie for cookie in page.cookies}

    assert set(cookies) == {"old", "sid"}
    sid = cookies["sid"]
    assert sid.value == "abc"
    assert sid.domain == "example.com"
    assert sid.host_only is False
    assert sid.path == "/app"
    assert sid.secure is True
    assert sid.http_only is True
    assert sid.same_site == "lax"


@pytest.mark.parametrize(
    ("failure_factory", "expected"),
    [
        (FakeConnectionError, WebPageConnectionError),
        (FakeTimeout, WebPageRequestTimeoutError),
        (FakeConnectTimeout, WebPageConnectTimeoutError),
        (FakeReadTimeout, WebPageReadTimeoutError),
        (FakeSSLError, WebPageSSLError),
        (FakeCertificateVerifyError, WebPageSSLError),
        (FakeProxyError, WebPageProxyError),
        (FakeDNSError, WebPageConnectionError),
        (FakeTooManyRedirects, WebPageRedirectError),
        (FakeRequestException, WebPageRequestError),
        (FakeCurlError, WebPageRequestError),
    ],
    ids=[
        "connection",
        "timeout",
        "connect-timeout",
        "read-timeout",
        "ssl",
        "certificate-verify",
        "proxy",
        "dns",
        "redirects",
        "request",
        "curl",
    ],
)
def test_exception_translation_and_owned_session_cleanup(
    fake_curl_cffi, failure_factory, expected
):
    failure = failure_factory("boom")

    def fail(session, url, kwargs):
        raise failure

    fake_curl_cffi.on_get = fail
    page = WebPageCurlCffi("https://example.com/")

    with pytest.raises(expected) as exc:
        page.open()

    assert type(exc.value) is expected
    assert exc.value.__cause__ is failure
    assert exc.value.status_code is None
    assert page.session is None
    assert fake_curl_cffi.sessions[0].closed is True


def test_too_many_redirects_translates_to_redirect_error(fake_curl_cffi):
    def fail(session, url, kwargs):
        raise FakeTooManyRedirects("Exceeded 30 redirects")

    fake_curl_cffi.on_get = fail
    page = WebPageCurlCffi("https://example.com/")

    with pytest.raises(WebPageRedirectError) as exc:
        page.open()

    assert type(exc.value) is WebPageRedirectError
    assert isinstance(exc.value.__cause__, FakeTooManyRedirects)
    assert page.session is None


@pytest.mark.parametrize(
    ("status", "result"),
    [(200, True), (404, False)],
    ids=["success", "client-error"],
)
def test_exists_reachability_contract(fake_curl_cffi, status, result):
    fake_curl_cffi.responses = [FakeResponse(status, url="https://example.com/")]
    page = WebPageCurlCffi("https://example.com/")

    assert page.exists() is result
    assert page.response is None


def test_exists_server_error_returns_false(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(503, url="https://example.com/")]
    page = WebPageCurlCffi("https://example.com/")

    assert page.exists() is False
    assert page.response is None


def test_raise_for_status_manual_and_existing_contract(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(404, url="https://example.com/missing")]
    page = WebPageCurlCffi("https://example.com/missing")
    page.open()
    assert page.response is not None
    with pytest.raises(WebPageClientError) as exc:
        page.raise_for_status()
    assert exc.value.status_code == 404
    assert exc.value.url == "https://example.com/missing"
    assert page.response.closed is False
    page.close()


def test_auto_raise_for_status_closes_response_and_owned_session(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(503, url="https://example.com/err")]
    page = WebPageCurlCffi("https://example.com/err", raise_for_status=True)

    with pytest.raises(WebPageServerError) as exc:
        page.open()

    assert exc.value.status_code == 503
    assert exc.value.url == "https://example.com/err"
    assert page.response is None
    assert page.session is None
    assert fake_curl_cffi.sessions[0].closed is True


def test_exists_ignores_auto_raise_for_status(fake_curl_cffi):
    fake_curl_cffi.responses = [FakeResponse(404, url="https://example.com/missing")]
    page = WebPageCurlCffi("https://example.com/missing", raise_for_status=True)

    assert page.exists() is False
    assert page.response is None
    assert fake_curl_cffi.sessions[0].closed is True


def test_shared_http_page_behaviour(fake_curl_cffi):
    fake_curl_cffi.responses = [
        FakeResponse(
            200,
            body=b"<html><body><a id='link'>ok</a></body></html>",
            url="https://example.com/?a=1&b=2",
        )
    ]
    page = WebPageCurlCffi("https://example.com/?a=1", params={"b": 2})

    assert page.url == "https://example.com/?a=1&b=2"
    with page:
        assert page.get("//a[@id='link']")[0].inner_text == "ok"
        page.encoding = "euc-jp"
        assert page.encoding == "euc-jp"


class _LocalHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.records.append(
            {
                "host": self.headers.get("Host"),
                "path": self.path,
                "cookie": self.headers.get("Cookie"),
                "user_agent": self.headers.get("User-Agent"),
                "authorization": self.headers.get("Authorization"),
            }
        )
        if self.path == "/auth-redirect":
            port = self.server.server_address[1]
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{port}/auth-target")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/auth-same-redirect":
            self.send_response(302)
            self.send_header("Location", "/auth-target")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/admin")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/cross-host-redirect":
            port = self.server.server_address[1]
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{port}/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        body = b"<html><body>ok</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        if self.path == "/set":
            self.send_header(
                "Set-Cookie",
                "sid=abc; Domain=localhost; Path=/app; HttpOnly; SameSite=Lax",
            )
            self.send_header(
                "Set-Cookie",
                "roothost=1; Path=/; HttpOnly; SameSite=Strict",
            )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


class _LocalServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


@pytest.fixture
def curl_cffi_local_server():
    pytest.importorskip("curl_cffi")
    server = _LocalServer(("::", 0), _LocalHandler)
    server.records = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.integration
def test_real_curl_cffi_enforces_cookie_policy_on_local_server(curl_cffi_local_server):
    port = curl_cffi_local_server.server_address[1]
    records = curl_cffi_local_server.records
    # curl_cffi/libcurl treats loopback as a secure context, so Secure-cookie
    # behavior is covered against a non-loopback URL via the proxy test below.
    jar = CookieJar(
        [
            _cookie("host", "1", domain="localhost", host_only=True),
            _cookie("domain", "1", domain="localhost", host_only=False),
            _cookie("admin", "1", domain="localhost", path="/admin", host_only=True),
            _cookie("expired", "1", domain="localhost", expires=1),
        ]
    )
    base = f"http://localhost:{port}"

    with WebPageCurlCffi(f"{base}/", cookies=jar) as page:
        assert "ok" in page.html
    with WebPageCurlCffi(f"{base}/admin", cookies=jar):
        pass
    with WebPageCurlCffi(f"http://sub.localhost:{port}/", cookies=jar):
        pass

    by_path = {(record["host"], record["path"]): record["cookie"] for record in records}
    root_cookie = by_path[(f"localhost:{port}", "/")]
    admin_cookie = by_path[(f"localhost:{port}", "/admin")]
    sub_cookie = by_path[(f"sub.localhost:{port}", "/")]

    root_parts = {part.strip() for part in (root_cookie or "").split(";") if part.strip()}
    admin_parts = {part.strip() for part in (admin_cookie or "").split(";") if part.strip()}
    assert {"host=1", "domain=1"} <= root_parts
    assert "admin=1" not in root_parts
    assert "expired=1" not in root_parts
    assert {"host=1", "domain=1", "admin=1"} <= admin_parts
    assert "host=1" not in (sub_cookie or "")


@pytest.mark.integration
def test_real_curl_cffi_captures_response_attributes_and_redirects(curl_cffi_local_server):
    port = curl_cffi_local_server.server_address[1]
    base = f"http://localhost:{port}"

    with WebPageCurlCffi(f"{base}/set") as page:
        cookies = {cookie.name: cookie for cookie in page.cookies}

        assert cookies["sid"].domain == "localhost"
        assert cookies["sid"].host_only is False
        assert cookies["sid"].path == "/app"
        assert cookies["sid"].http_only is True
        assert cookies["sid"].same_site == "lax"
        assert cookies["roothost"].host_only is True
        assert cookies["roothost"].http_only is True
        assert cookies["roothost"].same_site == "strict"

    with WebPageCurlCffi(f"{base}/redirect") as page:
        assert page.url == f"{base}/admin"
        assert [response.status_code for response in page.response.history] == [302]


@pytest.mark.integration
def test_real_curl_cffi_impersonate_does_not_use_default_user_agent(curl_cffi_local_server):
    port = curl_cffi_local_server.server_address[1]
    base = f"http://localhost:{port}"

    with WebPageCurlCffi(f"{base}/", impersonate="chrome"):
        pass

    assert curl_cffi_local_server.records[0]["user_agent"]
    assert "Chrome" in curl_cffi_local_server.records[0]["user_agent"]


@pytest.mark.integration
def test_real_curl_cffi_strips_auth_on_cross_origin_redirect(curl_cffi_local_server):
    port = curl_cffi_local_server.server_address[1]
    records = curl_cffi_local_server.records
    base = f"http://localhost:{port}"
    headers = {
        "Authorization": "Bearer secret",
        "Proxy-Authorization": "Basic proxy",
    }

    with WebPageCurlCffi(f"{base}/auth-redirect", headers=headers):
        pass

    by_path = {record["path"]: record for record in records}
    assert by_path["/auth-redirect"]["authorization"] == "Bearer secret"
    assert by_path["/auth-target"]["authorization"] is None

    before = len(records)
    with WebPageCurlCffi(f"{base}/auth-same-redirect", headers=headers):
        pass
    same_origin = records[before:]
    assert [record["path"] for record in same_origin] == [
        "/auth-same-redirect",
        "/auth-target",
    ]
    assert all(record["authorization"] == "Bearer secret" for record in same_origin)


@pytest.mark.integration
def test_real_curl_cffi_does_not_send_secure_cookie_to_remote_http(
    curl_cffi_local_server,
):
    from pyscraper import Cookie, CookieJar

    curl_requests = pytest.importorskip("curl_cffi.requests")
    port = curl_cffi_local_server.server_address[1]
    session = curl_requests.Session(proxies={"http": f"http://127.0.0.1:{port}"})
    session.trust_env = False
    jar = CookieJar(
        [
            Cookie("sec", "1", domain="example.com", secure=True),
            Cookie("plain", "2", domain="example.com"),
        ]
    )

    with WebPageCurlCffi(
        "http://example.com/",
        session=session,
        cookies=jar,
    ):
        pass

    record = curl_cffi_local_server.records[-1]
    assert record["host"] == "example.com"
    parts = {part.strip() for part in (record["cookie"] or "").split(";") if part.strip()}
    assert "plain=2" in parts
    assert "sec=1" not in parts


@pytest.mark.integration
def test_real_curl_cffi_cross_host_redirect_does_not_send_cookies(
    curl_cffi_local_server,
):
    from pyscraper import Cookie, CookieJar

    port = curl_cffi_local_server.server_address[1]
    base = f"http://localhost:{port}"
    jar = CookieJar([Cookie("host", "1", domain="localhost", host_only=True)])

    with WebPageCurlCffi(f"{base}/cross-host-redirect", cookies=jar) as page:
        assert page.url == f"http://127.0.0.1:{port}/"

    target = next(record for record in curl_cffi_local_server.records if record["path"] == "/")
    assert target["host"] == f"127.0.0.1:{port}"
    assert target["cookie"] is None
