import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pyscraper import Cookie, CookieJar, HlsFile, WebPageBrowserError
from pyscraper.cookies import coerce_cookie_jar
from pyscraper.webpage_selenium import WebPageSeleniumChrome


def _cookie(name, value="v", **kwargs):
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

    def test_failed_add_cookie_does_not_register_unscoped(self, mocker):
        import selenium.common.exceptions

        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/")
        page.driver = driver
        page._cookie_jar.add(Cookie(name="legacy", value="1"))
        driver.add_cookie.side_effect = selenium.common.exceptions.WebDriverException("no")
        with pytest.raises(selenium.common.exceptions.WebDriverException):
            page._apply_driver_cookies_for_url("https://example.com/")
        assert page._selenium_bound_unscoped == []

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

    def test_sync_replaces_same_name_cookie_with_changed_path(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome(
            "https://example.com/",
            cookies=CookieJar([_cookie("sid", "1", domain="example.com", path="/old")]),
        )
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        driver.get_cookies.return_value = [
            {
                "name": "sid",
                "value": "1",
                "domain": "example.com",
                "path": "/old",
                "secure": False,
            }
        ]
        driver.delete_cookie.reset_mock()
        driver.add_cookie.reset_mock()
        page.cookie_jar = CookieJar([_cookie("sid", "2", domain="example.com", path="/new")])
        driver.delete_cookie.assert_called_once_with("sid")
        added = [call.args[0] for call in driver.add_cookie.call_args_list]
        assert any(cookie["path"] == "/new" and cookie["value"] == "2" for cookie in added)

    def test_unscoped_tracking_across_hosts(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://a.example/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://a.example/", cookies={"legacy": "1"})
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()

        driver.current_url = "https://b.example/"
        page.go("https://b.example/")
        assert {c.domain for c in page._selenium_bound_unscoped} == {"a.example", "b.example"}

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
        cookies = [c for c in page.cookie_jar if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain is None
        assert cookies[0].value == "2"

    def test_view_change_keeps_harvested_browser_cookies(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/")
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        view = page.cookies
        driver.get_cookies.return_value = [
            {
                "name": "server",
                "value": "yes",
                "domain": "example.com",
                "path": "/",
                "secure": False,
            }
        ]
        driver.add_cookie.reset_mock()
        view["extra"] = "2"
        added = {call.args[0]["name"] for call in driver.add_cookie.call_args_list}
        assert {"server", "extra"} <= added
        assert page._cookie_jar.get_dict() == {"server": "yes", "extra": "2"}

    def test_request_cookies_setter_and_view_apply_while_open(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/")
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()

        driver.add_cookie.reset_mock()
        page.request_cookies = {"new": "1"}
        added = [call.args[0]["name"] for call in driver.add_cookie.call_args_list]
        assert "new" in added

        driver.add_cookie.reset_mock()
        page.cookies["extra"] = "2"
        added = [call.args[0]["name"] for call in driver.add_cookie.call_args_list]
        assert "extra" in added

    def test_unscoped_cookie_with_other_path_is_tracked(self, mocker):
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
        cookies = [c for c in page.cookie_jar if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain is None
        assert cookies[0].path == "/admin"
        assert cookies[0].value == "2"

    def test_unscoped_cookie_for_other_path_is_preserved(self, mocker):
        jar = CookieJar([_cookie("legacy", path="/admin")])
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/", cookies=jar)
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        cookies = [c for c in page.cookie_jar if c.name == "legacy"]
        assert len(cookies) == 1
        assert cookies[0].domain is None
        assert cookies[0].value == "v"

    def test_unscoped_cookie_same_path_attribute_change_becomes_scoped(self, mocker):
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
        cookies = [c for c in page.cookie_jar if c.name == "legacy"]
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

        jar = page.cookie_jar
        server = next(c for c in jar if c.name == "server")
        assert server.domain == "example.com"
        assert server.host_only is False
        assert server.path == "/app"
        assert server.secure is True
        assert server.http_only is True
        assert server.same_site == "strict"
        legacy = next(c for c in jar if c.name == "legacy")
        assert legacy.domain is None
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

        assert set(page.cookie_jar.get_dict()) == {"admin", "secure", "other"}

    def test_unscoped_cookie_deletion_and_attribute_change(self, mocker):
        driver = MagicMock()
        driver.current_url = "https://example.com/"
        driver.get_cookies.return_value = []
        page = WebPageSeleniumChrome("https://example.com/", cookies={"legacy": "1"})
        mocker.patch.object(page, "_create_driver", return_value=driver)
        page.open()
        page.close()
        assert "legacy" not in page.cookie_jar.get_dict()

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
        cookies = [c for c in page.cookie_jar if c.name == "legacy"]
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
        assert page.cookie_jar.get_dict() == {"keep": "v"}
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

        assert page.cookie_jar.get_dict() == {"other": "v"}


class _FakeWebFile:
    def __init__(self, cookies=None):
        self._cookie_jar = coerce_cookie_jar(cookies)

    @property
    def cookie_jar(self):
        return self._cookie_jar.copy()

    @cookie_jar.setter
    def cookie_jar(self, value):
        self._cookie_jar = coerce_cookie_jar(value)

    def __enter__(self):
        self._cookie_jar.add(Cookie(name="server", value="yes", domain="origin.example", path="/"))
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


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

        by_name = {cookie.name: cookie for cookie in child.cookie_jar}
        assert by_name["sid"].domain == "origin.example"
        assert by_name["sid"].path == "/hls"
        assert by_name["sid"].secure is True
        assert by_name["other"].domain == "cdn.example"
        child.cookies["extra"] = "1"
        assert "extra" not in hls.cookie_jar.get_dict()

    def test_resource_cookies_propagate_between_requests(self):
        hls = HlsFile("https://origin.example/playlist.m3u8")
        fake = _FakeWebFile()
        with hls._open_resource(fake) as opened:
            assert opened.cookie_jar.get_dict()["server"] == "yes"
        server = next(c for c in hls.cookie_jar if c.name == "server")
        assert server.domain == "origin.example"

    def test_unbound_external_session_does_not_mark_resource_open(self):
        class UnboundFake(_FakeWebFile):
            session = object()

        fake = UnboundFake(cookies=[_cookie("stale")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("parent")])
        with hls._open_resource(fake):
            pass
        assert set(hls.cookie_jar.get_dict()) == {"parent", "server"}

    def test_open_child_jar_is_merged_not_overwritten(self):
        class OpenFake(_FakeWebFile):
            response = object()

        fake = OpenFake(cookies=[_cookie("child")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("parent")])
        with hls._open_resource(fake):
            pass
        assert set(hls.cookie_jar.get_dict()) == {"parent", "child", "server"}

    def test_deleted_resource_cookie_is_removed(self):
        class DeletingFake(_FakeWebFile):
            def __enter__(self):
                self._cookie_jar = CookieJar()
                return self

        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("old")])
        with hls._open_resource(DeletingFake()):
            pass
        assert hls.cookie_jar.get_dict() == {}

    def test_playlist_response_cookies_are_retained(self, mocker):
        content = b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nseg.ts\n#EXT-X-ENDLIST\n"

        class PlaylistFake(_FakeWebFile):
            def __init__(self, url, session=None, headers=None, cookies=None, **kwargs):
                super().__init__(cookies)
                self.url = url
                self.response = SimpleNamespace(url=url)

            def read(self, size=None):
                return content

        mocker.patch("pyscraper.hlsfile.WebFile", PlaylistFake)
        jar = CookieJar([_cookie("initial", domain="origin.example")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=jar)
        assert hls.m3u8_obj is not None

        by_name = {cookie.name: cookie for cookie in hls.cookie_jar}
        assert set(by_name) >= {"initial", "server"}
        assert by_name["initial"].domain == "origin.example"
        assert by_name["server"].domain == "origin.example"
