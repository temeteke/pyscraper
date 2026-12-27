import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.no_mock

_BLOCKER = """
import sys

class _Block:
    def __init__(self, names):
        self.names = names

    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == name or fullname.startswith(name + ".") for name in self.names):
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None
"""


def _run(code):
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_core_and_http_work_without_optional_extras():
    _run(
        _BLOCKER
        + """
sys.meta_path.insert(0, _Block(["selenium", "playwright", "curl_cffi", "m3u8", "ffmpy"]))
import pyscraper
from pyscraper import Cookie, CookieJar, WebFile, WebPageRequests
from pyscraper.webpage.requests import WebPage

assert "selenium" not in sys.modules
assert "playwright" not in sys.modules
assert "pyscraper.webpage.selenium" not in sys.modules
assert "pyscraper.webpage.playwright" not in sys.modules
assert "curl_cffi" not in sys.modules
assert "m3u8" not in sys.modules
assert "ffmpy" not in sys.modules
assert "WebPageSeleniumChrome" not in pyscraper.__all__
assert "WebPagePlaywrightChromium" not in pyscraper.__all__
assert "WebPageCurlCffi" not in pyscraper.__all__
assert "HlsFile" not in pyscraper.__all__
assert "HlsFileError" not in pyscraper.__all__

namespace = {}
exec("from pyscraper import *", namespace)
assert namespace["WebPageRequests"] is WebPageRequests
assert "WebPageSeleniumChrome" not in namespace
assert "WebPagePlaywrightChromium" not in namespace
assert "WebPageCurlCffi" not in namespace
assert "HlsFile" not in namespace
assert "HlsFileError" not in namespace

page = WebPage("https://example.com/")
assert page.cookies.get_dict() == {}
assert WebFile("https://example.com/file").cookies.get_dict() == {}
assert Cookie("a", "1", domain="example.com")
assert len(CookieJar()) == 0

for name, extra in (
    ("WebPageSeleniumChrome", "selenium"),
    ("WebPagePlaywrightChromium", "playwright"),
    ("WebPageCurlCffi", "curl-cffi"),
    ("HlsFile", "hls"),
    ("HlsFileError", "hls"),
):
    try:
        getattr(pyscraper, name)
    except ImportError as exc:
        assert f"pyscraper[{extra}]" in str(exc)
    else:
        raise AssertionError(f"{name} should require the {extra} extra")
"""
    )


def test_setup_cfg_extras_do_not_add_optional_deps_to_core():
    import configparser

    config = configparser.ConfigParser()
    assert config.read(ROOT / "setup.cfg")
    requirements = [
        line.strip()
        for line in config["options"]["install_requires"].splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    core_names = {
        requirement.split(";")[0]
        .split(">")[0]
        .split("<")[0]
        .split("=")[0]
        .split("~")[0]
        .strip()
        .lower()
        for requirement in requirements
    }
    assert "selenium" not in core_names
    assert "playwright" not in core_names
    assert "curl-cffi" not in core_names
    assert "ffmpy" not in core_names
    assert "m3u8" not in core_names

    extras = config["options.extras_require"]
    assert extras["selenium"].strip() == "selenium"
    assert extras["playwright"].strip().startswith("playwright==")
    assert extras["curl-cffi"].strip().startswith("curl-cffi")
    assert "ffmpy" in extras["hls"]
    assert "m3u8" in extras["hls"]


def test_playwright_pin_and_dockerfile_extras_are_in_sync():
    import configparser
    import re

    config = configparser.ConfigParser()
    assert config.read(ROOT / "setup.cfg")
    playwright_extra = config["options.extras_require"]["playwright"]
    match = re.search(r"playwright==([0-9]+\.[0-9]+\.[0-9]+)", playwright_extra)
    assert match, playwright_extra
    version = match.group(1)

    for name in (
        "Dockerfile.playwright-node",
        "Dockerfile.playwright-session-manager",
        "Dockerfile.standalone",
    ):
        text = (ROOT / name).read_text()
        docker_version = re.search(r"ARG PLAYWRIGHT_VERSION=([0-9.]+)", text)
        assert docker_version, name
        assert docker_version.group(1) == version, name

    for name in ("Dockerfile", "Dockerfile.standalone"):
        assert ".[selenium,playwright,curl-cffi,hls]" in (ROOT / name).read_text(), name

    console_extra = config["options.extras_require"]["console"]
    fastapi_version = re.search(r"fastapi==([0-9.]+)", console_extra).group(1)
    uvicorn_version = re.search(r"uvicorn==([0-9.]+)", console_extra).group(1)
    websockets_requirement = re.search(r"websockets[^\n]+", console_extra).group(0).strip()

    for name in (
        "Dockerfile.playwright-session-manager",
        "Dockerfile.selenium-session-manager",
    ):
        text = (ROOT / name).read_text()
        assert f"ARG FASTAPI_VERSION={fastapi_version}" in text, name
        assert f"ARG UVICORN_VERSION={uvicorn_version}" in text, name

    assert websockets_requirement in (ROOT / "Dockerfile.playwright-hub").read_text()


def test_app_and_standalone_images_install_curl():
    import re

    for name in ("Dockerfile", "Dockerfile.standalone"):
        text = (ROOT / name).read_text()
        install_blocks = re.findall(r"apt-get install(?:[^\n]*\\\n)*[^\n]*", text)
        assert install_blocks, name
        assert any(re.search(r"\bcurl\b", block) for block in install_blocks), name


def test_selenium_image_tags_match_between_compose_and_chart():
    import re

    compose = (ROOT / "compose.yaml").read_text()
    values = (ROOT / "charts/pyscraper/values.yaml").read_text()
    for repository in (
        "selenium/hub",
        "selenium/node-chrome",
        "selenium/node-firefox",
    ):
        compose_tags = re.findall(rf"image:\s*{re.escape(repository)}:([^\s#]+)", compose)
        assert compose_tags, repository
        chart_match = re.search(
            rf"repository:\s*{re.escape(repository)}\s*\n\s*tag:\s*\"([^\"]+)\"",
            values,
        )
        assert chart_match, repository
        assert set(compose_tags) == {chart_match.group(1)}, repository


def test_workflow_yq_pins_are_consistent():
    import re

    pins = set()
    for name in (".github/workflows/tests.yml", ".github/workflows/release.yml"):
        text = (ROOT / name).read_text()
        pairs = re.findall(r"YQ_VERSION=(\S+)\s*\n\s*YQ_SHA256=([0-9a-f]{64})", text)
        assert pairs, name
        assert len(pairs) == len(re.findall(r"YQ_VERSION=", text)), name
        assert len(pairs) == len(re.findall(r"YQ_SHA256=", text)), name
        pins.update(pairs)
    assert len(pins) == 1


def test_missing_selenium_reports_extra_hint():
    _run(
        _BLOCKER
        + """
sys.meta_path.insert(0, _Block(["selenium"]))
import pyscraper

for accessor in (
    lambda: pyscraper.WebPageSeleniumChrome,
    lambda: __import__("pyscraper.webpage.selenium"),
    lambda: __import__("pyscraper.webpage.selenium.firefox"),
):
    try:
        accessor()
    except ImportError as exc:
        assert "pyscraper[selenium]" in str(exc)
    else:
        raise AssertionError("expected selenium install hint")
"""
    )


def test_missing_playwright_reports_extra_hint():
    _run(
        _BLOCKER
        + """
sys.meta_path.insert(0, _Block(["playwright"]))
import pyscraper

for accessor in (
    lambda: pyscraper.WebPagePlaywrightChromium,
    lambda: pyscraper.CaptureSession,
    lambda: __import__("pyscraper.webpage.playwright"),
    lambda: __import__("pyscraper.webpage.playwright.chromium"),
):
    try:
        accessor()
    except ImportError as exc:
        assert "pyscraper[playwright]" in str(exc)
    else:
        raise AssertionError("expected playwright install hint")
"""
    )


def test_missing_curl_cffi_reports_extra_hint():
    _run(
        _BLOCKER
        + """
sys.meta_path.insert(0, _Block(["curl_cffi"]))
import pyscraper

from pyscraper import create_curl_cffi_session

for accessor in (
    lambda: pyscraper.WebPageCurlCffi,
    lambda: __import__("pyscraper.webpage.curl_cffi"),
    lambda: create_curl_cffi_session(),
):
    try:
        accessor()
    except ImportError as exc:
        assert "pyscraper[curl-cffi]" in str(exc)
    else:
        raise AssertionError("expected curl-cffi install hint")
"""
    )


@pytest.mark.skipif(
    importlib.util.find_spec("curl_cffi") is None, reason="curl-cffi extra not installed"
)
def test_curl_cffi_backend_imports_when_extra_installed():
    _run(
        """
import pyscraper
from pyscraper import WebPageCurlCffi

assert pyscraper.WebPageCurlCffi is WebPageCurlCffi
assert "WebPageCurlCffi" in pyscraper.__all__
"""
    )


@pytest.mark.skipif(
    importlib.util.find_spec("selenium") is None, reason="selenium extra not installed"
)
def test_selenium_backend_imports_when_extra_installed():
    _run(
        """
import pyscraper
from pyscraper import WebPageSeleniumChrome, WebPageSeleniumFirefox

assert pyscraper.WebPageSeleniumChrome is WebPageSeleniumChrome
assert pyscraper.WebPageSeleniumFirefox is WebPageSeleniumFirefox
"""
    )


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None, reason="playwright extra not installed"
)
def test_playwright_backend_imports_when_extra_installed():
    _run(
        """
import pyscraper
from pyscraper import (
    WebPagePlaywrightChromium,
    WebPagePlaywrightFirefox,
    WebPagePlaywrightWebKit,
)
from pyscraper.webpage.playwright.base import CaptureSession, RequestEntry

assert pyscraper.WebPagePlaywrightChromium is WebPagePlaywrightChromium
assert pyscraper.WebPagePlaywrightFirefox is WebPagePlaywrightFirefox
assert pyscraper.WebPagePlaywrightWebKit is WebPagePlaywrightWebKit
assert CaptureSession.__module__ == "pyscraper.webpage.playwright.base"
assert RequestEntry.__module__ == "pyscraper.webpage.playwright.base"
import warnings
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    assert pyscraper.CaptureSession is CaptureSession
assert any("CaptureSession is deprecated" in str(item.message) for item in caught)
"""
    )


@pytest.mark.skipif(
    importlib.util.find_spec("selenium") is None or importlib.util.find_spec("playwright") is None,
    reason="both browser extras not installed",
)
def test_both_backends_import_when_both_extras_installed():
    _run(
        """
from pyscraper import WebPagePlaywrightChromium, WebPageSeleniumChrome
from pyscraper.webpage.playwright.chromium import WebPage as PlaywrightWebPage
from pyscraper.webpage.selenium.chrome import WebPage as SeleniumWebPage

assert WebPagePlaywrightChromium.__name__ == "WebPage"
assert WebPageSeleniumChrome.__name__ == "WebPage"
assert WebPagePlaywrightChromium is PlaywrightWebPage
assert WebPageSeleniumChrome is SeleniumWebPage
"""
    )


@pytest.mark.parametrize(
    "blocked",
    [["m3u8"], ["ffmpy"], ["m3u8", "ffmpy"]],
    ids=["missing-m3u8", "missing-ffmpy", "missing-both"],
)
def test_missing_hls_reports_extra_hint(blocked):
    _run(
        _BLOCKER
        + f"""
sys.meta_path.insert(0, _Block({blocked!r}))
import pyscraper

for accessor in (
    lambda: pyscraper.HlsFile,
    lambda: pyscraper.HlsFileError,
    lambda: __import__("pyscraper.hlsfile"),
):
    try:
        accessor()
    except ImportError as exc:
        assert "pyscraper[hls]" in str(exc)
    else:
        raise AssertionError("expected hls install hint")
"""
    )


@pytest.mark.skipif(
    importlib.util.find_spec("m3u8") is None or importlib.util.find_spec("ffmpy") is None,
    reason="hls extra not installed",
)
def test_hls_imports_when_extra_installed():
    _run(
        """
import pyscraper
from pyscraper import HlsFile, HlsFileError

assert pyscraper.HlsFile is HlsFile
assert pyscraper.HlsFileError is HlsFileError
assert "HlsFile" in pyscraper.__all__
assert "HlsFileError" in pyscraper.__all__
"""
    )
