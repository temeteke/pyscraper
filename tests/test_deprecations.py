"""Removed compatibility layers are no longer available."""

import importlib.util

import pytest

pytestmark = pytest.mark.no_mock


REMOVED_TOP_LEVEL_EXPORTS = (
    "CaptureSession",
    "PyscraperCurlCffiSession",
    "PyscraperRequestsSession",
    "RequestEntry",
    "WebPageCurl",
    "WebPageCurlCffi",
    "WebPagePlaywrightChromium",
    "WebPagePlaywrightFirefox",
    "WebPagePlaywrightWebKit",
    "WebPageRequests",
    "WebPageSeleniumChrome",
    "WebPageSeleniumFirefox",
)

REMOVED_MODULES = (
    "pyscraper._deprecation",
    "pyscraper.cookies.http_headers",
    "pyscraper.cookies.legacy_containers",
    "pyscraper.cookies.session_store",
    "pyscraper.cookies.store",
    "pyscraper.http_session",
    "pyscraper.requests",
    "pyscraper.sessions",
)

WEBPAGE_DEPRECATED_HELPERS = (
    "configure_no_proxy_for_remote",
    "dump_html",
    "iter_scroll_positions",
    "merge_url_params",
)

WEBPAGE_BASE_DEPRECATED_HELPERS = (
    "_get_env_anycase",
    "capture_scroll_screenshots",
    "configure_no_proxy_for_remote",
    "dump_html",
    "dump_with_scroll_screenshots",
    "iter_scroll_positions",
    "merge_url_params",
)

WEBFILE_DEPRECATED_EXPORTS = (
    "FileIOBase",
    "MyTqdm",
    "WebFileMixin",
    "logger",
    "_READ_CHUNK_SIZE",
    "_HEXDIGITS",
    "_parse_content_range",
    "_is_encoded_response",
    "_parse_header_params",
    "_has_invalid_percent_encoding",
    "_decode_extended_value",
    "_basename",
    "_is_valid_file_name",
    "_file_name_from_content_disposition",
)

HLSFILE_DEPRECATED_EXPORTS = (
    "HlsFileMixin",
    "logger",
    "ffmpy",
    "m3u8",
    "shutil",
    "WebFile",
    "WebFileClientError",
    "FileIOBase",
    "WebFileMixin",
    "MyTqdm",
    "_HLS_INSTALL_HINT",
    "_safe_basename",
    "_apply_base_query_string",
    "_validate_temp_directory",
)


def test_removed_modules_are_not_importable():
    for name in REMOVED_MODULES:
        assert importlib.util.find_spec(name) is None


def test_removed_top_level_exports_are_absent():
    import pyscraper

    for name in REMOVED_TOP_LEVEL_EXPORTS:
        assert name not in pyscraper.__all__
        assert not hasattr(pyscraper, name)


def test_removed_package_aliases_are_absent():
    import pyscraper.session as session_package
    import pyscraper.session.requests as requests_session_module
    import pyscraper.webpage.curl as curl_page
    import pyscraper.webpage.requests as requests_page

    for name in ("PyscraperRequestsSession", "PyscraperCurlCffiSession"):
        assert not hasattr(session_package, name)
        assert name not in session_package.__all__
    assert not hasattr(requests_session_module, "PyscraperRequestsSession")
    for module in (curl_page, requests_page):
        assert module.__all__ == ["WebPage"]


def test_removed_curl_cffi_aliases_are_absent():
    if importlib.util.find_spec("curl_cffi") is None:
        pytest.skip("curl_cffi extra not installed")

    import pyscraper.session.curl_cffi as curl_session_module
    import pyscraper.webpage.curl_cffi as curl_cffi_page

    assert not hasattr(curl_session_module, "PyscraperCurlCffiSession")
    assert curl_cffi_page.__all__ == ["WebPage"]
    assert not hasattr(curl_cffi_page, "WebPageCurlCffi")


def test_removed_selenium_package_aliases_are_absent():
    if importlib.util.find_spec("selenium") is None:
        pytest.skip("selenium extra not installed")

    import pyscraper.webpage.selenium as selenium_package

    for name in (
        "SeleniumWebPage",
        "SeleniumWebPageElement",
        "WebDriverWait",
        "WebPageSelenium",
        "WebPageSeleniumChrome",
        "WebPageSeleniumFirefox",
        "logger",
        "webdriver",
    ):
        assert not hasattr(selenium_package, name)
    assert selenium_package.__all__ == []


def test_removed_playwright_package_aliases_are_absent():
    if importlib.util.find_spec("playwright") is None:
        pytest.skip("playwright extra not installed")

    import pyscraper.webpage.playwright as playwright_package

    for name in (
        "CaptureSession",
        "PlaywrightError",
        "PlaywrightTimeoutError",
        "PlaywrightWebPage",
        "PlaywrightWebPageElement",
        "RequestEntry",
        "WebPagePlaywright",
        "WebPagePlaywrightChromium",
        "WebPagePlaywrightFirefox",
        "WebPagePlaywrightWebKit",
        "logger",
    ):
        assert not hasattr(playwright_package, name)
    assert playwright_package.__all__ == []


def test_removed_webfile_and_webpage_helper_reexports_are_absent():
    import pyscraper.webfile as webfile
    import pyscraper.webpage as webpage
    import pyscraper.webpage.base as webpage_base

    for name in WEBFILE_DEPRECATED_EXPORTS:
        assert not hasattr(webfile, name)
    for name in WEBPAGE_DEPRECATED_HELPERS:
        assert not hasattr(webpage, name)
    for name in WEBPAGE_BASE_DEPRECATED_HELPERS:
        assert not hasattr(webpage_base, name)


def test_removed_hlsfile_helper_reexports_are_absent():
    if importlib.util.find_spec("ffmpy") is None or importlib.util.find_spec("m3u8") is None:
        pytest.skip("hls extra not installed")

    import pyscraper.hlsfile as hlsfile

    for name in HLSFILE_DEPRECATED_EXPORTS:
        assert not hasattr(hlsfile, name)


def test_core_canonical_imports_are_available():
    import pyscraper
    import pyscraper.webpage as webpage_package
    from pyscraper import WebPage as TopLevelWebPage
    from pyscraper.session.cookies import SessionCookieMixin
    from pyscraper.session.requests import RequestsMixin, Session
    from pyscraper.webfile import WebFile
    from pyscraper.webpage.curl import WebPage as CurlPage
    from pyscraper.webpage.requests import WebPage as RequestsPage

    assert Session.__name__ == "Session"
    assert SessionCookieMixin.__name__ == "SessionCookieMixin"
    assert RequestsMixin.__name__ == "RequestsMixin"
    assert WebFile.__name__ == "WebFile"
    assert CurlPage.__name__ == RequestsPage.__name__ == "WebPage"
    assert TopLevelWebPage is RequestsPage
    assert pyscraper.WebPage is RequestsPage
    assert "WebPage" in pyscraper.__all__
    assert webpage_package.WebPage is not RequestsPage


def test_curl_cffi_canonical_imports_are_available():
    if importlib.util.find_spec("curl_cffi") is None:
        pytest.skip("curl_cffi extra not installed")

    from pyscraper.session.curl_cffi import Session as CurlCffiSession
    from pyscraper.webpage.curl_cffi import WebPage as CurlCffiPage

    assert CurlCffiSession.__name__ == "Session"
    assert CurlCffiPage.__name__ == "WebPage"


def test_session_cookie_helpers_live_outside_cookies_package():
    import pyscraper
    import pyscraper.cookies
    import pyscraper.session
    from pyscraper.session.cookies import UnsupportedCookieSessionError, apply_cookie_jar

    for name in ("UnsupportedCookieSessionError", "apply_cookie_jar"):
        assert name not in pyscraper.cookies.__all__
        assert not hasattr(pyscraper.cookies, name)
    assert pyscraper.apply_cookie_jar is apply_cookie_jar
    assert pyscraper.UnsupportedCookieSessionError is UnsupportedCookieSessionError
    assert pyscraper.session.apply_cookie_jar is apply_cookie_jar
    assert pyscraper.session.UnsupportedCookieSessionError is UnsupportedCookieSessionError
    assert "apply_cookie_jar" in pyscraper.session.__all__
    assert "UnsupportedCookieSessionError" in pyscraper.session.__all__


def test_cookie_response_metadata_apis_are_removed():
    import pyscraper
    import pyscraper.cookies
    import pyscraper.session

    removed = (
        "CookieStore",
        "ResponseCookie",
        "SameSite",
        "mark_cookie_attributes",
        "parse_response_cookies",
        "sync_response_cookies",
    )
    for module in (pyscraper, pyscraper.cookies):
        for name in removed:
            assert name not in module.__all__
            assert not hasattr(module, name)
    assert not hasattr(pyscraper.session, "sync_response_cookies")
    assert not hasattr(pyscraper.session.cookies, "sync_response_cookies")


def test_exception_translator_apis_are_removed():
    import pyscraper
    import pyscraper.errors
    import pyscraper.session
    import pyscraper.webpage

    removed = (
        "ExceptionTranslator",
        "ExceptionTranslatedSession",
        "adopt_exception_translator",
        "compose_exception_translators",
    )
    for name in removed:
        assert name not in pyscraper.__all__
        assert not hasattr(pyscraper, name)
        assert name not in pyscraper.session.__all__
        assert not hasattr(pyscraper.session, name)
        assert not hasattr(pyscraper.errors, name)
    assert importlib.util.find_spec("pyscraper.session.translation") is None
    for cls in (
        pyscraper.WebFile,
        pyscraper.webpage.requests.WebPage,
        pyscraper.webpage.curl.WebPage,
    ):
        assert "exception_translator" not in cls.__init__.__code__.co_varnames
