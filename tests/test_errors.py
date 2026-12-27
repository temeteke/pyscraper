import subprocess

import pytest
import requests
import selenium.common.exceptions
import urllib3.exceptions

from pyscraper import (
    HlsFile,
    HlsFileError,
    PyscraperError,
    WebFile,
    WebFileClientError,
    WebFileConnectionError,
    WebFileConnectTimeoutError,
    WebFileError,
    WebFileProxyError,
    WebFileReadTimeoutError,
    WebFileRedirectError,
    WebFileRequestError,
    WebFileRequestTimeoutError,
    WebFileResponseError,
    WebFileSeekError,
    WebFileServerError,
    WebFileSSLError,
)
from pyscraper.webpage import (
    WebPageBrowserError,
    WebPageClickInterceptedError,
    WebPageClientError,
    WebPageConnectionError,
    WebPageConnectTimeoutError,
    WebPageError,
    WebPageNoSuchElementError,
    WebPageProxyError,
    WebPageReadTimeoutError,
    WebPageRedirectError,
    WebPageRequestError,
    WebPageRequestTimeoutError,
    WebPageResponseError,
    WebPageServerError,
    WebPageSSLError,
    WebPageStaleElementReferenceError,
    WebPageTimeoutError,
)
from pyscraper.webpage.curl import WebPage as WebPageCurl
from pyscraper.webpage.requests import WebPage as WebPageRequests
from pyscraper.webpage.selenium.base import SeleniumWebPageElement
from pyscraper.webpage.selenium.firefox import WebPage as WebPageSeleniumFirefox


class TestPyscraperErrorBase:
    def test_common_base_catches_all_three_families(self):
        assert issubclass(WebPageError, PyscraperError)
        assert issubclass(WebFileError, PyscraperError)
        assert issubclass(HlsFileError, PyscraperError)

    def test_existing_except_still_works(self):
        with pytest.raises(WebPageError):
            raise WebPageTimeoutError("timeout")
        with pytest.raises(WebFileError):
            raise WebFileClientError("client")
        with pytest.raises(HlsFileError):
            raise HlsFileError("hls")

    def test_cross_family_catch(self):
        for exc in (
            WebPageTimeoutError("t"),
            WebFileClientError("c"),
            HlsFileError("h"),
        ):
            with pytest.raises(PyscraperError):
                raise exc

    def test_exported_from_package(self):
        import pyscraper

        assert pyscraper.PyscraperError is PyscraperError
        assert "PyscraperError" in pyscraper.__all__

    def test_status_code_defaults_to_none(self):
        assert PyscraperError("x").status_code is None
        assert WebPageError("x").status_code is None
        assert WebFileError("x").status_code is None
        assert HlsFileError("x").status_code is None


class TestResponseErrorHierarchy:
    def test_webpage_response_hierarchy(self):
        assert issubclass(WebPageResponseError, WebPageError)
        assert issubclass(WebPageClientError, WebPageResponseError)
        assert issubclass(WebPageServerError, WebPageResponseError)
        assert not issubclass(WebPageTimeoutError, WebPageRequestError)

        exc = WebPageClientError("HTTP 404", status_code=404, url="https://example.com/")
        assert exc.status_code == 404
        assert exc.url == "https://example.com/"

    def test_webfile_response_hierarchy(self):
        assert issubclass(WebFileResponseError, WebFileError)
        assert issubclass(WebFileClientError, WebFileResponseError)
        assert issubclass(WebFileServerError, WebFileResponseError)

        exc = WebFileServerError("HTTP 503", status_code=503, url="https://example.com/f")
        assert exc.status_code == 503
        assert exc.url == "https://example.com/f"

    def test_direct_construction_remains_compatible(self):
        assert WebFileClientError("client").status_code is None
        assert WebFileClientError("client").url is None
        assert WebPageClientError("client").status_code is None

    @pytest.mark.parametrize("derived", [WebPageSSLError, WebPageProxyError])
    def test_webpage_connection_catches_derived(self, derived):
        assert issubclass(derived, WebPageConnectionError)
        with pytest.raises(WebPageConnectionError):
            raise derived("failure")

    @pytest.mark.parametrize(
        "derived",
        [
            WebPageRequestTimeoutError,
            WebPageConnectTimeoutError,
            WebPageReadTimeoutError,
        ],
    )
    def test_webpage_timeout_is_not_connection_error(self, derived):
        assert issubclass(derived, WebPageRequestTimeoutError)
        assert issubclass(derived, WebPageRequestError)
        assert not issubclass(derived, WebPageConnectionError)
        with pytest.raises(WebPageRequestTimeoutError):
            raise derived("failure")

    @pytest.mark.parametrize(
        "derived",
        [
            WebPageRequestError,
            WebPageConnectionError,
            WebPageSSLError,
            WebPageProxyError,
            WebPageRequestTimeoutError,
            WebPageConnectTimeoutError,
            WebPageReadTimeoutError,
            WebPageRedirectError,
        ],
    )
    def test_webpage_request_error_catches_transport(self, derived):
        assert issubclass(derived, WebPageRequestError)
        with pytest.raises(WebPageRequestError):
            raise derived("failure")

    @pytest.mark.parametrize(
        "derived",
        [
            WebPageRedirectError,
            WebPageResponseError,
            WebPageClientError,
            WebPageServerError,
        ],
    )
    def test_webpage_error_catches_new_families(self, derived):
        assert issubclass(derived, WebPageError)
        with pytest.raises(WebPageError):
            raise derived("failure")

    @pytest.mark.parametrize("derived", [WebFileSSLError, WebFileProxyError])
    def test_webfile_connection_catches_derived(self, derived):
        assert issubclass(derived, WebFileConnectionError)
        with pytest.raises(WebFileConnectionError):
            raise derived("failure")

    @pytest.mark.parametrize(
        "derived",
        [
            WebFileRequestTimeoutError,
            WebFileConnectTimeoutError,
            WebFileReadTimeoutError,
        ],
    )
    def test_webfile_timeout_is_not_connection_error(self, derived):
        assert issubclass(derived, WebFileRequestTimeoutError)
        assert issubclass(derived, WebFileRequestError)
        assert not issubclass(derived, WebFileConnectionError)
        with pytest.raises(WebFileRequestTimeoutError):
            raise derived("failure")

    @pytest.mark.parametrize(
        "derived",
        [
            WebFileRequestError,
            WebFileConnectionError,
            WebFileSSLError,
            WebFileProxyError,
            WebFileRequestTimeoutError,
            WebFileConnectTimeoutError,
            WebFileReadTimeoutError,
            WebFileRedirectError,
        ],
    )
    def test_webfile_request_error_catches_transport(self, derived):
        assert issubclass(derived, WebFileRequestError)
        with pytest.raises(WebFileRequestError):
            raise derived("failure")

    @pytest.mark.parametrize(
        "derived",
        [
            WebFileRedirectError,
            WebFileResponseError,
            WebFileClientError,
            WebFileServerError,
        ],
    )
    def test_webfile_error_catches_new_families(self, derived):
        assert issubclass(derived, WebFileError)
        with pytest.raises(WebFileError):
            raise derived("failure")

    def test_new_errors_exported(self):
        import pyscraper
        import pyscraper.webfile as webfile
        import pyscraper.webpage as webpage

        for name in (
            "WebPageRequestError",
            "WebPageSSLError",
            "WebPageProxyError",
            "WebPageRequestTimeoutError",
            "WebPageConnectTimeoutError",
            "WebPageReadTimeoutError",
            "WebPageRedirectError",
            "WebPageResponseError",
            "WebPageClientError",
            "WebPageServerError",
        ):
            assert name in pyscraper.__all__
            assert getattr(pyscraper, name) is getattr(webpage, name)
            assert name in webpage.__all__
            assert getattr(webpage.errors, name).__module__ == "pyscraper.webpage.errors"

        for name in (
            "WebFileRequestError",
            "WebFileSSLError",
            "WebFileProxyError",
            "WebFileRequestTimeoutError",
            "WebFileConnectTimeoutError",
            "WebFileReadTimeoutError",
            "WebFileRedirectError",
            "WebFileResponseError",
        ):
            assert name in pyscraper.__all__
            assert getattr(pyscraper, name) is getattr(webfile, name)
            assert name in webfile.__all__
            assert getattr(webfile.errors, name).__module__ == "pyscraper.webfile.errors"

    def test_webpage_errors_are_not_reexported_from_base(self):
        import pyscraper.webpage.base as base

        assert not hasattr(base, "WebPageError")
        assert not hasattr(base, "WebPageConnectionError")


class TestSeleniumClickTranslation:
    @pytest.mark.parametrize(
        ("selenium_exc", "expected"),
        [
            (
                selenium.common.exceptions.ElementClickInterceptedException("intercepted"),
                WebPageClickInterceptedError,
            ),
            (
                selenium.common.exceptions.StaleElementReferenceException("stale"),
                WebPageStaleElementReferenceError,
            ),
            (
                selenium.common.exceptions.WebDriverException("generic"),
                WebPageBrowserError,
            ),
        ],
        ids=["intercepted", "stale", "generic"],
    )
    def test_element_click_translates(self, mocker, selenium_exc, expected):
        element = mocker.Mock()
        element.click.side_effect = selenium_exc
        with pytest.raises(expected) as exc:
            SeleniumWebPageElement(element).click()
        assert isinstance(exc.value, WebPageError)
        assert isinstance(exc.value, PyscraperError)
        assert exc.value.__cause__ is selenium_exc
        assert str(exc.value)

    @pytest.mark.parametrize(
        ("selenium_exc", "expected"),
        [
            (
                selenium.common.exceptions.ElementClickInterceptedException("intercepted"),
                WebPageClickInterceptedError,
            ),
            (
                selenium.common.exceptions.StaleElementReferenceException("stale"),
                WebPageStaleElementReferenceError,
            ),
            (
                selenium.common.exceptions.WebDriverException("generic"),
                WebPageBrowserError,
            ),
            (
                selenium.common.exceptions.TimeoutException("not clickable"),
                WebPageTimeoutError,
            ),
            (
                selenium.common.exceptions.NoSuchElementException("missing"),
                WebPageNoSuchElementError,
            ),
            (
                selenium.common.exceptions.InvalidSelectorException("bad xpath"),
                WebPageBrowserError,
            ),
        ],
        ids=["intercepted", "stale", "generic", "timeout", "no-such-element", "bad-xpath"],
    )
    def test_page_click_translates(self, mocker, selenium_exc, expected):
        page = WebPageSeleniumFirefox()
        page.driver = mocker.Mock()
        page.driver.find_element.side_effect = selenium_exc
        with pytest.raises(expected) as exc:
            page.click("//a")
        assert isinstance(exc.value, WebPageError)
        assert isinstance(exc.value, PyscraperError)
        assert exc.value.__cause__ is selenium_exc
        assert str(exc.value)

    def test_open_translates_webdriver_exception(self, mocker):
        page = WebPageSeleniumFirefox("http://example.com")
        driver = mocker.Mock()
        failure = selenium.common.exceptions.WebDriverException("no session")
        driver.get.side_effect = failure
        page._create_driver = mocker.Mock(return_value=driver)
        with pytest.raises(WebPageBrowserError) as exc:
            page.open()
        assert exc.value.__cause__ is failure
        assert page.driver is None

    def test_open_translates_driver_creation_failure(self, mocker):
        page = WebPageSeleniumFirefox("http://example.com")
        failure = selenium.common.exceptions.SessionNotCreatedException("no grid")
        page._create_driver = mocker.Mock(side_effect=failure)
        with pytest.raises(WebPageBrowserError) as exc:
            page.open()
        assert exc.value.__cause__ is failure
        assert page.driver is None

    @pytest.mark.parametrize("method", ["move_to", "go", "forward", "back", "refresh"])
    def test_navigation_translates(self, mocker, method):
        from selenium.webdriver.common.action_chains import ActionChains

        page = WebPageSeleniumFirefox()
        page.driver = mocker.Mock()
        failure = selenium.common.exceptions.WebDriverException("gone")
        if method == "move_to":
            mocker.patch.object(ActionChains, "move_to_element", side_effect=failure)

            def call():
                page.move_to("//a")
        elif method == "go":
            page.driver.get.side_effect = failure

            def call():
                page.go("https://example.com")
        elif method == "forward":
            page.driver.forward.side_effect = failure

            def call():
                page.forward()
        elif method == "back":
            page.driver.back.side_effect = failure

            def call():
                page.back()
        else:
            page.driver.refresh.side_effect = failure

            def call():
                page.refresh()

        with pytest.raises(WebPageBrowserError) as exc:
            call()
        assert exc.value.__cause__ is failure

    @pytest.mark.parametrize("prop", ["url", "html", "cookies", "user_agent"])
    def test_property_translates(self, mocker, prop):
        page = WebPageSeleniumFirefox("https://example.com")
        page.driver = mocker.Mock()
        failure = selenium.common.exceptions.WebDriverException("crashed")
        if prop == "url":
            mocker.patch.object(
                type(page.driver),
                "current_url",
                new_callable=mocker.PropertyMock,
                side_effect=failure,
                create=True,
            )
        elif prop == "html":
            page.driver.execute_script.side_effect = failure
        elif prop == "cookies":
            page.driver.get_cookies.side_effect = failure
        else:
            page.driver.execute_script.side_effect = failure
        with pytest.raises(WebPageBrowserError) as exc:
            getattr(page, prop)
        assert exc.value.__cause__ is failure

    def test_element_property_translates(self, mocker):
        element = mocker.Mock()
        failure = selenium.common.exceptions.StaleElementReferenceException("gone")
        element.get_attribute.side_effect = failure
        wrapped = SeleniumWebPageElement(element)
        with pytest.raises(WebPageStaleElementReferenceError) as exc:
            _ = wrapped.html
        assert exc.value.__cause__ is failure


class TestStatusCode:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [(403, WebFileClientError), (404, WebFileClientError), (500, WebFileServerError)],
        ids=["403", "404", "500"],
    )
    def test_http_errors_carry_status_code(self, status, expected):
        with pytest.raises(expected) as exc:
            with WebFile(f"https://httpbin.org/status/{status}"):
                pass
        assert exc.value.status_code == status

    def test_connection_error_has_no_status_code(self):
        with pytest.raises(WebFileConnectionError) as exc:
            with WebFile("http://a.temeteke.com"):
                pass
        assert exc.value.status_code is None

    @pytest.mark.parametrize(
        "failure",
        [
            requests.exceptions.Timeout("timed out"),
            requests.exceptions.ConnectTimeout("connect timed out"),
            requests.exceptions.ReadTimeout("read timed out"),
        ],
        ids=["timeout", "connect-timeout", "read-timeout"],
    )
    def test_timeout_is_request_timeout_without_status_code(self, mocker, failure):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = failure
        with pytest.raises(WebFileRequestTimeoutError) as exc:
            with WebFile("https://example.com/file", session=session):
                pass
        assert not isinstance(exc.value, WebFileConnectionError)
        assert exc.value.__cause__ is failure
        assert exc.value.status_code is None

    def test_request_residue_wraps_as_webfile_error(self, mocker):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        failure = requests.exceptions.TooManyRedirects("loop")
        session.get.side_effect = failure
        with pytest.raises(WebFileError) as exc:
            with WebFile("https://example.com/file", session=session):
                pass
        assert exc.value.__cause__ is failure
        assert exc.value.status_code is None

    def test_invalid_url_wraps_as_webfile_error(self, mocker):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        failure = requests.exceptions.InvalidURL("bad url")
        session.get.side_effect = failure
        with pytest.raises(WebFileError) as exc:
            with WebFile("https://example.com/file", session=session):
                pass
        assert exc.value.__cause__ is failure

    @pytest.mark.parametrize(
        ("failure", "expected"),
        [
            (requests.exceptions.ConnectionError("dns"), WebFileConnectionError),
            (requests.exceptions.Timeout("slow"), WebFileRequestTimeoutError),
            (requests.exceptions.ConnectTimeout("slow"), WebFileConnectTimeoutError),
            (requests.exceptions.ReadTimeout("slow"), WebFileReadTimeoutError),
            (requests.exceptions.SSLError("bad cert"), WebFileSSLError),
            (requests.exceptions.ProxyError("proxy"), WebFileProxyError),
            (requests.exceptions.TooManyRedirects("loop"), WebFileRedirectError),
            (requests.exceptions.InvalidURL("bad"), WebFileRequestError),
        ],
        ids=[
            "connection",
            "timeout",
            "connect-timeout",
            "read-timeout",
            "ssl",
            "proxy",
            "redirects",
            "invalid-url",
        ],
    )
    def test_requests_transport_exceptions_are_normalized(self, mocker, failure, expected):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = failure
        with pytest.raises(expected) as exc:
            with WebFile("https://example.com/file", session=session):
                pass
        assert type(exc.value) is expected
        assert exc.value.__cause__ is failure
        assert exc.value.status_code is None

    def test_webpage_response_errors_carry_status_and_url(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(404, b"", {}, "https://example.com/missing")
        with pytest.raises(WebPageClientError) as exc:
            with WebPageRequests(
                "https://example.com/missing",
                session=session,
                raise_for_status=True,
            ):
                pass
        assert exc.value.status_code == 404
        assert exc.value.url == "https://example.com/missing"

    def test_webfile_response_errors_carry_status_and_url(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(503, b"", {}, "https://example.com/file")
        with pytest.raises(WebFileServerError) as exc:
            with WebFile("https://example.com/file", session=session):
                pass
        assert exc.value.status_code == 503
        assert exc.value.url == "https://example.com/file"

    def test_webpage_raise_for_status(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        page = WebPageRequests("https://example.com/", session=session)

        with pytest.raises(WebPageError, match="not opened"):
            page.raise_for_status()

        for status in (200, 301):
            response = mock_http_response(status, b"", {}, "https://example.com/")
            session.get.return_value = response
            page.open()
            assert page.raise_for_status() is None
            response.close.assert_not_called()
            page.close()

        for status, expected in ((404, WebPageClientError), (500, WebPageServerError)):
            response = mock_http_response(status, b"", {}, "https://example.com/err")
            session.get.return_value = response
            page.open()
            with pytest.raises(expected) as exc:
                page.raise_for_status()
            assert type(exc.value) is expected
            assert exc.value.status_code == status
            assert exc.value.url == "https://example.com/err"
            response.close.assert_not_called()
            page.close()

        response = mock_http_response(200, b"", {}, "https://example.com/")
        response.status_code = None
        page.response = response
        assert page.raise_for_status() is None
        page.response = None

    def test_webpage_auto_raise_for_status_closes_response_and_borrowed_session_stays_open(
        self, mocker, mock_http_response
    ):
        response = mock_http_response(503, b"", {}, "https://example.com/err")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        page = WebPageRequests(
            "https://example.com/err",
            session=session,
            raise_for_status=True,
        )
        assert page._raise_for_status is True
        assert callable(page.raise_for_status)

        with pytest.raises(WebPageServerError) as exc:
            page.open()

        assert exc.value.status_code == 503
        assert exc.value.url == "https://example.com/err"
        assert page.response is None
        response.close.assert_called_once()
        session.close.assert_not_called()

    def test_webpage_auto_raise_for_status_uses_translator(self, mocker, mock_http_response):
        class CustomError(Exception):
            pass

        response = mock_http_response(404, b"", {}, "https://example.com/missing")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        seen = []

        def translator(exc, default):
            seen.append((exc, default))
            return CustomError("custom")

        page = WebPageRequests(
            "https://example.com/missing",
            session=session,
            raise_for_status=True,
            exception_translator=translator,
        )

        with pytest.raises(CustomError) as exc:
            page.open()

        assert page.response is None
        response.close.assert_called_once()
        assert len(seen) == 1
        assert isinstance(seen[0][0], WebPageClientError)
        assert seen[0][0] is seen[0][1]
        assert exc.value.__cause__ is seen[0][0]

    @pytest.mark.parametrize("translator", [lambda exc, default: None, lambda exc, default: exc])
    def test_webpage_auto_raise_for_status_preserves_default_translation(
        self, mocker, mock_http_response, translator
    ):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(404, b"", {}, "https://example.com/missing")
        page = WebPageRequests(
            "https://example.com/missing",
            session=session,
            raise_for_status=True,
            exception_translator=translator,
        )

        with pytest.raises(WebPageClientError) as exc:
            page.open()

        assert exc.value.status_code == 404
        assert exc.value.url == "https://example.com/missing"
        assert exc.value.__cause__ is None
        assert page.response is None

    def test_webpage_auto_raise_for_status_closes_owned_session(self, mocker, mock_http_response):
        response = mock_http_response(404, b"", {}, "https://example.com/missing")
        owned_session = mocker.Mock()
        owned_session.headers = {}
        owned_session.cookies = {}
        owned_session.get.return_value = response
        page = WebPageRequests("https://example.com/missing", raise_for_status=True)
        page._create_session = mocker.Mock(return_value=owned_session)

        with pytest.raises(WebPageClientError):
            page.open()

        assert page.session is None
        owned_session.close.assert_called_once()
        assert page.response is None
        response.close.assert_called_once()

    def test_webpage_default_keeps_non_2xx_open(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {"User-Agent": "test"}
        session.cookies = {}
        session.get.return_value = mock_http_response(
            404, b"not found", {}, "https://example.com/missing"
        )
        page = WebPageRequests("https://example.com/missing", session=session)
        page.open()
        assert page.response is not None
        page.close()

    def test_webpage_exists_ignores_auto_raise_for_status_and_translator(
        self, mocker, mock_http_response
    ):
        class CustomError(Exception):
            pass

        class RecordingPage(WebPageRequests):
            def __init__(self, *args, **kwargs):
                self.open_calls = 0
                self.response_calls = 0
                super().__init__(*args, **kwargs)

            def open(self):
                self.open_calls += 1
                return super().open()

            def open_response(self):
                self.response_calls += 1
                return super().open_response()

        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(404, b"", {}, "https://example.com/missing")
        seen = []

        def translator(exc, default):
            seen.append((exc, default))
            return CustomError("custom")

        page = RecordingPage(
            "https://example.com/missing",
            session=session,
            raise_for_status=True,
            exception_translator=translator,
        )
        assert page.exists() is False
        assert page.response is None
        assert page._raise_for_status is True
        assert page.open_calls == 1
        assert page.response_calls == 1
        assert seen == []

    def test_webpage_exists_server_error_returns_false(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(503, b"", {}, "https://example.com/err")
        page = WebPageRequests("https://example.com/err", session=session)
        assert page.exists() is False
        assert page.response is None

    def test_webfile_raise_for_status(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        wf = WebFile("https://example.com/file", session=session)

        with pytest.raises(WebFileError, match="not opened"):
            wf.raise_for_status()

        for status in (200, 301):
            response = mock_http_response(status, b"<html></html>", {}, "https://example.com/file")
            session.get.return_value = response
            wf.open()
            assert wf.raise_for_status() is None
            response.close.assert_not_called()
            wf.close()

        for status, expected in ((404, WebFileClientError), (500, WebFileServerError)):
            response = mock_http_response(status, b"", {}, "https://example.com/err")
            session.get.return_value = response
            wf = WebFile(
                "https://example.com/err",
                session=session,
                raise_for_status=False,
            )
            wf.open()
            with pytest.raises(expected) as exc:
                wf.raise_for_status()
            assert type(exc.value) is expected
            assert exc.value.status_code == status
            assert exc.value.url == "https://example.com/err"
            response.close.assert_not_called()
            wf.close()

    def test_webfile_auto_raise_for_status_default_and_opt_out(self, mocker, mock_http_response):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        response = mock_http_response(404, b"not found", {}, "https://example.com/err")
        session.get.return_value = response

        with pytest.raises(WebFileClientError) as exc:
            with WebFile("https://example.com/err", session=session):
                pass
        assert exc.value.status_code == 404
        assert exc.value.url == "https://example.com/err"
        response.close.assert_called_once()

        session.get.return_value = mock_http_response(
            404, b"not found", {}, "https://example.com/err"
        )
        wf = WebFile(
            "https://example.com/err",
            session=session,
            raise_for_status=False,
        )
        assert wf._raise_for_status is False
        assert callable(wf.raise_for_status)
        wf.open()
        assert wf.response is not None
        wf.close()

    def test_webfile_auto_raise_for_status_closes_owned_session(self, mocker, mock_http_response):
        response = mock_http_response(503, b"", {}, "https://example.com/err")
        owned_session = mocker.Mock()
        owned_session.headers = {}
        owned_session.cookies = {}
        owned_session.get.return_value = response
        wf = WebFile("https://example.com/err")
        wf._create_session = mocker.Mock(return_value=owned_session)

        with pytest.raises(WebFileServerError) as exc:
            wf.open()

        assert exc.value.status_code == 503
        assert exc.value.url == "https://example.com/err"
        assert wf.response is None
        assert wf.session is None
        owned_session.close.assert_called_once()
        response.close.assert_called_once()

    def test_webfile_exists_server_error_returns_false(self, mock_http_response):
        wf = WebFile("https://example.com/file")
        response = mock_http_response(503, b"", {}, "https://example.com/file")
        wf.response = response
        assert wf.exists() is False
        assert wf.response is response

    def test_webfile_raise_for_status_handles_missing_status_code(self, mock_http_response):
        wf = WebFile("https://example.com/file")
        response = mock_http_response(200, b"", {}, "https://example.com/file")
        response.status_code = None
        wf.response = response
        assert wf.raise_for_status() is None

    def test_webfile_exists_ignores_auto_raise_for_status_and_translator(
        self, mocker, mock_http_response
    ):
        class CustomError(Exception):
            pass

        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = mock_http_response(
            404, b"not found", {}, "https://example.com/missing"
        )
        seen = []

        def translator(exc, default):
            seen.append((exc, default))
            return CustomError("custom")

        wf = WebFile(
            "https://example.com/missing",
            session=session,
            raise_for_status=True,
            exception_translator=translator,
        )

        assert wf.exists() is False
        assert wf.response is None
        assert wf._raise_for_status is True
        assert seen == []

        session.get.return_value = mock_http_response(
            503, b"unavailable", {}, "https://example.com/missing"
        )
        assert wf.exists() is False
        assert wf.response is None
        assert seen == []


class _ChunkLengthStub:
    """Minimal response stub for ``InvalidChunkLength``."""

    length_remaining = 0

    def tell(self):
        return 0


class TestWebFileReadErrors:
    @staticmethod
    def _webfile_with_read_failure(mocker, mock_http_response, failure):
        response = mock_http_response(200, b"x" * 16)
        response.raw.read = mocker.Mock(side_effect=failure)
        wf = WebFile("https://example.com/file")
        wf.response = response
        return wf

    @pytest.mark.parametrize(
        ("make_failure", "expected"),
        [
            (
                lambda: urllib3.exceptions.ReadTimeoutError(None, "/", "Read timed out."),
                WebFileReadTimeoutError,
            ),
            (lambda: urllib3.exceptions.TimeoutError("timed out"), WebFileRequestTimeoutError),
            (lambda: urllib3.exceptions.ConnectTimeoutError(), WebFileConnectTimeoutError),
            (
                lambda: urllib3.exceptions.NewConnectionError(None, "refused"),
                WebFileConnectionError,
            ),
            (
                lambda: urllib3.exceptions.NameResolutionError("example.com", None, "dns"),
                WebFileConnectionError,
            ),
            (lambda: urllib3.exceptions.ProtocolError("broken"), WebFileConnectionError),
            (
                lambda: urllib3.exceptions.MaxRetryError(None, "/", "retries"),
                WebFileConnectionError,
            ),
            (lambda: urllib3.exceptions.SSLError("bad cert"), WebFileSSLError),
            (
                lambda: urllib3.exceptions.ProxyError("proxy", OSError("down")),
                WebFileProxyError,
            ),
            (lambda: urllib3.exceptions.IncompleteRead(1, 2), WebFileConnectionError),
            (
                lambda: urllib3.exceptions.InvalidChunkLength(_ChunkLengthStub(), b"z"),
                WebFileConnectionError,
            ),
            (
                lambda: urllib3.exceptions.ResponseNotChunked("not chunked"),
                WebFileError,
            ),
            (lambda: urllib3.exceptions.DecodeError("bad gzip"), WebFileError),
            (
                lambda: urllib3.exceptions.ClosedPoolError(None, "closed"),
                WebFileError,
            ),
            (lambda: urllib3.exceptions.HTTPError("generic"), WebFileError),
        ],
        ids=[
            "read-timeout",
            "timeout",
            "connect-timeout",
            "new-connection",
            "name-resolution",
            "protocol",
            "max-retry",
            "ssl",
            "proxy",
            "incomplete-read",
            "invalid-chunk-length",
            "response-not-chunked",
            "decode",
            "closed-pool",
            "generic-http",
        ],
    )
    def test_read_maps_urllib3_residue(self, mocker, mock_http_response, make_failure, expected):
        failure = make_failure()
        wf = self._webfile_with_read_failure(mocker, mock_http_response, failure)
        with pytest.raises(expected) as exc:
            wf.read()
        assert exc.value.__cause__ is failure
        assert exc.value.status_code is None
        assert type(exc.value) is expected

    def test_read_propagates_non_urllib3_errors(self, mocker, mock_http_response):
        failure = ValueError("programmer error")
        wf = self._webfile_with_read_failure(mocker, mock_http_response, failure)
        with pytest.raises(ValueError) as exc:
            wf.read()
        assert exc.value is failure

    def test_max_retry_reason_is_classified(self, mocker, mock_http_response):
        failure = urllib3.exceptions.MaxRetryError(
            None,
            "/",
            reason=urllib3.exceptions.SSLError("bad cert"),
        )
        wf = self._webfile_with_read_failure(mocker, mock_http_response, failure)
        with pytest.raises(WebFileSSLError) as exc:
            wf.read()
        assert exc.value.__cause__ is failure

    def test_new_connection_is_not_connect_timeout(self, mocker, mock_http_response):
        failure = urllib3.exceptions.NewConnectionError(None, "refused")
        wf = self._webfile_with_read_failure(mocker, mock_http_response, failure)
        with pytest.raises(WebFileConnectionError) as exc:
            wf.read()
        assert type(exc.value) is WebFileConnectionError


class TestWebFileSizeHeader:
    @pytest.mark.parametrize(
        ("status", "headers", "header_name"),
        [
            (200, {"Content-Length": "abc"}, "Content-Length"),
            (206, {"Content-Range": "bytes 0-9/abc"}, "Content-Range"),
            (206, {"Content-Range": "bytes 0-9/"}, "Content-Range"),
            (206, {"Content-Range": "bytes 0-9"}, "Content-Range"),
        ],
        ids=[
            "content-length",
            "content-range",
            "content-range-empty-total",
            "content-range-no-slash",
        ],
    )
    def test_malformed_size_header_raises_webfile_error(
        self, mock_http_response, status, headers, header_name
    ):
        response = mock_http_response(status, b"x" * 10, headers)
        wf = WebFile("https://example.com/file")
        wf.response = response
        with pytest.raises(WebFileError) as exc:
            _ = wf.size
        assert type(exc.value) is WebFileError
        assert exc.value.status_code is None
        assert isinstance(exc.value.__cause__, ValueError)
        assert header_name in str(exc.value)
        assert repr(headers[header_name].split("/")[-1]) in str(exc.value)

    @pytest.mark.parametrize(
        ("status", "headers"),
        [
            (200, {"Content-Length": "-5"}),
            (206, {"Content-Range": "bytes 0-9/-5"}),
        ],
        ids=["content-length", "content-range"],
    )
    def test_negative_size_header_raises_webfile_error(self, mock_http_response, status, headers):
        response = mock_http_response(status, b"x" * 10, headers)
        wf = WebFile("https://example.com/file")
        wf.response = response
        with pytest.raises(WebFileError) as exc:
            _ = wf.size
        assert type(exc.value) is WebFileError
        assert exc.value.status_code is None
        assert exc.value.__cause__ is None

    @pytest.mark.parametrize(
        "content_range",
        [
            "garbage/123",
            "bytes 0-9/100/200",
            "bytes 5-4/10",
            "bytes 0-10/10",
        ],
    )
    def test_structurally_malformed_content_range_raises(self, mock_http_response, content_range):
        response = mock_http_response(206, b"x", {"Content-Range": content_range})
        wf = WebFile("https://example.com/file")
        wf.response = response
        with pytest.raises(WebFileError) as exc:
            _ = wf.size
        assert type(exc.value) is WebFileError
        assert exc.value.status_code is None

    def test_content_range_takes_priority(self, mock_http_response):
        response = mock_http_response(
            206,
            b"x",
            {"Content-Range": "bytes 0-0/123", "Content-Length": "1"},
        )
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size == 123

    def test_content_range_used_when_content_length_is_blank(self, mock_http_response):
        response = mock_http_response(
            206,
            b"x",
            {"Content-Range": "bytes 0-0/123", "Content-Length": "   "},
        )
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size == 123

    def test_content_length_used_without_content_range(self, mock_http_response):
        response = mock_http_response(200, b"x", {"Content-Length": "42"})
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size == 42

    def test_missing_size_headers_returns_none(self, mock_http_response):
        response = mock_http_response(200, b"x")
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size is None

    def test_unknown_content_range_length_returns_none(self, mock_http_response):
        # RFC 9110 allows "*" for an unknown complete-length.
        response = mock_http_response(
            206,
            b"x",
            {"Content-Range": "bytes 0-0/*", "Content-Length": "1"},
        )
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size is None

    @pytest.mark.parametrize(
        ("header", "value"),
        [
            ("Content-Length", ""),
            ("Content-Length", "   "),
            ("Content-Range", ""),
            ("Content-Range", "   "),
        ],
        ids=["length-empty", "length-blank", "range-empty", "range-blank"],
    )
    def test_blank_size_header_is_treated_as_missing(self, mock_http_response, header, value):
        response = mock_http_response(200, b"x", {header: value})
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size is None

    def test_blank_content_range_does_not_fall_back_to_content_length(self, mock_http_response):
        response = mock_http_response(
            206,
            b"x",
            {"Content-Range": "   ", "Content-Length": "42"},
        )
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size is None

    def test_206_without_content_range_returns_none(self, mock_http_response):
        # Content-Length on a 206 is only the partial body length.
        response = mock_http_response(206, b"x", {"Content-Length": "10"})
        wf = WebFile("https://example.com/file")
        wf.response = response
        assert wf.size is None

    def test_size_without_open_raises_error(self):
        wf = WebFile("https://example.com/file")
        with pytest.raises(WebFileError, match="not opened"):
            _ = wf.size

    def test_unknown_total_makes_seek_fail(self, mock_http_response):
        response = mock_http_response(
            206,
            b"x",
            {"Accept-Ranges": "bytes", "Content-Range": "bytes 0-0/*"},
        )
        wf = WebFile("https://example.com/file")
        wf.response = response
        with pytest.raises(WebFileSeekError, match="unknown"):
            wf.seek(0)


class TestWebFileDownloadSize:
    def test_resume_unknown_total_uses_pre_seek_size(self, mocker, mock_http_response, tmp_path):
        content = b"x" * 1024
        temp_file = tmp_path / "file.part"
        temp_file.write_bytes(content[:128])

        initial = mock_http_response(200, content, {"Content-Length": "1024"})
        ranged = mock_http_response(
            206,
            content[128:],
            {"Content-Range": "bytes 128-1023/*", "Content-Length": "896"},
        )

        wf = WebFile("https://example.com/file", directory=tmp_path, file_name="file")
        wf.response = initial

        def fake_seek(offset):
            wf.response = ranged
            return offset

        mocker.patch.object(wf, "seek", side_effect=fake_seek)
        wf._download_known_size(wf, temp_file, None)

        assert temp_file.read_bytes() == content

    def test_resume_unknown_total_still_verifies_expected_size(
        self, mocker, mock_http_response, tmp_path
    ):
        content = b"x" * 1024
        temp_file = tmp_path / "file.part"
        temp_file.write_bytes(content[:128])

        initial = mock_http_response(200, content, {"Content-Length": "1024"})
        # Deliberately short body: verification must still use the pre-seek 1024.
        ranged = mock_http_response(
            206,
            content[128:256],
            {"Content-Range": "bytes 128-255/*", "Content-Length": "128"},
        )

        wf = WebFile("https://example.com/file", directory=tmp_path, file_name="file")
        wf.response = initial

        def fake_seek(offset):
            wf.response = ranged
            return offset

        mocker.patch.object(wf, "seek", side_effect=fake_seek)
        with pytest.raises(WebFileError, match="smaller than expected"):
            wf._download_known_size(wf, temp_file, None)
        assert temp_file.exists()

    def test_resume_progress_callback_uses_pre_seek_total(
        self, mocker, mock_http_response, tmp_path
    ):
        content = b"x" * 1024
        temp_file = tmp_path / "file.part"
        temp_file.write_bytes(content[:128])

        initial = mock_http_response(200, content, {"Content-Length": "1024"})
        ranged = mock_http_response(
            206,
            content[128:],
            {"Content-Range": "bytes 128-1023/*", "Content-Length": "896"},
        )

        wf = WebFile("https://example.com/file", directory=tmp_path, file_name="file")
        wf.response = initial

        def fake_seek(offset):
            wf.response = ranged
            return offset

        progresses = []
        mocker.patch.object(wf, "seek", side_effect=fake_seek)
        wf._download_known_size(
            wf, temp_file, lambda current, total: progresses.append((current, total))
        )

        assert progresses[-1] == (1024, 1024)

    def test_download_rejects_initial_206_with_unknown_size(
        self, mocker, mock_http_response, tmp_path
    ):
        response = mock_http_response(
            206,
            b"x" * 100,
            {"Content-Range": "bytes 0-99/*", "Content-Length": "100"},
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        wf = WebFile(
            "https://example.com/file",
            session=session,
            directory=tmp_path,
            file_name="file",
        )
        with pytest.raises(WebFileError, match="partial response"):
            wf.download()
        assert not wf.file_path.exists()

    def test_download_malformed_content_length_raises_webfile_error(
        self, mocker, mock_http_response, tmp_path
    ):
        response = mock_http_response(200, b"x", {"Content-Length": "abc"})
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        wf = WebFile(
            "https://example.com/file",
            session=session,
            directory=tmp_path,
            file_name="file",
        )
        with pytest.raises(WebFileError, match="Invalid Content-Length"):
            wf.download()
        assert not wf.file_path.exists()


class TestPlaywrightTranslation:
    def test_page_click_timeout(self, mocker):
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

        assert issubclass(PlaywrightTimeoutError, PlaywrightError)
        from pyscraper.webpage.playwright.chromium import WebPage as WebPagePlaywrightChromium

        page = WebPagePlaywrightChromium("https://example.com")
        page._page = mocker.Mock()
        failure = PlaywrightTimeoutError("Timeout 10000ms exceeded")
        page._page.locator.return_value.click.side_effect = failure
        with pytest.raises(WebPageTimeoutError) as exc:
            page.click("//a")
        assert exc.value.__cause__ is failure
        assert str(exc.value)

    def test_page_click_browser_error(self, mocker):
        from playwright.sync_api import Error as PlaywrightError

        from pyscraper.webpage.playwright.chromium import WebPage as WebPagePlaywrightChromium

        page = WebPagePlaywrightChromium("https://example.com")
        page._page = mocker.Mock()
        failure = PlaywrightError("Target crashed")
        page._page.locator.return_value.click.side_effect = failure
        with pytest.raises(WebPageBrowserError) as exc:
            page.click("//a")
        assert exc.value.__cause__ is failure
        assert str(exc.value)

    def test_open_translates(self, mocker):
        from playwright.sync_api import Error as PlaywrightError

        from pyscraper.webpage.playwright.chromium import WebPage as WebPagePlaywrightChromium

        page = WebPagePlaywrightChromium("https://example.com")
        failure = PlaywrightError("browser closed")
        mocker.patch("playwright.sync_api.sync_playwright", side_effect=failure)
        with pytest.raises(WebPageBrowserError) as exc:
            page.open()
        assert exc.value.__cause__ is failure

    @pytest.mark.parametrize("prop", ["url", "html", "cookies", "user_agent"])
    def test_property_translates(self, mocker, prop):
        from playwright.sync_api import Error as PlaywrightError

        from pyscraper.webpage.playwright.chromium import WebPage as WebPagePlaywrightChromium

        page = WebPagePlaywrightChromium("https://example.com")
        page._page = mocker.Mock()
        page._context = mocker.Mock()
        failure = PlaywrightError("crashed")
        if prop == "url":
            mocker.patch.object(
                type(page._page),
                "url",
                new_callable=mocker.PropertyMock,
                side_effect=failure,
                create=True,
            )
        elif prop == "html":
            page._page.content.side_effect = failure
        elif prop == "cookies":
            page._context.cookies.side_effect = failure
        else:
            page._page.evaluate.side_effect = failure
        with pytest.raises(WebPageBrowserError) as exc:
            getattr(page, prop)
        assert exc.value.__cause__ is failure

    def test_switch_to_frame_translates(self, mocker):
        from playwright.sync_api import Error as PlaywrightError

        from pyscraper.webpage.playwright.chromium import WebPage as WebPagePlaywrightChromium

        page = WebPagePlaywrightChromium("https://example.com")
        page._page = mocker.Mock()
        failure = PlaywrightError("crashed")
        page._page.locator.return_value.get_attribute.side_effect = failure
        with pytest.raises(WebPageBrowserError) as exc:
            with page.switch_to_frame("//iframe"):
                pass
        assert exc.value.__cause__ is failure

    def test_element_property_translates(self, mocker):
        from playwright.sync_api import Error as PlaywrightError

        from pyscraper.webpage.playwright.base import PlaywrightWebPageElement

        locator = mocker.Mock()
        failure = PlaywrightError("detached")
        locator.evaluate.side_effect = failure
        with pytest.raises(WebPageBrowserError) as exc:
            _ = PlaywrightWebPageElement(locator).html
        assert exc.value.__cause__ is failure


class TestRequestsCurlTranslation:
    @pytest.mark.parametrize(
        ("failure", "expected"),
        [
            (requests.exceptions.ConnectionError("dns"), WebPageConnectionError),
            (requests.exceptions.Timeout("slow"), WebPageRequestTimeoutError),
            (requests.exceptions.ConnectTimeout("slow"), WebPageConnectTimeoutError),
            (requests.exceptions.ReadTimeout("slow"), WebPageReadTimeoutError),
            (requests.exceptions.SSLError("bad cert"), WebPageSSLError),
            (requests.exceptions.ProxyError("proxy"), WebPageProxyError),
            (requests.exceptions.TooManyRedirects("loop"), WebPageRedirectError),
            (requests.exceptions.InvalidURL("bad"), WebPageRequestError),
        ],
        ids=[
            "connection",
            "timeout",
            "connect-timeout",
            "read-timeout",
            "ssl",
            "proxy",
            "redirects",
            "invalid-url",
        ],
    )
    def test_requests_open_response(self, mocker, failure, expected):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = failure
        with pytest.raises(expected) as exc:
            with WebPageRequests("https://example.com", session=session):
                pass
        assert type(exc.value) is expected
        assert exc.value.__cause__ is failure
        assert exc.value.status_code is None

    def test_requests_connect_timeout_is_not_connection_error(self, mocker):
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = requests.exceptions.ConnectTimeout("slow")
        with pytest.raises(WebPageConnectTimeoutError) as exc:
            WebPageRequests("https://example.com", session=session).open()
        assert not isinstance(exc.value, WebPageConnectionError)
        assert isinstance(exc.value, WebPageRequestTimeoutError)
        assert isinstance(exc.value, WebPageRequestError)

    def test_requests_exists_propagates_connection_error(self, mocker):
        failure = requests.exceptions.ConnectionError("dns")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = failure

        with pytest.raises(WebPageConnectionError) as exc:
            WebPageRequests("https://example.com", session=session).exists()

        assert exc.value.__cause__ is failure
        assert exc.value.status_code is None

    @pytest.mark.parametrize(
        "failure",
        [
            subprocess.CalledProcessError(7, ["curl", "https://example.com"]),
            OSError("curl missing"),
        ],
        ids=["nonzero-exit", "os-error"],
    )
    def test_curl_html(self, mocker, failure):
        mocker.patch("pyscraper.webpage.curl.subprocess.run", side_effect=failure)
        with pytest.raises(WebPageConnectionError) as exc:
            _ = WebPageCurl("https://example.com").html
        assert exc.value.__cause__ is failure

    def test_curl_decode_failure(self, mocker):
        result = mocker.Mock()
        result.stdout = b"\xff\xfe invalid"
        mocker.patch("pyscraper.webpage.curl.subprocess.run", return_value=result)
        with pytest.raises(WebPageError) as exc:
            _ = WebPageCurl("https://example.com").html
        assert isinstance(exc.value.__cause__, UnicodeDecodeError)

    def test_curl_unknown_encoding(self, mocker):
        result = mocker.Mock()
        result.stdout = b"<html></html>"
        mocker.patch("pyscraper.webpage.curl.subprocess.run", return_value=result)
        page = WebPageCurl("https://example.com")
        page.encoding = "unknown-encoding-xyz"
        with pytest.raises(WebPageError) as exc:
            _ = page.html
        assert isinstance(exc.value.__cause__, LookupError)


class TestHlsTranslation:
    def test_playlist_decode_failure(self, mocker, mock_http_response):
        response = mock_http_response(200, b"\xff\xfe invalid", {}, "https://x/v.m3u8")

        class _Raw:
            def read(self, size=None):
                return b"\xff\xfe invalid"

        response.raw = _Raw()
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        hls = HlsFile("https://example.com/v.m3u8", session=session)
        with pytest.raises(HlsFileError) as exc:
            _ = hls.m3u8_obj
        assert isinstance(exc.value.__cause__, UnicodeDecodeError)
        assert str(exc.value)

    def test_playlist_parse_failure(self, mocker, mock_http_response):
        response = mock_http_response(
            200,
            b"#EXTM3U\n#EXTINF:not-a-number,\nsegment.ts\n",
            {"Content-Type": "application/vnd.apple.mpegurl"},
            "https://example.com/bad.m3u8",
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        hls = HlsFile("https://example.com/bad.m3u8", session=session)
        with pytest.raises(HlsFileError) as exc:
            _ = hls.m3u8_obj
        assert isinstance(exc.value.__cause__, ValueError)

    def test_resource_request_uses_exception_translator(
        self, mocker, mock_http_response, tmp_path
    ):
        import requests

        from pyscraper import WebFileError

        playlist_response = mock_http_response(
            200,
            b"#EXTM3U\n#EXTINF:1,\nhttps://example.com/seg.ts\n#EXT-X-ENDLIST\n",
            {"Content-Type": "application/vnd.apple.mpegurl"},
            "https://example.com/list.m3u8",
        )
        failure = requests.exceptions.ConnectionError("boom")
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.side_effect = [playlist_response, failure]
        hls = HlsFile(
            "https://example.com/list.m3u8",
            session=session,
            timeout=3,
            exception_translator=lambda exc, default: WebFileError("translated"),
        )
        with pytest.raises(WebFileError, match="translated") as exc:
            hls.download(directory=tmp_path)
        assert isinstance(exc.value.__cause__, requests.exceptions.ConnectionError)

    def test_merge_failure(self, mocker, tmp_path):
        import ffmpy

        hls = HlsFile("https://example.com/v.m3u8", directory=tmp_path)
        failure = ffmpy.FFRuntimeError("cmd", "out", "err", 1)
        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg.run", side_effect=failure)
        with pytest.raises(HlsFileError) as exc:
            hls._merge_resources(tmp_path / "in.m3u8", tmp_path / "out.mp4")
        assert exc.value.__cause__ is failure
        assert str(exc.value)

    def test_empty_playlist(self, mocker, mock_http_response):
        response = mock_http_response(
            200,
            b"#EXTM3U\n",
            {"Content-Type": "application/vnd.apple.mpegurl"},
            "https://example.com/empty.m3u8",
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        hls = HlsFile("https://example.com/empty.m3u8", session=session)
        with pytest.raises(HlsFileError, match="Empty playlist"):
            _ = hls.m3u8_obj

    def test_empty_playlist_exists_false(self, mocker, mock_http_response):
        response = mock_http_response(
            200,
            b"#EXTM3U\n",
            {"Content-Type": "application/vnd.apple.mpegurl"},
            "https://example.com/empty.m3u8",
        )
        session = mocker.Mock()
        session.headers = {}
        session.cookies = {}
        session.get.return_value = response
        hls = HlsFile("https://example.com/empty.m3u8", session=session)
        assert hls.exists() is False

    def test_lxml_parse_failure(self, mocker):
        import lxml.etree

        element = mocker.Mock()
        failure = lxml.etree.ParserError("empty")
        mocker.patch("lxml.html.fromstring", side_effect=failure)
        wrapped = SeleniumWebPageElement(element)
        with pytest.raises(WebPageError) as exc:
            _ = wrapped.lxml_html
        assert exc.value.__cause__ is failure
