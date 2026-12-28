from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from pyscraper.webfile import (
    WebFile,
    WebFileClientError,
    WebFileConnectionError,
    WebFileError,
    WebFileSeekError,
)


@pytest.fixture(scope="session")
def url():
    return "https://httpbin.org/range/1024"


@pytest.fixture(scope="session")
def file_name():
    return "test.txt"


@pytest.fixture(scope="session")
def content(url):
    # Return mocked content instead of making real HTTP request
    # This matches what httpbin.org/range/1024 would return
    return b"x" * 1024


class TestWebFile:
    @pytest.fixture
    def webfile(self, url, file_name):
        return WebFile(url, file_name=file_name)

    def test_url_01(self, webfile, url):
        assert webfile.url == url

    def test_url_02(self, webfile):
        webfile.url = "https://httpbin.org/range/2048"
        assert webfile.url == "https://httpbin.org/range/2048"

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com/",
            "https://example.com/.",
            "https://example.com/..",
        ],
    )
    def test_invalid_url_basename_uses_safe_default(self, url):
        wf = WebFile(url)
        assert wf.file_name == "download"
        assert wf.file_path == Path("download")

    def test_file_name_takes_precedence_over_stem_and_suffix_overrides(self):
        wf = WebFile(
            "https://example.com/fallback.bin",
            file_stem="old",
            file_name="new.txt",
            file_suffix=".dat",
        )
        assert wf.file_name == "new.txt"
        assert wf.file_stem == "new"
        assert wf.file_suffix == ".txt"

    def test_directory(self, webfile):
        assert webfile.directory == Path(".")

    def test_file_stem(self, webfile):
        assert webfile.file_stem == "test"

    def test_file_suffix(self, webfile):
        assert webfile.file_suffix == ".txt"

    def test_file_name(self, webfile):
        assert webfile.file_name == "test.txt"

    def test_constructor_file_stem_and_suffix(self, url):
        wf = WebFile(url, file_stem="custom", file_suffix=".dat")
        assert wf.file_stem == "custom"
        assert wf.file_suffix == ".dat"
        assert wf.file_name == "custom.dat"

    def test_download_file_stem_and_suffix(self, url, tmp_path):
        wf = WebFile(url, directory=tmp_path)
        path = wf.download(file_stem="custom", file_suffix=".dat")
        assert path == tmp_path / "custom.dat"
        assert path.exists()

    def test_read_0(self, webfile, content):
        with webfile as wf:
            wf.seek(0)
            assert wf.read(128) == content[:128]

    def test_read_updates_position_and_seek_resets(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"0123456789",
            {"Accept-Ranges": "bytes", "Content-Length": "10"},
            "https://example.com/file",
        )
        reset = mock_http_response(
            200,
            b"0123456789",
            {"Accept-Ranges": "bytes", "Content-Length": "10"},
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, reset]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        assert wf.read(4) == b"0123"
        assert wf.tell() == 4
        assert wf.read(4) == b"4567"
        assert wf.tell() == 8
        wf.seek(0)
        assert mock_session.get.call_count == 2
        assert wf.read(4) == b"0123"
        assert wf.tell() == 4
        wf.close()

    def test_read_512(self, webfile, content):
        with webfile as wf:
            wf.seek(512)
            assert wf.read(128) == content[512 : 512 + 128]

    def test_read_576(self, webfile, content):
        with webfile.open() as wf:
            wf.seek(576)
            assert wf.read(128) == content[576 : 576 + 128]

    def test_read_256(self, webfile, content):
        with webfile.open() as wf:
            wf.seek(256)
            assert wf.read() == content[256:]

    def test_seek_read_0(self, webfile, content):
        with webfile.open() as wf:
            wf.seek(128)
            wf.seek(0)
            assert wf.read(128) == content[:128]

    def test_seek_error(self, webfile):
        with pytest.raises(WebFileError):
            webfile.seek(512)

    def test_seek_uses_request_scoped_range_and_preserves_headers(
        self, mock_session, mock_http_response
    ):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        ranged = mock_http_response(
            206,
            b"x" * 512,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 512-1023/1024",
                "Content-Length": "512",
            },
            "https://example.com/file",
        )
        reset = mock_http_response(
            206,
            b"x" * 1024,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 0-1023/1024",
                "Content-Length": "1024",
            },
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, ranged, reset]
        wf = WebFile(
            "https://example.com/file",
            headers={"Authorization": "Bearer secret", "X-Test": "1"},
            session=mock_session,
        )
        wf.open()
        assert "headers" not in mock_session.get.call_args_list[0].kwargs
        wf.seek(512)
        assert mock_session.get.call_args_list[1].kwargs["headers"] == {"Range": "bytes=512-"}
        assert wf.headers["Authorization"] == "Bearer secret"
        assert "Range" not in wf.headers
        assert mock_session.headers["Authorization"] == "Bearer secret"
        assert "Range" not in mock_session.headers
        wf.seek(0)
        assert mock_session.get.call_args_list[2].kwargs["headers"] == {"Range": None}
        assert "Range" not in wf.headers
        assert "Range" not in mock_session.headers
        assert wf.headers["Authorization"] == "Bearer secret"
        wf.close()

    def test_open_response_failure_clears_response(self, mocker, mock_session, mock_http_response):
        class FailingRaw:
            @property
            def decode_content(self):
                return False

            @decode_content.setter
            def decode_content(self, value):
                raise RuntimeError("decode configuration failed")

        response = mock_http_response(200, b"data", {"Content-Length": "4"})
        response.raw = FailingRaw()
        mock_session.get.return_value = response
        wf = WebFile("https://example.com/file", session=mock_session)
        with pytest.raises(RuntimeError, match="decode configuration failed"):
            wf.open()
        response.close.assert_called_once()
        assert wf.response is None

    def test_seek_server_ignoring_range_raises(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        ignored = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, ignored]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(WebFileSeekError, match="ignored Range"):
            wf.seek(512)
        ignored.close.assert_called_once()
        assert wf.response is None
        assert wf._seek_range is None
        wf.close()

    def test_seek_positive_offset_on_encoded_response_raises(
        self, mock_session, mock_http_response
    ):
        encoded = mock_http_response(
            200,
            b"compressed data",
            {
                "Accept-Ranges": "bytes",
                "Content-Length": "15",
                "Content-Encoding": "gzip",
            },
            "https://example.com/file",
        )
        mock_session.get.return_value = encoded
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(WebFileSeekError, match="compressed response"):
            wf.seek(5)
        assert mock_session.get.call_count == 1
        assert wf.response is encoded
        wf.close()

    def test_seek_rejects_encoded_range_response(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        encoded_range = mock_http_response(
            206,
            b"compressed",
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 512-1023/1024",
                "Content-Length": "10",
                "Content-Encoding": "gzip",
            },
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, encoded_range]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(WebFileSeekError, match="compressed response"):
            wf.seek(512)
        encoded_range.close.assert_called_once()
        assert wf.response is None
        assert wf._seek_range is None
        wf.close()

    @pytest.mark.parametrize("accept_ranges", ["Bytes", "bytes, none"])
    def test_seek_accepts_case_and_token_accept_ranges(
        self, mock_session, mock_http_response, accept_ranges
    ):
        first = mock_http_response(
            200,
            b"x" * 10,
            {"Accept-Ranges": accept_ranges, "Content-Length": "10"},
            "https://example.com/file",
        )
        ranged = mock_http_response(
            206,
            b"x" * 5,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 5-9/10",
                "Content-Length": "5",
            },
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, ranged]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        wf.seek(5)
        assert wf.response is ranged
        wf.close()

    def test_seek_mismatched_content_range_raises(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        wrong = mock_http_response(
            206,
            b"x" * 512,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 0-511/1024",
                "Content-Length": "512",
            },
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, wrong]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(WebFileSeekError, match="unexpected Content-Range"):
            wf.seek(512)
        wrong.close.assert_called_once()
        assert wf.response is None
        wf.close()

    def test_open_twice_closes_previous_response(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"first",
            {"Content-Length": "5"},
            "https://example.com/file",
        )
        second = mock_http_response(
            200,
            b"second",
            {"Content-Length": "6"},
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, second]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        wf.open()
        first.close.assert_called_once()
        assert wf.response is second
        assert mock_session.get.call_count == 2
        wf.close()

    def test_seek_range_does_not_leak_into_new_open(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        ranged = mock_http_response(
            206,
            b"x" * 512,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 512-1023/1024",
                "Content-Length": "512",
            },
            "https://example.com/file",
        )
        fresh = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, ranged, fresh]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        wf.seek(512)
        wf.close()
        wf.open()
        assert "headers" not in mock_session.get.call_args_list[2].kwargs
        assert wf._seek_range is None
        assert wf.position == 0
        wf.close()

    def test_url_change_clears_seek_range(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        ranged = mock_http_response(
            206,
            b"x" * 512,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 512-1023/1024",
                "Content-Length": "512",
            },
            "https://example.com/file",
        )
        changed = mock_http_response(
            200,
            b"y" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/other",
        )
        mock_session.get.side_effect = [first, ranged, changed]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        wf.seek(512)
        wf.url = "https://example.com/other"
        assert "headers" not in mock_session.get.call_args_list[2].kwargs
        assert wf._seek_range is None
        assert wf.position == 0
        wf.close()

    def test_seek_same_position_does_not_reopen(self, mock_session, mock_http_response):
        mock_session.get.return_value = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        with WebFile("https://example.com/file", session=mock_session) as wf:
            wf.seek(0)
            assert mock_session.get.call_count == 1

    def test_seek_closes_previous_response(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        ranged = mock_http_response(
            206,
            b"x" * 512,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 512-1023/1024",
                "Content-Length": "512",
            },
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, ranged]
        with WebFile("https://example.com/file", session=mock_session) as wf:
            wf.seek(512)
            first.close.assert_called_once()
            assert wf.response is ranged

    def test_seek_reopen_failure_clears_response(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, requests.exceptions.ConnectionError("boom")]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(WebFileConnectionError):
            wf.seek(512)
        first.close.assert_called_once()
        assert wf.response is None
        assert wf._seek_range is None
        assert "Range" not in wf.request_headers
        assert "Range" not in mock_session.headers
        wf.close()

    def test_seek_reopen_failure_restores_previous_range_coverage(
        self, mock_session, mock_http_response
    ):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        ranged = mock_http_response(
            206,
            b"x" * 512,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": "bytes 512-1023/1024",
                "Content-Length": "512",
            },
            "https://example.com/file",
        )
        mock_session.get.side_effect = [
            first,
            ranged,
            requests.exceptions.ConnectionError("boom"),
        ]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        wf.seek(512)
        assert wf._seek_range == "bytes=512-"
        with pytest.raises(WebFileConnectionError):
            wf.seek(768)
        assert wf.response is None
        assert wf._seek_range == "bytes=512-"
        assert "Range" not in wf.request_headers
        assert "Range" not in mock_session.headers
        wf.close()

    def test_seek_close_failure_clears_response_and_restores_range(
        self, mock_session, mock_http_response
    ):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        first.close.side_effect = RuntimeError("close failed")
        mock_session.get.return_value = first
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(RuntimeError, match="close failed"):
            wf.seek(512)
        assert wf.response is None
        assert wf._seek_range is None
        assert "Range" not in wf.request_headers
        assert "Range" not in mock_session.headers
        wf.close()

    def test_seek_reopen_http_error_restores_range(self, mock_session, mock_http_response):
        first = mock_http_response(
            200,
            b"x" * 1024,
            {"Accept-Ranges": "bytes", "Content-Length": "1024"},
            "https://example.com/file",
        )
        missing = mock_http_response(
            404,
            b"",
            {},
            "https://example.com/file",
        )
        mock_session.get.side_effect = [first, missing]
        wf = WebFile("https://example.com/file", session=mock_session)
        wf.open()
        with pytest.raises(WebFileClientError) as exc:
            wf.seek(512)
        assert exc.value.status_code == 404
        assert wf.response is None
        assert wf._seek_range is None
        assert "Range" not in wf.request_headers
        assert "Range" not in mock_session.headers
        wf.close()

    def test_seek_offset_equal_to_size_is_out_of_range(self, webfile):
        with pytest.raises(WebFileSeekError):
            with webfile as wf:
                wf.seek(1024)

    def test_seek_range_not_supported(self):
        with pytest.raises(WebFileSeekError):
            with WebFile("https://httpbin.org/bytes/1024") as wf:
                wf.seek(512)

    def test_seek_large_offset(self, webfile):
        with pytest.raises(WebFileSeekError):
            with webfile as wf:
                wf.seek(2048)

    def test_seek_negative_offset(self, webfile):
        with pytest.raises(WebFileSeekError):
            with webfile as wf:
                wf.seek(-1)

    def test_download_unlink(self, webfile):
        f = webfile.download()
        assert f.exists() is True
        assert webfile.download() == f

        webfile.unlink()
        assert f.exists() is False

    def test_headers_property_returns_copy(self, url):
        wf = WebFile(url, headers={"X-Test": "1"})
        snapshot = wf.headers
        snapshot["X-Test"] = "changed"
        assert wf.headers["X-Test"] == "1"

    def test_headers_setter_copies_mapping(self, url):
        wf = WebFile(url)
        headers = {"X-Test": "1"}
        wf.headers = headers
        headers["X-Test"] = "changed"
        assert wf.headers["X-Test"] == "1"

    def test_headers_getter_copies_session_headers(self, url):
        session = requests.Session()
        session.headers["X-Test"] = "1"
        wf = WebFile(url, session=session)
        snapshot = wf.headers
        snapshot["X-Test"] = "changed"
        assert session.headers["X-Test"] == "1"

    def test_headers_before_open_merges_configured_over_borrowed(self, url):
        session = requests.Session()
        session.headers["X-Session"] = "session"
        wf = WebFile(url, headers={"X-Configured": "configured"}, session=session)
        assert wf.headers["X-Session"] == "session"
        assert wf.headers["X-Configured"] == "configured"
        wf.headers = {"X-New": "new"}
        assert "X-New" not in session.headers

    def test_user_agent_lookup_is_case_insensitive(self, url):
        wf = WebFile(url, headers={"user-agent": "Custom/1.0"})
        assert wf.user_agent == "Custom/1.0"

    def test_headers_setter_updates_active_session_and_preserves_ua(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            200, b"ok", {"Content-Length": "2"}, "https://example.com/file"
        )
        wf = WebFile(
            "https://example.com/file",
            headers={"X-Old": "1", "User-Agent": "Custom/1.0"},
            directory=tmp_path,
            session=mock_session,
        )
        wf.open()
        mock_session.headers["User-Agent"] = "Custom/1.0"
        wf.headers = {"X-New": "2"}
        assert "X-Old" not in mock_session.headers
        assert mock_session.headers["X-New"] == "2"
        assert mock_session.headers["User-Agent"] == "Custom/1.0"
        wf.close()

    def test_download_unlink_file_name(self, webfile):
        f = webfile.download(file_name="test2.txt")
        assert f.exists() is True
        assert f.name == "test2.txt"
        assert webfile.file_name == "test2.txt"
        assert webfile.file_stem == "test2"
        assert webfile.file_suffix == ".txt"

        webfile.unlink()
        assert f.exists() is False

    def test_download_range(self, webfile, content):
        temp_file = Path("test.txt.part")

        with open(temp_file, "wb") as f:
            f.write(content[:128])

        f = webfile.download(file_name="test.txt")
        assert f.exists() is True
        assert temp_file.exists() is False

        webfile.unlink()
        assert f.exists() is False

    def test_download_range_not_supported(self, content):
        webfile = WebFile("https://httpbin.org/bytes/1024", file_name="test.txt")
        temp_file = Path("test.txt.part")

        with open(temp_file, "wb") as f:
            f.write(content[:128])

        f = webfile.download(file_name="test.txt")
        assert f.exists() is True
        assert temp_file.exists() is False

        webfile.unlink()
        assert f.exists() is False

    def test_download_progress_callback(self, url, file_name):
        web_file = WebFile(url, file_name=file_name)
        progresses = []

        def cb(current, total):
            progresses.append((current, total))

        web_file.download(progress_callback=cb)
        # The last callback should indicate completion
        assert progresses[-1][0] == progresses[-1][1] or progresses[-1][1] is None

        web_file.unlink()

    def test_eq01(self, webfile, url):
        assert webfile == WebFile(url)

    def test_exists_close(self):
        assert WebFile("https://httpbin.org/status/200").exists() is True

    def test_exists_open(self):
        with WebFile("https://httpbin.org/status/200") as wf:
            assert wf.exists() is True

    @pytest.mark.parametrize(
        ("status", "expected"),
        [(200, True), (404, False)],
    )
    def test_exists_open_response_status(self, status, expected, mock_http_response):
        wf = WebFile("https://example.com/file")
        wf.response = mock_http_response(status, b"", {}, "https://example.com/file")
        assert wf.exists() is expected

    def test_exists_open_server_error_returns_false(self, mock_http_response):
        wf = WebFile("https://example.com/file")
        response = mock_http_response(503, b"", {}, "https://example.com/file")
        wf.response = response
        assert wf.exists() is False
        assert wf.response is response

    def test_not_exists_close(self):
        assert WebFile("https://httpbin.org/status/404").exists() is False

    def test_not_found_error(self):
        with pytest.raises(WebFileClientError):
            with WebFile("https://httpbin.org/status/404"):
                pass

    def test_dnserror(self):
        with pytest.raises(WebFileError):
            with WebFile("http://a.temeteke.com"):
                pass

    def test_url_close(self):
        assert (
            WebFile("https://httpbin.org/redirect-to?url=https%3A%2F%2Fhttpbin.org%2F").url
            == "https://httpbin.org/redirect-to?url=https%3A%2F%2Fhttpbin.org%2F"
        )

    def test_url_open(self):
        with WebFile("https://httpbin.org/redirect-to?url=https%3A%2F%2Fhttpbin.org%2F") as wf:
            assert wf.url == "https://httpbin.org/"

    def test_headers_close(self):
        assert (
            WebFile("https://httpbin.org/headers", headers={"test": "test"}).headers["test"]
            == "test"
        )

    def test_headers_open(self):
        with WebFile("https://httpbin.org/headers", headers={"test": "test"}) as wf:
            assert wf.headers["test"] == "test"

    def test_cookies_close(self):
        cookies = WebFile("https://httpbin.org/cookies", cookies={"test": "test"}).cookies
        assert cookies.get_dict()["test"] == "test"

    def test_cookies_open(self):
        with WebFile("https://httpbin.org/cookies", cookies={"test": "test"}) as wf:
            assert wf.cookies.get_dict()["test"] == "test"

    def test_file_stem_close(self):
        assert WebFile("https://httpbin.org/image/jpeg").file_stem == "jpeg"

    def test_file_stem_open(self):
        with WebFile("https://httpbin.org/image/jpeg") as wf:
            assert wf.file_stem == "jpeg"

    def test_file_suffix_close(self):
        assert WebFile("https://httpbin.org/image/jpeg").file_suffix == ""

    def test_file_suffix_open(self):
        with WebFile("https://httpbin.org/image/jpeg") as wf:
            assert wf.file_suffix == ".jpg"

    def test_file_name_close(self):
        assert WebFile("https://httpbin.org/image/jpeg").file_name == "jpeg"

    def test_file_name_open(self):
        with WebFile("https://httpbin.org/image/jpeg") as wf:
            assert wf.file_name == "jpeg.jpg"

    def test_user_agent_close(self):
        assert not WebFile("https://httpbin.org/user-agent").user_agent

    def test_user_agent_open(self):
        with WebFile("https://httpbin.org/user-agent") as wf:
            assert "requests" not in wf.user_agent

    def test_session(self):
        session = requests.Session()
        session.headers["test"] = "test"
        assert WebFile("https://httpbin.org/headers", session=session).headers["test"] == "test"

    def test_jpeg_extension_close(self):
        """Test that .jpeg extension is preserved when WebFile is closed"""
        wf = WebFile("https://httpbin.org/image.jpeg")
        assert wf.file_suffix == ".jpeg"
        assert wf.file_name == "image.jpeg"

    def test_jpeg_extension_open(self):
        """Test that .jpeg extension is preserved when WebFile is opened (Content-Type: image/jpeg)"""
        wf = WebFile("https://example.com/photo.jpeg")

        # Mock the response with Content-Type: image/jpeg
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "image/jpeg"}
        mock_response.url = "https://example.com/photo.jpeg"
        wf.response = mock_response

        # Even though Content-Type is image/jpeg (which would default to .jpg),
        # the URL extension .jpeg should be preserved
        assert wf.file_suffix == ".jpeg"
        assert wf.file_name == "photo.jpeg"

    def test_jpg_extension_open(self):
        """Test that .jpg extension is preserved when WebFile is opened"""
        wf = WebFile("https://example.com/photo.jpg")

        # Mock the response with Content-Type: image/jpeg
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "image/jpeg"}
        mock_response.url = "https://example.com/photo.jpg"
        wf.response = mock_response

        assert wf.file_suffix == ".jpg"
        assert wf.file_name == "photo.jpg"

    def test_url_without_extension_uses_content_type(self):
        """Test that Content-Type is used when URL has no extension"""
        wf = WebFile("https://example.com/image")

        # Mock the response with Content-Type: image/png
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "image/png"}
        mock_response.url = "https://example.com/image"
        wf.response = mock_response

        # URL has no extension, so should use Content-Type which is image/png -> .png
        assert wf.file_suffix == ".png"
        assert wf.file_name == "image.png"

    def test_content_type_parameters_are_ignored(self):
        wf = WebFile("https://example.com/image")
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "image/png; charset=binary"}
        mock_response.url = "https://example.com/image"
        wf.response = mock_response

        assert wf.file_suffix == ".png"

    def test_read_without_open_raises_error(self, url, file_name):
        """Test that calling read() without opening raises WebFileError"""
        wf = WebFile(url, file_name=file_name)
        with pytest.raises(WebFileError, match="Response is not opened"):
            wf.read()

    def test_seek_without_open_raises_error(self, url, file_name):
        """Test that calling seek() without opening raises WebFileError"""
        wf = WebFile(url, file_name=file_name)
        with pytest.raises(WebFileError, match="not opened"):
            wf.seek(100)

    def test_temp_file_default(self, webfile):
        assert webfile.temp_file == webfile.file_path.with_name(webfile.file_path.name + ".part")
        assert webfile.temp_file == Path("test.txt.part")

    def test_download_temp_file_override(self, url, tmp_path):
        wf = WebFile(url, file_name="test.txt", directory=tmp_path)
        temp_file = tmp_path / "custom.part"

        f = wf.download(temp_file=temp_file)

        assert f.exists() is True
        assert wf.temp_file == tmp_path / "test.txt.part"
        assert temp_file.exists() is False
        assert (tmp_path / "test.txt.part").exists() is False

        wf.unlink()
        assert f.exists() is False

    def test_download_temp_file_override_is_not_stateful(self, url, tmp_path):
        wf = WebFile(url, file_name="test.txt", directory=tmp_path)

        wf.download(temp_file=tmp_path / "custom.part")

        assert wf.temp_file == tmp_path / "test.txt.part"

    def test_download_temp_file_override_unlink(self, url, tmp_path):
        wf = WebFile(url, file_name="test.txt", directory=tmp_path)
        temp_file = tmp_path / "custom.part"
        temp_file.write_bytes(b"partial")

        wf.unlink(temp_file=temp_file)

        assert temp_file.exists() is False

    def test_download_uses_content_disposition_name(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            200,
            b"payload",
            {"Content-Length": "7", "Content-Disposition": 'attachment; filename="real.mp4"'},
            "https://example.com/fallback.bin",
        )
        wf = WebFile(
            "https://example.com/fallback.bin",
            directory=tmp_path,
            session=mock_session,
        )

        result = wf.download()

        assert result == tmp_path / "real.mp4"
        assert result.read_bytes() == b"payload"
        assert wf.file_path == result
        wf.unlink()
        assert not result.exists()

    def test_download_resolved_name_survives_exists_and_unlink(
        self, tmp_path, mock_session, mock_http_response
    ):
        def response():
            return mock_http_response(
                200,
                b"payload",
                {
                    "Content-Length": "7",
                    "Content-Disposition": 'attachment; filename="real.mp4"',
                },
                "https://example.com/fallback.bin",
            )

        mock_session.get.side_effect = [response(), response()]
        wf = WebFile(
            "https://example.com/fallback.bin",
            directory=tmp_path,
            session=mock_session,
        )

        result = wf.download()
        assert result == tmp_path / "real.mp4"
        assert wf.exists() is True
        assert wf.file_path == result
        wf.unlink()
        assert not result.exists()

    def test_download_zero_length_known_size(self, tmp_path, mock_session, mock_http_response):
        mock_session.get.return_value = mock_http_response(
            200,
            b"",
            {"Content-Length": "0"},
            "https://example.com/empty.bin",
        )
        wf = WebFile(
            "https://example.com/empty.bin",
            directory=tmp_path,
            session=mock_session,
        )
        progress = []

        result = wf.download(
            progress_callback=lambda current, total: progress.append((current, total))
        )

        assert result == tmp_path / "empty.bin"
        assert result.read_bytes() == b""
        assert progress == [(0, 0)]

    def test_download_zero_length_rejects_extra_body(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            200,
            b"unexpected",
            {"Content-Length": "0"},
            "https://example.com/empty.bin",
        )
        wf = WebFile(
            "https://example.com/empty.bin",
            directory=tmp_path,
            session=mock_session,
        )
        with pytest.raises(WebFileError, match="larger"):
            wf.download()
        assert not (tmp_path / "empty.bin").exists()

    def test_file_suffix_none_keeps_existing_override(self, tmp_path, mock_session):
        mock_session.get.return_value = None
        wf = WebFile(
            "https://example.com/file",
            directory=tmp_path,
            file_suffix=".dat",
            session=mock_session,
        )
        wf.file_suffix = None
        assert wf.file_suffix == ".dat"

    def test_download_uses_content_type_extension_name(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            200,
            b"payload",
            {"Content-Length": "7", "Content-Type": "image/png"},
            "https://example.com/image",
        )
        wf = WebFile(
            "https://example.com/image",
            directory=tmp_path,
            session=mock_session,
        )

        result = wf.download()

        assert result == tmp_path / "image.png"
        assert result.read_bytes() == b"payload"
        assert wf.file_path == result
        wf.unlink()
        assert not result.exists()

    def test_download_reuses_complete_part_file(self, tmp_path, mock_session, mock_http_response):
        mock_session.get.return_value = mock_http_response(
            200,
            b"should not be read",
            {"Content-Length": "5", "Accept-Ranges": "bytes"},
            "https://example.com/file.bin",
        )
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )
        wf.temp_file.write_bytes(b"12345")
        progress = []

        result = wf.download(
            progress_callback=lambda current, total: progress.append((current, total))
        )

        assert result.read_bytes() == b"12345"
        assert not wf.temp_file.exists()
        assert progress == [(5, 5)]

    def test_download_content_encoding_ignores_part_and_range(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            200,
            b"decoded",
            {
                "Content-Encoding": "gzip",
                "Content-Length": "5",
                "Accept-Ranges": "bytes",
            },
            "https://example.com/file.bin",
        )
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )
        wf.temp_file.write_bytes(b"stale")

        result = wf.download()

        assert result.read_bytes() == b"decoded"
        assert mock_session.get.call_count == 1
        assert "headers" not in mock_session.get.call_args.kwargs

    def test_download_identity_encoding_allows_complete_part_reuse(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            200,
            b"should not be read",
            {
                "Content-Encoding": "identity",
                "Content-Length": "5",
                "Accept-Ranges": "bytes",
            },
            "https://example.com/file.bin",
        )
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )
        wf.temp_file.write_bytes(b"12345")
        progress = []

        result = wf.download(
            progress_callback=lambda current, total: progress.append((current, total))
        )

        assert result.read_bytes() == b"12345"
        assert progress == [(5, 5)]

    def test_new_response_content_type_is_not_masked_by_retained_name(
        self, tmp_path, mock_session, mock_http_response
    ):
        png = mock_http_response(
            200,
            b"payload",
            {"Content-Length": "7", "Content-Type": "image/png"},
            "https://example.com/image",
        )
        jpeg = mock_http_response(
            200,
            b"payload",
            {"Content-Length": "7", "Content-Type": "image/jpeg"},
            "https://example.com/image",
        )
        mock_session.get.side_effect = [png, jpeg]
        wf = WebFile(
            "https://example.com/image",
            directory=tmp_path,
            session=mock_session,
        )
        assert wf.download() == tmp_path / "image.png"

        wf.open()
        assert wf.file_path == tmp_path / "image.jpg"
        wf.close()
        assert wf.file_path == tmp_path / "image.png"

    def test_download_resume_restarts_on_http_416(
        self, tmp_path, mock_session, mock_http_response
    ):
        def full_response():
            return mock_http_response(
                200,
                b"x" * 1024,
                {
                    "Accept-Ranges": "bytes",
                    "Content-Length": "1024",
                    "Content-Disposition": 'attachment; filename="real.mp4"',
                },
                "https://example.com/fallback.bin",
            )

        unsatisfiable = mock_http_response(
            416,
            b"",
            {},
            "https://example.com/fallback.bin",
        )
        mock_session.get.side_effect = [full_response(), unsatisfiable, full_response()]
        wf = WebFile(
            "https://example.com/fallback.bin",
            directory=tmp_path,
            session=mock_session,
        )
        (tmp_path / "real.mp4.part").write_bytes(b"x" * 128)

        result = wf.download()

        assert result == tmp_path / "real.mp4"
        assert result.read_bytes() == b"x" * 1024
        assert mock_session.get.call_count == 3
        assert wf.file_path == result
        assert not (tmp_path / "real.mp4.part").exists()

    def test_download_rejects_partial_encoded_response(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            206,
            b"partial",
            {
                "Content-Encoding": "gzip",
                "Content-Range": "bytes 0-6/7",
                "Content-Length": "7",
            },
            "https://example.com/file.bin",
        )
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )
        with pytest.raises(WebFileError, match="Content-Encoding"):
            wf.download()
        assert not (tmp_path / "file.bin").exists()

    def test_download_existing_explicit_name_skips_request(self, tmp_path, mock_session):
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )
        existing = tmp_path / "file.bin"
        existing.write_bytes(b"already here")

        result = wf.download()

        assert result == existing
        assert result.read_bytes() == b"already here"
        mock_session.get.assert_not_called()

    def test_download_resume_restarts_when_server_ignores_range(
        self, tmp_path, mock_session, mock_http_response
    ):
        def full_response():
            return mock_http_response(
                200,
                b"x" * 1024,
                {"Accept-Ranges": "bytes", "Content-Length": "1024"},
                "https://example.com/file.bin",
            )

        mock_session.get.side_effect = [full_response(), full_response(), full_response()]
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )
        wf.temp_file.write_bytes(b"x" * 128)

        result = wf.download()

        assert result.read_bytes() == b"x" * 1024
        assert mock_session.get.call_count == 3
        assert not wf.temp_file.exists()

    @pytest.mark.parametrize(
        "override", [pytest.param(False, id="default"), pytest.param(True, id="override")]
    )
    def test_download_unknown_size_uses_temp_file(
        self, tmp_path, mock_session, mock_http_response, override
    ):
        mock_session.get.return_value = mock_http_response(200, b"generic response", {})
        wf = WebFile(
            "https://example.com/no-size.bin",
            file_name="no-size.bin",
            directory=tmp_path,
            session=mock_session,
        )
        temp_file = tmp_path / "custom.part" if override else wf.temp_file
        temp_file.write_bytes(b"stale")
        kwargs = {"temp_file": temp_file} if override else {}

        f = wf.download(**kwargs)

        assert f.read_bytes() == b"generic response"
        assert temp_file.exists() is False

    def test_download_unknown_size_interrupted_leaves_no_final_file(
        self, tmp_path, mock_session, mock_http_response, mocker
    ):
        mock_session.get.return_value = mock_http_response(200, b"partial data", {})
        wf = WebFile(
            "https://example.com/no-size.bin",
            file_name="no-size.bin",
            directory=tmp_path,
            session=mock_session,
        )
        mocker.patch.object(wf, "read", side_effect=[b"partial data", WebFileError("boom")])

        with pytest.raises(WebFileError):
            wf.download()

        assert wf.file_path.exists() is False
        assert wf.temp_file.read_bytes() == b"partial data"

    def test_download_size_mismatch_smaller_keeps_temp(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            206,
            b"x" * 10,
            {"Content-Range": "bytes 0-9/1024", "Accept-Ranges": "bytes", "Content-Length": "10"},
        )
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )

        with pytest.raises(WebFileError, match="smaller"):
            wf.download()

        assert wf.file_path.exists() is False
        assert wf.temp_file.read_bytes() == b"x" * 10

    def test_download_size_mismatch_larger_removes_temp(
        self, tmp_path, mock_session, mock_http_response
    ):
        mock_session.get.return_value = mock_http_response(
            206,
            b"x" * 10,
            {"Content-Range": "bytes 0-4/5", "Accept-Ranges": "bytes", "Content-Length": "10"},
        )
        wf = WebFile(
            "https://example.com/file.bin",
            file_name="file.bin",
            directory=tmp_path,
            session=mock_session,
        )

        with pytest.raises(WebFileError, match="larger"):
            wf.download()

        assert wf.file_path.exists() is False
        assert wf.temp_file.exists() is False

    def test_download_uses_move_for_cross_device(self, url, tmp_path, mocker):
        import errno

        wf = WebFile(url, file_name="test.txt", directory=tmp_path)
        mocker.patch(
            "os.rename",
            side_effect=OSError(errno.EXDEV, "Invalid cross-device link"),
        )

        f = wf.download()

        assert f.exists() is True
        assert f.read_bytes() == b"x" * 1024

    @staticmethod
    def _webfile_with_content_disposition(value, url="https://example.com/fallback.bin"):
        wf = WebFile(url)
        response = Mock()
        response.headers = {"Content-Disposition": value}
        response.url = url
        wf.response = response
        return wf

    def test_get_file_name_content_disposition_quoted(self):
        wf = self._webfile_with_content_disposition('attachment; filename="a.mp4"')
        assert wf.get_file_name() == "a.mp4"

    def test_get_file_name_content_disposition_without_type(self):
        wf = self._webfile_with_content_disposition("filename=a.mp4")
        assert wf.get_file_name() == "a.mp4"

    def test_get_file_name_content_disposition_without_type_multiple_params(self):
        wf = self._webfile_with_content_disposition('filename="a.mp4"; size=1')
        assert wf.get_file_name() == "a.mp4"

    def test_get_file_name_content_disposition_without_type_quoted_semicolon(self):
        wf = self._webfile_with_content_disposition('filename="a;b.mp4"')
        assert wf.get_file_name() == "a;b.mp4"

    def test_get_file_name_content_disposition_without_type_multiple_filenames(self):
        wf = self._webfile_with_content_disposition('filename="a.mp4"; filename="b.mp4"')
        assert wf.get_file_name() == "a.mp4"

    def test_get_file_name_content_disposition_extended_utf8(self):
        wf = self._webfile_with_content_disposition("attachment; filename*=UTF-8''a%20b.mp4")
        assert wf.get_file_name() == "a b.mp4"

    def test_get_file_name_content_disposition_extended_iso8859(self):
        wf = self._webfile_with_content_disposition(
            "attachment; filename*=iso-8859-1'en'%A3%20rates.mp4"
        )
        assert wf.get_file_name() == "\u00a3 rates.mp4"

    def test_get_file_name_content_disposition_extended_single_apostrophe(self):
        wf = self._webfile_with_content_disposition("attachment; filename*=UTF-8'a%20b.mp4")
        assert wf.get_file_name() == "a b.mp4"

    def test_get_file_name_content_disposition_extended_invalid_percent_falls_back(self):
        wf = self._webfile_with_content_disposition("attachment; filename*=UTF-8''a%ZZ.mp4")
        assert wf.get_file_name() == "fallback.bin"

    def test_get_file_name_content_disposition_unquoted_trailing_param(self):
        wf = self._webfile_with_content_disposition("attachment; filename=a.mp4; size=1")
        assert wf.get_file_name() == "a.mp4"

    def test_get_file_name_content_disposition_windows_path(self):
        wf = self._webfile_with_content_disposition(r'attachment; filename="C:\dir\a.mp4"')
        assert wf.get_file_name() == "a.mp4"

    def test_get_file_name_content_disposition_quoted_semicolon(self):
        wf = self._webfile_with_content_disposition('attachment; filename="a;b.mp4"')
        assert wf.get_file_name() == "a;b.mp4"

    def test_get_file_name_content_disposition_empty_falls_back(self):
        wf = self._webfile_with_content_disposition('attachment; filename=""')
        assert wf.get_file_name() == "fallback.bin"

    def test_get_file_name_content_disposition_dotdot_falls_back(self):
        wf = self._webfile_with_content_disposition('attachment; filename=".."')
        assert wf.get_file_name() == "fallback.bin"

    def test_get_file_name_content_disposition_unterminated_quote_falls_back(self):
        wf = self._webfile_with_content_disposition('attachment; filename="C:\\dir\\')
        assert wf.get_file_name() == "fallback.bin"

    def test_get_file_name_content_disposition_malformed_extended_falls_back(self):
        wf = self._webfile_with_content_disposition("attachment; filename*=a.mp4")
        assert wf.get_file_name() == "fallback.bin"

    def test_get_file_name_content_disposition_blank_falls_back(self):
        wf = self._webfile_with_content_disposition('attachment; filename="  "')
        assert wf.get_file_name() == "fallback.bin"

    def test_get_file_name_content_disposition_extended_priority(self):
        wf = self._webfile_with_content_disposition(
            "attachment; filename=\"a.mp4\"; filename*=UTF-8''b%20c.mp4"
        )
        assert wf.get_file_name() == "b c.mp4"

    def test_get_file_name_content_disposition_invalid_extended_falls_back_to_filename(self):
        wf = self._webfile_with_content_disposition(
            "attachment; filename=\"a.mp4\"; filename*=no-such-charset''b%20c.mp4"
        )
        assert wf.get_file_name() == "a.mp4"


# ============================================================================
# Integration Tests (require real HTTP connections)
# ============================================================================


@pytest.mark.integration
class TestWebFileIntegration:
    """Integration tests using real httpbin.org endpoints.

    These tests make actual network requests and verify the library
    works correctly with real-world HTTP responses.

    Run with: pytest tests/test_webfile.py -m integration -v
    """

    @pytest.mark.integration
    def test_real_http_download(self, tmp_path):
        """Test downloading a file from real httpbin.org"""
        url = "https://httpbin.org/bytes/1024"
        wf = WebFile(url, directory=tmp_path)

        with wf as f:
            content = f.read()
            assert len(content) == 1024

        wf.unlink()

    @pytest.mark.integration
    def test_real_range_request(self, tmp_path):
        """Test Range request with real httpbin.org"""
        url = "https://httpbin.org/range/1024"
        wf = WebFile(url, directory=tmp_path)

        with wf as f:
            # Read first 512 bytes
            content1 = f.read(512)
            assert len(content1) == 512

            # Read next 512 bytes
            content2 = f.read(512)
            assert len(content2) == 512

        wf.unlink()

    @pytest.mark.integration
    def test_real_headers(self):
        """Test that real HTTP headers are returned correctly"""
        url = "https://httpbin.org/headers"
        wf = WebFile(url, headers={"X-Test-Header": "test-value"})

        with wf as f:
            import json

            data = json.loads(f.read().decode())
            # httpbin.org echoes back the headers we sent
            assert "X-Test-Header" in data["headers"]
            assert data["headers"]["X-Test-Header"] == "test-value"

    @pytest.mark.integration
    def test_real_user_agent(self):
        """Test that User-Agent is set correctly in real requests"""
        url = "https://httpbin.org/user-agent"
        wf = WebFile(url)

        with wf as f:
            import json

            data = json.loads(f.read().decode())
            # Should contain some User-Agent string
            assert "user-agent" in data
            assert len(data["user-agent"]) > 0

    @pytest.mark.integration
    def test_real_redirect(self):
        """Test that redirects are followed correctly"""
        url = "https://httpbin.org/redirect-to?url=https://httpbin.org/get"
        wf = WebFile(url)

        with wf as f:
            # After redirect, final URL should be different
            assert "get" in wf.url
            content = f.read()
            assert len(content) > 0

    @pytest.mark.integration
    def test_real_404_error(self):
        """Test that 404 errors are handled correctly"""
        url = "https://httpbin.org/status/404"
        wf = WebFile(url)

        with pytest.raises(WebFileError):
            with wf:
                pass

    @pytest.mark.integration
    def test_real_file_download_with_progress(self, tmp_path):
        """Test downloading with progress callback"""
        url = "https://httpbin.org/bytes/10240"  # 10KB file
        wf = WebFile(url, directory=tmp_path, file_name="test_download.bin")

        progress_updates = []

        def progress_callback(current, total):
            progress_updates.append((current, total))

        file_path = wf.download(progress_callback=progress_callback)

        # Verify file was downloaded
        assert file_path.exists()
        assert file_path.stat().st_size == 10240

        # Verify progress was reported
        assert len(progress_updates) > 0
        # Last update should show completion
        assert progress_updates[-1][0] == progress_updates[-1][1]

        # Clean up
        file_path.unlink()

    @pytest.mark.integration
    def test_real_seek_operation(self, tmp_path):
        """Test seek operation with real Range request"""
        url = "https://httpbin.org/range/2048"
        wf = WebFile(url, directory=tmp_path)

        with wf as f:
            # Seek to middle
            f.seek(1024)
            content = f.read(512)
            assert len(content) == 512

        wf.unlink()


class TestWebFileMutableDefaults:
    def test_request_headers_not_shared(self):
        w1 = WebFile("https://a.com")
        w2 = WebFile("https://b.com")
        w1.request_headers["X"] = "1"
        assert "X" not in w2.request_headers

    def test_cookies_not_shared(self):
        from pyscraper import Cookie

        w1 = WebFile("https://a.com", cookies={"session": "abc"})
        w2 = WebFile("https://b.com", cookies={"other": "1"})
        assert w1.cookies.get_dict() == {"session": "abc"}
        assert w2.cookies.get_dict() == {"other": "1"}
        view = w1.cookies
        view.add(Cookie("mutated", "1", domain="a.com"))
        assert "mutated" not in w1.cookies.get_dict()


class TestWebFileIntegrationEdgeCases:
    """Integration tests for edge cases and error conditions."""

    @pytest.mark.integration
    def test_real_large_file_partial_download(self, tmp_path):
        """Test partially downloading a large file"""
        # Use a reasonably sized file (100KB)
        url = "https://httpbin.org/bytes/102400"
        wf = WebFile(url, directory=tmp_path)

        with wf as f:
            # Read only first 10KB
            content = f.read(10240)
            assert len(content) == 10240

        wf.unlink()

    @pytest.mark.integration
    def test_real_timeout_handling(self):
        """Test timeout handling with real endpoint"""
        # httpbin.org/delay/:n endpoint delays response by n seconds
        url = "https://httpbin.org/delay/10"
        wf = WebFile(url, timeout=2)  # 2 second timeout

        # This should timeout
        with pytest.raises(WebFileError):
            with wf:
                wf.read()

    @pytest.mark.integration
    def test_real_content_type_detection(self):
        """Test content type detection from real server"""
        # Request JSON endpoint
        url = "https://httpbin.org/json"
        wf = WebFile(url)

        with wf as f:
            # Should detect JSON content type
            assert "application/json" in f.response.headers.get("Content-Type", "")
            content = f.read()
            assert len(content) > 0

            # Parse to verify it's valid JSON
            import json

            data = json.loads(content.decode())
            assert isinstance(data, dict)


def test_file_package_modules_are_documented():
    from pathlib import Path

    architecture = Path("docs/development/architecture.md").read_text()
    for package in ("webfile", "hlsfile"):
        for module in (Path("pyscraper") / package).glob("*.py"):
            assert module.name in architecture
