"""Deprecation warnings for compatibility aliases and legacy package exports."""

import warnings

import pytest

from pyscraper._deprecation import warn_deprecated


def _assert_no_deprecation(func):
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        return func()


def test_webpage_backend_aliases_are_supported_and_canonical_names_are_clean():
    import pyscraper
    from pyscraper.webpage import curl, requests
    from pyscraper.webpage.requests import WebPage as RequestsWebPage

    assert _assert_no_deprecation(lambda: requests.WebPage) is RequestsWebPage
    assert _assert_no_deprecation(lambda: requests.WebPageRequests) is RequestsWebPage
    assert _assert_no_deprecation(lambda: pyscraper.WebPageRequests) is RequestsWebPage

    from pyscraper.webpage.curl import WebPage as CurlWebPage

    assert _assert_no_deprecation(lambda: curl.WebPage) is CurlWebPage
    assert _assert_no_deprecation(lambda: curl.WebPageCurl) is CurlWebPage
    assert _assert_no_deprecation(lambda: pyscraper.WebPageCurl) is CurlWebPage


def test_curl_cffi_alias_is_supported_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("curl_cffi") is None:
        pytest.skip("curl_cffi extra not installed")

    import pyscraper
    from pyscraper.webpage.curl_cffi import WebPage

    assert _assert_no_deprecation(lambda: WebPage).__name__ == "WebPage"
    assert _assert_no_deprecation(lambda: pyscraper.WebPageCurlCffi) is WebPage


def test_selenium_aliases_are_supported_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("selenium") is None:
        pytest.skip("selenium extra not installed")

    import pyscraper
    from pyscraper.webpage import selenium
    from pyscraper.webpage.selenium import base, chrome, firefox

    assert _assert_no_deprecation(lambda: selenium.WebPageSelenium) is base.SeleniumWebPage
    assert _assert_no_deprecation(lambda: selenium.WebPageSeleniumChrome) is chrome.WebPage
    assert _assert_no_deprecation(lambda: selenium.WebPageSeleniumFirefox) is firefox.WebPage
    assert _assert_no_deprecation(lambda: pyscraper.WebPageSeleniumChrome) is chrome.WebPage
    assert _assert_no_deprecation(lambda: pyscraper.WebPageSeleniumFirefox) is firefox.WebPage


def test_playwright_aliases_are_supported_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("playwright") is None:
        pytest.skip("playwright extra not installed")

    import pyscraper
    from pyscraper.webpage import playwright
    from pyscraper.webpage.playwright import base, chromium, firefox, webkit

    assert _assert_no_deprecation(lambda: playwright.WebPagePlaywright) is base.PlaywrightWebPage
    assert _assert_no_deprecation(lambda: playwright.WebPagePlaywrightChromium) is chromium.WebPage
    assert _assert_no_deprecation(lambda: playwright.WebPagePlaywrightFirefox) is firefox.WebPage
    assert _assert_no_deprecation(lambda: playwright.WebPagePlaywrightWebKit) is webkit.WebPage
    assert _assert_no_deprecation(lambda: pyscraper.WebPagePlaywrightChromium) is chromium.WebPage


def test_webpage_helper_reexports_are_deprecated():
    import pyscraper.webpage as webpage
    from pyscraper.webpage import base, helpers

    assert _assert_no_deprecation(lambda: helpers.dump_html) is helpers.dump_html
    with pytest.warns(DeprecationWarning, match="capture_scroll_screenshots"):
        assert base.capture_scroll_screenshots is helpers.capture_scroll_screenshots
    with pytest.warns(DeprecationWarning, match="dump_html"):
        assert base.dump_html is helpers.dump_html
    with pytest.warns(DeprecationWarning, match="dump_html"):
        assert webpage.dump_html is helpers.dump_html
    with pytest.warns(DeprecationWarning, match="merge_url_params"):
        assert webpage.merge_url_params is helpers.merge_url_params


def test_webfile_compatibility_exports_are_deprecated():
    import pyscraper.webfile as webfile
    from pyscraper.webfile import core, errors
    from pyscraper.webfile.base import FileIOBase, MyTqdm, WebFileMixin

    assert _assert_no_deprecation(lambda: webfile.WebFile) is core.WebFile
    assert _assert_no_deprecation(lambda: webfile.WebFileError) is errors.WebFileError
    with pytest.warns(DeprecationWarning, match="FileIOBase"):
        assert webfile.FileIOBase is FileIOBase
    with pytest.warns(DeprecationWarning, match="WebFileMixin"):
        assert webfile.WebFileMixin is WebFileMixin
    with pytest.warns(DeprecationWarning, match="MyTqdm"):
        assert webfile.MyTqdm is MyTqdm


def test_hlsfile_compatibility_exports_are_deprecated_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("ffmpy") is None or importlib.util.find_spec("m3u8") is None:
        pytest.skip("hls extra not installed")

    import pyscraper.hlsfile as hlsfile
    from pyscraper.hlsfile import core, errors, paths

    assert _assert_no_deprecation(lambda: hlsfile.HlsFile) is core.HlsFile
    assert _assert_no_deprecation(lambda: hlsfile.HlsFileError) is errors.HlsFileError
    with pytest.warns(DeprecationWarning, match="HlsFileMixin"):
        assert hlsfile.HlsFileMixin is core.HlsFileMixin
    with pytest.warns(DeprecationWarning, match="_validate_temp_directory"):
        assert hlsfile._validate_temp_directory is paths._validate_temp_directory


def test_cookie_session_store_shim_warns_on_import():
    import importlib
    import sys

    sys.modules.pop("pyscraper.cookies.session_store", None)
    with pytest.warns(DeprecationWarning, match="session_store is deprecated"):
        importlib.import_module("pyscraper.cookies.session_store")


def test_warn_deprecated_uses_standard_message():
    with pytest.warns(DeprecationWarning, match="old.name is deprecated; use new.name instead"):
        warn_deprecated("old.name", "new.name")


def test_public_and_deprecated_export_membership():
    import importlib.util

    import pyscraper
    import pyscraper.session
    import pyscraper.webpage
    from pyscraper.webpage import curl, playwright, requests, selenium

    for name in ("WebPageRequests", "WebPageCurl"):
        assert name in pyscraper.__all__
    assert ("WebPageSeleniumChrome" in pyscraper.__all__) is (
        importlib.util.find_spec("selenium") is not None
    )
    assert ("WebPagePlaywrightChromium" in pyscraper.__all__) is (
        importlib.util.find_spec("playwright") is not None
    )
    assert ("WebPageCurlCffi" in pyscraper.__all__) is (
        importlib.util.find_spec("curl_cffi") is not None
    )
    assert "PyscraperRequestsSession" in pyscraper.__all__
    assert "PyscraperRequestsSession" not in pyscraper.session.__all__
    assert "PyscraperCurlCffiSession" not in pyscraper.__all__
    assert "PyscraperCurlCffiSession" not in pyscraper.session.__all__
    assert ("CaptureSession" in pyscraper.__all__) is (
        importlib.util.find_spec("playwright") is not None
    )
    assert ("RequestEntry" in pyscraper.__all__) is (
        importlib.util.find_spec("playwright") is not None
    )
    assert "SessionCookieMixin" not in pyscraper.__all__
    assert "SessionCookieMixin" not in pyscraper.session.__all__
    assert not hasattr(pyscraper, "SessionCookieMixin")
    assert not hasattr(pyscraper.session, "SessionCookieMixin")
    for name in (
        "configure_no_proxy_for_remote",
        "dump_html",
        "iter_scroll_positions",
        "merge_url_params",
    ):
        assert name not in pyscraper.webpage.__all__
    assert "WebPageRequests" in requests.__all__
    assert "WebPageCurl" in curl.__all__
    assert "WebPageSeleniumFirefox" in selenium.__all__
    assert "WebPagePlaywrightChromium" in playwright.__all__


def test_hlsfile_module_object_aliases_are_deprecated_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("ffmpy") is None or importlib.util.find_spec("m3u8") is None:
        pytest.skip("hls extra not installed")

    import pyscraper.hlsfile as hlsfile
    from pyscraper.hlsfile import _deps, core

    with pytest.warns(DeprecationWarning, match="ffmpy"):
        assert hlsfile.ffmpy is _deps.ffmpy
    with pytest.warns(DeprecationWarning, match="shutil"):
        assert hlsfile.shutil is core.shutil


def test_restored_top_level_capture_aliases_are_deprecated():
    import importlib.util

    if importlib.util.find_spec("playwright") is None:
        pytest.skip("playwright extra not installed")

    import pyscraper
    from pyscraper.webpage.playwright.base import CaptureSession, RequestEntry

    with pytest.warns(DeprecationWarning, match="CaptureSession"):
        assert pyscraper.CaptureSession is CaptureSession
    with pytest.warns(DeprecationWarning, match="RequestEntry"):
        assert pyscraper.RequestEntry is RequestEntry
    assert "CaptureSession" in pyscraper.__all__
    assert "RequestEntry" in pyscraper.__all__


def test_http_session_compatibility_shim_is_deprecated():
    import importlib
    import sys

    from pyscraper.session.lifecycle import HTTPSessionLifecycleMixin

    sys.modules.pop("pyscraper.http_session", None)
    with pytest.warns(DeprecationWarning, match="http_session is deprecated"):
        module = importlib.import_module("pyscraper.http_session")

    assert module.HTTPSessionMixin is HTTPSessionLifecycleMixin


def test_exception_translator_apis_are_removed():
    import importlib.util

    import pyscraper
    import pyscraper.errors
    import pyscraper.session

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
        pyscraper.WebPageRequests,
        pyscraper.WebPageCurl,
        pyscraper.WebFile,
    ):
        assert "exception_translator" not in cls.__init__.__code__.co_varnames
