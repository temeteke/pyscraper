import contextlib
import json
import logging
import os
import subprocess
from unittest.mock import PropertyMock, patch

import pytest
import requests
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webelement import WebElement

from pyscraper.webpage import (
    WebPageBrowserError,
    WebPageError,
    WebPageNoSuchElementError,
    WebPageTimeoutError,
)
from pyscraper.webpage.curl import WebPage as WebPageCurl
from pyscraper.webpage.requests import WebPage as WebPageRequests
from pyscraper.webpage.selenium import SeleniumWebPageElement
from pyscraper.webpage.selenium.base import SeleniumWebPage as WebPageSelenium
from pyscraper.webpage.selenium.chrome import WebPage as WebPageSeleniumChrome
from pyscraper.webpage.selenium.firefox import WebPage as WebPageSeleniumFirefox


def test_selenium_public_names():
    import pyscraper
    from pyscraper.webpage import selenium as webpage_selenium
    from pyscraper.webpage.selenium import chrome, firefox

    for module, name in (
        (firefox, "WebPageSeleniumFirefox"),
        (chrome, "WebPageSeleniumChrome"),
    ):
        with pytest.warns(DeprecationWarning, match=name):
            page_class = getattr(webpage_selenium, name)
        assert module.WebPage.__name__ == "WebPage"
        assert page_class is module.WebPage
        with pytest.warns(DeprecationWarning, match=name):
            assert getattr(pyscraper, name) is page_class
        assert name not in pyscraper.__all__
    with pytest.warns(DeprecationWarning, match="WebPageSelenium"):
        assert webpage_selenium.WebPageSelenium is webpage_selenium.SeleniumWebPage
    assert not hasattr(pyscraper, "WebPageChrome")
    assert not hasattr(pyscraper, "WebPageFirefox")
    assert not hasattr(webpage_selenium, "WebPageChrome")
    assert not hasattr(webpage_selenium, "WebPageFirefox")


def test_http_backend_canonical_webpage_and_legacy_aliases():
    from pathlib import Path

    import pyscraper
    from pyscraper.webpage import curl, requests
    from pyscraper.webpage.base import WebPage as BaseWebPage

    assert curl.WebPage.__name__ == requests.WebPage.__name__ == "WebPage"
    assert curl.WebPage.__module__ == "pyscraper.webpage.curl"
    assert requests.WebPage.__module__ == "pyscraper.webpage.requests"
    assert issubclass(requests.WebPage, BaseWebPage)
    assert issubclass(curl.WebPage, BaseWebPage)
    for module, alias in ((requests, "WebPageRequests"), (curl, "WebPageCurl")):
        with pytest.warns(DeprecationWarning, match=alias):
            page_class = getattr(module, alias)
        assert page_class is module.WebPage
        with pytest.warns(DeprecationWarning, match=alias):
            assert getattr(pyscraper, alias) is page_class
        assert alias not in pyscraper.__all__

    spec = Path("docs/spec/webpages.md").read_text()
    assert "pyscraper.webpage.requests.WebPage" in spec
    assert "pyscraper.webpage.curl_cffi.WebPage" in spec
    assert "pyscraper.webpage.curl.WebPage" in spec


def test_selenium_variant_submodules_and_documentation():
    from pathlib import Path

    from pyscraper.webpage import selenium as webpage_selenium
    from pyscraper.webpage.selenium import base, chrome, firefox

    with pytest.warns(DeprecationWarning, match="WebPageSelenium"):
        assert webpage_selenium.WebPageSelenium is base.SeleniumWebPage
    with pytest.warns(DeprecationWarning, match="WebPageSeleniumChrome"):
        assert webpage_selenium.WebPageSeleniumChrome is chrome.WebPage
    with pytest.warns(DeprecationWarning, match="WebPageSeleniumFirefox"):
        assert webpage_selenium.WebPageSeleniumFirefox is firefox.WebPage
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


@pytest.fixture
def url():
    return "https://temeteke.github.io/pyscraper/tests/testdata/test.html"


class MixinTestWebPage:
    def test_url_01(self, web_page_instance, url):
        assert web_page_instance.url == url

    def test_url_02(self, web_page_instance):
        web_page_instance.close()
        web_page_instance.url = "https://temeteke.github.io/pyscraper/tests/testdata/test2.html"
        assert (
            web_page_instance.url
            == "https://temeteke.github.io/pyscraper/tests/testdata/test2.html"
        )

    def test_encoding_01(self, web_page_instance):
        assert web_page_instance.encoding == "utf-8"

    def test_encoding_02(self, web_page_instance):
        web_page_instance.encoding = "euc-jp"
        assert web_page_instance.encoding == "euc-jp"

    def test_get_01(self, web_page_instance):
        assert web_page_instance.get("//a[@id='link']")

    def test_get_02(self, web_page_instance):
        assert web_page_instance.get("//a[@id='link_']") == []

    def test_get_html_01(self, web_page_instance):
        assert web_page_instance.get("//p")[0].html == "<p>paragraph 1<a>link 1</a></p>"

    def test_get_inner_html_01(self, web_page_instance):
        assert web_page_instance.get("//p")[0].inner_html == "paragraph 1<a>link 1</a>"

    def test_get_text_01(self, web_page_instance):
        assert web_page_instance.get("//p")[0].text == "paragraph 1"

    def test_get_inner_text_01(self, web_page_instance):
        assert web_page_instance.get("//p")[0].inner_text == "paragraph 1link 1"

    def test_get_itertext_01(self, web_page_instance):
        assert list(web_page_instance.get("//p")[0].itertext()) == ["paragraph 1", "link 1"]

    def test_get_attributes_01(self, web_page_instance):
        element = web_page_instance.get("//a[@id='link']")[0]
        assert element.attributes["id"] == "link"
        assert not hasattr(element, "attrib")

    def test_get_get_01(self, web_page_instance):
        assert web_page_instance.get("//body")[0].get("a[@id='link']")

    def test_get_get_text_01(self, web_page_instance):
        assert web_page_instance.get("//body")[0].get("a[@id='link']")[0].text == "test2"

    def test_get_xpath_01(self, web_page_instance):
        assert web_page_instance.get("//a[@id='link']")[0].xpath("@href") == ["test2.html"]

    def test_xpath_01(self, web_page_instance):
        assert web_page_instance.xpath("//h1/text()")[0] == "Header"


class MixinTestWebPageOpenClose:
    def test_url_close(self, web_page_class):
        assert (
            web_page_class("https://httpbin.org/redirect-to?url=https%3A%2F%2Fhttpbin.org%2F").url
            == "https://httpbin.org/redirect-to?url=https%3A%2F%2Fhttpbin.org%2F"
        )

    def test_url_open(self, web_page_class):
        with web_page_class(
            "https://httpbin.org/redirect-to?url=https%3A%2F%2Fhttpbin.org%2F"
        ) as wp:
            assert wp.url == "https://httpbin.org/"

    def test_cookies_close(self, web_page_class):
        cookies = web_page_class("https://httpbin.org/cookies", cookies={"test": "test"}).cookies
        assert cookies.get_dict()["test"] == "test"

    def test_cookies_open(self, web_page_class):
        with web_page_class("https://httpbin.org/cookies", cookies={"test": "test"}) as wp:
            assert wp.cookies.get_dict()["test"] == "test"


class MixinTestWebPageSelenium:
    def test_wait_01(self, web_page_instance):
        web_page_instance.wait("//h1")

    def test_get_timeout_01(self, web_page_instance):
        assert web_page_instance.get("//a[@id='link']", timeout=0)

    def test_get_timeout_02(self, web_page_instance):
        assert web_page_instance.get("//a[@id='link_']", timeout=0) == []

    def test_get_timeout_03(self, web_page_instance):
        with pytest.raises(WebPageTimeoutError):
            web_page_instance.get("//a[@id='link_']", timeout=1)

    def test_get_wait_01(self, web_page_instance):
        web_page_instance.get("//body")[0].wait("a[@id='link']")

    def test_get_click_01(self, web_page_instance):
        web_page_instance.get("//a[@id='link']")[0].click()
        assert web_page_instance.url.endswith("test2.html")

    def test_get_click_timeout_01(self, web_page_instance):
        web_page_instance.get("//a[@id='link']")[0].click(timeout=0)

    def test_get_click_timeout_02(self, web_page_instance):
        web_page_instance.get("//a[@id='link']")[0].click(timeout=1)

    def test_get_mouse_over_01(self, web_page_instance):
        web_page_instance.get("//a[@id='link']")[0].mouse_over()

    def test_get_scroll_01(self, web_page_instance):
        web_page_instance.get("//a[@id='link']")[0].scroll()

    def test_get_switch_01(self, web_page_instance):
        assert web_page_instance.get("//title")[0].inner_text == "Title"
        with web_page_instance.get("//iframe")[0].switch():
            assert web_page_instance.get("//title")[0].inner_text == "Title 2"
        assert web_page_instance.get("//title")[0].inner_text == "Title"

    def test_click_01(self, web_page_instance):
        web_page_instance.click("//a[@id='link']")
        assert web_page_instance.url.endswith("test2.html")

    def test_click_02(self, web_page_instance):
        with pytest.raises(WebPageNoSuchElementError):
            web_page_instance.click("//a[@id='link_']")

    def test_go_01(self, web_page_instance):
        web_page_instance.go("https://temeteke.github.io/pyscraper/tests/testdata/test2.html")
        assert (
            web_page_instance.url
            == "https://temeteke.github.io/pyscraper/tests/testdata/test2.html"
        )

    def test_go_02(self, web_page_instance):
        web_page_instance.go(
            "https://temeteke.github.io/pyscraper/tests/testdata/test2.html",
            params={"param": "value"},
        )
        assert (
            web_page_instance.url
            == "https://temeteke.github.io/pyscraper/tests/testdata/test2.html?param=value"
        )

    def test_dump_01(self, web_page_instance):
        files = web_page_instance.dump()
        for f in files:
            assert f.exists()
            f.unlink()

    def test_proxy_01(self, monkeypatch, web_page_class, url):
        host = url.split("/")[2]
        monkeypatch.setenv("HTTP_PROXY", "proxy_url")
        monkeypatch.setenv("HTTPS_PROXY", "proxy_url")
        monkeypatch.setenv("NO_PROXY", f"no_proxy_01,{host}")
        with web_page_class(url):
            pass

    def test_proxy_02(self, monkeypatch, web_page_class, url):
        host = url.split("/")[2]
        monkeypatch.setenv("HTTP_PROXY", "proxy_url")
        monkeypatch.setenv("HTTPS_PROXY", "proxy_url")
        monkeypatch.setenv("NO_PROXY", f"no_proxy_01,no_proxy_02,{host}")
        with web_page_class(url):
            pass


class TestWebPageRequests(MixinTestWebPage, MixinTestWebPageOpenClose):
    @pytest.fixture
    def web_page_class(self):
        return WebPageRequests

    @pytest.fixture
    def web_page_instance(self, web_page_class, url):
        with web_page_class(url) as wp:
            yield wp

    def test_open_twice_closes_previous_response(self, mocker, mock_http_response):
        first = mock_http_response(200, b"<html></html>", url="https://example.com/")
        second = mock_http_response(200, b"<html></html>", url="https://example.com/")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = [first, second]
        page = WebPageRequests("https://example.com/", session=session)
        page.open()
        page.open()
        first.close.assert_called_once()
        assert page.response is second
        page.close()

    def test_open_response_failure_closes_response(self, mocker, mock_http_response):
        response = mock_http_response(200, b"<html></html>", url="https://example.com/")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        page = WebPageRequests("https://example.com/", session=session)
        mocker.patch.object(page, "_after_response", side_effect=RuntimeError("boom"))
        with pytest.raises(RuntimeError, match="boom"):
            page.open()
        response.close.assert_called_once()
        assert page.response is None

    def test_encoding_01(self, web_page_instance):
        assert web_page_instance.encoding == "utf-8"

    def test_encoding_02(self, web_page_instance):
        web_page_instance.encoding = "euc-jp"
        assert web_page_instance.encoding == "euc-jp"

    def test_eq_01(self, web_page_instance, url):
        assert web_page_instance == WebPageRequests(url)

    def test_url_change_while_open_raises(self, web_page_instance):
        with pytest.raises(WebPageError, match="close it first"):
            web_page_instance.url = "https://other.example/"

    def test_params_01(self, url):
        assert WebPageRequests(url, params={"param1": 1}).url == url + "?param1=1"

    def test_bare_param_preserved(self):
        url = "https://example.com/?key"
        assert WebPageRequests(url).url == url

    def test_bare_param_preserved_multiple(self):
        url = "https://example.com/?key&flag"
        assert WebPageRequests(url).url == url

    def test_bare_param_with_value_param_not_lost(self):
        url = "https://example.com/?key=value"
        assert WebPageRequests(url).url == url

    def test_mixed_bare_and_keyvalue(self):
        assert (
            WebPageRequests("https://example.com/?flag&key=value").url
            == "https://example.com/?flag&key=value"
        )

    def test_params_with_existing_query(self):
        assert (
            WebPageRequests("https://example.com/?a=1", params={"b": 2}).url
            == "https://example.com/?a=1&b=2"
        )

    def test_params_preserve_blank_existing_query(self):
        assert (
            WebPageRequests("https://example.com/?key=", params={"b": 2}).url
            == "https://example.com/?key=&b=2"
        )

    def test_params_preserve_bare_existing_query(self):
        assert (
            WebPageRequests("https://example.com/?key", params={"b": 2}).url
            == "https://example.com/?key=&b=2"
        )

    def test_get_html_without_response_encoding(self, mocker, mock_html_response):
        response = mock_html_response("<html><body><p>café</p></body></html>")
        response.encoding = None
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"
            assert page.get_html("//p") == ["<p>café</p>"]
            assert page.get_innerhtml("//p") == ["café"]

    @staticmethod
    def _real_response(html, encoding, content_type):
        content = html.encode(encoding) if isinstance(html, str) else html
        response = requests.Response()
        response.status_code = 200
        response.url = "https://example.com/"
        response.headers["Content-Type"] = content_type
        response._content = content
        response.history = []
        response.encoding = requests.utils.get_encoding_from_headers(response.headers)
        return response

    @pytest.mark.parametrize(
        ("html", "content_encoding", "content_type", "expected_encoding"),
        [
            (
                "<html><body><p>café</p></body></html>",
                "utf-8",
                "text/html",
                "utf-8",
            ),
            (
                "<html><head><meta charset='utf-8'></head><body><p>café</p></body></html>",
                "utf-8",
                "text/html",
                "utf-8",
            ),
            (
                "<html><head><meta charset='euc-jp'></head><body><p>café</p></body></html>",
                "euc-jp",
                "text/html",
                "euc-jp",
            ),
            (
                '<html><head><meta http-equiv="Content-Type" '
                'content="text/html; charset=euc-jp"></head><body><p>café</p></body></html>',
                "euc-jp",
                "text/html",
                "euc-jp",
            ),
            (
                "<html><body><p>café</p></body></html>",
                "euc-jp",
                "text/html; charset=euc-jp",
                "euc-jp",
            ),
            (
                "<html><body><p>café</p></body></html>",
                "utf-16-le",
                "text/html; charset=utf-16le",
                "utf-16-le",
            ),
            (
                "<html><body><p>café</p></body></html>",
                "utf-16-be",
                "text/html; charset=utf-16be",
                "utf-16-be",
            ),
            (
                '<?xml version="1.0" encoding="UTF-8"?><html><body><p>café</p></body></html>',
                "utf-8",
                "application/xhtml+xml; charset=utf-8",
                "utf-8",
            ),
            (
                '<?xml version="1.0" encoding="UTF-8"?><html><body><p>café</p></body></html>',
                "utf-8",
                "application/xhtml+xml",
                "utf-8",
            ),
            (
                '<?xml version="1.0" encoding="euc-jp"?><html><body><p>café</p></body></html>',
                "euc-jp",
                "application/xhtml+xml",
                "euc-jp",
            ),
        ],
    )
    def test_html_encoding_detection_with_real_response(
        self, mocker, html, content_encoding, content_type, expected_encoding
    ):
        response = self._real_response(html, content_encoding, content_type)
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == expected_encoding
            assert "café" in page.html
            assert page.get("//p")[0].text == "café"
            assert page.get_html("//p") == ["<p>café</p>"]
            assert page.get_innerhtml("//p") == ["café"]

    def test_explicit_encoding_overrides_detected_meta_charset(self, mocker):
        response = self._real_response(
            "<html><head><meta charset='utf-8'></head><body><p>café</p></body></html>",
            "utf-8",
            "text/html",
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            page.encoding = "latin-1"
            assert page.encoding == "iso8859-1"
            assert "cafÃ©" in page.html
            assert page.get("//p")[0].text == "cafÃ©"

    @pytest.mark.parametrize(
        "body",
        [
            '<!-- <meta charset="iso-8859-1"> -->'
            "<html><head><meta charset='utf-8'></head><body><p>café</p></body></html>",
            "<html><head><script>var x='<meta charset=iso-8859-1>';</script>"
            "<meta charset='utf-8'></head><body><p>café</p></body></html>",
            "<html><head><meta name='description' content='Use charset=iso-8859-1'>"
            "<meta charset='utf-8'></head><body><p>café</p></body></html>",
            "<html><head><meta data-charset='iso-8859-1'>"
            "<meta charset='utf-8'></head><body><p>café</p></body></html>",
        ],
    )
    def test_document_charset_sniffing_ignores_decoys(self, mocker, body):
        response = self._real_response(body, "utf-8", "text/html")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    def test_content_type_x_charset_is_ignored(self, mocker):
        response = self._real_response(
            "<html><body><p>café</p></body></html>",
            "utf-8",
            "text/html; x-charset=iso-8859-1",
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    def test_bom_takes_priority_over_wrong_header_charset(self, mocker):
        import codecs

        content = codecs.BOM_UTF8 + ("<html><body><p>café</p></body></html>".encode("utf-8"))
        response = self._real_response(content, "utf-8", "text/html; charset=iso-8859-1")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    def test_encoding_normalizes_codec_aliases(self, mocker):
        response = self._real_response(
            "<html><body><p>café</p></body></html>", "utf-8", "text/html"
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            page.encoding = "cp65001"
            assert page.encoding == "utf-8"
            assert page.get_html("//p") == ["<p>café</p>"]
            page.encoding = "rot_13"
            assert page.encoding == "utf-8"
            assert page.get_html("//p") == ["<p>café</p>"]

    @pytest.mark.parametrize(
        "content",
        [None, "<html><body><p>café</p></body></html>"],
    )
    def test_encoding_handles_non_bytes_response_content(self, content):
        from types import SimpleNamespace

        page = WebPageRequests("https://example.com/")
        page.response = SimpleNamespace(
            content=content,
            headers={},
            encoding=None,
            text="<html><body><p>café</p></body></html>",
            url="https://example.com/",
        )
        assert page.encoding == "utf-8"
        assert page.get_html("//p") == ["<p>café</p>"]

    def test_encoding_survives_apparent_encoding_error(self):
        from types import SimpleNamespace

        class BadApparent(SimpleNamespace):
            @property
            def apparent_encoding(self):
                raise TypeError("no charset detection")

        page = WebPageRequests("https://example.com/")
        page.response = BadApparent(
            content="<html><body><p>café</p></body></html>".encode(),
            headers={},
            encoding=None,
            text="",
            url="https://example.com/",
        )
        assert page.encoding == "utf-8"
        assert page.get_html("//p") == ["<p>café</p>"]

    def test_explicit_iso_8859_1_meta_is_honored_without_apparent(self):
        from types import SimpleNamespace

        body = (
            "<html><head><meta charset='iso-8859-1'></head><body><p>café</p></body></html>"
        ).encode("latin-1")
        page = WebPageRequests("https://example.com/")
        page.response = SimpleNamespace(
            content=body,
            headers={"Content-Type": "text/html"},
            encoding=None,
            text="",
            url="https://example.com/",
        )
        assert page.encoding == "iso8859-1"
        assert page.get("//p")[0].text == "café"
        assert page.get_html("//p") == ["<p>café</p>"]

    def test_explicit_endian_encoding_without_header_charset(self, mocker):
        response = self._real_response(
            "<html><body><p>café</p></body></html>",
            "utf-16-le",
            "text/html",
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests(
            "https://example.com/", encoding="utf-16-le", session=session
        ) as page:
            assert page.encoding == "utf-16-le"
            assert page.get("//p")[0].text == "café"
            assert page.get_html("//p") == ["<p>café</p>"]

    def test_encoding_cache_tracks_response_mutation(self, mocker):
        response = self._real_response(
            "<html><body><p>café</p></body></html>", "utf-8", "text/html"
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            response.headers["Content-Type"] = "text/html; charset=euc-jp"
            assert page.encoding == "euc-jp"

    @pytest.mark.parametrize("bad_encoding", ["idna", "punycode", "unicode_escape"])
    def test_unusable_codecs_fall_back_to_utf8(self, mocker, bad_encoding):
        meta_body = (
            f"<html><head><meta charset='{bad_encoding}'></head><body><p>café</p></body></html>"
        )
        for response in (
            self._real_response(meta_body, "utf-8", "text/html"),
            self._real_response(
                "<html><body><p>café</p></body></html>",
                "utf-8",
                f"text/html; charset={bad_encoding}",
            ),
        ):
            session = mocker.Mock()
            session.headers = {}
            session.cookies = {}
            session.get.return_value = response
            with WebPageRequests("https://example.com/", session=session) as page:
                assert page.encoding == "utf-8"
                assert page.get("//p")[0].text == "café"

        response = self._real_response(
            "<html><body><p>café</p></body></html>", "utf-8", "text/html"
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests(
            "https://example.com/", encoding=bad_encoding, session=session
        ) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    @pytest.mark.parametrize(
        ("encoding", "bom"),
        [
            ("utf-8", b"\xef\xbb\xbf"),
            ("utf-16-le", b"\xff\xfe"),
            ("utf-16-be", b"\xfe\xff"),
            ("utf-32-le", b"\xff\xfe\x00\x00"),
            ("utf-32-be", b"\x00\x00\xfe\xff"),
        ],
    )
    def test_explicit_endian_encoding_strips_bom(self, mocker, encoding, bom):
        document = ('<?xml version="1.0"?><html><body><p>café</p></body></html>').encode(encoding)
        response = self._real_response(bom + document, "utf-8", "text/html")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        with WebPageRequests("https://example.com/", encoding=encoding, session=session) as page:
            assert page.encoding == encoding
            assert not page.html.startswith("\ufeff")
            assert page.get("//p")[0].text == "café"
            assert page.get_html("//p") == ["<p>café</p>"]

    def test_encoding_cache_handles_mutable_bytearray(self):
        from types import SimpleNamespace

        body = bytearray(
            "<html><head><meta charset='utf-8'></head><body><p>café</p></body></html>".encode()
        )
        page = WebPageRequests("https://example.com/")
        page.response = SimpleNamespace(
            content=body,
            headers={"Content-Type": "text/html"},
            encoding=None,
            text="",
            url="https://example.com/",
        )
        assert page.encoding == "utf-8"
        start = body.index(b"utf-8")
        body[start : start + 5] = b"ascii"
        assert page.encoding == "ascii"

    def test_dump_01(self, web_page_instance):
        files = web_page_instance.dump()
        assert isinstance(files, list)
        assert files
        for f in files:
            assert f.exists()
            f.unlink()

    def test_dump_with_file_stem(self, web_page_instance):
        files = web_page_instance.dump(file_stem="requests_dump")
        assert files
        assert files[0].name == "requests_dump.html"
        for f in files:
            f.unlink()

    def test_dump_html_with_file_stem(self, tmp_path, monkeypatch):
        from pyscraper.webpage.helpers import dump_html

        monkeypatch.chdir(tmp_path)
        path = dump_html("<html></html>", file_stem="page_dump")
        assert path.resolve() == (tmp_path / "page_dump.html").resolve()
        assert path.exists()

    def test_headers_close(self, web_page_class):
        assert (
            web_page_class("https://httpbin.org/headers", headers={"test": "test"}).headers["test"]
            == "test"
        )

    def test_headers_open(self, web_page_class):
        with web_page_class("https://httpbin.org/headers", headers={"test": "test"}) as wp:
            assert wp.headers["test"] == "test"

    def test_session(self, web_page_class):
        session = requests.Session()
        session.headers["test"] = "test"
        assert (
            web_page_class("https://httpbin.org/headers", session=session).headers["test"]
            == "test"
        )

    def _exists_session(self, mocker, mock_http_response, status_code):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(
            status_code, b"<html></html>", url="https://example.com/"
        )
        return session

    def test_exists_true(self, mocker, mock_http_response):
        session = self._exists_session(mocker, mock_http_response, 200)
        page = WebPageRequests("https://example.com/", session=session)

        assert page.exists() is True
        assert page.response is None
        session.get.assert_called_once()

    def test_exists_false_client_error(self, mocker, mock_http_response):
        session = self._exists_session(mocker, mock_http_response, 404)
        page = WebPageRequests("https://example.com/", session=session)

        assert page.exists() is False
        assert page.response is None

    def test_exists_server_error_carries_status_code(self, mocker, mock_http_response):
        session = self._exists_session(mocker, mock_http_response, 503)
        page = WebPageRequests("https://example.com/", session=session)

        with pytest.raises(WebPageError) as exc:
            page.exists()

        assert exc.value.status_code == 503
        assert page.response is None

    def test_exists_open_reuses_response(self, mocker, mock_http_response):
        session = self._exists_session(mocker, mock_http_response, 200)
        page = WebPageRequests("https://example.com/", session=session)
        page.open()
        response = page.response

        assert page.exists() is True
        assert page.response is response
        session.get.assert_called_once()
        page.close()

    def test_exists_open_client_error_reuses_response(self, mocker, mock_http_response):
        session = self._exists_session(mocker, mock_http_response, 404)
        page = WebPageRequests("https://example.com/", session=session)
        page.open()
        response = page.response

        assert page.exists() is False
        assert page.response is response
        session.get.assert_called_once()
        page.close()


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


@pytest.mark.integration
class TestWebPageCurl(MixinTestWebPage):
    """Integration tests for WebPageCurl using actual curl command.

    WebPageCurl is a thin wrapper around subprocess.run(['curl', '--', url]).
    These tests execute real curl commands and may fail in environments
    where test URLs are inaccessible (e.g., firewall restrictions).

    Run with: pytest tests/test_webpage.py::TestWebPageCurl -m integration -v
    """

    @pytest.fixture
    def web_page_class(self):
        return WebPageCurl

    @pytest.fixture
    def web_page_instance(self, web_page_class, url):
        with web_page_class(url) as wp:
            yield wp


class TestWebPageCurlCommand:
    """Unit checks for how WebPageCurl invokes curl (no real network)."""

    def test_html_passes_check_and_captures_stderr(self):
        with patch("pyscraper.webpage.curl.subprocess.run") as run:
            run.return_value.stdout = b"<html></html>"
            assert WebPageCurl("https://example.com").html == "<html></html>"
        assert run.call_args.args[0] == ["curl", "--", "https://example.com"]
        kwargs = run.call_args.kwargs
        assert kwargs["check"] is True
        assert kwargs["stderr"] == subprocess.PIPE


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
            with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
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
            with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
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

        from pyscraper.webpage.selenium import _HTML_SERIALIZE_SCRIPT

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
        assert not hasattr(WebPageSeleniumChrome, "set_cookies_from_file")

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
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env)
        options = mock_remote.call_args.kwargs["options"]
        assert options.proxy.httpProxy == "proxy.example:3128"
        assert options.proxy.sslProxy == "proxy.example:3128"

    def test_local_chrome_proxy_from_env(self, selenium_env):
        with selenium_env(
            {"HTTP_PROXY": "http://proxy.example:3128", "HTTPS_PROXY": "http://proxy.example:3128"}
        ):
            with patch("pyscraper.webpage.selenium.webdriver.Chrome") as mock_chrome:
                WebPageSeleniumChrome("http://example.com")._create_driver()
        options = mock_chrome.call_args.kwargs["options"]
        assert options.proxy.httpProxy == "proxy.example:3128"
        assert options.proxy.sslProxy == "proxy.example:3128"

    def test_local_firefox_proxy_from_env(self, selenium_env):
        with selenium_env(
            {"HTTP_PROXY": "http://proxy.example:3128", "HTTPS_PROXY": "http://proxy.example:3128"}
        ):
            with patch("pyscraper.webpage.selenium.webdriver.Firefox") as mock_firefox:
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
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        options = self._remote_options(mock_remote)
        assert options.capabilities["grid:profile"] == "fixed-profile"
        assert options.capabilities["se:name"] == "my-session"

    def test_firefox_grid_profile_argument(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "-profile" in options.arguments
        assert "/tmp/arg-profile" in options.arguments

    def test_firefox_grid_ignores_legacy_profile_env(self, selenium_driver):
        env = {
            "SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub",
            "SELENIUM_FIREFOX_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env)
        options = self._remote_options(mock_remote)
        assert "-profile" not in options.arguments

    def test_firefox_grid_profile_argument_precedence(self, selenium_driver):
        env = {
            "SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub",
            "SELENIUM_FIREFOX_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "-profile" in options.arguments
        assert "/tmp/arg-profile" in options.arguments
        assert "/tmp/env-profile" not in options.arguments

    def test_chrome_grid_capabilities(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        caps = {"grid:profile": "fixed-profile", "se:name": "my-session"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, capabilities=caps)
        options = self._remote_options(mock_remote)
        assert options.capabilities["grid:profile"] == "fixed-profile"
        assert options.capabilities["se:name"] == "my-session"

    def test_chrome_grid_language_argument(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, language="ja")
        options = self._remote_options(mock_remote)
        assert "--lang=ja" in options.arguments

    def test_chrome_local_language_argument(self, selenium_driver):
        with patch("pyscraper.webpage.selenium.webdriver.Chrome") as mock_chrome:
            selenium_driver(WebPageSeleniumChrome, language="ja")
        mock_chrome.assert_called_once()
        _, kwargs = mock_chrome.call_args
        assert "--lang=ja" in kwargs["options"].arguments

    def test_chrome_grid_profile_argument(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "--user-data-dir=/tmp/arg-profile" in options.arguments

    def test_chrome_grid_ignores_legacy_profile_env(self, selenium_driver):
        env = {
            "SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub",
            "SELENIUM_CHROME_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env)
        options = self._remote_options(mock_remote)
        assert "--user-data-dir=/tmp/env-profile" not in options.arguments

    def test_chrome_grid_profile_argument_precedence(self, selenium_driver):
        env = {
            "SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub",
            "SELENIUM_CHROME_PROFILE": "/tmp/env-profile",
        }
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, profile="/tmp/arg-profile")
        options = self._remote_options(mock_remote)
        assert "--user-data-dir=/tmp/arg-profile" in options.arguments
        assert "--user-data-dir=/tmp/env-profile" not in options.arguments

    def test_chrome_grid_node_and_profile_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote"):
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
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, node="cf")
        options = self._remote_options(mock_remote)
        assert options.capabilities["pyscraper:node"] == "cf"

    def test_chrome_grid_node_capability(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumChrome, env, node="cf")
        options = self._remote_options(mock_remote)
        assert options.capabilities["pyscraper:node"] == "cf"

    def test_chrome_local_profile(self, selenium_driver):
        with patch("pyscraper.webpage.selenium.webdriver.Chrome") as mock_chrome:
            selenium_driver(WebPageSeleniumChrome, profile="/tmp/local-profile")
        mock_chrome.assert_called_once()
        _, kwargs = mock_chrome.call_args
        assert "--user-data-dir=/tmp/local-profile" in kwargs["options"].arguments

    def test_chrome_local_no_profile(self, selenium_driver):
        with patch("pyscraper.webpage.selenium.webdriver.Chrome") as mock_chrome:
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
            with patch("pyscraper.webpage.selenium.webdriver.Firefox") as mock_firefox:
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
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(
                WebPageSeleniumFirefox, env, capabilities=caps, page_load_strategy="none"
            )
        options = self._remote_options(mock_remote)
        assert options.capabilities["pageLoadStrategy"] == "none"

    def test_chrome_grid_page_load_strategy_argument_wins(self, selenium_driver):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        caps = {"pageLoadStrategy": "eager"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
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
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        options = self._remote_options(mock_remote)
        assert options.proxy.httpProxy == "proxy.example:80"

    def test_firefox_grid_language_argument_wins(self, selenium_driver):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"moz:firefoxOptions": {"prefs": {"intl.accept_languages": "en"}}}
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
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
        with patch("pyscraper.webpage.selenium.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert any("moz:firefoxOptions" in record.message for record in caplog.records)

    def test_chrome_grid_reserved_key_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_CHROME_URL": "http://chrome:9515/wd/hub"}
        caps = {"goog:chromeOptions": {"binary": "/custom/chrome"}}
        with patch("pyscraper.webpage.selenium.webdriver.Remote"):
            selenium_driver(WebPageSeleniumChrome, env, capabilities=caps)
        assert any("goog:chromeOptions" in record.message for record in caplog.records)

    def test_firefox_grid_proxy_key_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"proxy": {"proxyType": "system"}}
        with patch("pyscraper.webpage.selenium.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert any(repr("proxy") in record.message for record in caplog.records)

    def test_firefox_grid_non_json_value_warns(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"weird": {1, 2}}
        with patch("pyscraper.webpage.selenium.webdriver.Remote"):
            selenium_driver(WebPageSeleniumFirefox, env, capabilities=caps)
        assert any("not JSON serializable" in record.message for record in caplog.records)

    def test_firefox_grid_normal_key_no_warning(self, selenium_driver, caplog):
        env = {"SELENIUM_FIREFOX_URL": "http://firefox:4444/wd/hub"}
        caps = {"grid:profile": "fixed-profile"}
        with patch("pyscraper.webpage.selenium.webdriver.Remote"):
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
        with patch("pyscraper.webpage.selenium.webdriver.Remote") as mock_remote:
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
        mocker.patch("pyscraper.webpage.selenium.webdriver.FirefoxProfile", return_value=profile)
        mocker.patch(
            "pyscraper.webpage.selenium.webdriver.FirefoxOptions.profile",
            new_callable=PropertyMock,
            side_effect=AttributeError("profile setter unavailable"),
        )
        with patch("pyscraper.webpage.selenium.webdriver.Firefox") as mock_firefox:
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
        mocker.patch("pyscraper.webpage.selenium.WebDriverWait.until", side_effect=timeout)
        with pytest.raises(WebPageTimeoutError) as exc:
            SeleniumWebPageElement(element).click(timeout=1)
        assert exc.value.__cause__ is timeout
        element.click.assert_not_called()

    def test_page_click_preserves_selenium_timeout(self, mocker):
        page = WebPageSeleniumFirefox()
        page.driver = mocker.Mock()
        timeout = TimeoutException("not clickable")
        mocker.patch("pyscraper.webpage.selenium.WebDriverWait.until", side_effect=timeout)
        with pytest.raises(WebPageTimeoutError) as exc:
            page.click("//a", timeout=0)
        assert exc.value.__cause__ is timeout
        page.driver.find_element.return_value.click.assert_not_called()


class TestWebPageMutableDefaults:
    def test_request_headers_not_shared(self):
        w1 = WebPageRequests("https://a.com")
        w2 = WebPageRequests("https://b.com")
        w1.request_headers["X"] = "1"
        assert "X" not in w2.request_headers

    def test_cookies_not_shared(self):
        from pyscraper import Cookie

        w1 = WebPageRequests("https://a.com", cookies={"session": "abc"})
        w2 = WebPageRequests("https://b.com", cookies={"other": "1"})
        assert w1.cookies.get_dict() == {"session": "abc"}
        assert w2.cookies.get_dict() == {"other": "1"}
        view = w1.cookies
        view.add(Cookie("mutated", "1", domain="a.com"))
        assert "mutated" not in w1.cookies.get_dict()


class TestWebPageElementInnerText:
    def test_inner_text_includes_child_tail(self):
        import lxml.html

        from pyscraper.webpage import WebPageElement

        html = "<div>Hello <b>World</b> and more</div>"
        element = lxml.html.fromstring(html)
        wp_element = WebPageElement(element)
        assert "and more" in wp_element.inner_text

    def test_inner_text_includes_nested_text(self):
        import lxml.html

        from pyscraper.webpage import WebPageElement

        html = "<div>Hello <b><i>deep</i> world</b></div>"
        element = lxml.html.fromstring(html)
        assert WebPageElement(element).inner_text == "Hello deep world"

    def test_outer_html_excludes_tail(self):
        import lxml.html

        from pyscraper.webpage import WebPageElement, WebPageParserMixin

        class Page(WebPageParserMixin):
            html = "<div><p>inside</p>outside</div>"

        assert Page().get_html("//p") == ["<p>inside</p>"]
        element = lxml.html.fromstring("<div><p>inside</p>outside</div>")
        assert WebPageElement(element.find("p")).html == "<p>inside</p>"

    def test_inner_html_includes_child_tail(self):
        import lxml.html

        from pyscraper.webpage import WebPageElement

        html = "<div>Hello <b>World</b> and more</div>"
        element = lxml.html.fromstring(html)
        wp_element = WebPageElement(element)
        assert "and more" in wp_element.inner_html

    def test_inner_html_escapes_text_nodes(self):
        import lxml.html

        from pyscraper.webpage import WebPageElement
        from pyscraper.webpage.base import WebPageParserMixin

        html = "<html><body><div>x &lt; y &amp; z &gt; w <b>a &amp; b</b></div></body></html>"
        element = lxml.html.fromstring(html).xpath("//div")[0]
        expected = "x &lt; y &amp; z &gt; w <b>a &amp; b</b>"
        assert WebPageElement(element).inner_html == expected

        Page = type("Page", (WebPageParserMixin,), {"html": html})
        page = Page()
        assert page.get_innerhtml("//div") == [expected]

    @pytest.mark.parametrize(
        ("method_name", "expected"),
        [
            ("get_html", ["<p>ok</p>"]),
            ("get_innerhtml", ["ok"]),
            ("xpath", ["ok"]),
        ],
    )
    def test_parser_evaluates_lxml_html_once(self, method_name, expected):
        from pyscraper.webpage.base import WebPageParserMixin

        class CountingPage(WebPageParserMixin):
            html = "<html><body><p>ok</p></body></html>"
            calls = 0

            @property
            def lxml_html(self):
                type(self).calls += 1
                return super().lxml_html

        page = CountingPage()
        xpath = "//p/text()" if method_name == "xpath" else "//p"
        assert getattr(page, method_name)(xpath) == expected
        assert CountingPage.calls == 1

    def test_unicode_output_encoding_falls_back_to_utf8(self):
        import lxml.html

        from pyscraper.webpage import WebPageElement

        element = WebPageElement(lxml.html.fromstring("<p>café</p>"), encoding="unicode")
        assert element.html == "<p>café</p>"
        assert element.inner_html == "café"


class TestWebPageParserXMLDeclarationOnly:
    def test_xml_declaration_only_returns_empty_results(self):
        from pyscraper.webpage.base import WebPageParserMixin

        class Page(WebPageParserMixin):
            html = "<?xml version='1.0'?>"

        page = Page()
        assert page.lxml_html is None
        assert page.get("//p") == []
        assert page.get_html("//p") == []
        assert page.get_innerhtml("//p") == []

    def test_xml_declaration_is_removed_but_stylesheet_pi_is_kept(self):
        from pyscraper.webpage.base import _XML_DECLARATION_RE, _parse_html

        declaration = '<?xml version="1.0" encoding="UTF-8"?><html><body><p>ok</p></body></html>'
        assert _parse_html(declaration).xpath("string(//p)") == "ok"

        stylesheet = "<?xml-stylesheet type='text/xsl' href='s.xsl'?><p>ok</p>"
        assert _XML_DECLARATION_RE.sub("", stylesheet, count=1) == stylesheet


class TestWebPageGetInnerhtml:
    def test_get_innerhtml_includes_child_tail(self, url):
        with WebPageRequests(url) as wp:
            results = wp.get_innerhtml("//p")
            assert results
            for result in results:
                assert isinstance(result, str)
