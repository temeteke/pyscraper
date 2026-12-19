"""Tests for Playwright-based web page backend.

Unit tests mock the Playwright API to avoid requiring an actual browser.
Integration tests are marked with @pytest.mark.integration.
"""

import json
import os
from unittest.mock import MagicMock, patch

import pytest

from pyscraper import Cookie, CookieJar
from pyscraper.webpage import (
    WebPageBrowserError,
    WebPageError,
)
from pyscraper.webpage_playwright import (
    CaptureSession,
    PlaywrightWebPageElement,
    WebPagePlaywrightChromium,
    WebPagePlaywrightFirefox,
    WebPagePlaywrightWebKit,
)


@pytest.fixture
def url():
    return "https://temeteke.github.io/pyscraper/tests/testdata/test.html"


# ---------------------------------------------------------------------------
# Mock infrastructure
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_html_content():
    return """<!DOCTYPE html>
<html>
<head><title>Title</title></head>
<body>
<h1>Header</h1>
<p>paragraph 1<a>link 1</a></p>
<a id="link" href="test2.html">test2</a>
<iframe src="iframe.html"></iframe>
</body>
</html>"""


def _make_mock_locator(outer_html=None, inner_html_content=None, inner_text_content=None):
    """Create a mocked Playwright Locator."""
    loc = MagicMock()
    loc.evaluate.return_value = outer_html or "<div>mock</div>"
    loc.inner_html.return_value = inner_html_content or "mock"
    loc.inner_text.return_value = inner_text_content or "mock"
    loc.text_content.return_value = inner_text_content or "mock"
    loc.all.return_value = []
    return loc


def _make_mock_page(html_content="<html><body>Mock</body></html>"):
    """Create a mocked Playwright Page."""
    page = MagicMock()
    page.content.return_value = html_content
    page.url = "https://example.com/"
    page.viewport_size = {"height": 768, "width": 1024}

    def _locator(selector):
        loc = _make_mock_locator(
            outer_html="<div>element</div>",
            inner_html_content="element",
            inner_text_content="element",
        )
        loc.all.return_value = [loc]
        loc.page = page
        return loc

    page.locator.side_effect = _locator
    return page


@pytest.fixture(autouse=True)
def playwright_env(request, monkeypatch):
    """Isolate unit-test browser/proxy settings and restore library mutations."""
    if "integration" in request.keywords or os.getenv("INTEGRATION_TEST") == "1":
        return monkeypatch
    for key in (
        "PLAYWRIGHT_CHROMIUM_URL",
        "PLAYWRIGHT_FIREFOX_URL",
        "PLAYWRIGHT_WEBKIT_URL",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
    ):
        # Register even absent keys so direct library changes are undone.
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    return monkeypatch


@pytest.fixture
def mock_pw(page_html=None):
    """Patch sync_playwright and return a (page_mock, browser, context, pw_instance) tuple.

    Ambient PLAYWRIGHT_*_URL values (e.g. devcontainer Hub URLs) are dropped
    so local-launch tests are hermetic; remote tests set the env var they
    need explicitly.

    Usage:
        def test_xxx(mock_pw):
            page_mock, browser, context, pw_instance = mock_pw
            page_mock.content.return_value = "<html>custom</html>"
    """
    if page_html is None:
        page_html = "<html><body>Mock</body></html>"

    page = _make_mock_page(page_html)

    context = MagicMock()
    context.new_page.return_value = page
    context.cookies.return_value = []

    browser = MagicMock()
    browser.new_context.return_value = context

    pw_instance = MagicMock()
    pw_instance.chromium.launch.return_value = browser
    pw_instance.firefox.launch.return_value = browser
    pw_instance.webkit.launch.return_value = browser
    pw_instance.chromium.launch_persistent_context.return_value = context
    pw_instance.firefox.launch_persistent_context.return_value = context
    pw_instance.webkit.launch_persistent_context.return_value = context
    pw_instance.chromium.connect.return_value = browser
    pw_instance.firefox.connect.return_value = browser
    pw_instance.webkit.connect.return_value = browser
    context.browser = browser
    browser.contexts = [context]

    with patch("playwright.sync_api.sync_playwright") as mock_sync:
        mock_sync.return_value.start.return_value = pw_instance
        yield page, browser, context, pw_instance


# ---------------------------------------------------------------------------
# PlaywrightWebPageElement unit tests
# ---------------------------------------------------------------------------


class TestPlaywrightWebPageElement:
    @pytest.fixture
    def locator(self):
        return _make_mock_locator(
            outer_html="<p>hello</p>",
            inner_html_content="hello",
            inner_text_content="hello",
        )

    @pytest.fixture
    def element(self, locator):
        return PlaywrightWebPageElement(locator)

    def test_html(self, element, locator):
        assert element.html == "<p>hello</p>"
        locator.evaluate.assert_called_with("el => el.outerHTML")

    def test_inner_html(self, element, locator):
        assert element.inner_html == "hello"
        locator.inner_html.assert_called_once()

    def test_inner_text(self, element, locator):
        assert element.inner_text == "hello"
        locator.inner_text.assert_called_once()

    def test_lxml_html(self, element):
        parsed = element.lxml_html
        assert parsed is not None
        assert parsed.tag == "p"

    def test_text_fallback_to_lxml(self, element):
        assert element.text == "hello"

    def test_attrib_fallback_to_lxml(self, element):
        assert element.attrib == {}

    def test_wait(self, element, locator):
        mock_page = MagicMock()
        locator.page = mock_page
        element.wait("//div", timeout=5)
        mock_page.wait_for_selector.assert_called_once_with("xpath=//div", timeout=5000)

    def test_get(self, element, locator):
        child_loc = _make_mock_locator()
        locator.locator.return_value.all.return_value = [child_loc]
        results = element.get("//span")
        assert len(results) == 1
        assert isinstance(results[0], PlaywrightWebPageElement)

    def test_click(self, element, locator):
        element.click()
        locator.click.assert_called_once_with()

    def test_click_with_timeout(self, element, locator):
        element.click(timeout=5)
        locator.click.assert_called_once_with(timeout=5000)

    def test_mouse_over(self, element, locator):
        element.mouse_over()
        locator.hover.assert_called_once()

    def test_scroll(self, element, locator):
        element.scroll()
        locator.scroll_into_view_if_needed.assert_called_once()

    def test_switch_success(self):
        mock_page = MagicMock()
        mock_frame = MagicMock()
        locator = _make_mock_locator()
        locator.page = mock_page
        handle = MagicMock()
        handle.content_frame.return_value = mock_frame
        locator.element_handle.return_value = handle

        element = PlaywrightWebPageElement(locator, page=mock_page)
        with element.switch():
            assert element._page is mock_frame
        assert element._page is mock_page

    def test_switch_not_iframe(self):
        locator = _make_mock_locator()
        handle = MagicMock()
        handle.content_frame.return_value = None
        locator.element_handle.return_value = handle

        element = PlaywrightWebPageElement(locator)
        with pytest.raises(WebPageError, match="not an iframe"):
            with element.switch():
                pass


# ---------------------------------------------------------------------------
# WebPagePlaywright base class unit tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightBase:
    def test_ensure_open_raises(self):
        wp = WebPagePlaywrightChromium("https://example.com")
        with pytest.raises(WebPageError, match="Page is not opened yet"):
            wp._ensure_open()

    def test_url_before_open(self):
        wp = WebPagePlaywrightChromium("https://example.com/page")
        assert wp.url == "https://example.com/page"

    def test_html_before_open_raises(self):
        wp = WebPagePlaywrightChromium("https://example.com")
        with pytest.raises(WebPageError, match="Page is not opened yet"):
            _ = wp.html

    def test_cookies_before_open(self):
        wp = WebPagePlaywrightChromium("https://example.com", cookies={"a": "1"})
        assert wp.cookies["a"] == "1"

    def test_params_encoding(self, url):
        wp = WebPagePlaywrightChromium(url, params={"p": "1"})
        assert "p=1" in wp.url

    def test_str(self):
        wp = WebPagePlaywrightChromium("https://example.com")
        assert str(wp) == "https://example.com"

    def test_eq(self):
        wp1 = WebPagePlaywrightChromium("https://example.com")
        wp2 = WebPagePlaywrightChromium("https://example.com")
        assert wp1 == wp2

    def test_eq_different_urls(self):
        wp1 = WebPagePlaywrightChromium("https://a.com")
        wp2 = WebPagePlaywrightChromium("https://b.com")
        assert wp1 != wp2

    def test_eq_different_type(self):
        wp = WebPagePlaywrightChromium("https://example.com")
        assert wp.__eq__("not a webpage") is NotImplemented


# ---------------------------------------------------------------------------
# WebPagePlaywrightChromium open/close tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightChromium:
    @pytest.fixture
    def wp(self, url, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        page_mock.content.return_value = (
            """<html><body><h1>Header</h1><a id="link" href="test2.html">test2</a></body></html>"""
        )
        page_mock.url = url
        with WebPagePlaywrightChromium(url) as wp:
            yield wp

    def test_url_after_open(self, wp, url):
        assert wp.url == url

    def test_url_change(self, wp, url):
        wp.url = "https://other.com/page"
        assert wp.request_url == "https://other.com/page"

    def test_html(self, wp):
        html = wp.html
        assert "<h1>Header</h1>" in html

    def test_get(self, wp):
        results = wp.get("//a[@id='link']")
        assert len(results) == 1
        assert isinstance(results[0], PlaywrightWebPageElement)

    def test_get_no_match(self, wp, mock_pw):
        page_mock = mock_pw[0]
        empty_loc = MagicMock()
        empty_loc.all.return_value = []
        page_mock.locator.side_effect = lambda sel: empty_loc
        assert wp.get("//nonexistent") == []

    def test_wait(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.wait("//h1", timeout=3)
        page_mock.wait_for_selector.assert_called_with("xpath=//h1", timeout=3000)

    def test_click(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.click("//a[@id='link']")
        page_mock.locator.assert_called_with("xpath=//a[@id='link']")

    def test_click_no_element(self, wp, mock_pw):
        from playwright.sync_api import Error as PlaywrightError

        page_mock = mock_pw[0]
        empty_loc = MagicMock()
        empty_loc.click.side_effect = PlaywrightError("not found")
        page_mock.locator.side_effect = lambda sel: empty_loc
        with pytest.raises(WebPageBrowserError):
            wp.click("//nonexistent")

    def test_move_to(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.move_to("//h1")
        page_mock.locator.assert_called_with("xpath=//h1")

    def test_go(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.go("https://other.com")
        page_mock.goto.assert_called_with("https://other.com")

    def test_go_with_params(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.go("https://other.com", params={"key": "val"})
        args = page_mock.goto.call_args[0][0]
        assert "key=val" in args

    def test_forward(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.forward()
        page_mock.go_forward.assert_called_once()

    def test_back(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.back()
        page_mock.go_back.assert_called_once()

    def test_refresh(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.refresh()
        page_mock.reload.assert_called_once()

    def test_execute_script(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.execute_script("return 1 + 1")
        page_mock.evaluate.assert_called_with("return 1 + 1")

    def test_execute_async_script(self, wp, mock_pw):
        page_mock = mock_pw[0]
        wp.execute_async_script("return Promise.resolve(42)")
        page_mock.evaluate_async.assert_called_with("return Promise.resolve(42)")

    def test_user_agent(self, wp, mock_pw):
        page_mock = mock_pw[0]
        page_mock.evaluate.return_value = "PlaywrightMock/1.0"
        assert wp.user_agent == "PlaywrightMock/1.0"

    def test_cookies_after_open(self, wp, mock_pw):
        context = mock_pw[2]
        context.cookies.return_value = [{"name": "session", "value": "abc"}]
        assert wp.cookies["session"] == "abc"

    def test_cookies_setter(self, wp, mock_pw):
        context = mock_pw[2]
        context.cookies.return_value = [
            {"name": "new", "value": "cookie", "domain": "example.com", "path": "/"}
        ]
        wp.cookies = {"new": "cookie"}
        assert wp.cookies["new"] == "cookie"

    def test_dump(self, wp, mock_pw):
        page_mock = mock_pw[0]
        page_mock.evaluate.return_value = 0
        files = wp.dump()
        assert files
        for f in files:
            assert f.exists()
            f.unlink()

    def test_dump_with_filestem(self, wp, mock_pw):
        page_mock = mock_pw[0]
        page_mock.evaluate.return_value = 0
        files = wp.dump(filestem="test_dump")
        for f in files:
            assert f.exists()
            f.unlink()

    def test_context_manager(self, wp):
        assert wp._page is not None

    def test_switch_to_frame(self, wp, mock_pw):
        page_mock = mock_pw[0]
        loc = MagicMock()
        loc.get_attribute.return_value = "iframe.html"
        handle = MagicMock()
        mock_frame = MagicMock()
        handle.content_frame.return_value = mock_frame
        loc.element_handle.return_value = handle
        page_mock.locator.side_effect = lambda sel: loc

        src = wp.switch_to_frame("//iframe")
        assert src == "iframe.html"
        assert wp._page is mock_frame

    def test_switch_to_frame_not_iframe(self, wp, mock_pw):
        page_mock = mock_pw[0]
        loc = MagicMock()
        handle = MagicMock()
        handle.content_frame.return_value = None
        loc.element_handle.return_value = handle
        page_mock.locator.side_effect = lambda sel: loc

        with pytest.raises(WebPageError, match="not an iframe"):
            wp.switch_to_frame("//iframe")


# ---------------------------------------------------------------------------
# Browser type specific tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightCookieJar:
    def test_add_cookies_preserves_attributes(self, mock_pw):
        _, _, context, _ = mock_pw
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
                    expires=4102444800,
                ),
                Cookie(
                    name="sub",
                    value="1",
                    domain="example.com",
                    host_only=False,
                ),
                Cookie(name="other", value="2", domain="other.com", host_only=False),
                Cookie(name="legacy", value="3"),
            ]
        )
        with WebPagePlaywrightChromium("https://example.com/app/page", cookies=jar):
            passed = context.add_cookies.call_args.args[0]

        by_name = {entry["name"]: entry for entry in passed}
        sid = by_name["sid"]
        assert "domain" not in sid
        assert sid["url"].startswith("https://example.com/app/")
        assert sid["secure"] is True
        assert sid["httpOnly"] is True
        assert sid["sameSite"] == "Lax"
        assert sid["expires"] == 4102444800
        sub = by_name["sub"]
        assert sub["domain"] == ".example.com"
        assert sub["path"] == "/"
        assert by_name["other"]["domain"] == ".other.com"
        assert by_name["legacy"]["url"] == "https://example.com/"

    def test_browser_cookies_are_harvested_before_close(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/", cookies={"legacy": "1"})
        with wp:
            context.cookies.return_value = [
                {
                    "name": "server",
                    "value": "yes",
                    "domain": ".example.com",
                    "path": "/app",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                    "expires": 4102444800,
                },
                {
                    "name": "legacy",
                    "value": "2",
                    "domain": "example.com",
                    "path": "/",
                    "secure": False,
                    "httpOnly": False,
                    "sameSite": "Lax",
                    "expires": -1,
                },
            ]

        jar = wp.cookie_jar
        server = next(c for c in jar if c.name == "server")
        assert server.domain == "example.com"
        assert server.host_only is False
        assert server.path == "/app"
        assert server.secure is True
        assert server.http_only is True
        assert server.same_site == "strict"
        assert server.expires == 4102444800
        legacy = next(c for c in jar if c.name == "legacy")
        assert legacy.domain is None
        assert legacy.value == "2"
        assert len([c for c in jar if c.name == "legacy"]) == 1

    def test_deleted_browser_cookie_is_removed(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/", cookies={"a": "1", "b": "2"})
        with wp:
            context.cookies.return_value = [
                {
                    "name": "a",
                    "value": "updated",
                    "domain": "example.com",
                    "path": "/",
                    "expires": -1,
                    "httpOnly": False,
                    "secure": False,
                    "sameSite": "Lax",
                }
            ]
        assert wp.cookie_jar.get_dict() == {"a": "updated"}

    def test_storage_state_cookies_are_imported_once_and_deleted_not_resurrected(self, mock_pw):
        _, _, context, _ = mock_pw
        state_cookies = [
            {
                "name": "stored",
                "value": "old",
                "domain": "example.com",
                "path": "/",
                "expires": -1,
                "httpOnly": False,
                "secure": False,
                "sameSite": "Lax",
            },
            {
                "name": "keep",
                "value": "1",
                "domain": "example.com",
                "path": "/",
                "expires": -1,
                "httpOnly": False,
                "secure": False,
                "sameSite": "Lax",
            },
        ]
        context.cookies.return_value = state_cookies
        wp = WebPagePlaywrightChromium(
            "https://example.com/",
            cookies={"stored": "new"},
            storage_state={"cookies": state_cookies, "origins": []},
        )
        wp.open()
        first_added = {c["name"]: c for c in context.add_cookies.call_args.args[0]}
        assert first_added["stored"]["value"] == "new"
        assert first_added["keep"]["value"] == "1"
        assert len(context.add_cookies.call_args.args[0]) == 2
        context.clear_cookies.assert_called()
        context.cookies.return_value = [state_cookies[1]]
        wp.close()

        context.cookies.return_value = state_cookies
        wp.open()
        second_added = {c["name"]: c for c in context.add_cookies.call_args.args[0]}
        assert set(second_added) == {"keep"}
        wp.close()

    def test_open_failure_releases_browser(self, mock_pw):
        _, _, context, pw_instance = mock_pw
        context.new_page.side_effect = RuntimeError("boom")
        wp = WebPagePlaywrightChromium("https://example.com/")
        with pytest.raises(RuntimeError):
            wp.open()
        context.close.assert_called()
        assert wp._playwright is None
        assert wp._browser is None
        assert wp._context is None
        assert wp._page is None

    def test_about_blank_with_unscoped_cookie_keeps_cookie(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium(cookies={"legacy": "1"})
        wp.open()
        assert wp.cookie_jar.get_dict() == {"legacy": "1"}
        wp.close()
        assert wp.cookie_jar.get_dict() == {"legacy": "1"}

    def test_view_read_then_deleted_unscoped_is_not_reinjected(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/", cookies={"legacy": "1"})
        wp.open()
        context.cookies.return_value = [
            {
                "name": "legacy",
                "value": "1",
                "domain": "example.com",
                "path": "/",
                "expires": -1,
                "httpOnly": False,
                "secure": False,
                "sameSite": "Lax",
            }
        ]
        assert wp.cookies["legacy"] == "1"
        context.cookies.return_value = []
        context.add_cookies.reset_mock()
        wp.go("https://example.com/next")
        context.add_cookies.assert_not_called()
        wp.close()
        assert "legacy" not in wp.cookie_jar.get_dict()

    def test_view_change_keeps_harvested_browser_cookies(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/")
        wp.open()
        view = wp.cookies
        context.cookies.return_value = [
            {
                "name": "server",
                "value": "yes",
                "domain": "example.com",
                "path": "/",
                "expires": -1,
                "httpOnly": False,
                "secure": False,
                "sameSite": "Lax",
            }
        ]
        context.add_cookies.reset_mock()
        view["extra"] = "2"
        passed = context.add_cookies.call_args.args[0]
        assert {entry["name"] for entry in passed} == {"server", "extra"}
        assert wp._cookie_jar.get_dict() == {"server": "yes", "extra": "2"}

    def test_forward_applies_unscoped_cookie_to_destination(self, mock_pw):
        page_mock, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium(cookies={"legacy": "1"})
        wp.open()
        context.add_cookies.reset_mock()
        wp.forward()
        page_mock.go_forward.assert_called_once()
        passed = context.add_cookies.call_args.args[0]
        assert passed[0]["name"] == "legacy"
        page_mock.reload.assert_called_once()

    def test_harvest_keeps_cookie_dict_view_alive(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/")
        wp.open()
        view = wp.cookies
        context.cookies.return_value = [
            {
                "name": "server",
                "value": "yes",
                "domain": "example.com",
                "path": "/",
                "expires": -1,
                "httpOnly": False,
                "secure": False,
                "sameSite": "Lax",
            }
        ]
        wp.close()
        assert view["server"] == "yes"
        view["extra"] = "1"
        assert wp.cookie_jar.get_dict()["extra"] == "1"

    def test_request_cookies_setter_and_view_reapply_while_open(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/")
        wp.open()

        context.add_cookies.reset_mock()
        wp.request_cookies = {"new": "1"}
        passed = context.add_cookies.call_args.args[0]
        assert any(entry["name"] == "new" for entry in passed)

        context.add_cookies.reset_mock()
        wp.cookies["extra"] = "2"
        passed = context.add_cookies.call_args.args[0]
        assert any(entry["name"] == "extra" for entry in passed)

    def test_go_binds_unscoped_cookie_from_about_blank(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium(cookies={"legacy": "1"})
        wp.open()
        context.add_cookies.reset_mock()
        wp.go("https://example.com/path")
        passed = context.add_cookies.call_args.args[0]
        assert passed[0]["name"] == "legacy"
        assert passed[0]["url"] == "https://example.com/"

    def test_go_does_not_reinject_bound_cookie_on_same_host(self, mock_pw):
        _, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium(cookies={"legacy": "1"})
        wp.open()
        wp.go("https://example.com/")
        context.add_cookies.reset_mock()
        wp.go("https://example.com/next")
        context.add_cookies.assert_not_called()

    def test_cookie_setter_updates_context_without_restarting_page(self, mock_pw):
        page_mock, _, context, _ = mock_pw
        wp = WebPagePlaywrightChromium("https://example.com/")
        wp.open()
        page_mock.goto.reset_mock()
        context.add_cookies.reset_mock()
        wp.cookies = {"a": "1"}
        page_mock.goto.assert_not_called()
        passed = context.add_cookies.call_args.args[0]
        assert any(entry["name"] == "a" for entry in passed)

        with pytest.raises(TypeError):
            wp.cookies = object()
        assert wp._page is page_mock


class TestWebPagePlaywrightConcreteClasses:
    def test_chromium_default_url(self):
        wp = WebPagePlaywrightChromium()
        assert wp.url == "about:blank"

    def test_firefox_default_url(self):
        wp = WebPagePlaywrightFirefox()
        assert wp.url == "about:blank"

    def test_webkit_default_url(self):
        wp = WebPagePlaywrightWebKit()
        assert wp.url == "about:blank"

    def test_chromium_launch(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightChromium("https://example.com"):
            pw_instance.chromium.launch.assert_called_once_with(headless=True)

    def test_firefox_launch(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightFirefox("https://example.com"):
            pw_instance.firefox.launch.assert_called_once_with(headless=True)

    def test_webkit_launch(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightWebKit("https://example.com"):
            pw_instance.webkit.launch.assert_called_once_with(headless=True)

    def test_chromium_launch_headless_false(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightChromium("https://example.com", headless=False):
            pw_instance.chromium.launch.assert_called_once_with(headless=False)

    def test_firefox_launch_headless_false(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightFirefox("https://example.com", headless=False):
            pw_instance.firefox.launch.assert_called_once_with(headless=False)

    def test_webkit_launch_headless_false(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightWebKit("https://example.com", headless=False):
            pw_instance.webkit.launch.assert_called_once_with(headless=False)

    def test_cookies_passed_to_context(self, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        with WebPagePlaywrightChromium("https://example.com", cookies={"sess": "val"}):
            context.add_cookies.assert_called()


# ---------------------------------------------------------------------------
# Persistent context (user_data_dir) tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightPersistent:
    BROWSERS = [
        (WebPagePlaywrightChromium, "chromium"),
        (WebPagePlaywrightFirefox, "firefox"),
        (WebPagePlaywrightWebKit, "webkit"),
    ]

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_persistent_context_launched(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", user_data_dir="/tmp/profile"):
            getattr(pw_instance, browser_attr).launch_persistent_context.assert_called_once()
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["user_data_dir"] == "/tmp/profile"
        assert kwargs["headless"] is True

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_persistent_context_headless_false(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", headless=False, user_data_dir="/tmp/profile"):
            pass
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["headless"] is False

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_no_persistent_without_user_data_dir(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com"):
            pass
        getattr(pw_instance, browser_attr).launch_persistent_context.assert_not_called()
        getattr(pw_instance, browser_attr).launch.assert_called_once()

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_persistent_browser_bound_from_context(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        wp = page_class("https://example.com", user_data_dir="/tmp/profile")
        with wp:
            assert wp._browser is context.browser
            assert wp._persistent is True

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_profile_alias_launches_persistent(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", profile="/tmp/profile"):
            getattr(pw_instance, browser_attr).launch_persistent_context.assert_called_once()
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["user_data_dir"] == "/tmp/profile"
        assert kwargs["headless"] is True

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_profile_preferred_over_user_data_dir(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with pytest.warns(UserWarning, match="profile takes precedence"):
            with page_class(
                "https://example.com", profile="/tmp/profile", user_data_dir="/tmp/udd"
            ):
                pass
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["user_data_dir"] == "/tmp/profile"

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_remote_with_node_header(self, playwright_env, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        env_var = f"PLAYWRIGHT_{browser_attr.upper()}_URL"
        playwright_env.setenv(env_var, "ws://playwright:4444/ws")
        wp = page_class("https://example.com", node="cf")
        with wp:
            bt = getattr(pw_instance, browser_attr)
            # All browsers use plain connect() over the Hub (no CDP);
            # the context is always freshly created and disposable.
            kwargs = bt.connect.call_args[1]
            options = json.loads(kwargs["headers"]["x-playwright-launch-options"])
            assert options["node"] == "cf"
            assert options["browser"] == browser_attr
            assert wp._context is bt.connect.return_value.new_context.return_value
            assert wp._persistent is False

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_remote_without_node_header_minimal(
        self, playwright_env, mock_pw, page_class, browser_attr
    ):
        page_mock, browser, context, pw_instance = mock_pw
        env_var = f"PLAYWRIGHT_{browser_attr.upper()}_URL"
        playwright_env.setenv(env_var, "ws://playwright:4444/ws")
        wp = page_class("https://example.com")
        with wp:
            connect = getattr(pw_instance, browser_attr).connect
            kwargs = connect.call_args[1]
            options = json.loads(kwargs["headers"]["x-playwright-launch-options"])
            assert "node" not in options
            # No persistent context was pre-bound; open() builds a fresh one.
            assert wp._context is connect.return_value.new_context.return_value

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_remote_close_tears_down_session(
        self, playwright_env, mock_pw, page_class, browser_attr
    ):
        # Stateless nodes: the client owns the session and must close it.
        page_mock, browser, context, pw_instance = mock_pw
        env_var = f"PLAYWRIGHT_{browser_attr.upper()}_URL"
        playwright_env.setenv(env_var, "ws://playwright:4444/ws")
        wp = page_class("https://example.com", node="cf")
        with wp:
            pass
        remote_browser = getattr(pw_instance, browser_attr).connect.return_value
        remote_context = remote_browser.new_context.return_value
        remote_context.close.assert_called_once()
        remote_browser.close.assert_called_once()

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_proxy_reflected_in_persistent(
        self, playwright_env, mock_pw, page_class, browser_attr
    ):
        for k, v in {"HTTP_PROXY": "http://proxy:8080", "NO_PROXY": "localhost"}.items():
            playwright_env.setenv(k, v)
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", user_data_dir="/tmp/profile"):
            pass
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["proxy"]["server"] == "http://proxy:8080"
        assert kwargs["proxy"]["bypass"] == "localhost"

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_proxy_https_preferred_in_persistent(
        self, playwright_env, mock_pw, page_class, browser_attr
    ):
        for k, v in {
            "HTTP_PROXY": "http://http-proxy:8080",
            "HTTPS_PROXY": "http://https-proxy:8080",
        }.items():
            playwright_env.setenv(k, v)
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", user_data_dir="/tmp/profile"):
            pass
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["proxy"]["server"] == "http://https-proxy:8080"

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_no_proxy_env_means_proxy_none_in_persistent(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", user_data_dir="/tmp/profile"):
            pass
        kwargs = getattr(pw_instance, browser_attr).launch_persistent_context.call_args[1]
        assert kwargs["proxy"] is None

    @pytest.mark.parametrize(
        "page_class,env_var,browser_attr",
        [
            (WebPagePlaywrightChromium, "PLAYWRIGHT_CHROMIUM_URL", "chromium"),
            (WebPagePlaywrightFirefox, "PLAYWRIGHT_FIREFOX_URL", "firefox"),
            (WebPagePlaywrightWebKit, "PLAYWRIGHT_WEBKIT_URL", "webkit"),
        ],
    )
    def test_remote_wins_over_user_data_dir(
        self, playwright_env, mock_pw, page_class, env_var, browser_attr
    ):
        # A remote URL takes precedence; user_data_dir is local-only.
        # Remote persistence uses storage_state= instead.
        playwright_env.setenv(env_var, "ws://playwright:4444/ws")
        page_mock, browser, context, pw_instance = mock_pw
        with pytest.warns(UserWarning, match="user_data_dir is ignored"):
            with page_class("https://example.com", user_data_dir="/tmp/profile"):
                pass
        getattr(pw_instance, browser_attr).connect.assert_called_once()
        getattr(pw_instance, browser_attr).launch_persistent_context.assert_not_called()

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_close_does_not_double_close_browser(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        with page_class("https://example.com", user_data_dir="/tmp/profile"):
            pass
        context.close.assert_called_once()
        browser.close.assert_not_called()


# ---------------------------------------------------------------------------
# Remote browser URL tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightRemote:
    REMOTE_URL = "ws://playwright:4444/ws"

    def test_chromium_remote(self, playwright_env, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", self.REMOTE_URL)
        with WebPagePlaywrightChromium("https://example.com"):
            pw_instance.chromium.connect.assert_called_once_with(
                self.REMOTE_URL,
                headers={
                    "x-playwright-launch-options": json.dumps(
                        {"headless": True, "browser": "chromium"}
                    )
                },
            )

    def test_firefox_remote(self, playwright_env, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        playwright_env.setenv("PLAYWRIGHT_FIREFOX_URL", self.REMOTE_URL)
        with WebPagePlaywrightFirefox("https://example.com"):
            pw_instance.firefox.connect.assert_called_once_with(
                self.REMOTE_URL,
                headers={
                    "x-playwright-launch-options": json.dumps(
                        {"headless": True, "browser": "firefox"}
                    )
                },
            )

    def test_webkit_remote(self, playwright_env, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        playwright_env.setenv("PLAYWRIGHT_WEBKIT_URL", self.REMOTE_URL)
        with WebPagePlaywrightWebKit("https://example.com"):
            pw_instance.webkit.connect.assert_called_once_with(
                self.REMOTE_URL,
                headers={
                    "x-playwright-launch-options": json.dumps(
                        {"headless": True, "browser": "webkit"}
                    )
                },
            )

    def test_remote_preferred_over_launch(self, playwright_env, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", self.REMOTE_URL)
        with WebPagePlaywrightChromium("https://example.com"):
            pw_instance.chromium.launch.assert_not_called()

    def test_remote_headless_false(self, playwright_env, mock_pw):
        page_mock, browser, context, pw_instance = mock_pw
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", self.REMOTE_URL)
        with WebPagePlaywrightChromium("https://example.com", headless=False):
            pw_instance.chromium.connect.assert_called_once_with(
                self.REMOTE_URL,
                headers={
                    "x-playwright-launch-options": json.dumps(
                        {"headless": False, "browser": "chromium"}
                    )
                },
            )

    def test_cdp_connect_no_launch_options(self, playwright_env, mock_pw):
        # CDP was removed in v2: http(s) URLs are rejected early with a
        # clear error instead of failing obscurely inside connect().
        page_mock, browser, context, pw_instance = mock_pw
        cdp_url = "http://playwright:9222"
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", cdp_url)
        with pytest.raises(WebPageError, match="must be a ws://"):
            with WebPagePlaywrightChromium("https://example.com", headless=False):
                pass
        pw_instance.chromium.connect.assert_not_called()


# ---------------------------------------------------------------------------
# storage_state / context_options tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightStorageState:
    BROWSERS = [
        (WebPagePlaywrightChromium, "chromium"),
        (WebPagePlaywrightFirefox, "firefox"),
        (WebPagePlaywrightWebKit, "webkit"),
    ]

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_storage_state_dict_passed_to_context(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        state = {"cookies": [], "origins": []}
        with page_class("https://example.com", storage_state=state):
            pass
        kwargs = browser.new_context.call_args[1]
        assert kwargs["storage_state"] == state

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_storage_state_path_passed_to_context(
        self, mock_pw, page_class, browser_attr, tmp_path
    ):
        page_mock, browser, context, pw_instance = mock_pw
        state_file = tmp_path / "state.json"
        state_file.write_text('{"cookies": [], "origins": []}')
        with page_class("https://example.com", storage_state=str(state_file)):
            pass
        kwargs = browser.new_context.call_args[1]
        assert kwargs["storage_state"] == str(state_file)

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_context_options_passthrough(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        options = {"locale": "ja-JP", "timezone_id": "Asia/Tokyo"}
        with page_class("https://example.com", context_options=options):
            pass
        kwargs = browser.new_context.call_args[1]
        assert kwargs["locale"] == "ja-JP"
        assert kwargs["timezone_id"] == "Asia/Tokyo"

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_save_storage_state_returns_dict(self, mock_pw, page_class, browser_attr):
        page_mock, browser, context, pw_instance = mock_pw
        expected = {"cookies": [{"name": "s", "value": "1"}], "origins": []}
        context.storage_state.return_value = expected
        with page_class("https://example.com") as wp:
            result = wp.save_storage_state()
        context.storage_state.assert_called_once_with(path=None)
        assert result == expected

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_save_storage_state_with_path(self, mock_pw, page_class, browser_attr, tmp_path):
        page_mock, browser, context, pw_instance = mock_pw
        expected = {"cookies": [], "origins": []}
        context.storage_state.return_value = expected
        state_file = tmp_path / "saved.json"
        with page_class("https://example.com") as wp:
            result = wp.save_storage_state(state_file)
        context.storage_state.assert_called_once_with(path=state_file)
        assert result == expected

    def test_save_storage_state_before_open_raises(self):
        wp = WebPagePlaywrightChromium("https://example.com")
        with pytest.raises(WebPageError, match="Page is not opened yet"):
            wp.save_storage_state()

    @pytest.mark.parametrize("page_class,browser_attr", BROWSERS)
    def test_persistent_ignores_storage_state_with_warning(
        self, mock_pw, page_class, browser_attr
    ):
        page_mock, browser, context, pw_instance = mock_pw
        with pytest.warns(UserWarning, match="storage_state is ignored"):
            with page_class(
                "https://example.com",
                user_data_dir="/tmp/profile",
                storage_state={"cookies": [], "origins": []},
            ):
                pass
        getattr(pw_instance, browser_attr).launch_persistent_context.assert_called_once()


# ---------------------------------------------------------------------------
# Proxy configuration tests
# ---------------------------------------------------------------------------


class TestWebPagePlaywrightProxy:
    @pytest.mark.parametrize(
        ("env_vars", "expected_proxy"),
        [
            ({"HTTP_PROXY": "http://proxy:8080"}, {"server": "http://proxy:8080"}),
            ({"HTTPS_PROXY": "http://proxy:8080"}, {"server": "http://proxy:8080"}),
            (
                {"HTTP_PROXY": "http://http-proxy:8080", "HTTPS_PROXY": "http://https-proxy:8080"},
                {"server": "http://https-proxy:8080"},
            ),
            (
                {"HTTP_PROXY": "http://proxy:8080", "NO_PROXY": "localhost,.local"},
                {"server": "http://proxy:8080", "bypass": "localhost,.local"},
            ),
            ({"NO_PROXY": "localhost"}, None),
            (
                {"http_proxy": "http://lower:8080", "HTTP_PROXY": "http://UPPER:8080"},
                {"server": "http://lower:8080"},
            ),
        ],
        ids=[
            "http",
            "https",
            "https-priority",
            "bypass",
            "bypass-without-server",
            "lowercase-priority",
        ],
    )
    def test_proxy_settings(self, mock_pw, playwright_env, env_vars, expected_proxy):
        for key, value in env_vars.items():
            playwright_env.setenv(key, value)
        _, browser, _, _ = mock_pw
        with WebPagePlaywrightChromium("https://example.com"):
            pass
        kwargs = browser.new_context.call_args.kwargs
        if expected_proxy is None:
            # NO_PROXY without a proxy server must not become a proxy config.
            assert "proxy" not in kwargs
        else:
            assert kwargs["proxy"] == expected_proxy


# ---------------------------------------------------------------------------
# no_proxy configuration for remote Playwright servers
# ---------------------------------------------------------------------------


class TestConfigureNoProxyForRemote:
    """Unit tests for WebPagePlaywright._configure_no_proxy_for_remote.

    Tests that the method correctly updates lowercase 'no_proxy' and
    uppercase 'NO_PROXY' env vars when connecting to a remote Playwright
    server, mirroring WebPageSelenium._configure_no_proxy_for_remote.
    """

    BROWSERS = [
        (
            WebPagePlaywrightChromium,
            "PLAYWRIGHT_CHROMIUM_URL",
            "ws://playwright:4444/ws",
            "playwright:4444",
        ),
        (
            WebPagePlaywrightFirefox,
            "PLAYWRIGHT_FIREFOX_URL",
            "ws://playwright:4444/ws",
            "playwright:4444",
        ),
        (
            WebPagePlaywrightWebKit,
            "PLAYWRIGHT_WEBKIT_URL",
            "ws://playwright:4444/ws",
            "playwright:4444",
        ),
    ]

    @pytest.mark.parametrize("page_class,env_var,remote_url,netloc", BROWSERS)
    def test_lowercase_updated(
        self, playwright_env, mock_pw, page_class, env_var, remote_url, netloc
    ):
        playwright_env.setenv(env_var, remote_url)
        playwright_env.setenv("no_proxy", "localhost,127.0.0.1")
        playwright_env.setenv("NO_PROXY", "localhost,127.0.0.1")
        with page_class("https://example.com"):
            pass
        assert netloc in os.environ["no_proxy"]
        assert netloc in os.environ["NO_PROXY"]

    @pytest.mark.parametrize("page_class,env_var,remote_url,netloc", BROWSERS)
    def test_uppercase_only(
        self, playwright_env, mock_pw, page_class, env_var, remote_url, netloc
    ):
        playwright_env.setenv(env_var, remote_url)
        playwright_env.delenv("no_proxy", raising=False)
        playwright_env.setenv("NO_PROXY", "localhost,127.0.0.1")
        with page_class("https://example.com"):
            pass
        assert netloc in os.environ["no_proxy"]
        assert netloc in os.environ["NO_PROXY"]

    @pytest.mark.parametrize("page_class,env_var,remote_url,netloc", BROWSERS)
    def test_neither_set(self, playwright_env, mock_pw, page_class, env_var, remote_url, netloc):
        playwright_env.setenv(env_var, remote_url)
        playwright_env.delenv("no_proxy", raising=False)
        playwright_env.delenv("NO_PROXY", raising=False)
        with page_class("https://example.com"):
            pass
        assert os.environ["no_proxy"] == netloc
        assert os.environ["NO_PROXY"] == netloc

    @pytest.mark.parametrize("page_class,env_var,remote_url,netloc", BROWSERS)
    def test_duplicate_not_added(
        self, playwright_env, mock_pw, page_class, env_var, remote_url, netloc
    ):
        playwright_env.setenv(env_var, remote_url)
        playwright_env.setenv("no_proxy", netloc)
        playwright_env.setenv("NO_PROXY", netloc)
        with page_class("https://example.com"):
            pass
        assert os.environ["no_proxy"] == netloc
        assert os.environ["NO_PROXY"] == netloc

    def test_partial_hostname_not_matched(self, playwright_env, mock_pw):
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", "ws://playwright:4444/ws")
        playwright_env.setenv("no_proxy", "myplaywright:4444")
        playwright_env.setenv("NO_PROXY", "myplaywright:4444")
        with WebPagePlaywrightChromium("https://example.com"):
            pass
        assert "playwright:4444" in os.environ["no_proxy"]
        assert "playwright:4444" in os.environ["NO_PROXY"]

    def test_http_url_rejected(self, playwright_env, mock_pw):
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", "http://playwright:9222")
        with pytest.raises(WebPageError, match="must be a ws://"):
            with WebPagePlaywrightChromium("https://example.com"):
                pass

    def test_bypass_includes_remote_host(self, playwright_env, mock_pw):
        _, browser, _, pw_instance = mock_pw
        pw_instance.chromium.connect.return_value = browser
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", "ws://playwright:4444/ws")
        playwright_env.setenv("HTTP_PROXY", "http://proxy:8080")
        playwright_env.setenv("no_proxy", "localhost,.local")
        playwright_env.setenv("NO_PROXY", "localhost,.local")
        with WebPagePlaywrightChromium("https://example.com"):
            pass
        kwargs = browser.new_context.call_args[1]
        assert kwargs["proxy"]["server"] == "http://proxy:8080"
        assert "localhost" in kwargs["proxy"]["bypass"]
        assert "playwright:4444" in kwargs["proxy"]["bypass"]


# ---------------------------------------------------------------------------
# CaptureSession tests
# ---------------------------------------------------------------------------


class TestCaptureSession:
    def test_wp_capture_returns_session(self, mock_pw):
        with WebPagePlaywrightChromium("https://example.com") as wp:
            cap = wp.capture()
            assert isinstance(cap, CaptureSession)
            assert cap._wp is wp
            assert cap._filter_url is None
            assert cap.requests == []

    def test_wp_capture_with_filter(self, mock_pw):
        with WebPagePlaywrightChromium("https://example.com") as wp:

            def f(u):
                return "api" in u

            cap = wp.capture(filter_url=f)
            assert cap._filter_url is f

    def test_enter_registers_listeners(self, mock_pw):
        page_mock = mock_pw[0]
        with WebPagePlaywrightChromium("https://example.com") as wp:
            with wp.capture():
                request_calls = [c for c in page_mock.on.call_args_list if c.args[0] == "request"]
                response_calls = [
                    c for c in page_mock.on.call_args_list if c.args[0] == "response"
                ]
                assert len(request_calls) == 1
                assert len(response_calls) == 1

    def test_exit_removes_listeners(self, mock_pw):
        page_mock = mock_pw[0]
        with WebPagePlaywrightChromium("https://example.com") as wp:
            with wp.capture():
                pass
            remove_calls = page_mock.remove_listener.call_args_list
            names = [c.args[0] for c in remove_calls]
            assert names == ["request", "response"]

    def test_captures_request(self, mock_pw):
        page_mock = mock_pw[0]
        with WebPagePlaywrightChromium("https://example.com") as wp:
            with wp.capture() as cap:
                handler = next(
                    c.args[1] for c in page_mock.on.call_args_list if c.args[0] == "request"
                )
                req = MagicMock()
                req.url = "https://cdn.example.com/video.mp4"
                req.method = "GET"
                req.headers = {"Accept": "*/*"}
                req.resource_type = "media"
                handler(req)
                assert len(cap.requests) == 1
                assert cap.requests[0].url == "https://cdn.example.com/video.mp4"
                assert cap.requests[0].method == "GET"
                assert cap.requests[0].resource_type == "media"
                assert cap.requests[0].status is None

    def test_response_updates_entry(self, mock_pw):
        page_mock = mock_pw[0]
        with WebPagePlaywrightChromium("https://example.com") as wp:
            with wp.capture() as cap:
                handlers = {c.args[0]: c.args[1] for c in page_mock.on.call_args_list}
                req = MagicMock()
                req.url = "https://example.com/data.json"
                req.method = "GET"
                req.headers = {}
                req.resource_type = "xhr"
                handlers["request"](req)
                res = MagicMock()
                res.status = 200
                res.headers = {"Content-Type": "application/json"}
                res.request = req
                handlers["response"](res)
                entry = cap.requests[0]
                assert entry.status == 200
                assert entry.response_headers == {"Content-Type": "application/json"}

    def test_filter_url_excludes_unmatched(self, mock_pw):
        page_mock = mock_pw[0]
        with WebPagePlaywrightChromium("https://example.com") as wp:
            with wp.capture(filter_url=lambda u: "api" in u) as cap:
                handler = next(
                    c.args[1] for c in page_mock.on.call_args_list if c.args[0] == "request"
                )
                api_req = MagicMock()
                api_req.url = "https://example.com/api/data"
                api_req.method = "GET"
                api_req.headers = {}
                api_req.resource_type = "xhr"
                handler(api_req)
                css_req = MagicMock()
                css_req.url = "https://example.com/style.css"
                css_req.method = "GET"
                css_req.headers = {}
                css_req.resource_type = "stylesheet"
                handler(css_req)
                assert len(cap.requests) == 1
                assert cap.requests[0].url == "https://example.com/api/data"

    def test_capture_before_open_no_error(self):
        wp = WebPagePlaywrightChromium("https://example.com")
        cap = wp.capture()
        with cap:
            pass
        assert cap.requests == []

    def test_stop_idempotent(self, mock_pw):
        with WebPagePlaywrightChromium("https://example.com") as wp:
            with wp.capture() as cap:
                pass
            cap.stop()
            assert cap._stopped


# ============================================================================
# Integration Tests (require real Playwright browser server)
# ============================================================================


@pytest.mark.integration
class TestWebPagePlaywrightIntegration:
    """Integration tests using real Playwright servers via the Hub.

    On the host, start the services with ``make up`` before running these tests:
      make up
      pytest tests/test_webpage_playwright.py -m integration -k Playwright -v

    In the Dev Container, VS Code starts the stack from the same Compose files,
    and ``.devcontainer/compose.yaml`` sets ``PLAYWRIGHT_HUB_WS_URL``. On the host
    without that variable, the test falls back to ``docker inspect``. The
    fallback requires a Linux host; container IPs are not routable through
    Docker Desktop networking.

    Manual checks (not automated here): Hub registry from inside the Compose
    network at ``http://playwright-hub:4001/health`` and the console through
    Traefik at ``http://pyscraper.localhost/``.
    """

    TARGET = "https://temeteke.github.io/pyscraper/tests/testdata/test.html"

    @staticmethod
    def _get_hub_ws():
        import subprocess

        configured = os.environ.get("PLAYWRIGHT_HUB_WS_URL")
        if configured:
            return configured

        try:
            result = subprocess.run(
                [
                    "docker",
                    "inspect",
                    "pyscraper-playwright-hub-1",
                    "-f",
                    "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (FileNotFoundError, subprocess.SubprocessError) as exc:
            raise RuntimeError(
                "Playwright Hub URL is not configured and Docker is unavailable. "
                "Start the stack on the host with `make up`, or set "
                "PLAYWRIGHT_HUB_WS_URL (for example ws://playwright-hub:4000/ws "
                "inside the Dev Container)."
            ) from exc

        ip = result.stdout.strip()
        if result.returncode != 0 or not ip:
            raise RuntimeError(
                "Playwright Hub URL is not configured and the Hub container was "
                "not found. Start the stack on the host with `make up`, or set "
                "PLAYWRIGHT_HUB_WS_URL (for example ws://playwright-hub:4000/ws "
                "inside the Dev Container)."
            )
        return f"ws://{ip}:4000/ws"

    @pytest.mark.integration
    @pytest.mark.parametrize(
        "page_class,env_var,node",
        [
            (WebPagePlaywrightChromium, "PLAYWRIGHT_CHROMIUM_URL", "chromium"),
            (WebPagePlaywrightFirefox, "PLAYWRIGHT_FIREFOX_URL", "firefox"),
            (WebPagePlaywrightWebKit, "PLAYWRIGHT_WEBKIT_URL", "webkit"),
        ],
    )
    def test_remote_open_via_hub(self, playwright_env, page_class, env_var, node):
        hub_ws = self._get_hub_ws()
        playwright_env.setenv(env_var, hub_ws)
        with page_class(self.TARGET, node=node) as wp:
            html = wp.html
            assert "<h1>Header</h1>" in html or "<h1>Test</h1>" in html
            results = wp.get("//h1")
            assert len(results) >= 1

    @pytest.mark.integration
    def test_storage_state_roundtrip_via_hub(self, playwright_env, tmp_path):
        hub_ws = self._get_hub_ws()
        playwright_env.setenv("PLAYWRIGHT_CHROMIUM_URL", hub_ws)
        with WebPagePlaywrightChromium(self.TARGET, node="chromium") as wp:
            state = wp.save_storage_state()
            assert isinstance(state, dict)
            assert "cookies" in state
            state_file = tmp_path / "state.json"
            saved = wp.save_storage_state(state_file)
            assert state_file.exists()
            assert isinstance(saved, dict)
        with WebPagePlaywrightChromium(self.TARGET, storage_state=str(state_file)) as wp2:
            assert "<h1>Header</h1>" in wp2.html or "<h1>Test</h1>" in wp2.html
