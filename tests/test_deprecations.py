"""Deprecation warnings for compatibility aliases and legacy package exports."""

import warnings

import pytest

from pyscraper._deprecation import warn_deprecated


def _assert_no_deprecation(func):
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        return func()


def test_webpage_backend_aliases_are_deprecated_and_canonical_names_are_clean():
    import pyscraper
    from pyscraper.webpage import curl, requests
    from pyscraper.webpage.requests import WebPage as RequestsWebPage

    assert _assert_no_deprecation(lambda: requests.WebPage) is RequestsWebPage
    with pytest.warns(DeprecationWarning, match="WebPageRequests"):
        assert requests.WebPageRequests is RequestsWebPage
    with pytest.warns(DeprecationWarning, match="WebPageRequests"):
        assert pyscraper.WebPageRequests is RequestsWebPage

    from pyscraper.webpage.curl import WebPage as CurlWebPage

    assert _assert_no_deprecation(lambda: curl.WebPage) is CurlWebPage
    with pytest.warns(DeprecationWarning, match="WebPageCurl"):
        assert curl.WebPageCurl is CurlWebPage
    with pytest.warns(DeprecationWarning, match="WebPageCurl"):
        assert pyscraper.WebPageCurl is CurlWebPage


def test_curl_cffi_alias_is_deprecated_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("curl_cffi") is None:
        pytest.skip("curl_cffi extra not installed")

    import pyscraper
    from pyscraper.webpage.curl_cffi import WebPage

    assert _assert_no_deprecation(lambda: WebPage).__name__ == "WebPage"
    with pytest.warns(DeprecationWarning, match="WebPageCurlCffi"):
        assert pyscraper.WebPageCurlCffi is WebPage


def test_selenium_aliases_are_deprecated_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("selenium") is None:
        pytest.skip("selenium extra not installed")

    import pyscraper
    from pyscraper.webpage import selenium
    from pyscraper.webpage.selenium import base, chrome, firefox

    with pytest.warns(DeprecationWarning, match="WebPageSelenium"):
        assert selenium.WebPageSelenium is base.SeleniumWebPage
    with pytest.warns(DeprecationWarning, match="WebPageSeleniumChrome"):
        assert selenium.WebPageSeleniumChrome is chrome.WebPage
    with pytest.warns(DeprecationWarning, match="WebPageSeleniumFirefox"):
        assert selenium.WebPageSeleniumFirefox is firefox.WebPage
    with pytest.warns(DeprecationWarning, match="WebPageSeleniumChrome"):
        assert pyscraper.WebPageSeleniumChrome is chrome.WebPage
    with pytest.warns(DeprecationWarning, match="WebPageSeleniumFirefox"):
        assert pyscraper.WebPageSeleniumFirefox is firefox.WebPage


def test_playwright_aliases_are_deprecated_when_extra_is_available():
    import importlib.util

    if importlib.util.find_spec("playwright") is None:
        pytest.skip("playwright extra not installed")

    import pyscraper
    from pyscraper.webpage import playwright
    from pyscraper.webpage.playwright import base, chromium, firefox, webkit

    with pytest.warns(DeprecationWarning, match="WebPagePlaywright"):
        assert playwright.WebPagePlaywright is base.PlaywrightWebPage
    with pytest.warns(DeprecationWarning, match="WebPagePlaywrightChromium"):
        assert playwright.WebPagePlaywrightChromium is chromium.WebPage
    with pytest.warns(DeprecationWarning, match="WebPagePlaywrightFirefox"):
        assert playwright.WebPagePlaywrightFirefox is firefox.WebPage
    with pytest.warns(DeprecationWarning, match="WebPagePlaywrightWebKit"):
        assert playwright.WebPagePlaywrightWebKit is webkit.WebPage
    with pytest.warns(DeprecationWarning, match="WebPagePlaywrightChromium"):
        assert pyscraper.WebPagePlaywrightChromium is chromium.WebPage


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


def test_deprecated_names_are_not_in_public_all():
    import pyscraper
    import pyscraper.session
    import pyscraper.webpage
    from pyscraper.webpage import playwright, selenium

    for name in (
        "WebPageRequests",
        "WebPageCurl",
        "WebPageCurlCffi",
        "WebPageSeleniumChrome",
        "WebPageSeleniumFirefox",
        "WebPagePlaywrightChromium",
        "WebPagePlaywrightFirefox",
        "WebPagePlaywrightWebKit",
        "PyscraperRequestsSession",
        "PyscraperCurlCffiSession",
    ):
        assert name not in pyscraper.__all__
    assert "PyscraperRequestsSession" not in pyscraper.session.__all__
    assert "PyscraperCurlCffiSession" not in pyscraper.session.__all__
    for name in (
        "configure_no_proxy_for_remote",
        "dump_html",
        "iter_scroll_positions",
        "merge_url_params",
    ):
        assert name not in pyscraper.webpage.__all__
    assert "WebPageSeleniumFirefox" not in selenium.__all__
    assert "WebPagePlaywrightChromium" not in playwright.__all__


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
