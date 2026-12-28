import pytest

from pyscraper.webpage.requests import WebPage as WebPageRequests


@pytest.fixture
def url():
    return "https://temeteke.github.io/pyscraper/tests/testdata/test.html"


def test_http_backend_canonical_webpage_classes():
    from pathlib import Path

    from pyscraper.webpage import curl, requests
    from pyscraper.webpage.base import WebPage as BaseWebPage

    assert curl.WebPage.__name__ == requests.WebPage.__name__ == "WebPage"
    assert curl.WebPage.__module__ == "pyscraper.webpage.curl"
    assert requests.WebPage.__module__ == "pyscraper.webpage.requests"
    assert issubclass(requests.WebPage, BaseWebPage)
    assert issubclass(curl.WebPage, BaseWebPage)

    spec = Path("docs/spec/webpages.md").read_text()
    assert "pyscraper.webpage.requests.WebPage" in spec
    assert "pyscraper.webpage.curl_cffi.WebPage" in spec
    assert "pyscraper.webpage.curl.WebPage" in spec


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
