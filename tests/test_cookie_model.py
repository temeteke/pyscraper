import time

import pytest
from requests.cookies import RequestsCookieJar, create_cookie

from pyscraper import Cookie, CookieJar
from pyscraper.cookies import CookieJar as PublicCookieJar
from pyscraper.cookies import (
    coerce_cookie_jar,
)
from pyscraper.webpage.requests import WebPage as WebPageRequests


def _cookie(name, value="v", **kwargs):
    kwargs.setdefault("domain", "example.com")
    return Cookie(name=name, value=value, **kwargs)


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

    @pytest.mark.parametrize(
        "expires",
        [float("nan"), float("inf"), float("-inf"), "nan", "inf", 10**400],
    )
    def test_cookie_rejects_invalid_expiry(self, expires):
        with pytest.raises(ValueError, match="Invalid cookie expiry"):
            Cookie("a", "1", domain="example.com", expires=expires)

    def test_mapping_cookie_requires_url_and_is_host_only(self):
        with pytest.raises(ValueError):
            coerce_cookie_jar({"legacy": "1"})
        jar = coerce_cookie_jar({"legacy": "1"}, url="https://example.com/path")
        cookie = next(iter(jar))
        assert cookie.domain == "example.com"
        assert cookie.host_only is True
        assert jar.for_url("https://example.com/").get_dict() == {"legacy": "1"}
        assert jar.for_url("https://sub.example.com/").get_dict() == {}
        assert jar.for_url("http://other.example/path").get_dict() == {}

    def test_replace_same_name_domain_path(self):
        jar = CookieJar([_cookie("a", "old", domain="example.com")])
        jar.add(_cookie("a", "new", domain="example.com"))
        assert len(jar) == 1
        assert jar.get_dict() == {"a": "new"}

    def test_cookies_property_returns_canonical_jar_with_duplicate_scopes(self):
        page = WebPageRequests(
            "https://example.com/",
            cookies=CookieJar(
                [
                    _cookie(
                        "sid",
                        "host",
                        domain="example.com",
                        path="/",
                        secure=True,
                    ),
                    _cookie("sid", "sub", domain="sub.example.com", path="/app"),
                ]
            ),
        )
        jar = page.cookies
        assert isinstance(jar, PublicCookieJar)
        assert {(cookie.name, cookie.domain, cookie.path, cookie.secure) for cookie in jar} == {
            ("sid", "example.com", "/", True),
            ("sid", "sub.example.com", "/app", False),
        }
        assert jar.get_dict() == {"sid": "host"}
        jar.add(_cookie("extra"))
        assert "extra" not in page.cookies.get_dict()

    def test_constructor_mapping_cookie_is_bound_host_only(self):
        page = WebPageRequests("https://example.com/app", cookies={"a": "1"})
        cookie = next(iter(page.cookies))
        assert cookie.domain == "example.com"
        assert cookie.path == "/"
        assert cookie.host_only is True

    def test_host_only_and_domain_cookie_share_storage_key(self):
        jar = CookieJar(
            [
                _cookie("a", "host", domain="example.com", host_only=True),
                _cookie("a", "domain", domain="example.com", host_only=False),
            ]
        )
        assert len(jar) == 1
        cookie = next(iter(jar))
        assert cookie.value == "domain"
        assert cookie.host_only is False

        raw = RequestsCookieJar()
        host = create_cookie("a", "host", domain="example.com", path="/")
        host.domain_specified = False
        domain = create_cookie("a", "domain", domain=".example.com", path="/")
        raw.set_cookie(host)
        raw.set_cookie(domain)
        restored = CookieJar.from_http_cookiejar(raw)
        assert len(restored) == 1
        restored_cookie = next(iter(restored))
        assert restored_cookie.value in {"host", "domain"}

        restored = CookieJar.from_http_cookiejar([host, domain])
        restored_cookie = next(iter(restored))
        assert restored_cookie.value == "domain"
        assert restored_cookie.host_only is False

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


def test_cookie_package_public_imports():
    from pyscraper import Cookie as TopCookie
    from pyscraper import CookieJar as TopCookieJar
    from pyscraper.cookies import Cookie, CookieJar

    assert Cookie is TopCookie
    assert CookieJar is TopCookieJar


def test_cookie_package_modules_are_documented():
    from pathlib import Path

    import pyscraper.cookies

    architecture = Path("docs/development/architecture.md").read_text()
    package_dir = Path(pyscraper.cookies.__file__).parent
    for module in package_dir.glob("*.py"):
        assert module.name in architecture
