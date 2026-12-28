import pytest
import requests
from webpage_helpers import MixinTestWebPage, MixinTestWebPageOpenClose

from pyscraper.webpage import (
    WebPageError,
)
from pyscraper.webpage.requests import WebPage as WebPageRequests


@pytest.fixture
def url():
    return "https://temeteke.github.io/pyscraper/tests/testdata/test.html"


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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(side_effect=[first, second])
        page = WebPageRequests("https://example.com/", session=session)
        page.open()
        page.open()
        first.close.assert_called_once()
        assert page.response is second
        page.close()

    def test_open_response_failure_closes_response(self, mocker, mock_http_response):
        response = mock_http_response(200, b"<html></html>", url="https://example.com/")
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    def test_content_type_x_charset_is_ignored(self, mocker):
        response = self._real_response(
            "<html><body><p>café</p></body></html>",
            "utf-8",
            "text/html; x-charset=iso-8859-1",
        )
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    def test_bom_takes_priority_over_wrong_header_charset(self, mocker):
        import codecs

        content = codecs.BOM_UTF8 + ("<html><body><p>café</p></body></html>".encode("utf-8"))
        response = self._real_response(content, "utf-8", "text/html; charset=iso-8859-1")
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
        with WebPageRequests("https://example.com/", session=session) as page:
            assert page.encoding == "utf-8"
            assert page.get("//p")[0].text == "café"

    def test_encoding_normalizes_codec_aliases(self, mocker):
        response = self._real_response(
            "<html><body><p>café</p></body></html>", "utf-8", "text/html"
        )
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
            session = requests.Session()
            session.close = mocker.Mock(wraps=session.close)
            session.get = mocker.Mock(return_value=response)
            with WebPageRequests("https://example.com/", session=session) as page:
                assert page.encoding == "utf-8"
                assert page.get("//p")[0].text == "café"

        response = self._real_response(
            "<html><body><p>café</p></body></html>", "utf-8", "text/html"
        )
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(return_value=response)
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
        session = requests.Session()
        session.close = mocker.Mock(wraps=session.close)
        session.get = mocker.Mock(
            return_value=mock_http_response(
                status_code, b"<html></html>", url="https://example.com/"
            )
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

    def test_exists_server_error_returns_false(self, mocker, mock_http_response):
        session = self._exists_session(mocker, mock_http_response, 503)
        page = WebPageRequests("https://example.com/", session=session)

        assert page.exists() is False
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
