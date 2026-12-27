import time
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pyscraper import Cookie, CookieJar, WebPageBrowserError

if find_spec("m3u8") is not None and find_spec("ffmpy") is not None:
    from pyscraper import HlsFile
else:
    HlsFile = None
from pyscraper.cookies import coerce_cookie_jar
from pyscraper.webpage.selenium.chrome import WebPage as WebPageSeleniumChrome


def _cookie(name, value="v", **kwargs):
    kwargs.setdefault("domain", "example.com")
    return Cookie(name=name, value=value, **kwargs)


class TestSeleniumCookies:
    def test_go_with_existing_cookies_navigates_once(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome(
            "https://example.com/",
            cookies=CookieJar([_cookie("sid", "1", domain="example.com")]),
        )
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.get_cookies.return_value = [
            {
                "name": "sid",
                "value": "1",
                "domain": "example.com",
                "path": "/",
                "secure": False,
            }
        ]
        driver.get.reset_mock()
        driver.add_cookie.reset_mock()
        page.go("https://example.com/next")
        assert driver.get.call_count == 1
        driver.add_cookie.assert_not_called()

    def test_go_with_path_mismatched_cookie_navigates_once(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome(
            "https://example.com/",
            cookies=CookieJar([_cookie("admin", "1", domain="example.com", path="/admin")]),
        )
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.get.reset_mock()
        driver.add_cookie.reset_mock()
        page.go("https://example.com/next")
        assert driver.get.call_count == 1
        added = [call.args[0] for call in driver.add_cookie.call_args_list]
        assert any(cookie["name"] == "admin" for cookie in added)

    def test_go_with_new_applicable_cookie_navigates_twice(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome(
            "https://example.com/",
            cookies=CookieJar([_cookie("sid", "1", domain="example.com")]),
        )
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.get.reset_mock()
        page.go("https://example.com/next")
        assert driver.get.call_count == 2

    def test_about_blank_does_not_harvest_or_inject_cookies(self, mocker):
        driver = MagicMock()
        driver.current_url = "about:blank"
        driver.get_cookies.return_value = []
        jar = CookieJar([_cookie("keep", domain="example.com")])
        page = WebPageSeleniumChrome("https://example.com/", cookies=jar)
        page.driver = driver
        assert page._current_url_for_cookies() == "about:blank"
        assert page.cookies.get_dict() == {"keep": "v"}
        assert page._apply_driver_cookies_for_url("about:blank") is False
        driver.add_cookie.assert_not_called()

    def test_mapping_cookie_rejects_non_http_default_url(self):
        with pytest.raises(ValueError, match=r"HTTP\(S\) URL"):
            WebPageSeleniumChrome(cookies={"a": "1"})

    def test_failed_add_cookie_leaves_jar_unchanged(self, mocker):
        import selenium.common.exceptions

        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/")
        page.driver = driver
        page._cookie_jar.add(Cookie(name="legacy", value="1", domain="example.com"))
        driver.add_cookie.side_effect = selenium.common.exceptions.WebDriverException("no")
        with pytest.raises(selenium.common.exceptions.WebDriverException):
            page._apply_driver_cookies_for_url("https://example.com/")
        assert page._cookie_jar.get_dict() == {"legacy": "1"}

    @pytest.mark.parametrize("method", ["forward", "back"])
    def test_history_navigation_reloads_after_adding_cookie(self, mocker, method):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome(
            "https://example.com/",
            cookies=CookieJar([_cookie("sid", "1", domain="other.example")]),
        )
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.current_url = "https://other.example/"
        driver.add_cookie.reset_mock()
        driver.refresh.reset_mock()

        getattr(page, method)()

        driver.add_cookie.assert_called_once()
        driver.refresh.assert_called_once_with()

    def test_navigation_does_not_overwrite_browser_updated_cookie(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome(
            "https://example.com/",
            cookies=CookieJar([_cookie("sid", "old", domain="example.com")]),
        )
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.get_cookies.return_value = [
            {
                "name": "sid",
                "value": "new",
                "domain": "example.com",
                "path": "/",
                "secure": False,
            }
        ]
        driver.add_cookie.reset_mock()
        page.refresh()
        driver.add_cookie.assert_not_called()
        driver.refresh.assert_called_once()

    def test_mapping_cookie_is_bound_to_initial_host(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://a.example/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://a.example/", cookies={"legacy": "1"})
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()

        driver.current_url = "https://b.example/"
        driver.add_cookie.reset_mock()
        page.go("https://b.example/")
        added = [call.args[0] for call in driver.add_cookie.call_args_list]
        assert all(cookie["domain"] != "b.example" for cookie in added)

        driver.current_url = "https://a.example/"
        driver.get_cookies.return_value = [
            {
                "name": "legacy",
                "value": "2",
                "domain": "a.example",
                "path": "/",
                "secure": False,
            }
        ]
        page.close()
        cookies = [c for c in page.cookies if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain == "a.example"
        assert cookies[0].value == "2"

    def test_view_change_keeps_harvested_browser_cookies(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/")
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.get_cookies.return_value = [
            {
                "name": "server",
                "value": "yes",
                "domain": "example.com",
                "path": "/",
                "secure": False,
            }
        ]
        cookies = page.cookies
        assert cookies.get_dict() == {"server": "yes"}

    def test_scoped_cookie_with_other_path_is_tracked(self, mocker):
        jar = CookieJar([_cookie("legacy", path="/admin")])
        driver = MagicMock()
        driver.current_url = "https://example.com/admin"
        driver.get_cookies.return_value = [
            {
                "name": "legacy",
                "value": "2",
                "domain": "example.com",
                "path": "/admin",
                "secure": False,
            }
        ]
        page = WebPageSeleniumChrome("https://example.com/admin", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        cookies = [c for c in page.cookies if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain == "example.com"
        assert cookies[0].path == "/admin"
        assert cookies[0].value == "2"

    def test_scoped_cookie_for_other_path_is_preserved(self, mocker):
        jar = CookieJar([_cookie("legacy", path="/admin")])
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        cookies = [c for c in page.cookies if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain == "example.com"
        assert cookies[0].value == "v"

    def test_scoped_cookie_same_path_attribute_change(self, mocker):
        jar = CookieJar([_cookie("legacy")])
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = [
            {
                "name": "legacy",
                "value": "2",
                "domain": "example.com",
                "path": "/",
                "secure": False,
                "httpOnly": True,
            }
        ]
        page = WebPageSeleniumChrome("https://example.com/", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        cookies = [c for c in page.cookies if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain == "example.com"
        assert cookies[0].http_only is True
        assert cookies[0].value == "2"

    def test_open_reflects_scoped_cookie_attributes(self, mocker):
        jar = CookieJar(
            [
                Cookie(
                    name="sid",
                    value="abc",
                    domain="example.com",
                    path="/app",
                    secure=True,
                    http_only=True,
                    same_site="lax",
                    expires=time.time() + 3600,
                ),
                _cookie("domain", domain="example.com", host_only=False),
                _cookie("other", domain="other.com"),
            ]
        )
        driver = MagicMock()
        driver.current_url = "https://example.com/start"
        driver.get_cookies.return_value = []

        page = WebPageSeleniumChrome("https://example.com/start", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()

        added = {call.args[0]["name"]: call.args[0] for call in driver.add_cookie.call_args_list}
        assert set(added) == {"sid", "domain"}
        sid = added["sid"]
        assert sid["domain"] == "example.com"
        assert sid["path"] == "/app"
        assert sid["secure"] is True
        assert sid["httpOnly"] is True
        assert sid["sameSite"] == "Lax"
        assert sid["expiry"] > time.time()
        assert added["domain"]["domain"] == ".example.com"
        assert driver.get.call_count == 2
        page.close()

    def test_harvests_browser_cookies_before_close(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = [
            {
                "name": "server",
                "value": "yes",
                "domain": ".example.com",
                "path": "/app",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
                "expiry": int(time.time()) + 3600,
            },
            {
                "name": "legacy",
                "value": "2",
                "domain": "example.com",
                "path": "/",
                "secure": False,
            },
        ]
        page = WebPageSeleniumChrome("https://example.com/", cookies={"legacy": "1"})
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()

        jar = page.cookies
        server = next(c for c in jar if c.name == "server")
        assert server.domain == "example.com"
        assert server.host_only is False
        assert server.path == "/app"
        assert server.secure is True
        assert server.http_only is True
        assert server.same_site == "strict"
        legacy = next(c for c in jar if c.name == "legacy")
        assert legacy.domain == "example.com"
        assert legacy.value == "2"
        assert len([c for c in jar if c.name == "legacy"]) == 1

    def test_harvest_preserves_path_secure_and_other_host_cookies(self, mocker):
        jar = CookieJar(
            [
                _cookie("root", domain="example.com"),
                _cookie("admin", domain="example.com", path="/admin"),
                _cookie("secure", domain="example.com", secure=True),
                _cookie("other", domain="other.com"),
                _cookie("legacy"),
            ]
        )
        driver = MagicMock()
        driver.current_url = "http://example.com/"
        driver.get_cookies.return_value = []

        page = WebPageSeleniumChrome("http://example.com/", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()

        assert set(page.cookies.get_dict()) == {"admin", "secure", "other"}

    def test_mapping_cookie_deletion_and_attribute_change(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/", cookies={"legacy": "1"})
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        assert "legacy" not in page.cookies.get_dict()

        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = [
            {
                "name": "legacy",
                "value": "2",
                "domain": "example.com",
                "path": "/app",
                "secure": False,
            }
        ]
        page = WebPageSeleniumChrome("https://example.com/", cookies={"legacy": "1"})
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        cookies = [c for c in page.cookies if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain == "example.com"
        assert cookies[0].path == "/app"
        assert cookies[0].value == "2"

    def test_open_failure_does_not_harvest_partial_driver(self, mocker):
        import selenium.common.exceptions

        jar = CookieJar([_cookie("keep", domain="example.com")])
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.add_cookie.side_effect = selenium.common.exceptions.WebDriverException("no")
        driver.get_cookies.return_value = []

        page = WebPageSeleniumChrome("https://example.com/", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        with pytest.raises(WebPageBrowserError):
            page.open()
        assert page.cookies.get_dict() == {"keep": "v"}
        driver.quit.assert_called_once()

    def test_deleted_cookie_is_removed_but_other_hosts_are_kept(self, mocker):
        jar = CookieJar(
            [
                _cookie("current", domain="example.com", secure=True),
                _cookie("other", domain="other.com"),
            ]
        )
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []

        page = WebPageSeleniumChrome("https://example.com/", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()

        assert page.cookies.get_dict() == {"other": "v"}


class _FakeWebFile:
    def __init__(self, cookies=None):
        self._cookie_jar = coerce_cookie_jar(cookies)

    @property
    def cookies(self):
        return self._cookie_jar.copy()

    def _replace_cookie_jar(self, value):
        self._cookie_jar = coerce_cookie_jar(value)

    def __enter__(self):
        self._cookie_jar.add(Cookie(name="server", value="yes", domain="origin.example", path="/"))
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


@pytest.mark.skipif(HlsFile is None, reason="hls extra not installed")
class TestHlsCookies:
    def test_child_web_file_receives_cookie_jar_attributes(self, tmp_path):
        jar = CookieJar(
            [
                _cookie("sid", domain="origin.example", path="/hls", secure=True),
                _cookie("other", domain="cdn.example"),
            ]
        )
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=jar)
        hls.__dict__["_uri_to_local_name"] = {"https://origin.example/seg.ts": "seg.ts"}
        child = hls._make_resource_file("https://origin.example/seg.ts", tmp_path)

        by_name = {cookie.name: cookie for cookie in child.cookies}
        assert by_name["sid"].domain == "origin.example"
        assert by_name["sid"].path == "/hls"
        assert by_name["sid"].secure is True
        assert by_name["other"].domain == "cdn.example"
        child_jar = child.cookies
        child_jar.add(Cookie("extra", "1", domain="origin.example"))
        assert "extra" not in child.cookies.get_dict()
        assert "extra" not in hls.cookies.get_dict()

    def test_resource_cookies_propagate_between_requests(self):
        hls = HlsFile("https://origin.example/playlist.m3u8")
        fake = _FakeWebFile()
        with hls._open_resource(fake) as opened:
            assert opened.cookies.get_dict()["server"] == "yes"
        server = next(c for c in hls.cookies if c.name == "server")
        assert server.domain == "origin.example"

    def test_unbound_external_session_does_not_mark_resource_open(self):
        class UnboundFake(_FakeWebFile):
            session = object()

        fake = UnboundFake(cookies=[_cookie("stale")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("parent")])
        with hls._open_resource(fake):
            pass
        assert set(hls.cookies.get_dict()) == {"parent", "server"}

    def test_open_child_jar_is_merged_not_overwritten(self):
        class OpenFake(_FakeWebFile):
            response = object()

        fake = OpenFake(cookies=[_cookie("child")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("parent")])
        with hls._open_resource(fake):
            pass
        assert set(hls.cookies.get_dict()) == {"parent", "child", "server"}

    def test_deleted_resource_cookie_is_removed(self):
        class DeletingFake(_FakeWebFile):
            def __enter__(self):
                self._cookie_jar = CookieJar()
                return self

        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("old")])
        with hls._open_resource(DeletingFake()):
            pass
        assert hls.cookies.get_dict() == {}

    def test_closed_borrowed_session_resource_is_not_treated_as_open(self):
        class ClosedBorrowedFake(_FakeWebFile):
            def __init__(self, cookies=None):
                super().__init__(cookies)
                self.session = object()
                self._cookie_session = self.session
                self.response = None

            def __enter__(self):
                self._cookie_jar = CookieJar()
                return self

        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("old")])
        with hls._open_resource(ClosedBorrowedFake()):
            pass
        assert hls.cookies.get_dict() == {}

    def test_playlist_response_cookies_are_retained(self, mocker):
        content = b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nseg.ts\n#EXT-X-ENDLIST\n"

        class PlaylistFake(_FakeWebFile):
            def __init__(self, url, session=None, headers=None, cookies=None, **kwargs):
                super().__init__(cookies)
                self.url = url
                self.response = SimpleNamespace(url=url)

            def read(self, size=None):
                return content

        mocker.patch("pyscraper.hlsfile.core.WebFile", PlaylistFake)
        jar = CookieJar([_cookie("initial", domain="origin.example")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=jar)
        assert hls.m3u8_obj is not None

        by_name = {cookie.name: cookie for cookie in hls.cookies}
        assert set(by_name) >= {"initial", "server"}
        assert by_name["initial"].domain == "origin.example"
        assert by_name["server"].domain == "origin.example"
