from http.cookiejar import CookieJar as HttpCookieJar
from urllib.request import Request as UrllibRequest

import pytest
import requests
from requests.cookies import MockRequest, RequestsCookieJar, create_cookie

from pyscraper import Cookie, CookieJar
from pyscraper.cookies import (
    coerce_cookie_jar,
)


def _cookie(name, value="v", **kwargs):
    kwargs.setdefault("domain", "example.com")
    return Cookie(name=name, value=value, **kwargs)


def _cookie_header_parts(header):
    return {part.strip() for part in (header or "").split(";") if part.strip()}


class TestCookieConversions:
    def test_requests_roundtrip_preserves_attributes(self):
        source = CookieJar(
            [
                Cookie(
                    name="sid",
                    value="abc",
                    domain="example.com",
                    path="/app",
                    secure=True,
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

        restored = CookieJar.from_http_cookiejar(requests_jar)
        by_name = {cookie.name: cookie for cookie in restored}
        sid = by_name["sid"]
        assert sid.domain == "example.com"
        assert sid.host_only is True
        assert sid.path == "/app"
        assert sid.secure is True
        assert sid.expires == 4102444800
        sub = by_name["sub"]
        assert sub.host_only is False

        raw_sid = next(c for c in requests_jar if c.name == "sid")
        assert raw_sid.domain_specified is False
        assert raw_sid.domain_initial_dot is False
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
        jar = CookieJar.from_http_cookiejar([raw])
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

    def test_http_cookie_expires_zero_stays_expired(self):
        raw = create_cookie("dead", "1", domain=".example.com", expires=0)
        jar = CookieJar.from_http_cookiejar([raw])
        cookie = next(iter(jar))
        assert cookie.expires == 0
        assert cookie.is_expired(now=1) is True
        assert jar.for_url("https://example.com/", now=1).get_dict() == {}

        session_jar = CookieJar.from_http_cookiejar([raw], zero_expiry_is_session=True)
        assert next(iter(session_jar)).expires is None

    def test_from_http_cookiejar_accepts_http_cookiejar(self):
        std = HttpCookieJar()
        response_cookie = create_cookie("a", "1", domain=".example.com")
        std.set_cookie(response_cookie)
        jar = CookieJar.from_http_cookiejar(std)
        cookie = next(iter(jar))
        assert cookie.domain == "example.com"
        assert cookie.host_only is False

    def test_mapping_to_requests_is_host_only(self):
        jar = coerce_cookie_jar({"a": "1"}, url="https://example.com/")
        raw = next(iter(jar.to_requests_jar()))
        assert raw.domain == "example.com"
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
                "expiry": 4102444800,
            }
        ]
        restored = CookieJar.from_selenium(entries)
        cookie = next(iter(restored))
        assert cookie.domain == "example.com"
        assert cookie.host_only is True
        assert cookie.path == "/app"
        assert cookie.secure is True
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

    def test_selenium_keeps_host_only_domain(self):
        jar = CookieJar([_cookie("legacy")])
        entry = jar.to_selenium_cookies("https://example.com/x")[0]
        assert entry["domain"] == "example.com"
        assert entry["path"] == "/"
        assert entry["secure"] is False

        assert jar.to_selenium_cookies("https://sub.example.com/x") == []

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
        assert "httpOnly" not in sid
        assert "sameSite" not in sid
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

    def test_playwright_malformed_expires_is_skipped(self):
        jar = CookieJar.from_playwright(
            [
                {"name": "bad", "value": "1", "domain": "example.com", "expires": "nope"},
                {"name": "nan", "value": "1", "domain": "example.com", "expires": "nan"},
                {"name": "inf", "value": "1", "domain": "example.com", "expires": "inf"},
                {"name": "neginf", "value": "1", "domain": "example.com", "expires": "-inf"},
                {
                    "name": "negfinf",
                    "value": "1",
                    "domain": "example.com",
                    "expires": float("-inf"),
                },
                {"name": "huge", "value": "1", "domain": "example.com", "expires": 10**400},
                {"name": "good", "value": "2", "domain": "example.com", "expires": "100"},
            ]
        )
        by_name = {cookie.name: cookie for cookie in jar}
        assert set(by_name) == {"good"}
        assert by_name["good"].expires == 100

    def test_selenium_malformed_expires_is_skipped(self):
        jar = CookieJar.from_selenium(
            [
                {"name": "bad", "value": "1", "domain": "example.com", "expiry": "nope"},
                {"name": "type", "value": "1", "domain": "example.com", "expiry": {}},
                {"name": "nan", "value": "1", "domain": "example.com", "expiry": "nan"},
                {"name": "inf", "value": "1", "domain": "example.com", "expiry": "inf"},
                {"name": "neginf", "value": "1", "domain": "example.com", "expiry": "-inf"},
                {"name": "huge", "value": "1", "domain": "example.com", "expiry": 10**400},
                {"name": "good", "value": "2", "domain": "example.com", "expiry": 100},
            ]
        )
        by_name = {cookie.name: cookie for cookie in jar}
        assert set(by_name) == {"good"}
        assert by_name["good"].expires == 100

    def test_playwright_host_only_and_expired(self):
        jar = CookieJar([_cookie("legacy")])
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

    def test_browser_conversions_skip_missing_domains(self):
        assert len(CookieJar.from_selenium([{"name": "a", "value": "1", "domain": ""}])) == 0
        assert len(CookieJar.from_playwright([{"name": "a", "value": "1", "domain": "."}])) == 0
        assert len(CookieJar.from_playwright([{"name": "a", "value": "1"}])) == 0

    def test_domainless_http_cookiejar_requires_url_or_binds_to_url(self):
        raw = RequestsCookieJar()
        raw.set("a", "1")
        with pytest.raises(ValueError):
            coerce_cookie_jar(raw)
        jar = coerce_cookie_jar(raw, url="https://example.com/")
        cookie = next(iter(jar))
        assert cookie.domain == "example.com"
        assert cookie.host_only is True

    def test_coerce_accepts_supported_inputs(self):
        assert isinstance(coerce_cookie_jar(None), CookieJar)
        assert len(coerce_cookie_jar({})) == 0
        assert coerce_cookie_jar({"a": "1"}, url="https://example.com/").get_dict() == {"a": "1"}
        assert coerce_cookie_jar(CookieJar([_cookie("a")])).get_dict() == {"a": "v"}
        requests_jar = RequestsCookieJar()
        requests_jar.set("b", "2", domain="example.com", path="/")
        assert coerce_cookie_jar(requests_jar).get_dict() == {"b": "2"}
        assert coerce_cookie_jar([_cookie("c")]).get_dict() == {"c": "v"}
        assert coerce_cookie_jar(_cookie("d")).get_dict() == {"d": "v"}
        with pytest.raises(TypeError):
            coerce_cookie_jar(object())
