from http.cookiejar import CookieJar as HttpCookieJar

import pytest
import requests
from requests.adapters import BaseAdapter
from requests.cookies import create_cookie

from pyscraper import Cookie, CookieJar, WebFile
from pyscraper.cookies import (
    coerce_cookie_jar,
)
from pyscraper.webfile import WebFileConnectionError
from pyscraper.webpage.requests import WebPage as WebPageRequests


def _cookie(name, value="v", **kwargs):
    kwargs.setdefault("domain", "example.com")
    return Cookie(name=name, value=value, **kwargs)


def _cookie_header_parts(header):
    return {part.strip() for part in (header or "").split(";") if part.strip()}


class RecordingAdapter(BaseAdapter):
    def __init__(self):
        self.calls = []
        self.session = None
        self.set_cookie = None

    def send(self, request, **kwargs):
        self.calls.append((request.url, request.headers.get("Cookie")))
        if self.set_cookie is not None:
            self.set_cookie(self.session, request)
        response = requests.Response()
        response.status_code = 200
        response.url = request.url
        response.request = request
        response.headers["Content-Length"] = "2"
        response.raw = __import__("io").BytesIO(b"ok")
        response.raw.decode_content = True
        return response

    def close(self):
        pass


def _session_with_adapter(adapter, *, host_only=False):
    if host_only:
        from pyscraper.session.requests import Session

        session = Session()
    else:
        session = requests.Session()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    adapter.session = session
    return session


class _StructuralJar:
    """Non-subclass cookie jar exposing the stdlib jar operations."""

    def __init__(self, inner=None):
        self._inner = inner or HttpCookieJar()

    def __iter__(self):
        return iter(self._inner)

    def clear(self, *args, **kwargs):
        return self._inner.clear(*args, **kwargs)

    def set_cookie(self, cookie):
        return self._inner.set_cookie(cookie)


@pytest.mark.no_mock_http
class TestRequestsIntegration:
    def test_each_host_receives_only_its_cookies(self):
        jar = CookieJar(
            [
                _cookie("example", domain="example.com"),
                _cookie("other", domain="other.com"),
                _cookie("admin", domain="example.com", path="/admin"),
                _cookie("secure", domain="example.com", secure=True),
            ]
        )

        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter, host_only=True)
        with WebFile("https://example.com/public", cookies=jar, session=session) as wf:
            wf.read()
        header = adapter.calls[0][1]
        assert "example=v" in header
        assert "secure=v" in header  # https, so the secure cookie applies
        assert "other=" not in header
        assert "admin=" not in header

    def test_host_only_cookie_not_sent_to_subdomain(self):
        jar = CookieJar(
            [
                _cookie("host", domain="example.com", host_only=True),
                _cookie("domain", domain="example.com", host_only=False),
            ]
        )
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter, host_only=True)

        with WebFile("https://example.com/", cookies=jar, session=session) as wf:
            wf.read()
        assert _cookie_header_parts(adapter.calls[0][1]) == {"host=v", "domain=v"}

        adapter.calls.clear()
        with WebFile("https://sub.example.com/", cookies=jar, session=session) as wf:
            wf.read()
        assert adapter.calls[0][1] == "domain=v"

    def test_host_only_cookie_not_sent_to_subdomain_after_redirect(self):
        class RedirectAdapter(RecordingAdapter):
            def send(self, request, **kwargs):
                self.calls.append((request.url, request.headers.get("Cookie")))
                response = requests.Response()
                response.url = request.url
                response.request = request
                if request.url.startswith("https://example.com/"):
                    response.status_code = 302
                    response.headers["Location"] = "https://sub.example.com/"
                else:
                    response.status_code = 200
                response.headers["Content-Length"] = "0"
                response.raw = __import__("io").BytesIO(b"")
                return response

        jar = CookieJar(
            [
                _cookie("host", domain="example.com", host_only=True),
                _cookie("domain", domain="example.com", host_only=False),
            ]
        )
        adapter = RedirectAdapter()
        session = _session_with_adapter(adapter, host_only=True)
        with WebFile("https://example.com/", cookies=jar, session=session) as wf:
            wf.read()
        assert adapter.calls[0][0] == "https://example.com/"
        assert _cookie_header_parts(adapter.calls[0][1]) == {"host=v", "domain=v"}
        assert adapter.calls[1] == ("https://sub.example.com/", "domain=v")

    def test_path_and_secure_selection_over_http(self):
        jar = CookieJar(
            [
                _cookie("admin", domain="example.com", path="/admin"),
                _cookie("secure", domain="example.com", secure=True),
                _cookie("root", domain="example.com", path="/"),
            ]
        )

        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter, host_only=True)
        with WebFile("http://example.com/admin/x", cookies=jar, session=session) as wf:
            wf.read()
        header = adapter.calls[0][1]
        assert "admin=v" in header
        assert "root=v" in header
        assert "secure=" not in header

    def test_ipv6_localhost_and_trailing_dot_hosts(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter, host_only=True)

        jar = CookieJar(
            [
                _cookie("ip6", domain="::1", host_only=True),
                _cookie("localhost", domain="localhost", host_only=True),
                _cookie("localdomain", domain="localhost", host_only=False),
                _cookie("example", domain="example.com", host_only=True),
            ]
        )
        with WebFile("http://[::1]:8080/x", cookies=jar, session=session) as wf:
            wf.read()
        assert adapter.calls[-1][1] == "ip6=v"

        adapter.calls.clear()
        with WebFile("http://localhost/x", cookies=jar, session=session) as wf:
            wf.read()
        header = adapter.calls[-1][1]
        assert "localhost=v" in header
        assert "localdomain=v" in header

        adapter.calls.clear()
        with WebFile("http://example.com./x", cookies=jar, session=session) as wf:
            wf.read()
        assert adapter.calls[-1][1] == "example=v"

    def test_external_session_prepare_request_is_not_modified(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        assert "prepare_request" not in session.__dict__
        with WebFile("https://example.com/", session=session) as wf:
            assert "prepare_request" not in session.__dict__
            wf.read()
        assert "prepare_request" not in session.__dict__

    def test_explicit_cookie_header_is_preserved(self):
        for source, header_name in (
            ("request", "Cookie"),
            ("session", "Cookie"),
            ("request", "cookie"),
            ("session", "cookie"),
        ):
            adapter = RecordingAdapter()
            session = _session_with_adapter(adapter, host_only=True)
            session.cookies = CookieJar([_cookie("jar", domain="example.com")]).to_requests_jar()

            if source == "request":
                session.get("https://example.com/", headers={header_name: "manual=1"})
            else:
                session.headers[header_name] = "manual=1"
                session.get("https://example.com/")

            assert adapter.calls[0][1] == "manual=1"

    def test_none_cookie_header_does_not_disable_host_only_policy(self):
        for session_cookie in (None, "manual=1"):
            adapter = RecordingAdapter()
            session = _session_with_adapter(adapter, host_only=True)
            session.cookies = CookieJar(
                [_cookie("host", domain="example.com", host_only=True)]
            ).to_requests_jar()
            if session_cookie is not None:
                session.headers["Cookie"] = session_cookie

            session.get("https://example.com/", headers={"Cookie": None})
            assert adapter.calls[-1][1] == "host=v"

            session.get("https://sub.example.com/", headers={"Cookie": None})
            assert adapter.calls[-1][1] is None

    def test_session_cookies_identity_is_preserved(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        original_jar = session.cookies
        session.cookies.set("old", "1", domain="example.com", path="/")
        with WebFile("https://example.com/", cookies={"a": "2"}, session=session) as wf:
            wf.read()
            assert session.cookies is original_jar
        assert session.cookies is original_jar

    def test_headers_setter_keeps_bound_external_session(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        wf = WebFile("https://example.com/", session=session)
        wf.open()
        wf.headers = {"X-Test": "1"}
        assert wf.session is session
        assert session.headers["X-Test"] == "1"
        new_headers = {"Y-Test": "2"}
        wf.headers = new_headers
        new_headers["Y-Test"] = "mutated"
        assert wf.session is session
        assert "X-Test" not in session.headers
        assert session.headers["Y-Test"] == "2"
        assert "User-Agent" in session.headers
        wf.close()

    def test_owned_session_is_not_confused_with_replacement_external(self, mocker):
        wf = WebFile("https://example.com/")
        owned = requests.Session()
        owned_close = mocker.MagicMock()
        owned.close = owned_close
        wf.session = owned
        wf._owned_session = owned

        external = requests.Session()
        external_close = mocker.MagicMock()
        external.close = external_close
        wf.session = external
        wf.close_session()

        external_close.assert_not_called()
        owned_close.assert_called_once()

    def test_open_session_failure_cleans_owned_session(self, mocker):
        wf = WebFile("https://example.com/")
        mocker.patch.object(wf, "_bind_session_cookies", side_effect=RuntimeError("boom"))
        with pytest.raises(RuntimeError):
            wf.open()
        assert wf.session is None
        assert wf._owned_session is None

    def test_open_failure_restores_external_session(self):
        class FailingAdapter(BaseAdapter):
            def send(self, request, **kwargs):
                raise requests.exceptions.ConnectionError("boom")

            def close(self):
                pass

        adapter = FailingAdapter()
        session = _session_with_adapter(adapter)
        assert "prepare_request" not in session.__dict__
        with pytest.raises(WebFileConnectionError):
            WebFile("https://example.com/", session=session).open()
        assert "prepare_request" not in session.__dict__

    def test_close_session_before_bind_does_not_overwrite_jar(self):
        session = requests.Session()
        session.cookies.set("old", "1", domain="example.com", path="/")
        wf = WebFile("https://example.com/", cookies={"a": "2"}, session=session)
        wf.close_session()
        assert wf.cookies.get_dict() == {"a": "2"}

    def test_dict_cookie_sent_to_requested_host(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        with WebFile("https://anything.example/x", cookies={"fixed": "1"}, session=session) as wf:
            wf.read()
        assert adapter.calls[0][1] == "fixed=1"

    def test_response_cookies_harvested_on_close(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)

        def add_server_cookie(session, request):
            session.cookies.set("srv", "yes", domain="example.com", path="/app", secure=True)

        adapter.set_cookie = add_server_cookie
        wf = WebFile("https://example.com/", session=session)
        wf.open()
        wf.close()

        cookie = next(c for c in wf.cookies if c.name == "srv")
        assert cookie.domain == "example.com"
        assert cookie.path == "/app"
        assert cookie.secure is True

    def test_existing_session_cookies_preserved_and_explicit_overrides(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        session.cookies.set("old", "1", domain="example.com", path="/")
        session.cookies.set("override", "old", domain="example.com", path="/")

        jar = CookieJar([_cookie("override", "new", domain="example.com")])
        with WebFile("https://example.com/", cookies=jar, session=session) as wf:
            wf.read()
        header = adapter.calls[0][1]
        assert "old=1" in header
        assert "override=new" in header

    def test_mapping_cookie_replaces_same_scope_domain_cookie(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        session.cookies.set("sid", "old", domain="example.com", path="/")
        wf = WebFile("https://example.com/", cookies={"sid": "new"}, session=session)
        wf.open()
        wf.close()
        header = adapter.calls[0][1]
        assert _cookie_header_parts(header) == {"sid=new"}

    def test_close_session_harvests_replaced_owned_session(self, mocker):
        wf = WebFile("https://example.com/")
        owned = requests.Session()
        owned.cookies.set("old", "1", domain="example.com", path="/")
        owned_close = mocker.MagicMock()
        owned.close = owned_close
        wf.session = owned
        wf._owned_session = owned
        wf._cookie_session = owned

        external = requests.Session()
        external_close = mocker.MagicMock()
        external.close = external_close
        wf.session = external
        wf.close_session()

        assert wf.cookies.get_dict()["old"] == "1"
        external_close.assert_not_called()
        owned_close.assert_called_once()


def test_page_and_file_reject_unsupported_session_cookie_container():
    import importlib.util
    from collections.abc import Mapping

    from pyscraper.session import UnsupportedCookieSessionError

    class UnsupportedSession:
        def __init__(self, cookies=None):
            self.headers = {}
            self.cookies = {} if cookies is None else cookies

        def close(self):
            pass

    class CurlLikeWrapper:
        def __init__(self):
            self.jar = HttpCookieJar()

    class ReadOnlyMapping(Mapping):
        def __getitem__(self, key):
            raise KeyError(key)

        def __iter__(self):
            return iter(())

        def __len__(self):
            return 0

    bad_requests_session = requests.Session()
    bad_requests_session.cookies = ReadOnlyMapping()

    sessions = [
        UnsupportedSession({}),
        UnsupportedSession(HttpCookieJar()),
        UnsupportedSession(CurlLikeWrapper()),
        bad_requests_session,
    ]

    for session in sessions:
        with pytest.raises(UnsupportedCookieSessionError):
            WebPageRequests("https://example.com/", session=session).open_session()
        with pytest.raises(UnsupportedCookieSessionError):
            WebPageRequests("https://example.com/", session=session).open()
        with pytest.raises(UnsupportedCookieSessionError):
            WebPageRequests("https://example.com/", session=session).exists()

        with pytest.raises(UnsupportedCookieSessionError):
            WebFile("https://example.com/", session=session).open_session()
        with pytest.raises(UnsupportedCookieSessionError):
            WebFile("https://example.com/", session=session).open()
        with pytest.raises(UnsupportedCookieSessionError):
            WebFile("https://example.com/", session=session).exists()

    if (
        importlib.util.find_spec("ffmpy") is not None
        and importlib.util.find_spec("m3u8") is not None
    ):
        from pyscraper import HlsFile

        hls = HlsFile(
            "https://example.com/list.m3u8", session=UnsupportedSession(CurlLikeWrapper())
        )
        with pytest.raises(UnsupportedCookieSessionError):
            _ = hls.m3u8_obj


class TestSessionCookiePolicy:
    def test_apply_cookie_jar_preserves_requests_attributes_and_identity(self):
        from pyscraper.session import apply_cookie_jar

        session = requests.Session()
        raw_jar = session.cookies
        source = CookieJar(
            [
                _cookie("sid", "1", domain="example.com", path="/a", secure=True),
                _cookie("sid", "2", domain="sub.example.com", path="/b"),
            ]
        )

        result = apply_cookie_jar(session, source)

        assert session.cookies is raw_jar
        assert {(c.name, c.domain, c.path, c.secure) for c in result} == {
            ("sid", "example.com", "/a", True),
            ("sid", "sub.example.com", "/b", False),
        }
        assert {(c.domain, c.path, c.secure) for c in session.cookies} == {
            ("example.com", "/a", True),
            ("sub.example.com", "/b", False),
        }

    def test_owned_session_applies_host_only_policy(self):
        page = WebPageRequests(
            "https://example.com/app",
            cookies=CookieJar(
                [
                    _cookie("host", "1", domain="example.com", path="/app"),
                    _cookie("sub", "2", domain="sub.example.com", path="/app"),
                    _cookie("secure", "3", domain="example.com", path="/", secure=True),
                ]
            ),
        )
        page.open_session()

        prepared = page.session.prepare_request(requests.Request("GET", "http://example.com/app"))
        header = prepared.headers["Cookie"]
        page.close_session()

        assert "host=1" in header
        assert "sub=2" not in header
        assert "secure=3" not in header

    def test_external_wrapper_and_policy_are_not_modified(self):
        session = requests.Session()
        original_policy = session.cookies._policy

        def custom_prepare(request):
            return requests.Session().prepare_request(request)

        session.prepare_request = custom_prepare
        page = WebPageRequests("https://example.com/", session=session)
        page.open_session()

        assert session.prepare_request is custom_prepare
        assert session.cookies._policy is original_policy
        page.close_session()
        assert session.prepare_request is custom_prepare
        assert session.cookies._policy is original_policy

    def test_unsupported_session_is_rejected_by_apply(self):
        from pyscraper.session import UnsupportedCookieSessionError, apply_cookie_jar

        class Unsupported:
            cookies = None

        with pytest.raises(UnsupportedCookieSessionError):
            apply_cookie_jar(Unsupported(), CookieJar([_cookie("a")]))

    def test_read_only_mapping_is_not_replaced_by_apply(self):
        from collections.abc import Mapping

        from pyscraper.session import UnsupportedCookieSessionError, apply_cookie_jar

        class ReadOnlyMapping(Mapping):
            def __init__(self, values):
                self._values = values

            def __getitem__(self, key):
                return self._values[key]

            def __iter__(self):
                return iter(self._values)

            def __len__(self):
                return len(self._values)

        session = requests.Session()
        original = ReadOnlyMapping({"old": "1"})
        session.cookies = original

        with pytest.raises(UnsupportedCookieSessionError):
            apply_cookie_jar(session, CookieJar([_cookie("new", "2")]))

        assert session.cookies is original


def test_curl_cffi_session_cookie_attributes_are_preserved():
    curl_requests = pytest.importorskip("curl_cffi.requests")
    jar = CookieJar(
        [
            _cookie(
                "sid",
                "host",
                domain="example.com",
                path="/app",
                secure=True,
                expires=4102444800,
            ),
            _cookie("sid", "sub", domain="sub.example.com", path="/app"),
        ]
    )
    session = curl_requests.Session()
    session.cookies = jar.to_requests_jar()
    wp = WebPageRequests("https://example.com/", session=session)

    wp.open_session()
    cookies = list(wp.cookies)
    wp.close_session()

    assert {(c.name, c.domain, c.path, c.secure, c.expires) for c in cookies} == {
        ("sid", "example.com", "/app", True, 4102444800),
        ("sid", "sub.example.com", "/app", False, None),
    }
    assert session.cookies is not None


class _SpyLock:
    def __init__(self):
        self.depth = 0
        self.entries = 0
        self.exits = 0
        self.events = []

    def acquire(self):
        self.depth += 1
        self.entries += 1
        self.events.append(("acquire", self.depth))

    def release(self):
        self.events.append(("release", self.depth))
        self.depth -= 1
        self.exits += 1

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def _http_cookie(name, value, *, domain="", path="/", rest=None, secure=False, expires=None):
    from http.cookiejar import Cookie as HttpCookie

    return HttpCookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=bool(domain),
        domain_initial_dot=domain.startswith("."),
        path=path,
        path_specified=True,
        secure=secure,
        expires=expires,
        discard=expires is None,
        comment=None,
        comment_url=None,
        rest=rest or {},
        rfc2109=False,
    )


@pytest.mark.no_mock_http
class TestPublicSessionCookieAccess:
    def test_public_imports(self):
        from pyscraper.session import (
            apply_cookie_jar as session_apply,
        )
        from pyscraper.session import (
            read_session_cookie_jar as session_read,
        )
        from pyscraper.session.cookies import (
            SessionCookieMixin,
            apply_cookie_jar,
            read_session_cookie_jar,
        )

        assert apply_cookie_jar is session_apply
        assert read_session_cookie_jar is session_read
        assert SessionCookieMixin.__module__ == "pyscraper.session.cookies"

    def test_owned_requests_session_provides_cookie_methods(self):
        from pyscraper.session import apply_cookie_jar
        from pyscraper.session.requests import Session

        session = Session()
        assert isinstance(session, requests.Session)
        apply_cookie_jar(session, CookieJar([_cookie("sid", "1")]))
        assert session.read_cookie_jar().get_dict() == {"sid": "1"}
        apply_cookie_jar(session, CookieJar([_cookie("new", "2")]))
        assert session.read_cookie_jar().get_dict() == {"new": "2"}

    def test_external_requests_session_and_subclass_are_supported(self):
        from pyscraper.session import (
            apply_cookie_jar,
            read_session_cookie_jar,
        )

        class CloudScraperLike(requests.Session):
            pass

        for session in (requests.Session(), CloudScraperLike()):
            apply_cookie_jar(session, CookieJar([_cookie("sid", "1")]))
            assert read_session_cookie_jar(session).get_dict() == {"sid": "1"}
            apply_cookie_jar(session, CookieJar([_cookie("new", "2")]))
            assert read_session_cookie_jar(session).get_dict() == {"new": "2"}
            assert not hasattr(session, "read_cookie_jar")

    def test_custom_requests_session_with_mixin_gets_methods(self):
        from pyscraper.session.cookies import SessionCookieMixin, apply_cookie_jar

        class CustomSession(SessionCookieMixin, requests.Session):
            pass

        session = CustomSession()
        apply_cookie_jar(session, CookieJar([_cookie("sid", "1")]))
        assert session.read_cookie_jar().get_dict() == {"sid": "1"}
        apply_cookie_jar(session, CookieJar([_cookie("new", "2")]))
        assert session.read_cookie_jar().get_dict() == {"new": "2"}

    def test_mixin_on_unknown_session_is_rejected(self):

        from pyscraper.session.cookies import SessionCookieMixin, UnsupportedCookieSessionError

        class Unsupported(SessionCookieMixin):
            cookies = {"sid": "1"}

        with pytest.raises(UnsupportedCookieSessionError):
            Unsupported().read_cookie_jar(url="https://example.com/")

    def test_read_is_detached_and_preserves_attributes(self):
        from pyscraper.session import apply_cookie_jar, read_session_cookie_jar

        session = requests.Session()
        source = CookieJar(
            [
                _cookie(
                    "sid",
                    "1",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    expires=4102444800,
                )
            ]
        )
        apply_cookie_jar(session, source)

        result = read_session_cookie_jar(session)
        result.add(_cookie("extra", domain="example.com"))

        assert [(c.name, c.domain, c.path, c.secure, c.expires) for c in result] == [
            ("sid", "example.com", "/app", True, 4102444800),
            ("extra", "example.com", "/", False, None),
        ]
        assert read_session_cookie_jar(session).get_dict() == {"sid": "1"}

    def test_writeback_preserves_transport_only_cookie_attributes(self):
        from pyscraper.session import apply_cookie_jar

        session = requests.Session()
        raw = create_cookie("sid", "1", domain="example.com", path="/")
        raw.domain_specified = False
        raw._rest = {"HttpOnly": True, "SameSite": "Lax"}
        session.cookies.set_cookie(raw)

        apply_cookie_jar(session, CookieJar([_cookie("sid", "2")]))
        cookie = next(c for c in session.cookies if c.name == "sid")
        assert cookie.value == "2"
        assert cookie._rest == {"HttpOnly": True, "SameSite": "Lax"}

    def test_borrowed_session_bind_preserves_transport_only_attributes(self):
        session = requests.Session()
        raw = create_cookie("sid", "1", domain="example.com", path="/")
        raw.domain_specified = False
        raw._rest = {"HttpOnly": True, "SameSite": "Lax"}
        session.cookies.set_cookie(raw)

        page = WebPageRequests("https://example.com/", session=session)
        page.open_session()
        page.close_session()

        cookie = next(c for c in session.cookies if c.name == "sid")
        assert cookie._rest == {"HttpOnly": True, "SameSite": "Lax"}

    def test_read_uses_transport_lock(self):
        from pyscraper.session import read_session_cookie_jar

        session = requests.Session()
        jar = session.cookies
        jar.set_cookie(_http_cookie("sid", "1", domain="example.com"))
        lock = _SpyLock()
        jar._cookies_lock = lock

        result = read_session_cookie_jar(session)

        assert result.get_dict() == {"sid": "1"}
        assert lock.entries == 1
        assert lock.exits == 1
        assert lock.depth == 0

    def test_read_domainless_requests_cookies_requires_binding(self):
        from pyscraper.session import read_session_cookie_jar

        session = requests.Session()
        raw = session.cookies
        raw.set_cookie(_http_cookie("sid", "1"))

        with pytest.raises(ValueError):
            read_session_cookie_jar(session)

        by_url = read_session_cookie_jar(session, url="https://example.com/app")
        by_domain = read_session_cookie_jar(session, domain="example.com")
        assert {c.domain for c in by_url} == {"example.com"}
        assert {c.domain for c in by_domain} == {"example.com"}
        assert all(c.host_only for c in by_url)
        assert all(c.host_only for c in by_domain)
        assert by_url.get_dict() == by_domain.get_dict() == {"sid": "1"}

    def test_read_unsupported_sessions_raise_public_error(self):
        from types import SimpleNamespace

        from pyscraper.session import UnsupportedCookieSessionError, read_session_cookie_jar

        for session in (
            SimpleNamespace(cookies=None),
            SimpleNamespace(cookies=HttpCookieJar()),
            SimpleNamespace(cookies={"sid": "1"}),
            SimpleNamespace(),
        ):
            with pytest.raises(UnsupportedCookieSessionError):
                read_session_cookie_jar(session, url="https://example.com/")

    def test_known_requests_session_with_custom_container_is_rejected(self):
        from collections.abc import Mapping

        from pyscraper.session import UnsupportedCookieSessionError, read_session_cookie_jar

        class ReadOnlyMapping(Mapping):
            def __getitem__(self, key):
                raise KeyError(key)

            def __iter__(self):
                return iter(())

            def __len__(self):
                return 0

        session = requests.Session()
        session.cookies = ReadOnlyMapping()
        with pytest.raises(UnsupportedCookieSessionError):
            read_session_cookie_jar(session, url="https://example.com/")

    def test_transform_preserves_identity_attributes_and_lock(self):
        from pyscraper.session import apply_cookie_jar
        from pyscraper.session.cookies import _resolve_session_cookie_adapter

        session = requests.Session()
        apply_cookie_jar(
            session,
            CookieJar(
                [
                    _cookie(
                        "sid",
                        "1",
                        domain="example.com",
                        path="/app",
                        secure=True,
                    ),
                    _cookie("sid", "sub", domain="sub.example.com", path="/"),
                ]
            ),
        )
        container = session.cookies
        lock = _SpyLock()
        container._cookies_lock = lock
        real_set_cookie = container.set_cookie

        def recording_set_cookie(cookie):
            lock.events.append(("write", lock.depth))
            return real_set_cookie(cookie)

        container.set_cookie = recording_set_cookie

        def transform(snapshot):
            lock.events.append(("transform", lock.depth))
            snapshot.add(_cookie("new", "2", domain="example.com", path="/"))
            return snapshot

        result = _resolve_session_cookie_adapter(session).transform(transform)

        assert session.cookies is container
        assert lock.entries == lock.exits
        assert lock.depth == 0
        assert ("transform", 1) in lock.events
        assert any(event[0] == "write" for event in lock.events)
        assert all(depth >= 1 for kind, depth in lock.events if kind in {"transform", "write"})
        assert {(c.name, c.domain, c.path, c.secure) for c in result} == {
            ("sid", "example.com", "/app", True),
            ("sid", "sub.example.com", "/", False),
            ("new", "example.com", "/", False),
        }
        assert {
            (c.name, c.domain, c.path, c.secure) for c in coerce_cookie_jar(session.cookies)
        } == {
            ("sid", "example.com", "/app", True),
            ("sid", "sub.example.com", "/", False),
            ("new", "example.com", "/", False),
        }

    def test_transform_callback_error_leaves_session_unchanged(self):
        from pyscraper.session import apply_cookie_jar
        from pyscraper.session.cookies import _resolve_session_cookie_adapter

        session = requests.Session()
        apply_cookie_jar(session, CookieJar([_cookie("old", "1")]))
        original = session.cookies

        def fail(snapshot):
            snapshot.add(_cookie("new", "2"))
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            _resolve_session_cookie_adapter(session).transform(fail)

        assert session.cookies is original
        assert {(c.name, c.value) for c in coerce_cookie_jar(session.cookies)} == {("old", "1")}

    def test_transform_write_failure_rolls_back(self):
        from pyscraper.session import apply_cookie_jar
        from pyscraper.session.cookies import _resolve_session_cookie_adapter

        session = requests.Session()
        apply_cookie_jar(session, CookieJar([_cookie("old", "1")]))
        jar = session.cookies
        real_set_cookie = jar.set_cookie

        def failing_set_cookie(cookie):
            if cookie.name == "new":
                raise RuntimeError("cannot store")
            return real_set_cookie(cookie)

        jar.set_cookie = failing_set_cookie

        def transform(snapshot):
            return CookieJar([_cookie("new", "2")])

        with pytest.raises(RuntimeError, match="cannot store"):
            _resolve_session_cookie_adapter(session).transform(transform)

        assert session.cookies is jar
        assert {(c.name, c.value) for c in coerce_cookie_jar(jar)} == {("old", "1")}

    def test_transform_rejects_unknown_and_lockless_containers(self):
        from types import SimpleNamespace

        from pyscraper.session import UnsupportedCookieSessionError
        from pyscraper.session.cookies import _resolve_session_cookie_adapter

        called = False

        def transform(snapshot):
            nonlocal called
            called = True
            return snapshot

        for session in (
            SimpleNamespace(cookies={"old": "1"}),
            SimpleNamespace(cookies=HttpCookieJar()),
            SimpleNamespace(cookies=None),
        ):
            with pytest.raises(UnsupportedCookieSessionError):
                _resolve_session_cookie_adapter(session).transform(
                    transform, url="https://example.com/"
                )
        assert called is False

        session = requests.Session()
        del session.cookies._cookies_lock
        with pytest.raises(UnsupportedCookieSessionError):
            _resolve_session_cookie_adapter(session).transform(transform)
        assert called is False

    def test_transform_rejects_invalid_callback_result_without_writing(self):
        from pyscraper.session import apply_cookie_jar
        from pyscraper.session.cookies import _resolve_session_cookie_adapter

        session = requests.Session()
        apply_cookie_jar(session, CookieJar([_cookie("old", "1")]))

        with pytest.raises(TypeError, match="must return CookieJar"):
            _resolve_session_cookie_adapter(session).transform(lambda snapshot: None)

        assert {(c.name, c.value) for c in coerce_cookie_jar(session.cookies)} == {("old", "1")}


@pytest.mark.no_mock_http
class TestCurlCffiCookiesConversion:
    def test_coerce_preserves_curl_cookies_attributes(self):
        curl_requests = pytest.importorskip("curl_cffi.requests")
        from pyscraper.session import apply_cookie_jar

        source = CookieJar(
            [
                _cookie(
                    "sid",
                    "1",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    expires=4102444800,
                ),
                _cookie("sid", "sub", domain="sub.example.com", path="/"),
            ]
        )
        cookies = curl_requests.Cookies(source.to_http_cookiejar())
        raw_jar = cookies.jar
        before = {(c.name, c.domain, c.path) for c in cookies.jar}

        jar = coerce_cookie_jar(cookies)
        assert jar is not cookies
        assert cookies.jar is raw_jar
        assert {(c.name, c.domain, c.path) for c in cookies.jar} == before
        assert {(c.name, c.value, c.domain, c.path, c.secure, c.expires) for c in jar} == {
            ("sid", "1", "example.com", "/app", True, 4102444800),
            ("sid", "sub", "sub.example.com", "/", False, None),
        }

        session = requests.Session()
        apply_cookie_jar(session, cookies)
        assert {(c.name, c.value, c.domain, c.path, c.secure) for c in session.cookies} == {
            ("sid", "1", "example.com", "/app", True),
            ("sid", "sub", "sub.example.com", "/", False),
        }

    def test_curl_cookies_domain_binding_and_empty_jar(self):
        curl_requests = pytest.importorskip("curl_cffi.requests")

        empty = curl_requests.Cookies()
        assert list(coerce_cookie_jar(empty)) == []

        cookies = curl_requests.Cookies()
        cookies.jar.set_cookie(_http_cookie("sid", "1"))
        with pytest.raises(ValueError):
            coerce_cookie_jar(cookies)

        by_url = coerce_cookie_jar(cookies, url="https://example.com/app")
        by_domain = coerce_cookie_jar(cookies, domain="example.com")
        assert [(c.name, c.domain, c.path, c.host_only) for c in by_url] == [
            ("sid", "example.com", "/", True)
        ]
        assert [(c.name, c.domain, c.path, c.host_only) for c in by_domain] == [
            ("sid", "example.com", "/", True)
        ]

    def test_curl_session_read_and_transform_use_jar_lock_and_keep_identity(self):
        curl_requests = pytest.importorskip("curl_cffi.requests")
        from pyscraper.session import (
            apply_cookie_jar,
            read_session_cookie_jar,
        )
        from pyscraper.session.cookies import _resolve_session_cookie_adapter

        source = CookieJar(
            [
                _cookie(
                    "sid",
                    "1",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    expires=4102444800,
                )
            ]
        )
        session = curl_requests.Session()
        apply_cookie_jar(session, source)
        cookies = session.cookies
        raw_jar = cookies.jar
        lock = _SpyLock()
        raw_jar._cookies_lock = lock

        read = read_session_cookie_jar(session)
        assert read.get_dict() == {"sid": "1"}
        assert next(iter(read)).host_only is True
        assert next(iter(read)).secure is True
        assert next(iter(read)).expires == 4102444800
        assert lock.depth == 0
        assert lock.entries == lock.exits

        def transform(snapshot):
            assert lock.depth == 1
            snapshot.add(_cookie("new", "2", domain="example.com"))
            return snapshot

        updated = _resolve_session_cookie_adapter(session).transform(transform)
        assert session.cookies is cookies
        assert session.cookies.jar is raw_jar
        assert lock.depth == 0
        assert {(c.name, c.domain, c.path, c.secure) for c in updated} == {
            ("sid", "example.com", "/app", True),
            ("new", "example.com", "/", False),
        }
        assert {(c.name, c.domain, c.path, c.secure) for c in raw_jar} == {
            ("sid", "example.com", "/app", True),
            ("new", "example.com", "/", False),
        }

    def test_owned_curl_session_and_external_subclass_are_supported(self):
        curl_requests = pytest.importorskip("curl_cffi.requests")
        from pyscraper.session import apply_cookie_jar, read_session_cookie_jar
        from pyscraper.session.cookies import SessionCookieMixin
        from pyscraper.session.curl_cffi import Session as CurlCffiSession

        owned = CurlCffiSession()
        assert isinstance(owned, CurlCffiSession)
        assert isinstance(owned, curl_requests.Session)
        assert isinstance(owned, SessionCookieMixin)
        assert hasattr(owned, "read_cookie_jar")
        owned.cookies.jar.set_cookie(_http_cookie("sid", "1", domain="example.com"))
        assert owned.read_cookie_jar().get_dict() == {"sid": "1"}
        apply_cookie_jar(owned, CookieJar([_cookie("new", "2")]))
        assert owned.read_cookie_jar().get_dict() == {"new": "2"}

        class CustomCurlSession(curl_requests.Session):
            pass

        external = CustomCurlSession()
        external.cookies.jar.set_cookie(_http_cookie("sid", "1", domain="example.com"))
        assert not hasattr(external, "read_cookie_jar")
        assert read_session_cookie_jar(external).get_dict() == {"sid": "1"}

    def test_structural_cookie_wrapper_preserves_attributes(self):
        class Wrapper:
            def __init__(self, jar):
                self.jar = jar
                self.mapping_calls = 0

            def __getitem__(self, key):
                self.mapping_calls += 1
                raise KeyError(key)

            def __iter__(self):
                self.mapping_calls += 1
                return iter(())

            def __len__(self):
                self.mapping_calls += 1
                return 0

            def clear(self):
                self.mapping_calls += 1

        source = CookieJar(
            [
                _cookie(
                    "sid",
                    "1",
                    domain="example.com",
                    path="/app",
                    secure=True,
                )
            ]
        )
        wrapper = Wrapper(source.to_http_cookiejar())

        jar = coerce_cookie_jar(wrapper)

        assert jar.get_dict() == {"sid": "1"}
        cookie = next(iter(jar))
        assert (cookie.domain, cookie.path, cookie.secure) == (
            "example.com",
            "/app",
            True,
        )
        assert wrapper.mapping_calls == 0
