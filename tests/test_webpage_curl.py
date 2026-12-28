import subprocess
from unittest.mock import patch

import pytest
from webpage_helpers import MixinTestWebPage

from pyscraper.webpage.curl import WebPage as WebPageCurl


@pytest.fixture
def url():
    return "https://temeteke.github.io/pyscraper/tests/testdata/test.html"


@pytest.mark.integration
class TestWebPageCurl(MixinTestWebPage):
    """Integration tests for WebPageCurl using actual curl command.

    WebPageCurl is a thin wrapper around subprocess.run(['curl', '--', url]).
    These tests execute real curl commands and may fail in environments
    where test URLs are inaccessible (e.g., firewall restrictions).

    Run with: pytest tests/test_webpage_curl.py::TestWebPageCurl -m integration -v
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
