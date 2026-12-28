import contextlib
import json
import logging
import os
import time
from unittest.mock import MagicMock, PropertyMock, patch

import pytest
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webelement import WebElement
from webpage_helpers import (
    MixinTestWebPage,
    MixinTestWebPageOpenClose,
    MixinTestWebPageSelenium,
)

from pyscraper import Cookie, CookieJar
from pyscraper.webpage import (
    WebPageBrowserError,
    WebPageError,
    WebPageNoSuchElementError,
    WebPageTimeoutError,
)
from pyscraper.webpage.selenium.base import SeleniumWebPage as WebPageSelenium
from pyscraper.webpage.selenium.base import SeleniumWebPageElement
from pyscraper.webpage.selenium.chrome import WebPage as WebPageSeleniumChrome
from pyscraper.webpage.selenium.firefox import WebPage as WebPageSeleniumFirefox


def test_selenium_public_names():
    from pyscraper.webpage.selenium import chrome, firefox

    for module in (firefox, chrome):
        assert module.WebPage.__name__ == "WebPage"


def test_selenium_variant_submodules_and_documentation():
    from pathlib import Path

    from pyscraper.webpage import selenium as webpage_selenium
    from pyscraper.webpage.selenium import base, chrome, firefox

    assert issubclass(chrome.WebPage, base.SeleniumWebPage)
    assert issubclass(firefox.WebPage, base.SeleniumWebPage)
    assert chrome.WebPage.__name__ == firefox.WebPage.__name__ == "WebPage"
    assert base.SeleniumWebPage.__module__ == "pyscraper.webpage.selenium.base"
    assert chrome.WebPage.__module__ == "pyscraper.webpage.selenium.chrome"
    assert firefox.WebPage.__module__ == "pyscraper.webpage.selenium.firefox"

    architecture = Path("docs/development/architecture.md").read_text()
    spec = Path("docs/spec/webpages.md").read_text()
    tree = architecture.split("    selenium/\n", 1)[1].split("    playwright/\n", 1)[0]
    for module in Path(webpage_selenium.__file__).parent.glob("*.py"):
        assert module.name in tree
    assert "pyscraper.webpage.selenium.firefox.WebPage" in spec
    assert "pyscraper.webpage.selenium.chrome.WebPage" in spec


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


@pytest.fixture
def url():
    return "https://temeteke.github.io/pyscraper/tests/testdata/test.html"


@pytest.mark.integration
class TestWebPageSeleniumFirefox(
    MixinTestWebPage, MixinTestWebPageOpenClose, MixinTestWebPageSelenium
):
    """Integration tests using Firefox browser automation."""

    @pytest.fixture
    def web_page_class(self):
        return WebPageSeleniumFirefox

    @pytest.fixture
    def web_page_instance(self, web_page_class, url):
        with web_page_class(url) as wp:
            yield wp

    def test_language(self):
        with WebPageSeleniumFirefox("https://httpbin.org/headers", language="ja") as wp:
            assert wp.execute_script("return window.navigator.languages") == ["ja"]


@pytest.mark.integration
class TestWebPageSeleniumChrome(
    MixinTestWebPage, MixinTestWebPageOpenClose, MixinTestWebPageSelenium
):
    """Integration tests using Chrome browser automation."""

    @pytest.fixture
    def web_page_class(self):
        return WebPageSeleniumChrome

    @pytest.fixture
    def web_page_instance(self, web_page_class, url):
        with web_page_class(url) as wp:
            yield wp


@pytest.fixture
def selenium_env(monkeypatch):
    """Isolate browser and proxy settings, including changes made by the library."""
    keys = (
        "SELENIUM_FIREFOX_URL",
        "SELENIUM_CHROME_URL",
        "SELENIUM_FIREFOX_PROFILE",
        "SELENIUM_CHROME_PROFILE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
    )

    @contextlib.contextmanager
    def configure(env_vars=None):
        with monkeypatch.context() as env:
            for key in keys:
                # Track absent keys too: the library can add them directly.
                env.setenv(key, "")
                env.delenv(key)
            for key, value in (env_vars or {}).items():
                env.setenv(key, value)
            yield

    return configure


@pytest.fixture
def selenium_driver(selenium_env):
    def create(page_class, env_vars=None, **kwargs):
        with selenium_env(env_vars):
            return page_class("http://example.com", **kwargs)._create_driver()

    return create


@pytest.mark.parametrize("original", [None, "original-host"])
def test_selenium_env_restores_library_changes(monkeypatch, selenium_env, original):
    for key in ("no_proxy", "NO_PROXY"):
        if original is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, original)
    with pytest.raises(RuntimeError), selenium_env():
        for key in ("no_proxy", "NO_PROXY"):
            os.environ[key] = "firefox:4444"
        raise RuntimeError("session failed")
    for key in ("no_proxy", "NO_PROXY"):
        assert os.environ.get(key) == original


class TestConfigureNoProxyForRemote:
    """Remote sessions bypass proxies without losing existing exclusions."""

    @pytest.mark.parametrize(
        ("page_class", "remote_env", "remote_url", "host"),
        [
            (
                WebPageSeleniumFirefox,
                "SELENIUM_FIREFOX_URL",
                "http://firefox:4444/wd/hub",
                "firefox:4444",
            ),
            (
                WebPageSeleniumChrome,
                "SELENIUM_CHROME_URL",
                "http://chrome:9515/wd/hub",
                "chrome:9515",
            ),
        ],
        ids=["firefox", "chrome"],
    )
    @pytest.mark.parametrize(
        ("env_vars", "expected_lower", "expected_upper"),
        [
            (
                {"no_proxy": "localhost,127.0.0.1", "NO_PROXY": "localhost,127.0.0.1"},
                "localhost,127.0.0.1,{host}",
                "localhost,127.0.0.1,{host}",
            ),
            (
                {"NO_PROXY": "localhost,127.0.0.1"},
                "localhost,127.0.0.1,{host}",
                "localhost,127.0.0.1,{host}",
            ),
            ({}, "{host}", "{host}"),
            ({"no_proxy": "{host}", "NO_PROXY": "{host}"}, "{host}", "{host}"),
            (
                {"no_proxy": "my{host}", "NO_PROXY": "my{host}"},
                "my{host},{host}",
                "my{host},{host}",
            ),
        ],
        ids=["both-cases", "uppercase-only", "unset", "duplicate", "partial-hostname"],
    )
    def test_remote_host_added(
        self,
        selenium_env,
        page_class,
        remote_env,
        remote_url,
        host,
        env_vars,
        expected_lower,
        expected_upper,
    ):
        env_vars = {key: value.format(host=host) for key, value in env_vars.items()}
        env_vars[remote_env] = remote_url
        with selenium_env(env_vars):
            with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
                with page_class("http://example.com"):
                    pass
            mock_remote.assert_called_once()
            assert os.environ["no_proxy"] == expected_lower.format(host=host)
            assert os.environ["NO_PROXY"] == expected_upper.format(host=host)

    @pytest.mark.parametrize(
        ("env_vars", "expected_proxy", "expected_no_proxy"),
        [
            (
                {
                    "http_proxy": "http://lower-proxy:80",
                    "https_proxy": "http://lower-proxy:80",
                    "no_proxy": "localhost,.local",
                },
                "lower-proxy:80",
                ["localhost", ".local"],
            ),
            (
                {
                    "http_proxy": "http://lower-proxy:80",
                    "https_proxy": "http://lower-proxy:80",
                    "no_proxy": "localhost,.local",
                    "HTTP_PROXY": "http://UPPER-proxy:80",
                    "HTTPS_PROXY": "http://UPPER-proxy:80",
                    "NO_PROXY": "192.168.1.0/24",
                },
                "lower-proxy:80",
                ["localhost", ".local"],
            ),
            (
                {
                    "HTTP_PROXY": "http://upper-proxy:80",
                    "HTTPS_PROXY": "http://upper-proxy:80",
                    "NO_PROXY": "192.168.1.0/24",
                },
                "upper-proxy:80",
                ["192.168.1.0/24"],
            ),
            (
                {
                    "http_proxy": "plain-proxy:3128",
                    "https_proxy": "plain-proxy:3128",
                    "no_proxy": "localhost",
                },
                "plain-proxy:3128",
                ["localhost"],
            ),
            # NO_PROXY without a proxy server must not select a manual proxy.
            ({"NO_PROXY": "localhost"}, "", ""),
        ],
        ids=[
            "lowercase-only",
            "lowercase-priority",
            "uppercase-only",
            "no-scheme",
            "no-proxy-without-server",
        ],
    )
    def test_firefox_proxy(self, selenium_env, env_vars, expected_proxy, expected_no_proxy):
        env_vars = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub", **env_vars}
        with selenium_env(env_vars):
            with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
                with WebPageSeleniumFirefox("http://example.com"):
                    pass
            mock_remote.assert_called_once()
            options = mock_remote.call_args.kwargs["options"]
            assert options.proxy.httpProxy == expected_proxy
            assert options.proxy.sslProxy == expected_proxy
            assert options.proxy.noProxy == expected_no_proxy
            assert "firefox:4444" in os.environ["no_proxy"].split(",")
            assert "firefox:4444" in os.environ["NO_PROXY"].split(",")


class TestWebPageSeleniumCapabilitiesAndProfile:
    """Unit tests for WebPageSeleniumFirefox/WebPageSeleniumChrome capabilities and profile arguments."""

    def test_base_class_is_abstract(self):
        with pytest.raises(TypeError):
            WebPageSelenium()

    def test_dump_with_file_stem(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock

        monkeypatch.chdir(tmp_path)
        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        driver.execute_script.side_effect = lambda script: (
            "<html></html>" if "outerHTML" in script else 0
        )
        page.driver = driver
        files = page.dump(file_stem="sel_dump")
        assert [f.name for f in files] == ["sel_dump.html"]
        assert files[0].exists()

    def test_element_scroll_passes_parameters_as_arguments(self, mocker):
        element = mocker.Mock()
        wrapped = SeleniumWebPageElement(element)
        block = "center'); window.evil = 1; //"
        wrapped.scroll(block=block, inline="end")
        element.parent.execute_script.assert_called_once_with(
            "arguments[0].scrollIntoView({block: arguments[1], inline: arguments[2]});",
            element,
            block,
            "end",
        )

    def test_iter_scroll_positions_handles_missing_height(self):
        from pyscraper.webpage.helpers import iter_scroll_positions

        assert list(iter_scroll_positions(None, 768)) == []

    def test_open_twice_closes_previous_driver(self, mocker):
        page = WebPageSeleniumFirefox("https://example.com/")
        first = mocker.Mock()
        second = mocker.Mock()
        page._create_driver = mocker.Mock(side_effect=[first, second])
        page.open()
        page.open()
        first.quit.assert_called_once()
        assert page.driver is second
        page.close()

    def test_open_closing_previous_driver_error_translates(self, mocker):
        from selenium.common.exceptions import WebDriverException

        page = WebPageSeleniumFirefox("https://example.com/")
        old = mocker.Mock()
        old.quit.side_effect = WebDriverException("close failed")
        page.driver = old
        page._create_driver = mocker.Mock()
        with pytest.raises(WebPageBrowserError) as exc:
            page.open()
        assert isinstance(exc.value.__cause__, WebDriverException)
        assert page.driver is None
        page._create_driver.assert_not_called()

    def test_html_uses_current_document_outer_html(self):
        from unittest.mock import MagicMock

        from pyscraper.webpage.selenium.base import _HTML_SERIALIZE_SCRIPT

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        driver.execute_script.return_value = "<!DOCTYPE html><html><body>frame</body></html>"
        page.driver = driver
        assert page.html == "<!DOCTYPE html><html><body>frame</body></html>"
        driver.execute_script.assert_called_once_with(_HTML_SERIALIZE_SCRIPT)
        assert "document.doctype" in _HTML_SERIALIZE_SCRIPT
        assert "document.documentElement ?" in _HTML_SERIALIZE_SCRIPT

    def test_switch_to_frame_is_temporary_scope(self):
        from unittest.mock import MagicMock

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        iframe = driver.find_element.return_value
        iframe.get_attribute.return_value = "iframe.html"
        page.driver = driver

        with page.switch_to_frame("//iframe") as src:
            assert src == "iframe.html"
            driver.switch_to.frame.assert_called_once_with(iframe)
        driver.switch_to.parent_frame.assert_called_once_with()

    def test_switch_to_frame_translates_missing_iframe(self, mocker):
        from selenium.common.exceptions import NoSuchElementException

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = mocker.Mock()
        page.driver = driver
        driver.find_element.side_effect = NoSuchElementException("missing")
        with pytest.raises(WebPageNoSuchElementError):
            with page.switch_to_frame("//iframe"):
                pass
        driver.switch_to.parent_frame.assert_not_called()

    def test_switch_to_frame_restores_on_body_error(self):
        from unittest.mock import MagicMock

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        page.driver = driver
        with pytest.raises(RuntimeError, match="boom"):
            with page.switch_to_frame("//iframe"):
                raise RuntimeError("boom")
        driver.switch_to.parent_frame.assert_called_once_with()

    def test_switch_to_frame_skips_restore_after_driver_replacement(self):
        from unittest.mock import MagicMock

        page = WebPageSeleniumFirefox("https://example.com/")
        old_driver = MagicMock()
        new_driver = MagicMock()
        page.driver = old_driver
        with page.switch_to_frame("//iframe"):
            page.driver = new_driver
        old_driver.switch_to.parent_frame.assert_not_called()
        new_driver.switch_to.parent_frame.assert_not_called()

    def test_element_switch_restores_parent_frame(self):
        from unittest.mock import MagicMock

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        page.driver = driver
        element = MagicMock()
        child = SeleniumWebPageElement(element, owner=page)
        with child.switch():
            driver.switch_to.frame.assert_called_once_with(element)
        driver.switch_to.parent_frame.assert_called_once_with()

    def test_element_switch_restores_on_body_error(self):
        from unittest.mock import MagicMock

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        page.driver = driver
        child = SeleniumWebPageElement(MagicMock(), owner=page)
        with pytest.raises(RuntimeError, match="boom"):
            with child.switch():
                raise RuntimeError("boom")
        driver.switch_to.parent_frame.assert_called_once_with()

    def test_element_switch_restore_failure_translates(self):
        from unittest.mock import MagicMock

        from selenium.common.exceptions import WebDriverException

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        driver.switch_to.parent_frame.side_effect = WebDriverException("restore failed")
        page.driver = driver
        child = SeleniumWebPageElement(MagicMock(), owner=page)
        with pytest.raises(WebPageBrowserError):
            with child.switch():
                pass

    def test_element_switch_preserves_body_error_when_restore_fails(self):
        from unittest.mock import MagicMock

        from selenium.common.exceptions import WebDriverException

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        driver.switch_to.parent_frame.side_effect = WebDriverException("restore failed")
        page.driver = driver
        child = SeleniumWebPageElement(MagicMock(), owner=page)
        with pytest.raises(RuntimeError, match="boom"):
            with child.switch():
                raise RuntimeError("boom")

    def test_element_switch_skips_restore_after_driver_replacement(self):
        from unittest.mock import MagicMock

        page = WebPageSeleniumFirefox("https://example.com/")
        old_driver = MagicMock()
        new_driver = MagicMock()
        page.driver = old_driver
        element = SeleniumWebPageElement(MagicMock(), owner=page)
        with element.switch():
            page.driver = new_driver
        old_driver.switch_to.parent_frame.assert_not_called()
        new_driver.switch_to.parent_frame.assert_not_called()

    def test_switch_to_frame_preserves_body_error_when_restore_fails(self):
        from unittest.mock import MagicMock

        from selenium.common.exceptions import WebDriverException

        page = WebPageSeleniumFirefox("https://example.com/")
        driver = MagicMock()
        driver.switch_to.parent_frame.side_effect = WebDriverException("restore failed")
        page.driver = driver
        with pytest.raises(RuntimeError, match="boom"):
            with page.switch_to_frame("//iframe"):
                raise RuntimeError("boom")

    def test_firefox_and_chrome_signatures_match(self):
        import inspect

        assert list(inspect.signature(WebPageSeleniumChrome).parameters) == list(
            inspect.signature(WebPageSeleniumFirefox).parameters
        )

    def test_cookies_file_removed(self):
        import inspect

        assert "cookies_file" not in inspect.signature(WebPageSeleniumChrome).parameters
        assert "cookies_file" not in inspect.signature(WebPageSeleniumFirefox).parameters

    def test_url_change_while_open_raises(self):
        page = WebPageSeleniumChrome("https://example.com/")
        page.driver = object()
        with pytest.raises(WebPageError, match="close it first"):
            page.url = "https://other.example/"

    def test_chrome_remote_proxy_from_env(self, selenium_driver):
        env = {
            "SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub",
            "HTTP_PROXY": "http://proxy.example:3128",
            "HTTPS_PROXY": "http://proxy.example:3128",
        }
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env)
        options = mock_remote.call_args.kwargs["options"]
        assert options.proxy.httpProxy == "proxy.example:3128"
        assert options.proxy.sslProxy == "proxy.example:3128"

    def test_local_chrome_proxy_from_env(self, selenium_env):
        with selenium_env(
            {"HTTP_PROXY": "http://proxy.example:3128", "HTTPS_PROXY": "http://proxy.example:3128"}
        ):
            with patch("pyscraper.webpage.selenium.base.webdriver.Chrome") as mock_chrome:
                WebPageSeleniumChrome("http://example.com")._create_driver()
        options = mock_chrome.call_args.kwargs["options"]
        assert options.proxy.httpProxy == "proxy.example:3128"
        assert options.proxy.sslProxy == "proxy.example:3128"

    def test_local_firefox_proxy_from_env(self, selenium_env):
        with selenium_env(
            {"HTTP_PROXY": "http://proxy.example:3128", "HTTPS_PROXY": "http://proxy.example:3128"}
        ):
            with patch("pyscraper.webpage.selenium.base.webdriver.Firefox") as mock_firefox:
                WebPageSeleniumFirefox("http://example.com")._create_driver()
        options = mock_firefox.call_args.kwargs["options"]
        assert options.proxy.httpProxy == "proxy.example:3128"
        assert options.proxy.sslProxy == "proxy.example:3128"

    def _remote_options(self, mock_remote):
        mock_remote.assert_called_once()
        _, kwargs = mock_remote.call_args
        return kwargs["options"]

    def test_firefox_grid_capabilities(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"grid:profile": "fixed-profile", "se:name": "my-session"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        options = self._remote_options(mock_remote)
        assert options.capabilities["grid:profile"] == "fixed-profile"
        assert options.capabilities["se:name"] == "my-session"

    def test_firefox_grid_profile_argument(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "-profile" in options.arguments
        assert "/tmp/arg-profile" in options.arguments

    def test_firefox_grid_ignores_legacy_profile_env(self, selenium_driver):
        env = {
            "SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub",
            "SELENIUM_FIREFOX_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env)
        options = self._remote_options(mock_remote)
        assert "-profile" not in options.arguments

    def test_firefox_grid_profile_argument_precedence(self, selenium_driver):
        env = {
            "SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub",
            "SELENIUM_FIREFOX_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "-profile" in options.arguments
        assert "/tmp/arg-profile" in options.arguments
        assert "/tmp/env-profile" not in options.arguments

    def test_chrome_grid_capabilities(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        caps = {"grid:profile": "fixed-profile", "se:name": "my-session"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, capabilities=caps)
        options = self._remote_options(mock_remote)
        assert options.capabilities["grid:profile"] == "fixed-profile"
        assert options.capabilities["se:name"] == "my-session"

    def test_chrome_grid_language_argument(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, language="ja")
        options = self._remote_options(mock_remote)
        assert "--lang=ja" in options.arguments

    def test_chrome_local_language_argument(self, selenium_driver):
        with patch("pyscraper.webpage.selenium.base.webdriver.Chrome") as mock_chrome:
            selenium_driver(WebPageSeleniumChrome, language="ja")
        mock_chrome.assert_called_once()
        _, kwargs = mock_chrome.call_args
        assert "--lang=ja" in kwargs["options"].arguments

    def test_chrome_grid_profile_argument(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "--user-data-dir=/tmp/arg-profile" in options.arguments

    def test_chrome_grid_ignores_legacy_profile_env(self, selenium_driver):
        env = {
            "SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub",
            "SELENIUM_CHROME_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env)
        options = self._remote_options(mock_remote)
        assert "--user-data-dir=/tmp/env-profile" not in options.arguments

    def test_chrome_grid_profile_argument_precedence(self, selenium_driver):
        env = {
            "SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub",
            "SELENIUM_CHROME_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "--user-data-dir=/tmp/arg-profile" in options.arguments
        assert "--user-data-dir=/tmp/env-profile" not in options.arguments

    def test_chrome_grid_node_and_profile_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote"):
            selenium_driver(
                WebPageSeleniumChrome,
                env,
                node="chrome-profile",
                profile="/tmp/client-profile",
            )
        assert any(
            "may override the node-owned profile" in record.message for record in caplog.records
        )

    def test_firefox_grid_node_capability(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, node="cf")
        options = self._remote_options(mock_remote)
        assert options.capabilities["pyscraper:node"] == "cf"

    def test_chrome_grid_node_capability(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, node="cf")
        options = self._remote_options(mock_remote)
        assert options.capabilities["pyscraper:node"] == "cf"

    def test_chrome_local_profile(self, selenium_driver):
        with patch("pyscraper.webpage.selenium.base.webdriver.Chrome") as mock_chrome:
            selenium_driver(WebPageSeleniumChrome, profile="/tmp/local-profile")
        mock_chrome.assert_called_once()
        _, kwargs = mock_chrome.call_args
        assert "--user-data-dir=/tmp/local-profile" in kwargs["options"].arguments

    def test_chrome_local_no_profile(self, selenium_driver):
        with patch("pyscraper.webpage.selenium.base.webdriver.Chrome") as mock_chrome:
            selenium_driver(WebPageSeleniumChrome)
        mock_chrome.assert_called_once()
        _, kwargs = mock_chrome.call_args
        assert not any(
            argument.startswith("--user-data-dir") for argument in kwargs["options"].arguments
        )

    def test_firefox_local_profile(self, selenium_driver):
        import tempfile

        profile_dir = tempfile.mkdtemp()
        try:
            with patch("pyscraper.webpage.selenium.base.webdriver.Firefox") as mock_firefox:
                selenium_driver(WebPageSeleniumFirefox, profile=profile_dir)
        finally:
            import shutil

            shutil.rmtree(profile_dir, ignore_errors=True)
        mock_firefox.assert_called_once()
        _, kwargs = mock_firefox.call_args
        # FirefoxProfile via options.profile is preferred (deprecated firefox_profile kwarg fallback)
        opts = kwargs["options"]
        profile = kwargs.get("firefox_profile") or getattr(opts, "profile", None)
        assert profile is not None

    def test_firefox_grid_page_load_strategy_argument_wins(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"pageLoadStrategy": "eager"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(
                WebPageSeleniumFirefox, env, capabilities=caps, page_load_strategy="none"
            )
        options = self._remote_options(mock_remote)
        assert options.capabilities["pageLoadStrategy"] == "none"

    def test_chrome_grid_page_load_strategy_argument_wins(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        caps = {"pageLoadStrategy": "eager"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(
                WebPageSeleniumChrome, env, capabilities=caps, page_load_strategy="none"
            )
        options = self._remote_options(mock_remote)
        assert options.capabilities["pageLoadStrategy"] == "none"

    def test_firefox_grid_proxy_env_wins(self, selenium_driver):
        env = {
            "SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub",
            "HTTP_PROXY": "http://proxy.example:80",
        }
        caps = {"proxy": {"proxyType": "system"}}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        options = self._remote_options(mock_remote)
        assert options.proxy.httpProxy == "proxy.example:80"

    def test_firefox_grid_language_argument_wins(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"moz:firefoxOptions": {"prefs": {"intl.accept_languages": "en"}}}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps, language="ja")
        options = self._remote_options(mock_remote)
        prefs = options.to_capabilities()["moz:firefoxOptions"]["prefs"]
        assert prefs["intl.accept_languages"] == "ja"

    def test_capabilities_defensive_copy(self):
        caps = {"grid:profile": "fixed"}
        page = WebPageSeleniumFirefox("http://example.com", capabilities=caps)
        caps["grid:profile"] = "mutated"
        assert page.capabilities["grid:profile"] == "fixed"

    def test_firefox_grid_reserved_key_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"moz:firefoxOptions": {"binary": "/custom/ff"}}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert any("moz:firefoxOptions" in record.message for record in caplog.records)

    def test_chrome_grid_reserved_key_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        caps = {"goog:chromeOptions": {"binary": "/custom/chrome"}}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote"):
            selenium_driver(WebPageSeleniumChrome, env, capabilities=caps)
        assert any("goog:chromeOptions" in record.message for record in caplog.records)

    def test_firefox_grid_proxy_key_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"proxy": {"proxyType": "system"}}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert any(repr("proxy") in record.message for record in caplog.records)

    def test_firefox_grid_non_json_value_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"weird": {1, 2}}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert any("not JSON serializable" in record.message for record in caplog.records)

    def test_firefox_grid_normal_key_no_warning(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"grid:profile": "fixed-profile"}
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert not [r for r in caplog.records if r.levelno == logging.WARNING]

    @pytest.mark.parametrize(
        ("page_class", "remote_env", "browser_options", "foreign_options"),
        [
            (
                WebPageSeleniumFirefox,
                "SELENIUM_FIREFOX_URL",
                "moz:firefoxOptions",
                "goog:chromeOptions",
            ),
            (
                WebPageSeleniumChrome,
                "SELENIUM_CHROME_URL",
                "goog:chromeOptions",
                "moz:firefoxOptions",
            ),
        ],
    )
    @pytest.mark.parametrize("invalid_kind", ["set", "circular"])
    def test_unsupported_capabilities_excluded_from_session(
        self,
        selenium_driver,
        caplog,
        page_class,
        remote_env,
        browser_options,
        foreign_options,
        invalid_kind,
    ):
        invalid_value = {1, 2} if invalid_kind == "set" else []
        if invalid_kind == "circular":
            invalid_value.append(invalid_value)
        caps = {
            "moz:firefoxOptions": {"binary": "/custom/firefox"},
            "goog:chromeOptions": {"binary": "/custom/chrome"},
            "proxy": {"proxyType": "system"},
            "custom:invalid": invalid_value,
            "custom:valid": {"labels": ["session"]},
        }
        with patch("pyscraper.webpage.selenium.base.webdriver.Remote") as mock_remote:
            selenium_driver(page_class, {remote_env: "http://grid:4444/wd/hub"}, capabilities=caps)
        options = self._remote_options(mock_remote)
        request_caps = options.to_capabilities()
        # Exercise the serialization boundary hidden by the mocked Remote driver.
        json.dumps(request_caps)
        assert "custom:invalid" not in request_caps
        assert foreign_options not in request_caps
        assert "binary" not in request_caps[browser_options]
        assert request_caps.get("proxy", {}).get("proxyType") != "system"
        assert request_caps["custom:valid"] == caps["custom:valid"]
        assert caps["custom:invalid"] is invalid_value
        for key in ("moz:firefoxOptions", "goog:chromeOptions", "proxy", "custom:invalid"):
            assert any(repr(key) in record.message for record in caplog.records)

    def test_firefox_local_legacy_profile_fallback(self, selenium_driver, mocker):
        profile = mocker.Mock()
        mocker.patch(
            "pyscraper.webpage.selenium.base.webdriver.FirefoxProfile", return_value=profile
        )
        mocker.patch(
            "pyscraper.webpage.selenium.base.webdriver.FirefoxOptions.profile",
            new_callable=PropertyMock,
            side_effect=AttributeError("profile setter unavailable"),
        )
        with patch("pyscraper.webpage.selenium.base.webdriver.Firefox") as mock_firefox:
            selenium_driver(
                WebPageSeleniumFirefox,
                profile="/tmp/profile",
                page_load_strategy="eager",
                language="ja",
            )
        mock_firefox.assert_called_once()
        kwargs = mock_firefox.call_args.kwargs
        assert kwargs["firefox_profile"] is profile
        assert "-headless" in kwargs["options"].arguments
        assert kwargs["options"].page_load_strategy == "eager"
        assert (
            kwargs["options"].to_capabilities()["moz:firefoxOptions"]["prefs"][
                "intl.accept_languages"
            ]
            == "ja"
        )


class TestSeleniumWaits:
    @pytest.mark.parametrize("target_kind", ["page", "element"])
    def test_wait_uses_target_search_context(self, mocker, target_kind):
        context = mocker.Mock()
        if target_kind == "page":
            target = WebPageSeleniumFirefox()
            target.driver = context
        else:
            target = SeleniumWebPageElement(context)
        assert target.wait(".//a", timeout=0) is None
        context.find_element.assert_called_once_with(By.XPATH, ".//a")

    @pytest.mark.parametrize("target_kind", ["page", "element"])
    def test_wait_translates_timeout(self, mocker, target_kind):
        context = mocker.Mock()
        context.find_element.side_effect = NoSuchElementException("missing")
        if target_kind == "page":
            target = WebPageSeleniumFirefox()
            target.driver = context
        else:
            target = SeleniumWebPageElement(context)
        with pytest.raises(WebPageTimeoutError) as exc:
            target.wait(".//missing", timeout=0)
        assert isinstance(exc.value.__cause__, TimeoutException)

    @pytest.mark.parametrize("timeout", [0, 1])
    def test_element_click(self, mocker, timeout):
        element = mocker.Mock(spec=WebElement)
        element.is_displayed.return_value = True
        element.is_enabled.return_value = True
        SeleniumWebPageElement(element).click(timeout=timeout)
        element.click.assert_called_once_with()
        if timeout:
            element.is_displayed.assert_called_once_with()
            element.is_enabled.assert_called_once_with()
        else:
            element.is_displayed.assert_not_called()

    def test_element_click_does_not_click_after_timeout(self, mocker):
        element = mocker.Mock()
        timeout = TimeoutException("not clickable")
        mocker.patch("pyscraper.webpage.selenium.base.WebDriverWait.until", side_effect=timeout)
        with pytest.raises(WebPageTimeoutError) as exc:
            SeleniumWebPageElement(element).click(timeout=1)
        assert exc.value.__cause__ is timeout
        element.click.assert_not_called()

    def test_page_click_preserves_selenium_timeout(self, mocker):
        page = WebPageSeleniumFirefox()
        page.driver = mocker.Mock()
        timeout = TimeoutException("not clickable")
        mocker.patch("pyscraper.webpage.selenium.base.WebDriverWait.until", side_effect=timeout)
        with pytest.raises(WebPageTimeoutError) as exc:
            page.click("//a", timeout=0)
        assert exc.value.__cause__ is timeout
        page.driver.find_element.return_value.click.assert_not_called()
