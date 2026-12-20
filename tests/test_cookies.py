import time
from http.cookiejar import CookieJar as HttpCookieJar
from urllib.request import Request as UrllibRequest

import pytest
import requests
from requests.adapters import BaseAdapter
from requests.cookies import MockRequest, RequestsCookieJar, create_cookie

from pyscraper import Cookie, CookieJar, WebFile, WebFileConnectionError, WebPageRequests
from pyscraper.cookies import CookieDict, coerce_cookie_jar


def _cookie(name, value="v", **kwargs):
    return Cookie(name=name, value=value, **kwargs)


def _cookie_header_parts(header):
    return {part.strip() for part in (header or "").split(";") if part.strip()}


class TestCookieJarMatching:
    def test_host_only_and_domain_cookies(self):
        jar = CookieJar(
            [
                _cookie("host", domain="example.com", host_only=True),
                _cookie("domain", domain="example.com", host_only=False),
            ]
        )

        assert jar.for_url("https://example.com/").get_dict() == {
            "host": "v",
            "domain": "v",
        }
        assert jar.for_url("https://sub.example.com/").get_dict() == {"domain": "v"}
        assert jar.for_url("https://notexample.com/").get_dict() == {}

    def test_leading_dot_means_domain_cookie(self):
        cookie = _cookie("a", domain=".Example.COM", host_only=True)
        assert cookie.domain == "example.com"
        assert cookie.host_only is False

    def test_ip_address_matches_exactly(self):
        jar = CookieJar([_cookie("ip", domain="127.0.0.1", host_only=False)])
        assert jar.for_url("http://127.0.0.1/").get_dict() == {"ip": "v"}
        assert jar.for_url("http://sub.127.0.0.1/").get_dict() == {}

    def test_path_boundaries(self):
        jar = CookieJar([_cookie("app", path="/app"), _cookie("root", path="/")])
        assert jar.for_url("https://example.com/app").get_dict() == {
            "app": "v",
            "root": "v",
        }
        assert jar.for_url("https://example.com/app/x").get_dict() == {
            "app": "v",
            "root": "v",
        }
        assert jar.for_url("https://example.com/application").get_dict() == {"root": "v"}
        assert jar.for_url("https://example.com/").get_dict() == {"root": "v"}

    def test_longer_path_wins_for_duplicate_names(self):
        jar = CookieJar(
            [
                _cookie("sid", "root", path="/"),
                _cookie("sid", "app", path="/app"),
            ]
        )
        assert jar.for_url("https://example.com/app/x").get_dict() == {"sid": "app"}

    def test_secure_cookie_requires_https(self):
        jar = CookieJar([_cookie("s", domain="example.com", secure=True)])
        assert jar.for_url("http://example.com/").get_dict() == {}
        assert jar.for_url("https://example.com/").get_dict() == {"s": "v"}

    def test_expiry_boundary_and_now(self):
        jar = CookieJar(
            [
                _cookie("live", expires=100),
                _cookie("boundary", expires=50),
                _cookie("session", expires=None),
            ]
        )
        assert jar.for_url("https://example.com/", now=49).get_dict() == {
            "live": "v",
            "boundary": "v",
            "session": "v",
        }
        assert jar.for_url("https://example.com/", now=50).get_dict() == {
            "live": "v",
            "session": "v",
        }
        assert jar.for_url("https://example.com/", now=100).get_dict() == {"session": "v"}

    def test_expired_cookie_rejected_by_default_now(self):
        expired = _cookie("old", expires=time.time() - 1)
        jar = CookieJar([expired])
        assert jar.for_url("https://example.com/").get_dict() == {}

    def test_unscoped_mapping_cookie_sent_everywhere(self):
        jar = coerce_cookie_jar({"legacy": "1"})
        assert jar.for_url("http://other.example/path").get_dict() == {"legacy": "1"}
        assert jar.for_url("https://example.com/").get_dict() == {"legacy": "1"}

    def test_replace_same_name_domain_path(self):
        jar = CookieJar([_cookie("a", "old", domain="example.com")])
        jar.add(_cookie("a", "new", domain="example.com"))
        assert len(jar) == 1
        assert jar.get_dict() == {"a": "new"}

    def test_host_only_and_domain_cookie_can_coexist(self):
        jar = CookieJar(
            [
                _cookie("a", "host", domain="example.com", host_only=True),
                _cookie("a", "domain", domain="example.com", host_only=False),
            ]
        )
        assert len(jar) == 2
        matching = list(jar.for_url("https://example.com/"))
        assert {cookie.value for cookie in matching} == {"host", "domain"}

        raw = RequestsCookieJar()
        host = create_cookie("a", "host", domain="example.com", path="/")
        host.domain_specified = False
        domain = create_cookie("a", "domain", domain=".example.com", path="/")
        raw.set_cookie(host)
        raw.set_cookie(domain)
        restored = CookieJar.from_requests(raw)
        assert len(restored) == 2
        assert len(restored.to_requests_jar()) == 2

    def test_remove_expired(self):
        jar = CookieJar([_cookie("old", expires=10), _cookie("live", expires=100)])
        jar.remove_expired(now=50)
        assert jar.get_dict() == {"live": "v"}

    def test_copy_is_independent(self):
        jar = CookieJar([_cookie("a", domain="example.com")])
        copied = jar.copy()
        copied.add(_cookie("b", domain="example.com"))
        assert len(jar) == 1
        assert len(copied) == 2

    def test_empty_domain_is_rejected(self):
        for domain in ("", ".", "  "):
            with pytest.raises(ValueError):
                _cookie("bad", domain=domain)

    def test_remove_for_url_includes_expired(self):
        jar = CookieJar([_cookie("old", domain="example.com", expires=1)])
        jar.remove_for_url("https://example.com/")
        assert len(jar) == 0

    def test_bind_unscoped_and_remove_for_host(self):
        jar = CookieJar(
            [
                _cookie("legacy"),
                _cookie("example", domain="example.com", host_only=False),
                _cookie("other", domain="other.com"),
            ]
        )
        bound = jar.bind_unscoped("example.com")
        by_name = {cookie.name: cookie for cookie in bound}
        assert by_name["legacy"].domain == "example.com"
        assert by_name["legacy"].host_only is True

        bound.remove_for_host("example.com")
        assert bound.get_dict() == {"other": "v"}

    def test_cookie_dict_view_updates_jar(self):
        jar = CookieJar(
            [
                _cookie("scoped", "old", domain="example.com", path="/app", secure=True),
                _cookie("other", "1", domain="other.com"),
            ]
        )
        view = CookieDict(jar)
        view["scoped"] = "new"
        view["added"] = "2"
        assert isinstance(view, dict)
        assert view == {"scoped": "new", "other": "1", "added": "2"}
        scoped = next(c for c in jar if c.name == "scoped")
        assert scoped.value == "new"
        assert scoped.domain == "example.com"
        assert scoped.path == "/app"
        assert scoped.secure is True
        del view["other"]
        assert "other" not in jar.get_dict()
        assert view.pop("added") == "2"
        view.clear()
        assert len(jar) == 0

    def test_cookie_dict_operators_and_equality_are_live(self):
        jar = CookieJar([_cookie("a", "1", domain="example.com")])
        first = CookieDict(jar)
        second = CookieDict(jar)
        jar.add(_cookie("b", "2", domain="example.com"))
        assert first == second
        first |= {"c": "3"}
        assert jar.get_dict()["c"] == "3"
        assert list(reversed(first)) == list(reversed(jar.get_dict()))
        assert dict(first) == jar.get_dict()

    def test_cookie_dict_change_callback(self):
        jar = CookieJar()
        changes = []
        view = CookieDict(jar, on_change=lambda names: changes.append((set(names), view.get("a"))))
        view["a"] = "1"
        assert changes == [({"a"}, "1")]
        view.update({"b": "2"})
        assert changes[-1] == ({"b"}, "1")
        view.clear()
        assert changes[-1] == ({"a", "b"}, None)
        assert view != "not a dict"


class TestAdapters:
    def test_requests_roundtrip_preserves_attributes(self):
        source = CookieJar(
            [
                Cookie(
                    name="sid",
                    value="abc",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    http_only=True,
                    same_site="lax",
                    expires=4102444800,
                    host_only=True,
                ),
                Cookie(
                    name="sub",
                    value="1",
                    domain="example.com",
                    path="/",
                    host_only=False,
                ),
            ]
        )

        requests_jar = source.to_requests_jar()
        assert isinstance(requests_jar, RequestsCookieJar)

        restored = CookieJar.from_requests(requests_jar)
        by_name = {cookie.name: cookie for cookie in restored}
        sid = by_name["sid"]
        assert sid.domain == "example.com"
        assert sid.host_only is True
        assert sid.path == "/app"
        assert sid.secure is True
        assert sid.http_only is True
        assert sid.same_site == "lax"
        assert sid.expires == 4102444800
        sub = by_name["sub"]
        assert sub.host_only is False

        raw_sid = next(c for c in requests_jar if c.name == "sid")
        assert raw_sid.domain_specified is False
        assert raw_sid.domain_initial_dot is False
        assert raw_sid.has_nonstandard_attr("HttpOnly")
        assert raw_sid.get_nonstandard_attr("SameSite") == "Lax"
        raw_sub = next(c for c in requests_jar if c.name == "sub")
        assert raw_sub.domain == ".example.com"
        assert raw_sub.domain_initial_dot is True

    def test_converted_jars_enforce_host_only(self):
        jar = CookieJar(
            [
                _cookie("host", domain="example.com", host_only=True),
                _cookie("domain", domain="example.com", host_only=False),
            ]
        )
        for converted in (jar.to_requests_jar(), jar.to_http_cookiejar()):
            prepared = requests.Request("GET", "https://sub.example.com/").prepare()
            mock_request = MockRequest(prepared)
            converted.add_cookie_header(mock_request)
            assert mock_request.get_new_headers().get("Cookie") == "domain=v"

        requests_jar = jar.to_requests_jar()
        prepared = requests.Request("GET", "https://example.com/").prepare()
        mock_request = MockRequest(prepared)
        requests_jar.add_cookie_header(mock_request)
        assert _cookie_header_parts(mock_request.get_new_headers()["Cookie"]) == {
            "host=v",
            "domain=v",
        }

        http_jar = jar.to_http_cookiejar()
        urllib_request = UrllibRequest("https://sub.example.com/")
        http_jar.add_cookie_header(urllib_request)
        assert urllib_request.get_header("Cookie") == "domain=v"

    def test_http_jar_explicit_domain_without_dot_is_domain_cookie(self):
        raw = create_cookie("x", "1", domain="example.com")
        assert raw.domain_specified is True
        assert raw.domain_initial_dot is False
        jar = CookieJar.from_requests([raw])
        cookie = next(iter(jar))
        assert cookie.host_only is False
        assert cookie.domain == "example.com"
        roundtrip = next(iter(jar.to_http_cookiejar()))
        assert roundtrip.domain == ".example.com"
        assert roundtrip.domain_initial_dot is True
        prepared = requests.Request("GET", "https://sub.example.com/").prepare()
        mock_request = MockRequest(prepared)
        jar.to_requests_jar().add_cookie_header(mock_request)
        assert mock_request.get_new_headers().get("Cookie") == "x=1"

    def test_http_only_flag_requires_explicit_true(self):
        programmatic = create_cookie("plain", "1", domain=".example.com")
        assert programmatic._rest.get("HttpOnly") is None
        assert next(iter(CookieJar.from_requests([programmatic]))).http_only is False

        flagged = create_cookie("secure", "1", domain=".example.com", rest={"HttpOnly": True})
        assert next(iter(CookieJar.from_requests([flagged]))).http_only is True

        empty = create_cookie("empty", "1", domain=".example.com", rest={"HttpOnly": ""})
        assert next(iter(CookieJar.from_requests([empty]))).http_only is False

    def test_http_cookie_expires_zero_stays_expired(self):
        raw = create_cookie("dead", "1", domain=".example.com", expires=0)
        jar = CookieJar.from_requests([raw])
        cookie = next(iter(jar))
        assert cookie.expires == 0
        assert cookie.is_expired(now=1) is True
        assert jar.for_url("https://example.com/", now=1).get_dict() == {}

        session_jar = CookieJar.from_http_cookiejar([raw], zero_expiry_is_session=True)
        assert next(iter(session_jar)).expires is None

    def test_from_http_cookiejar_accepts_http_cookiejar(self):
        std = HttpCookieJar()
        response_cookie = create_cookie(
            "a",
            "1",
            domain=".example.com",
            rest={"HttpOnly": True, "SameSite": "Strict"},
        )
        std.set_cookie(response_cookie)
        jar = CookieJar.from_http_cookiejar(std)
        cookie = next(iter(jar))
        assert cookie.domain == "example.com"
        assert cookie.host_only is False
        assert cookie.http_only is True
        assert cookie.same_site == "strict"

    def test_legacy_mapping_to_requests_stays_unscoped(self):
        jar = coerce_cookie_jar({"a": "1"})
        raw = next(iter(jar.to_requests_jar()))
        assert raw.domain == ""
        assert raw.domain_specified is False
        assert raw.path == "/"

    def test_selenium_roundtrip(self):
        jar = CookieJar(
            [
                Cookie(
                    name="sid",
                    value="abc",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    http_only=True,
                    same_site="strict",
                    expires=4102444800,
                )
            ]
        )
        entries = jar.to_selenium_cookies("https://example.com/")
        assert entries == [
            {
                "name": "sid",
                "value": "abc",
                "path": "/app",
                "domain": "example.com",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
                "expiry": 4102444800,
            }
        ]
        restored = CookieJar.from_selenium(entries)
        cookie = next(iter(restored))
        assert cookie.domain == "example.com"
        assert cookie.host_only is True
        assert cookie.path == "/app"
        assert cookie.secure is True
        assert cookie.http_only is True
        assert cookie.same_site == "strict"
        assert cookie.expires == 4102444800

    def test_selenium_domain_cookie_and_filtering(self):
        jar = CookieJar(
            [
                _cookie("domain", domain="example.com", host_only=False),
                _cookie("host", domain="example.com", host_only=True),
                _cookie("other", domain="other.com", host_only=True),
                _cookie("secure", domain="sub.example.com", secure=True),
            ]
        )
        entries = jar.to_selenium_cookies("https://sub.example.com/x")
        by_name = {entry["name"]: entry for entry in entries}
        assert set(by_name) == {"domain", "secure"}
        assert by_name["domain"]["domain"] == ".example.com"
        assert by_name["secure"]["domain"] == "sub.example.com"

        http_entries = jar.to_selenium_cookies("http://sub.example.com/x")
        assert {entry["name"] for entry in http_entries} == {"domain"}

    def test_selenium_binds_unscoped_cookie_to_url(self):
        jar = CookieJar([_cookie("legacy")])
        entry = jar.to_selenium_cookies("https://example.com/x")[0]
        assert entry["domain"] == "example.com"
        assert entry["path"] == "/"
        assert entry["secure"] is False

        trailing_dot = jar.to_selenium_cookies("http://example.com./x")[0]
        assert trailing_dot["domain"] == "example.com"

    def test_selenium_skips_expired(self):
        jar = CookieJar([_cookie("old", expires=10)])
        assert jar.to_selenium_cookies("https://example.com/", now=50) == []

    def test_playwright_roundtrip(self):
        jar = CookieJar(
            [
                Cookie(
                    name="sid",
                    value="abc",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    http_only=True,
                    same_site="none",
                    expires=4102444800,
                    host_only=True,
                ),
                Cookie(
                    name="sub",
                    value="1",
                    domain="example.com",
                    path="/x",
                    host_only=False,
                ),
            ]
        )
        entries = jar.to_playwright_cookies("https://example.com/")
        by_name = {entry["name"]: entry for entry in entries}
        sid = by_name["sid"]
        assert "domain" not in sid
        assert sid["url"].startswith("https://example.com/app/")
        assert sid["secure"] is True
        assert sid["httpOnly"] is True
        assert sid["sameSite"] == "None"
        assert sid["expires"] == 4102444800
        sub = by_name["sub"]
        assert sub["domain"] == ".example.com"
        assert sub["path"] == "/x"
        assert "url" not in sub

        restored = CookieJar.from_playwright(entries)
        by_name = {cookie.name: cookie for cookie in restored}
        assert by_name["sid"].domain == "example.com"
        assert by_name["sid"].host_only is True
        assert by_name["sid"].path == "/app"
        assert by_name["sid"].secure is True
        assert by_name["sid"].http_only is True
        assert by_name["sid"].same_site == "none"
        assert by_name["sid"].expires == 4102444800
        assert by_name["sub"].host_only is False

    def test_playwright_from_browser_session_cookie(self):
        restored = CookieJar.from_playwright(
            [
                {
                    "name": "s",
                    "value": "1",
                    "domain": "example.com",
                    "path": "/",
                    "expires": -1,
                    "httpOnly": False,
                    "secure": False,
                    "sameSite": "Lax",
                }
            ]
        )
        cookie = next(iter(restored))
        assert cookie.expires is None
        assert cookie.host_only is True

    def test_playwright_zero_expiry_is_not_session(self):
        jar = CookieJar.from_playwright(
            [
                {
                    "name": "expired",
                    "value": "1",
                    "domain": "example.com",
                    "path": "/",
                    "expires": 0,
                },
                {
                    "name": "session",
                    "value": "2",
                    "domain": "example.com",
                    "path": "/",
                    "expires": -1,
                },
            ]
        )
        by_name = {cookie.name: cookie for cookie in jar}
        assert by_name["expired"].expires == 0
        assert by_name["expired"].is_expired(now=1) is True
        assert by_name["session"].expires is None

    def test_playwright_unscoped_requires_url_and_skips_expired(self):
        jar = CookieJar([_cookie("legacy")])
        with pytest.raises(ValueError):
            jar.to_playwright_cookies()
        entry = jar.to_playwright_cookies("https://example.com/a?b=1")[0]
        assert entry["url"] == "https://example.com/"
        expired = CookieJar([_cookie("old", expires=10)])
        assert expired.to_playwright_cookies("https://example.com/", now=50) == []

    def test_ip_domain_is_exported_host_only(self):
        jar = CookieJar([_cookie("ip", domain="127.0.0.1", host_only=False)])
        selenium = jar.to_selenium_cookies()[0]
        assert selenium["domain"] == "127.0.0.1"

        ipv6 = CookieJar([_cookie("ip6", domain="::1", host_only=False)])
        selenium6 = ipv6.to_selenium_cookies()[0]
        assert selenium6["domain"] == "::1"
        playwright = ipv6.to_playwright_cookies()[0]
        assert "domain" not in playwright
        assert playwright["url"].startswith("http://[::1]/")

    def test_browser_adapters_skip_empty_domains(self):
        assert len(CookieJar.from_selenium([{"name": "a", "value": "1", "domain": ""}])) == 0
        assert len(CookieJar.from_playwright([{"name": "a", "value": "1", "domain": "."}])) == 0
        legacy = CookieJar.from_playwright([{"name": "a", "value": "1"}])
        assert next(iter(legacy)).domain is None

    def test_coerce_accepts_supported_inputs(self):
        assert isinstance(coerce_cookie_jar(None), CookieJar)
        assert coerce_cookie_jar({"a": "1"}).get_dict() == {"a": "1"}
        assert coerce_cookie_jar(CookieJar([_cookie("a")])).get_dict() == {"a": "v"}
        requests_jar = RequestsCookieJar()
        requests_jar.set("b", "2")
        assert coerce_cookie_jar(requests_jar).get_dict() == {"b": "2"}
        assert coerce_cookie_jar([_cookie("c")]).get_dict() == {"c": "v"}
        with pytest.raises(TypeError):
            coerce_cookie_jar(object())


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


def _session_with_adapter(adapter, *, scoped=False):
    if scoped:
        from pyscraper.requests import _PyscraperRequestsSession

        session = _PyscraperRequestsSession()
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
        session = _session_with_adapter(adapter, scoped=True)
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
        session = _session_with_adapter(adapter, scoped=True)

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
        session = _session_with_adapter(adapter, scoped=True)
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
        session = _session_with_adapter(adapter, scoped=True)
        with WebFile("http://example.com/admin/x", cookies=jar, session=session) as wf:
            wf.read()
        header = adapter.calls[0][1]
        assert "admin=v" in header
        assert "root=v" in header
        assert "secure=" not in header

    def test_ipv6_localhost_and_trailing_dot_hosts(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter, scoped=True)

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

    def test_cookie_setter_keeps_external_session_identity(self, mocker):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        close_spy = mocker.MagicMock()
        session.close = close_spy
        wf = WebFile("https://example.com/", session=session)
        wf.cookies = {"a": "1"}
        assert wf.session is session
        close_spy.assert_not_called()

        wf.open()
        session.cookies.set("direct", "1", domain="example.com", path="/")
        wf.request_cookies["live"] = "2"
        assert session.cookies.get("direct") == "1"
        assert session.cookies.get("live") == "2"
        assert wf.cookies["direct"] == "1"
        assert wf.cookies["live"] == "2"

        wf.cookies = {"only": "3"}
        assert wf.session is session
        assert session.cookies.get("only") == "3"
        assert session.cookies.get("direct") is None
        wf.close()
        assert wf.session is None
        close_spy.assert_not_called()

    def test_session_cookies_identity_is_preserved(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        original_jar = session.cookies
        session.cookies.set("old", "1", domain="example.com", path="/")
        with WebFile("https://example.com/", cookies={"a": "2"}, session=session) as wf:
            wf.read()
            assert session.cookies is original_jar
        assert session.cookies is original_jar

    def test_http_only_from_response_is_preserved(self):
        class HttpOnlyAdapter(RecordingAdapter):
            def send(self, request, **kwargs):
                response = super().send(request, **kwargs)
                response.headers["Set-Cookie"] = "srv=yes; Path=/; HttpOnly"
                cookie = create_cookie("srv", "yes", domain="example.com", path="/")
                cookie.domain_specified = False
                self.session.cookies.set_cookie(cookie)
                return response

        adapter = HttpOnlyAdapter()
        session = _session_with_adapter(adapter)
        wf = WebFile("https://example.com/", session=session)
        wf.open()
        wf.close()
        srv = next(c for c in wf.cookie_jar if c.name == "srv")
        assert srv.http_only is True

    def test_http_only_redirect_and_multiple_paths(self):
        from types import SimpleNamespace

        from pyscraper.cookies.http_headers import _mark_cookie_attributes_from_response

        class RawHeaders:
            def __init__(self, values):
                self.values = values

            def getlist(self, name):
                return self.values

        jar = RequestsCookieJar()
        root = create_cookie("s", "final", domain="example.com", path="/")
        root.domain_specified = False
        other_path = create_cookie("s", "final", domain="example.com", path="/open")
        other_path.domain_specified = False
        jar.set_cookie(root)
        jar.set_cookie(other_path)

        history = [
            SimpleNamespace(
                url="https://example.com/start",
                headers={},
                raw=SimpleNamespace(headers=RawHeaders(["s=old; Path=/; HttpOnly"])),
            )
        ]
        final = SimpleNamespace(
            url="https://example.com/final",
            headers={},
            raw=SimpleNamespace(
                headers=RawHeaders(
                    [
                        "s=final; Path=/",
                        's=final; Path="/open"; HttpOnly',
                    ]
                )
            ),
        )
        response = SimpleNamespace(
            history=history, url=final.url, headers=final.headers, raw=final.raw
        )
        _mark_cookie_attributes_from_response(response, jar)

        by_path = {cookie.path: cookie for cookie in jar}
        assert "HttpOnly" not in by_path["/"]._rest
        assert by_path["/open"]._rest.get("HttpOnly") is True

    def test_http_only_host_only_parent_not_marked(self):
        from types import SimpleNamespace

        from pyscraper.cookies.http_headers import _mark_cookie_attributes_from_response

        jar = RequestsCookieJar()
        parent = create_cookie("s", "1", domain="example.com", path="/")
        parent.domain_specified = False
        jar.set_cookie(parent)
        response = SimpleNamespace(
            history=[],
            url="https://sub.example.com/",
            headers={"Set-Cookie": "s=1; Path=/; HttpOnly"},
            raw=None,
        )
        _mark_cookie_attributes_from_response(response, jar)
        assert parent._rest.get("HttpOnly") is not True

    def test_http_only_marking_resolves_wrapped_jar(self):
        from types import SimpleNamespace

        from pyscraper.cookies.http_headers import _mark_cookie_attributes_from_response

        raw_jar = HttpCookieJar()
        cookie = create_cookie("s", "1", domain="example.com", path="/")
        cookie.domain_specified = False
        raw_jar.set_cookie(cookie)
        wrapper = SimpleNamespace(jar=_StructuralJar(raw_jar))
        response = SimpleNamespace(
            history=[],
            url="https://example.com/",
            headers={"Set-Cookie": "s=1; Path=/; HttpOnly"},
            raw=None,
        )

        _mark_cookie_attributes_from_response(response, wrapper)

        assert cookie._rest.get("HttpOnly") is True

    def test_headers_setter_keeps_bound_external_session(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        wf = WebFile("https://example.com/", session=session)
        wf.open()
        wf.headers = {"X-Test": "1"}
        assert wf.session is session
        assert session.headers["X-Test"] == "1"
        wf.headers = {"Y-Test": "2"}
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

    def test_live_view_writes_are_synced_to_open_session(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        wf = WebFile("https://example.com/", session=session)
        wf.open()
        view = wf.request_cookies
        view["live"] = "1"
        assert wf.cookies["live"] == "1"
        wf.close()
        assert wf.cookie_jar.get_dict()["live"] == "1"
        assert session.cookies.get("live") == "1"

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
        assert wf.cookie_jar.get_dict() == {"a": "2"}

    def test_request_cookies_mutation_is_kept_per_instance(self):
        w1 = WebFile("https://example.com/")
        w2 = WebFile("https://example.com/")
        w1.request_cookies["session"] = "abc"
        assert w1.cookies["session"] == "abc"
        assert "session" not in w2.cookies
        w1.request_cookies.update({"other": "1"})
        assert w1.cookies == {"session": "abc", "other": "1"}
        del w1.request_cookies["session"]
        assert "session" not in w1.cookies

    def test_unscoped_dict_cookie_sent_to_any_host(self):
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

        cookie = next(c for c in wf.cookie_jar if c.name == "srv")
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

    def test_unscoped_cookie_overrides_existing_scoped_cookie(self):
        adapter = RecordingAdapter()
        session = _session_with_adapter(adapter)
        session.cookies.set("sid", "old", domain="example.com", path="/")
        wf = WebFile("https://example.com/", cookies={"sid": "new"}, session=session)
        wf.open()
        wf.close()
        header = adapter.calls[0][1]
        assert header == "sid=new"
        assert header.count("sid=") == 1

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

        assert wf.cookie_jar.get_dict()["old"] == "1"
        external_close.assert_not_called()
        owned_close.assert_called_once()

    def test_cookie_jar_getter_and_setter_preserve_attributes(self):
        page = WebPageRequests("https://example.com/")
        jar = CookieJar([_cookie("a", domain="example.com", secure=True)])
        page.cookie_jar = jar
        assert next(iter(page.cookie_jar)).secure is True
        assert page.cookies == {"a": "v"}
        page.cookies = jar
        assert next(iter(page.cookie_jar)).secure is True
        page.cookies = {"b": "2"}
        assert page.cookie_jar.get_dict() == {"b": "2"}
        assert page.cookie_jar.for_url("https://other.com/").get_dict() == {"b": "2"}


class _CurlCookieWrapper(dict):
    """Structural stand-in for curl_cffi's mapping facade over ``.jar``."""

    def __init__(self, jar=None):
        super().__init__()
        self.jar = jar or HttpCookieJar()
        self.mapping_calls = []

    def __getitem__(self, key):
        return self.jar._find_no_duplicates(key).value

    def __iter__(self):
        return iter({cookie.name for cookie in self.jar})

    def __len__(self):
        return len({cookie.name for cookie in self.jar})

    def clear(self):
        self.mapping_calls.append("clear")
        super().clear()

    def update(self, *args, **kwargs):
        self.mapping_calls.append("update")
        return super().update(*args, **kwargs)


class _CurlLikeSession:
    def __init__(self, cookies):
        self.cookies = cookies
        self.headers = {}
        self.closed = False

    def close(self):
        self.closed = True


def _scoped_curl_cookies():
    from pyscraper.cookies.core import cookie_to_http_cookie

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
    raw = HttpCookieJar()
    for cookie in jar:
        raw.set_cookie(cookie_to_http_cookie(cookie))
    return _CurlCookieWrapper(raw), jar


class TestCurlCompatibleSessionCookies:
    def test_open_session_preserves_scoped_attributes_and_container(self):
        wrapper, original = _scoped_curl_cookies()
        raw_jar = wrapper.jar
        session = _CurlLikeSession(wrapper)
        page = WebPageRequests("https://example.com/", session=session)

        page.open_session()

        cookies = list(page.cookie_jar)
        assert {(c.name, c.domain, c.path) for c in cookies} == {
            ("sid", "example.com", "/app"),
            ("sid", "sub.example.com", "/app"),
        }
        host_cookie = next(c for c in cookies if c.domain == "example.com")
        assert host_cookie.value == "host"
        assert host_cookie.secure is True
        assert host_cookie.expires == 4102444800
        assert session.cookies is wrapper
        assert session.cookies.jar is raw_jar
        assert wrapper.mapping_calls == []

        page.close_session()

        assert session.cookies is wrapper
        assert session.cookies.jar is raw_jar
        assert wrapper.mapping_calls == []
        assert {
            (c.name, c.domain, c.path, c.value) for c in CookieJar.from_http_cookiejar(raw_jar)
        } == {
            ("sid", "example.com", "/app", "host"),
            ("sid", "sub.example.com", "/app", "sub"),
        }

    def test_cookie_view_updates_preserve_scoped_curl_cookies(self):
        wrapper, _ = _scoped_curl_cookies()
        raw_jar = wrapper.jar
        session = _CurlLikeSession(wrapper)
        page = WebPageRequests("https://example.com/", session=session)
        page.open_session()

        view = page.request_cookies
        view["sid"] = "updated"
        view["extra"] = "yes"

        assert page.request_cookies == {"sid": "updated", "extra": "yes"}
        stored = {
            (c.name, c.value, c.domain, c.path, c.secure, c.expires)
            for c in CookieJar.from_http_cookiejar(raw_jar)
        }
        assert stored == {
            ("sid", "updated", "example.com", "/app", True, 4102444800),
            ("sid", "updated", "sub.example.com", "/app", False, None),
            ("extra", "yes", None, "/", False, None),
        }
        assert session.cookies is wrapper
        assert session.cookies.jar is raw_jar
        assert wrapper.mapping_calls == []
        page.close_session()

    def test_structural_jar_without_subclass_preserves_attributes(self):
        wrapper, _ = _scoped_curl_cookies()
        wrapper.jar = _StructuralJar(wrapper.jar)
        session = _CurlLikeSession(wrapper)
        page = WebPageRequests("https://example.com/", session=session)

        page.open_session()
        cookies = {(c.name, c.domain, c.path, c.secure) for c in page.cookie_jar}
        page.close_session()

        assert cookies == {
            ("sid", "example.com", "/app", True),
            ("sid", "sub.example.com", "/app", False),
        }
        assert wrapper.mapping_calls == []

    def test_webfile_open_session_preserves_curl_cookie_attributes(self):
        wrapper, _ = _scoped_curl_cookies()
        session = _CurlLikeSession(wrapper)

        wf = WebFile("https://example.com/", session=session)
        wf.open_session()
        cookies = {(c.name, c.domain, c.path, c.secure) for c in wf.cookie_jar}
        wf.close_session()

        assert cookies == {
            ("sid", "example.com", "/app", True),
            ("sid", "sub.example.com", "/app", False),
        }
        assert session.cookies is wrapper
        assert wrapper.mapping_calls == []


class TestSessionCookiePolicy:
    def test_apply_cookie_jar_preserves_requests_attributes_and_identity(self):
        from pyscraper import apply_cookie_jar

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

    def test_requests_cookie_view_updates_preserve_scoped_attributes(self):
        session = requests.Session()
        raw_jar = session.cookies
        page = WebPageRequests(
            "https://example.com/",
            cookies=CookieJar(
                [
                    _cookie("sid", "1", domain="example.com", path="/app", secure=True),
                    _cookie("sid", "2", domain="sub.example.com", path="/app"),
                ]
            ),
            session=session,
        )
        page.open_session()
        view = page.request_cookies
        view["sid"] = "updated"

        stored = {
            (c.name, c.value, c.domain, c.path, c.secure)
            for c in CookieJar.from_http_cookiejar(raw_jar)
        }
        page.close_session()

        assert stored == {
            ("sid", "updated", "example.com", "/app", True),
            ("sid", "updated", "sub.example.com", "/app", False),
        }
        assert session.cookies is raw_jar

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
        from pyscraper import UnsupportedCookieSessionError, apply_cookie_jar

        class Unsupported:
            cookies = None

        with pytest.raises(UnsupportedCookieSessionError):
            apply_cookie_jar(Unsupported(), {"a": "1"})

    def test_read_only_mapping_is_not_replaced_by_apply(self):
        from collections.abc import Mapping

        from pyscraper import UnsupportedCookieSessionError, apply_cookie_jar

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
            apply_cookie_jar(session, {"new": "2"})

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
    cookies = list(wp.cookie_jar)
    wp.close_session()

    assert {(c.name, c.domain, c.path, c.secure, c.expires) for c in cookies} == {
        ("sid", "example.com", "/app", True, 4102444800),
        ("sid", "sub.example.com", "/app", False, None),
    }
    assert session.cookies is not None


def test_legacy_scoped_requests_cookie_jar_import():
    from pyscraper.cookies import ScopedRequestsCookieJar as legacy
    from pyscraper.cookies.requests_adapter import ScopedRequestsCookieJar as current

    assert legacy is current


def test_cookie_package_public_imports():
    from pyscraper import Cookie as TopCookie
    from pyscraper import CookieJar as TopCookieJar
    from pyscraper.cookies import Cookie, CookieJar

    assert Cookie is TopCookie
    assert CookieJar is TopCookieJar


def test_cookie_core_has_no_backend_imports():
    import ast
    from pathlib import Path

    import pyscraper.cookies.core as core

    tree = ast.parse(Path(core.__file__).read_text())
    forbidden = {"requests", "selenium", "playwright", "curl_cffi"}
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])

    assert imported.isdisjoint(forbidden)


@pytest.mark.parametrize(
    "module_name",
    ["pyscraper.http_session", "pyscraper.cookies.http_headers"],
)
def test_generic_http_modules_have_no_backend_imports(module_name):
    import ast
    import importlib
    from pathlib import Path

    module = importlib.import_module(module_name)
    tree = ast.parse(Path(module.__file__).read_text())
    forbidden = {"requests", "selenium", "playwright", "curl_cffi"}
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])

    assert imported.isdisjoint(forbidden)


def test_curl_cffi_backend_does_not_import_requests():
    import ast
    from pathlib import Path

    import pyscraper.webpage_curl_cffi as backend

    tree = ast.parse(Path(backend.__file__).read_text())
    imported_modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported_modules.append(node.module)

    assert not any(
        name == "requests" or name.startswith("pyscraper.requests") for name in imported_modules
    )
