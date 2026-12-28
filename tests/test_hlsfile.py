from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from pyscraper import Cookie, CookieJar
from pyscraper.cookies import coerce_cookie_jar
from pyscraper.hlsfile import HlsFile, HlsFileError
from pyscraper.hlsfile.paths import _validate_temp_directory
from pyscraper.webfile import WebFile


def _cookie(name, value="v", **kwargs):
    kwargs.setdefault("domain", "example.com")
    return Cookie(name=name, value=value, **kwargs)


@pytest.fixture(scope="session")
def url():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video.m3u8"


@pytest.fixture(scope="session")
def url_absolute():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_absolute_url.m3u8"


@pytest.fixture(scope="session")
def url_with_map():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_with_map.m3u8"


@pytest.fixture(scope="session")
def url_collide_seg():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_collide_seg.m3u8"


@pytest.fixture(scope="session")
def url_collide_init_query():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_collide_init_query.m3u8"


@pytest.fixture(scope="session")
def url_with_key():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_with_key.m3u8"


@pytest.fixture(scope="session")
def url_error():
    return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_.m3u8"


@pytest.fixture(scope="session")
def web_files():
    return [
        WebFile(
            "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video000.ts"
        ),
        WebFile(
            "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video001.ts"
        ),
        WebFile(
            "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video002.ts"
        ),
    ]


@pytest.fixture(scope="session")
def content(web_files):
    # Return mocked content instead of making real HTTP requests
    # This simulates the concatenated video segments
    # video000.ts (57152 bytes) + video001.ts (56400 bytes) + video002.ts (23312 bytes) = 136864 bytes
    segment_size = 20000  # Mock segment size
    return b"\x47" + b"x" * (segment_size * 3 - 1)  # 3 segments of ~20KB each


class TestHlsFile:
    @pytest.fixture
    def hls_file(self, url):
        return HlsFile(url)

    @pytest.fixture
    def hls_file_absolute_url(self, url_absolute):
        return HlsFile(url_absolute)

    @pytest.fixture
    def hls_file_error(self, url_error):
        return HlsFile(url_error)

    def test_url_01(self, hls_file, url):
        assert hls_file.url == url

    def test_url_02(self, hls_file, url_error):
        hls_file.web_files[0]
        hls_file.url = url_error
        assert hls_file.url == url_error

    def test_directory(self, hls_file):
        assert hls_file.directory == Path(".")

    def test_file_stem(self, hls_file):
        assert hls_file.file_stem == "video"

    def test_file_suffix(self, hls_file):
        assert hls_file.file_suffix == ".mp4"

    def test_file_name(self, hls_file):
        assert hls_file.file_name == "video.mp4"

    def test_constructor_file_stem_and_suffix(self, url, tmp_path):
        hls = HlsFile(url, directory=tmp_path, file_stem="custom", file_suffix=".mkv")
        assert hls.file_stem == "custom"
        assert hls.file_suffix == ".mkv"
        assert hls.file_name == "custom.mkv"
        assert hls.temp_directory == tmp_path / "custom"

    def test_m3u8_content_url(self, hls_file):
        assert (
            hls_file.m3u8_content_url.strip()
            == """
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:8
#EXTINF:8.341667,
https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video000.ts
#EXTINF:8.341667,
https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video001.ts
#EXTINF:3.336667,
https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video002.ts
#EXT-X-ENDLIST
""".strip()
        )

    def test_m3u8_content_file_name(self, hls_file):
        assert (
            hls_file.m3u8_content_file_name.strip()
            == """
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:8
#EXTINF:8.341667,
video000.ts
#EXTINF:8.341667,
video001.ts
#EXTINF:3.336667,
video002.ts
#EXT-X-ENDLIST
""".strip()
        )

    def test_web_files_01(self, hls_file):
        expected = [
            WebFile(
                "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video000.ts"
            ),
            WebFile(
                "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video001.ts"
            ),
            WebFile(
                "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video002.ts"
            ),
        ]
        assert list(hls_file.web_files) == expected
        assert list(hls_file.web_files) == expected

    def test_web_files_02(self, hls_file):
        assert (
            WebFile(
                "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video000.ts"
            )
            in hls_file.web_files
        )
        assert (
            WebFile(
                "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video001.ts"
            )
            in hls_file.web_files
        )
        assert (
            WebFile(
                "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video002.ts"
            )
            in hls_file.web_files
        )

    def test_read_all(self, hls_file, content):
        assert hls_file.read() == content

    def test_read_0(self, hls_file, content):
        hls_file.seek(0)
        assert hls_file.read(128) == content[:128]

    def test_read_512(self, hls_file, content):
        hls_file.seek(512)
        assert hls_file.read(128) == content[512 : 512 + 128]

    def test_read_57152(self, hls_file, content):
        hls_file.seek(57152)
        assert hls_file.read(128) == content[57152 : 57152 + 128]

    def test_read_60000(self, hls_file, content):
        hls_file.seek(60000)
        assert hls_file.read(128) == content[60000 : 60000 + 128]

    def test_read_256(self, hls_file, content):
        hls_file.seek(256)
        assert hls_file.read() == content[256:]

    def test_seek_then_reread_from_start(self, hls_file, content):
        hls_file.seek(512)
        assert hls_file.read(128) == content[512 : 512 + 128]
        hls_file.seek(0)
        assert hls_file.read(128) == content[:128]

    def test_read_files(self, hls_file, web_files):
        for hls_file_content, web_file in zip(hls_file.read_files(), web_files, strict=True):
            with web_file.open() as wf:
                assert hls_file_content == wf.read()

    def test_exists_true(self, hls_file):
        assert hls_file.exists()

    def test_exists_false(self, hls_file_error):
        assert not hls_file_error.exists()

    def test_download_unlink(self, hls_file):
        f = hls_file.download()
        assert f.exists()

        hls_file.unlink()
        assert not f.exists()

    def test_download_unlink_absolute_url(self, hls_file_absolute_url):
        f = hls_file_absolute_url.download()
        assert f.exists()

        hls_file_absolute_url.unlink()
        assert not f.exists()

    def test_download_unlink_file_name(self, hls_file):
        f = hls_file.download(file_name="video_file.mp4")
        assert f.exists()
        assert f.name == "video_file.mp4"

        hls_file.unlink()
        assert not f.exists()

    @pytest.mark.parametrize("failure_stage", ["resource", "merge"])
    def test_download_preserves_scratch_files_on_failure(
        self, url, tmp_path, mocker, failure_stage
    ):
        import ffmpy

        hls = HlsFile(url)
        scratch = tmp_path / "scratch"
        ffmpeg = mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg")
        if failure_stage == "resource":
            failure = RuntimeError("download failed")
            mocker.patch("pyscraper.hlsfile.core.WebFile.download", side_effect=failure)
            expected = RuntimeError
        else:
            failure = ffmpy.FFRuntimeError("ffmpeg", "", "boom", 1)
            ffmpeg.return_value.run.side_effect = failure
            expected = HlsFileError
        with pytest.raises(expected) as exc:
            hls.download(directory=tmp_path, temp_directory=scratch)
        assert exc.value is failure or exc.value.__cause__ is failure
        assert (scratch / "video.m3u8").exists()
        assert not hls.file_path.exists()
        if failure_stage == "resource":
            ffmpeg.assert_not_called()
        else:
            assert (scratch / "video000.ts").exists()
            ffmpeg.return_value.run.assert_called_once()

    def test_download_progress_callback(self, hls_file):
        progresses = []

        def cb(current, total):
            progresses.append((current, total))

        hls_file.download(progress_callback=cb)
        # The last callback should indicate completion
        assert progresses[-1][0] == progresses[-1][1]

        hls_file.unlink()

    def test_download_uses_allowed_extensions_all(self, url, tmp_path, mocker):
        from pyscraper.hlsfile import HlsFile

        hls = HlsFile(url)
        calls = []

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                calls.append((inputs, outputs, global_options, executable))
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0] if self.outputs else None
                if out_file:
                    Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        hls.download(directory=tmp_path)
        assert calls
        inputs, _, _, _ = calls[0]
        m3u8_key = str(tmp_path / "video" / "video.m3u8")
        input_opts = str(inputs.get(m3u8_key))
        assert "-allowed_extensions ALL" in input_opts
        assert "-extension_picky 0" in input_opts

    def test_temp_file_default(self, hls_file):
        assert hls_file.temp_file == hls_file.file_path.with_name("." + hls_file.file_path.name)
        assert hls_file.temp_file == Path(".video.mp4")

    def test_temp_directory_default(self, hls_file):
        assert hls_file.temp_directory == hls_file.directory / hls_file.file_stem
        assert hls_file.temp_directory == Path("video")

    def test_download_temp_file_override(self, url, tmp_path, mocker):
        hls = HlsFile(url)
        calls = []

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                calls.append((inputs, outputs))
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0] if self.outputs else None
                if out_file:
                    Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        temp_file = tmp_path / "custom.mp4"
        f = hls.download(directory=tmp_path, temp_file=temp_file)

        assert calls
        _, outputs = calls[0]
        assert str(temp_file) in outputs
        assert f == tmp_path / "video.mp4"
        assert f.exists()

    def test_download_temp_directory_override(self, url, tmp_path, mocker):
        hls = HlsFile(url)
        calls = []

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                calls.append((inputs, outputs))
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0] if self.outputs else None
                if out_file:
                    Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        mocker.patch("pyscraper.hlsfile.core.shutil.rmtree")
        temp_directory = tmp_path / "alt"

        hls.download(directory=tmp_path, temp_directory=temp_directory)

        assert hls.temp_directory == tmp_path / "video"
        inputs, _ = calls[0]
        assert str(temp_directory / "video.m3u8") in inputs
        assert (temp_directory / "video000.ts").exists()
        assert (temp_directory / "video001.ts").exists()
        assert (temp_directory / "video002.ts").exists()

    def test_download_file_stem_and_suffix(self, url, tmp_path, mocker):
        hls = HlsFile(url)
        calls = []

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                calls.append((inputs, outputs))
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0]
                Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        path = hls.download(directory=tmp_path, file_stem="custom", file_suffix=".mkv")
        assert path == tmp_path / "custom.mkv"
        inputs, _ = calls[0]
        assert str(tmp_path / "custom" / "custom.m3u8") in inputs

    def test_exists_then_download_temp_directory_override(self, url, tmp_path, mocker):
        hls = HlsFile(url)
        assert hls.exists() is True

        calls = []

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                calls.append((inputs, outputs))
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0] if self.outputs else None
                if out_file:
                    Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        mocker.patch("pyscraper.hlsfile.core.shutil.rmtree")
        temp_directory = tmp_path / "alt"

        hls.download(directory=tmp_path, temp_directory=temp_directory)

        inputs, _ = calls[0]
        assert str(temp_directory / "video.m3u8") in inputs
        assert (temp_directory / "video000.ts").exists()

    def test_unlink_removes_temp_file_and_directory(self, url, tmp_path):
        hls = HlsFile(url, directory=tmp_path)
        temp_file = hls.temp_file
        temp_directory = hls.temp_directory
        temp_file.write_bytes(b"partial")
        temp_directory.mkdir(parents=True, exist_ok=True)
        (temp_directory / "video000.ts").write_bytes(b"segment")

        hls.unlink()

        assert temp_file.exists() is False
        assert temp_directory.exists() is False

    def test_download_temp_paths_are_not_stateful(self, url, tmp_path, mocker):
        hls = HlsFile(url)

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0] if self.outputs else None
                if out_file:
                    Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        mocker.patch("pyscraper.hlsfile.core.shutil.rmtree")

        hls.download(directory=tmp_path, temp_directory=tmp_path / "alt")

        assert hls.temp_directory == tmp_path / "video"
        assert hls.temp_file == tmp_path / ".video.mp4"

    def test_download_uses_move_for_cross_device(self, url, tmp_path, mocker):
        import errno

        hls = HlsFile(url)
        mocker.patch(
            "os.rename",
            side_effect=OSError(errno.EXDEV, "Invalid cross-device link"),
        )

        f = hls.download(directory=tmp_path)

        assert f == tmp_path / "video.mp4"
        assert f.exists()
        assert f.read_bytes() == b"mock ffmpeg output"

    def test_unlink_temp_path_overrides(self, url, tmp_path):
        hls = HlsFile(url, directory=tmp_path)
        temp_file = tmp_path / "custom.mp4"
        temp_directory = tmp_path / "alt"
        temp_file.write_bytes(b"partial")
        temp_directory.mkdir(parents=True, exist_ok=True)
        (temp_directory / "video000.ts").write_bytes(b"segment")

        hls.unlink(temp_file=temp_file, temp_directory=temp_directory)

        assert temp_file.exists() is False
        assert temp_directory.exists() is False

    def test_extensionless_file_name_avoids_temp_directory_collision(self, tmp_path):
        hls = HlsFile(
            "https://example.com/video.m3u8",
            directory=tmp_path,
            file_name="video",
        )
        assert hls.temp_directory != hls.file_path
        assert hls.temp_directory == tmp_path / "video_hls"

    def test_get_file_name_ignores_content_disposition(self, url):
        from unittest.mock import Mock

        hls = HlsFile(url)
        hls.response = Mock(headers={"Content-Disposition": 'attachment; filename="evil.mp4"'})

        assert hls.get_file_name() == "video.mp4"

    def test_get_file_name_with_empty_url_basename(self):
        assert HlsFile("https://example.com/").get_file_name() == "video.mp4"

    @pytest.mark.parametrize("url", ["https://example.com/.", "https://example.com/.."])
    def test_get_file_name_with_dot_basenames(self, url):
        assert HlsFile(url).get_file_name() == "video.mp4"

    def test_uri_to_local_name_normalizes_dot_basename(self):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            "#EXTM3U\n#EXTINF:1,\nhttps://example.com/.\n#EXT-X-ENDLIST\n"
        )
        assert hls._uri_to_local_name == {"https://example.com/.": "video"}

    def test_resource_files_inherit_transport_settings(self, url, tmp_path):
        session = requests.Session()

        hls = HlsFile(
            url,
            headers={"X-Explicit": "1"},
            session=session,
            timeout=7,
        )
        resource_uri = next(iter(hls._uri_to_local_name))
        resource = hls._make_resource_file(resource_uri, tmp_path)
        assert resource.session is session
        assert resource.timeout == 7
        assert resource.request_headers == {"X-Explicit": "1"}
        playlist = hls._make_playlist_file(url)
        assert playlist.session is session
        assert playlist.timeout == 7
        assert playlist.request_headers == {"X-Explicit": "1"}

    def test_download_creates_output_directory_and_returns_existing_path(
        self, url, tmp_path, mocker
    ):
        hls = HlsFile(url)
        output_dir = tmp_path / "nested" / "out"

        class CaptureFFmpeg:
            def __init__(
                self, inputs=None, outputs=None, global_options=None, executable="ffmpeg"
            ):
                self.outputs = outputs or {}

            def run(self, *args, **kwargs):
                out_file = list(self.outputs.keys())[0]
                Path(out_file).write_bytes(b"mock")

        mocker.patch("pyscraper.hlsfile.core.ffmpy.FFmpeg", CaptureFFmpeg)
        result = hls.download(directory=output_dir)
        assert result == output_dir / "video.mp4"
        assert result.exists()
        assert hls.download(directory=output_dir) == result

    @pytest.mark.parametrize(
        "temp_directory", ["", "  ", " \t ", ".", "..", "./", "//", "/./", "foo/..", "/"]
    )
    def test_validate_temp_directory_rejects_dangerous(self, temp_directory, tmp_path):
        output = tmp_path / "out" / "video.mp4"
        with pytest.raises(ValueError):
            _validate_temp_directory(temp_directory, output)

    def test_validate_temp_directory_rejects_cwd(self, tmp_path):
        output = tmp_path / "video.mp4"
        with pytest.raises(ValueError):
            _validate_temp_directory(str(Path.cwd()), output)

    def test_validate_temp_directory_rejects_cwd_ancestor(self, tmp_path, monkeypatch):
        cwd = tmp_path / "cwd" / "sub"
        cwd.mkdir(parents=True)
        monkeypatch.chdir(cwd)
        output = tmp_path / "out" / "video.mp4"
        with pytest.raises(ValueError):
            _validate_temp_directory(tmp_path / "cwd", output)

    def test_validate_temp_directory_rejects_output_and_ancestors(self, tmp_path):
        output = tmp_path / "out" / "video.mp4"
        for temp_directory in (output, output.parent, tmp_path):
            with pytest.raises(ValueError):
                _validate_temp_directory(temp_directory, output)

    def test_validate_temp_directory_allows_sibling(self, tmp_path):
        output = tmp_path / "out" / "video.mp4"
        sibling = tmp_path / "alt"
        assert _validate_temp_directory(sibling, output) == sibling

    @pytest.mark.parametrize("method", ["download", "unlink"])
    @pytest.mark.parametrize(
        "temp_directory, expected",
        [("", ""), (None, "default"), ("custom", "custom")],
    )
    def test_temp_directory_is_forwarded_to_validator(
        self, url, mocker, method, temp_directory, expected
    ):
        hls = HlsFile(url)
        default = hls.temp_directory
        validator = mocker.patch(
            "pyscraper.hlsfile.core._validate_temp_directory", side_effect=ValueError
        )

        with pytest.raises(ValueError):
            getattr(hls, method)(temp_directory=temp_directory)

        passed = validator.call_args.args[0]
        if expected == "default":
            assert passed == default
        else:
            assert passed == expected

    def test_download_rejects_temp_directory_containing_output(self, url, tmp_path):
        hls = HlsFile(url)
        output_dir = tmp_path / "out"
        with pytest.raises(ValueError):
            hls.download(directory=output_dir, temp_directory=output_dir)
        assert output_dir.exists() is False

    def test_download_rejects_temp_directory_equal_to_output(self, url, tmp_path):
        hls = HlsFile(url)
        with pytest.raises(ValueError):
            hls.download(directory=tmp_path, temp_directory=tmp_path / "video.mp4")
        assert (tmp_path / "video.mp4").exists() is False

    def test_unlink_rejects_temp_directory_containing_output_without_deleting(self, url, tmp_path):
        hls = HlsFile(url, directory=tmp_path, file_name="video.mp4")
        file_path = hls.file_path
        temp_directory = hls.temp_directory
        file_path.write_bytes(b"merged")
        temp_directory.mkdir(parents=True, exist_ok=True)
        (temp_directory / "video000.ts").write_bytes(b"segment")

        with pytest.raises(ValueError):
            hls.unlink(temp_directory=tmp_path)

        assert file_path.exists() is True
        assert temp_directory.exists() is True

    def test_session(self):
        session = requests.Session()
        session.headers["test"] = "test"
        assert HlsFile("https://httpbin.org/headers", session=session).headers["test"] == "test"

    def test_clear_cache(self, hls_file):
        """Test that clear_cache removes all cached properties"""
        # Access cached properties to ensure they are cached
        _ = hls_file.m3u8_obj
        _ = hls_file.m3u8_content
        _ = hls_file.m3u8_content_url
        _ = hls_file.m3u8_content_file_name
        _ = hls_file._uri_to_local_name
        _ = hls_file.web_files

        # Verify properties are cached (accessing __dict__ directly)
        assert "m3u8_obj" in hls_file.__dict__
        assert "m3u8_content" in hls_file.__dict__
        assert "m3u8_content_url" in hls_file.__dict__
        assert "m3u8_content_file_name" in hls_file.__dict__
        assert "_uri_to_local_name" in hls_file.__dict__
        assert "web_files" in hls_file.__dict__

        # Clear cache
        hls_file.clear_cache()

        # Verify all cached properties are removed
        assert "m3u8_obj" not in hls_file.__dict__
        assert "m3u8_content" not in hls_file.__dict__
        assert "m3u8_content_url" not in hls_file.__dict__
        assert "m3u8_content_file_name" not in hls_file.__dict__
        assert "_uri_to_local_name" not in hls_file.__dict__
        assert "web_files" not in hls_file.__dict__

    def test_url_change_clears_cache(self, hls_file, url_error):
        """Test that changing URL automatically clears cached properties"""
        # Access cached properties
        _ = hls_file.m3u8_obj
        _ = hls_file.web_files

        # Verify properties are cached
        assert "m3u8_obj" in hls_file.__dict__
        assert "web_files" in hls_file.__dict__

        # Change URL (should trigger clear_cache)
        hls_file.url = url_error

        # Verify cache was cleared
        assert "m3u8_obj" not in hls_file.__dict__
        assert "web_files" not in hls_file.__dict__

    def test_cached_property_recomputation(self, hls_file):
        """Test that cached properties are recomputed after clearing cache"""
        # Access and cache a property
        first_obj = hls_file.m3u8_obj
        first_id = id(first_obj)

        # Clear cache
        hls_file.clear_cache()

        # Access again - should create new object
        second_obj = hls_file.m3u8_obj
        second_id = id(second_obj)

        # Objects should have same content but different identity (new instance)
        assert first_id != second_id
        assert first_obj.is_variant == second_obj.is_variant

    def test_web_files_headers_cookies_not_shared(self):
        hls = HlsFile("https://a.com/playlist.m3u8")
        wf1 = WebFile(
            "https://a.com/seg0.ts", headers=dict(hls.headers), cookies=dict(hls.cookies)
        )
        wf2 = WebFile(
            "https://a.com/seg1.ts", headers=dict(hls.headers), cookies=dict(hls.cookies)
        )
        wf1.request_headers["X"] = "1"
        assert "X" not in wf2.request_headers

    def test_no_map_in_segment_only_playlist(self, hls_file):
        content = hls_file.m3u8_content_file_name
        assert "#EXT-X-MAP:" not in content
        assert (
            content.strip()
            == """
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:8
#EXTINF:8.341667,
video000.ts
#EXTINF:8.341667,
video001.ts
#EXTINF:3.336667,
video002.ts
#EXT-X-ENDLIST
""".strip()
        )


class TestHlsFileWithMap:
    @pytest.fixture
    def hls_file_with_map(self, url_with_map):
        return HlsFile(url_with_map)

    def test_m3u8_content_file_name_has_map(self, hls_file_with_map):
        content = hls_file_with_map.m3u8_content_file_name
        assert "#EXT-X-MAP:" in content
        assert "init.mp4?token=abc" not in content
        assert '#EXT-X-MAP:URI="init.mp4"' in content
        assert "BYTERANGE" in content

    def test_m3u8_content_file_name_segments(self, hls_file_with_map):
        content = hls_file_with_map.m3u8_content_file_name
        assert "seg0.m4s" in content
        assert "seg1.m4s" in content
        assert "#EXTINF:" in content
        assert "seg0.m4s" in content

    def test_web_files_order(self, hls_file_with_map):
        files = hls_file_with_map.web_files
        assert len(files) == 3
        assert files[0].file_name == "init.mp4"
        assert files[0].file_name.endswith(".mp4")
        assert files[1].file_name == "seg0.m4s"
        assert files[2].file_name == "seg1.m4s"

    def test_read_contains_init(self, hls_file_with_map):
        data = hls_file_with_map.read()
        assert data[:5] == b"i" * 5
        assert b"xx" in data

    def test_download_with_map(self, hls_file_with_map):
        f = hls_file_with_map.download()
        assert f.exists()
        hls_file_with_map.unlink()
        assert not f.exists()


class TestHlsFileCollideSeg:
    @pytest.fixture
    def hls_file_collide_seg(self, url_collide_seg):
        return HlsFile(url_collide_seg)

    def test_uri_to_local_name_uses_hash(self, hls_file_collide_seg):
        mapping = hls_file_collide_seg._uri_to_local_name
        uris = list(mapping.keys())
        assert len(uris) == 4
        names = list(mapping.values())
        for name in names:
            assert "_" in name

    def test_seg_filenames_differ(self, hls_file_collide_seg):
        mapping = hls_file_collide_seg._uri_to_local_name
        seg_uris = [s.absolute_uri for s in hls_file_collide_seg.m3u8_obj.segments]
        f0, f1 = (mapping[u] for u in seg_uris)
        assert f0 != f1
        assert f0.endswith(".ts")
        assert f1.endswith(".ts")
        assert f0 != "seg.ts"
        assert f1 != "seg.ts"

    def test_init_filenames_differ(self, hls_file_collide_seg):
        mapping = hls_file_collide_seg._uri_to_local_name
        init_uris = [s.init_section.absolute_uri for s in hls_file_collide_seg.m3u8_obj.segments]
        f0, f1 = (mapping[u] for u in init_uris)
        assert f0 != f1
        assert f0.endswith(".mp4")
        assert f1.endswith(".mp4")
        assert f0 != "init.mp4"
        assert f1 != "init.mp4"

    def test_m3u8_content_file_name_no_original(self, hls_file_collide_seg):
        content = hls_file_collide_seg.m3u8_content_file_name
        assert "a/init.mp4" not in content
        assert "b/init.mp4" not in content
        assert "a/seg.ts" not in content
        assert "b/seg.ts" not in content

    def test_web_files_filenames_differ(self, hls_file_collide_seg):
        filenames = [wf.file_name for wf in hls_file_collide_seg.web_files]
        assert len(filenames) == len(set(filenames))

    def test_web_files_order(self, hls_file_collide_seg):
        files = hls_file_collide_seg.web_files
        assert len(files) == 4
        assert files[0].file_name.endswith(".mp4")
        assert files[1].file_name.endswith(".ts")
        assert files[2].file_name.endswith(".mp4")
        assert files[3].file_name.endswith(".ts")
        assert files[0].file_name != files[2].file_name

    def test_download(self, hls_file_collide_seg):
        f = hls_file_collide_seg.download()
        assert f.exists()
        hls_file_collide_seg.unlink()
        assert not f.exists()

    def test_read_order(self, hls_file_collide_seg):
        data = hls_file_collide_seg.read()
        assert data[:200] == b"i" * 200
        assert data[200:20200] == b"x" * 20000
        assert data[20200:20400] == b"i" * 200
        assert data[20400:] == b"x" * 20000


class TestHlsFileCollideInitQuery:
    @pytest.fixture
    def hls_file_collide_query(self, url_collide_init_query):
        return HlsFile(url_collide_init_query)

    def test_uri_to_local_name_size(self, hls_file_collide_query):
        mapping = hls_file_collide_query._uri_to_local_name
        assert len(mapping) == 4

    def test_init_filenames_differ(self, hls_file_collide_query):
        mapping = hls_file_collide_query._uri_to_local_name
        init_uris = [s.init_section.absolute_uri for s in hls_file_collide_query.m3u8_obj.segments]
        f0, f1 = (mapping[u] for u in init_uris)
        assert f0 != f1

    def test_web_files_order(self, hls_file_collide_query):
        files = hls_file_collide_query.web_files
        assert len(files) == 4
        assert files[0].file_name.endswith(".mp4")
        assert "seg0" in files[1].file_name
        assert files[2].file_name.endswith(".mp4")
        assert "seg1" in files[3].file_name
        assert files[0].file_name != files[2].file_name

    def test_m3u8_content_file_name_uses_local(self, hls_file_collide_query):
        content = hls_file_collide_query.m3u8_content_file_name
        assert "init.mp4?token=a" not in content
        assert "init.mp4?token=b" not in content

    def test_download(self, hls_file_collide_query):
        f = hls_file_collide_query.download()
        assert f.exists()
        hls_file_collide_query.unlink()
        assert not f.exists()


class TestHlsFileQueryString:
    @pytest.fixture
    def url_with_qs(self):
        return "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video.m3u8?token=abc123"

    @pytest.fixture
    def hls_file_qs(self, url_with_qs):
        return HlsFile(url_with_qs)

    def test_web_files_preserve_query_string(self, hls_file_qs):
        files = hls_file_qs.web_files
        for wf in files:
            assert "token=abc123" in wf.url, f"Query string missing in {wf.url}"

    def test_web_files_urls(self, hls_file_qs):
        files = hls_file_qs.web_files
        assert len(files) == 3
        assert (
            files[0].url
            == "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video000.ts?token=abc123"
        )
        assert (
            files[1].url
            == "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video001.ts?token=abc123"
        )
        assert (
            files[2].url
            == "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video002.ts?token=abc123"
        )

    def test_m3u8_content_url_no_query_params_in_segments(self, hls_file_qs):
        content = hls_file_qs.m3u8_content_url
        assert "?token=abc123" not in content

    def test_with_map_preserves_query_string(self):
        url = "https://raw.githubusercontent.com/temeteke/pyscraper/master/tests/testdata/video_with_map.m3u8?token=xyz"
        hls = HlsFile(url)
        files = hls.web_files
        assert len(files) == 3
        # init.mp4 already has ?token=abc in the playlist, so it keeps its own query
        assert "?token=abc" in files[0].url
        # segments get the parent query string appended
        assert files[1].url.endswith("?token=xyz")
        assert files[2].url.endswith("?token=xyz")

    def test_from_url_getter(self, hls_file_qs, url_with_qs):
        assert hls_file_qs.url == url_with_qs


class TestHlsFileResourceOrder:
    def test_repeated_init_sections_follow_segment_order(self):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:4
#EXT-X-MAP:URI="a.mp4"
#EXTINF:4,
seg1.m4s
#EXT-X-MAP:URI="b.mp4"
#EXTINF:4,
seg2.m4s
#EXT-X-MAP:URI="a.mp4"
#EXTINF:4,
seg3.m4s
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        assert [wf.file_name for wf in hls.web_files] == [
            "a.mp4",
            "seg1.m4s",
            "b.mp4",
            "seg2.m4s",
            "a.mp4",
            "seg3.m4s",
        ]

    def test_read_handles_short_reads_within_and_across_resources(self, mocker):
        import contextlib

        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-TARGETDURATION:4
#EXTINF:4,
seg1.m4s
#EXTINF:4,
seg2.m4s
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        content = {
            "https://example.com/seg1.m4s": b"abcde",
            "https://example.com/seg2.m4s": b"fghij",
        }

        class ShortReader:
            def __init__(self, data):
                self.data = data
                self.pos = 0
                self.size = len(data)

            def read(self, size=None):
                if self.pos >= len(self.data):
                    return b""
                limit = 2 if size is None else min(size, 2)
                chunk = self.data[self.pos : self.pos + limit]
                self.pos += len(chunk)
                return chunk

        @contextlib.contextmanager
        def fake_open(web_file):
            yield ShortReader(content[web_file.url])

        mocker.patch.object(hls, "_open_resource", fake_open)
        assert hls.read(5) == b"abcde"
        assert hls.read(5) == b"fghij"
        assert hls.read(1) == b""
        hls.seek(0)
        assert hls.read() == b"abcdefghij"
        hls.seek(0)
        assert hls.read(-1) == b"abcdefghij"
        hls.seek(0)
        assert list(hls.read_files()) == [b"abcde", b"fghij"]

    def test_resource_download_reuses_scratch_without_request(self, tmp_path, mock_session):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8", session=mock_session)
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\nseg.m4s\n#EXT-X-ENDLIST\n",
            uri="https://example.com/list.m3u8",
        )
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        (scratch / "seg.m4s").write_bytes(b"cached")
        resource = hls._make_resource_file("https://example.com/seg.m4s", scratch)

        resource.download()

        assert (scratch / "seg.m4s").read_bytes() == b"cached"
        mock_session.get.assert_not_called()

    def test_cache_invalidates_on_headers_and_name_changes(self, tmp_path):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\nseg.ts\n#EXT-X-ENDLIST\n",
            uri="https://example.com/list.m3u8",
        )
        _ = hls.web_files
        assert "web_files" in hls.__dict__
        hls.headers = {"X-Test": "1"}
        assert "m3u8_obj" not in hls.__dict__
        assert "web_files" not in hls.__dict__

        hls.__dict__["m3u8_obj"] = m3u8.loads(
            "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\nseg.ts\n#EXT-X-ENDLIST\n",
            uri="https://example.com/list.m3u8",
        )
        _ = hls.web_files
        hls.directory = tmp_path
        assert "web_files" not in hls.__dict__
        _ = hls.web_files
        hls.file_stem = "custom"
        assert "web_files" not in hls.__dict__
        _ = hls.web_files
        hls.file_name = "custom.mp4"
        assert "web_files" not in hls.__dict__

    def test_url_change_resets_position(self):
        hls = HlsFile("https://example.com/a.m3u8")
        hls.position = 100
        hls.url = "https://example.com/b.m3u8"
        assert hls.position == 0

    def test_uri_less_segment_rewrite_does_not_raise(self):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n#EXT-X-ENDLIST\n",
            uri="https://example.com/list.m3u8",
        )
        assert isinstance(hls.m3u8_content_file_name, str)

    def test_variant_playlist_cycle_is_wrapped(self):
        content = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\nvariant.m3u8\n"

        class CyclicHlsFile(HlsFile):
            def _fetch_playlist(self, url):
                return content, url, None

        hls = CyclicHlsFile("https://example.com/master.m3u8")
        with pytest.raises(HlsFileError, match="cycle"):
            _ = hls.m3u8_obj

    def test_unknown_size_resource_can_be_read_repeatedly(self, mocker):
        import contextlib

        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-TARGETDURATION:4
#EXTINF:4,
seg1.m4s
#EXTINF:4,
seg2.m4s
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        content = {
            "https://example.com/seg1.m4s": b"abcde",
            "https://example.com/seg2.m4s": b"fghij",
        }

        class UnknownSizeReader:
            def __init__(self, data):
                self.data = data
                self.pos = 0
                self.size = None

            def read(self, size=None):
                if self.pos >= len(self.data):
                    return b""
                if size is None or size < 0:
                    chunk = self.data[self.pos :]
                else:
                    chunk = self.data[self.pos : self.pos + min(size, 2)]
                self.pos += len(chunk)
                return chunk

        @contextlib.contextmanager
        def fake_open(web_file):
            yield UnknownSizeReader(content[web_file.url])

        mocker.patch.object(hls, "_open_resource", fake_open)
        assert hls.read(3) == b"abc"
        assert hls.read(3) == b"def"
        assert hls.read(3) == b"ghi"
        assert hls.read(3) == b"j"
        assert hls.read(1) == b""

    def test_read_files_shares_one_operation_session(self, url, mocker):
        hls = HlsFile(url)
        sessions = []
        original = hls._make_resource_file

        def record_session(uri, temp_directory):
            resource = original(uri, temp_directory)
            sessions.append(resource.session)
            return resource

        mocker.patch.object(hls, "_make_resource_file", side_effect=record_session)
        assert list(hls.read_files())
        assert sessions
        assert all(session is sessions[0] for session in sessions)
        assert hls.session is None

    def test_unreferenced_segment_map_is_not_downloaded(self):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:4
#EXTINF:4,
seg1.m4s
#EXT-X-MAP:URI="solo.mp4"
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        assert [wf.file_name for wf in hls.web_files] == ["seg1.m4s"]
        assert hls.web_files[0].url == "https://example.com/seg1.m4s"
        assert "https://example.com/solo.mp4" not in hls._uri_to_local_name
        assert "solo.mp4" not in hls.m3u8_content_file_name

    def test_read_preserves_repeated_init_bytes_in_stream_order(self, mocker):
        import contextlib

        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:4
#EXT-X-MAP:URI="a.mp4"
#EXTINF:4,
seg1.m4s
#EXT-X-MAP:URI="b.mp4"
#EXTINF:4,
seg2.m4s
#EXT-X-MAP:URI="a.mp4"
#EXTINF:4,
seg3.m4s
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        content = {
            "https://example.com/a.mp4": b"A",
            "https://example.com/b.mp4": b"B",
            "https://example.com/seg1.m4s": b"1",
            "https://example.com/seg2.m4s": b"2",
            "https://example.com/seg3.m4s": b"3",
        }

        class Reader:
            def __init__(self, data):
                self.data = data
                self.done = False
                self.size = len(data)

            def read(self, size=None):
                if self.done:
                    return b""
                self.done = True
                return self.data

        @contextlib.contextmanager
        def fake_open(web_file):
            yield Reader(content[web_file.url])

        mocker.patch.object(hls, "_open_resource", fake_open)
        assert hls.read() == b"A1B2A3"

    def test_exists_checks_first_referenced_resource(self, mocker):
        import m3u8

        from pyscraper.webfile import WebFile

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:4
#EXTINF:4,
seg1.m4s
#EXT-X-MAP:URI="solo.mp4"
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        checked = []
        mocker.patch.object(
            WebFile,
            "exists",
            lambda self: checked.append(self.url) or True,
        )
        assert hls.exists() is True
        assert checked == ["https://example.com/seg1.m4s"]

    def test_download_deduplicates_repeated_init_resources(self, tmp_path, mocker):
        import m3u8

        hls = HlsFile("https://example.com/list.m3u8")
        hls.__dict__["m3u8_obj"] = m3u8.loads(
            """#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:4
#EXT-X-MAP:URI="a.mp4"
#EXTINF:4,
seg1.m4s
#EXT-X-MAP:URI="b.mp4"
#EXTINF:4,
seg2.m4s
#EXT-X-MAP:URI="a.mp4"
#EXTINF:4,
seg3.m4s
#EXT-X-ENDLIST
""",
            uri="https://example.com/list.m3u8",
        )
        download = mocker.patch.object(hls, "_download_resource")
        progress = []
        hls._download_resources(tmp_path, lambda current, total: progress.append((current, total)))
        assert [call.args[0].file_name for call in download.call_args_list] == [
            "a.mp4",
            "seg1.m4s",
            "b.mp4",
            "seg2.m4s",
            "seg3.m4s",
        ]
        assert progress == [(1, 5), (2, 5), (3, 5), (4, 5), (5, 5)]


class TestHlsFileWithKey:
    @pytest.fixture
    def hls_file_with_key(self, url_with_key):
        return HlsFile(url_with_key)

    def test_uri_to_local_name_contains_key(self, hls_file_with_key):
        mapping = hls_file_with_key._uri_to_local_name
        assert "https://cdn.example.com/key.bin" in mapping
        assert mapping["https://cdn.example.com/key.bin"] == "key.bin"

    def test_m3u8_content_file_name_rewrites_key_uri(self, hls_file_with_key):
        content = hls_file_with_key.m3u8_content_file_name
        assert 'URI="key.bin"' in content
        assert "https://cdn.example.com/key.bin" not in content

    def test_web_files_contains_key(self, hls_file_with_key):
        files = hls_file_with_key.web_files
        assert len(files) == 4
        assert files[0].file_name.endswith(".ts")
        assert files[3].file_name == "key.bin"

    def test_web_files_keys_at_end(self, hls_file_with_key):
        files = hls_file_with_key.web_files
        assert files[-1].file_name == "key.bin"

    def test_read_raises_on_encrypted(self, hls_file_with_key):
        with pytest.raises(HlsFileError, match=r"Cannot read\(\) encrypted"):
            hls_file_with_key.read()

    def test_read_files_raises_on_encrypted(self, hls_file_with_key):
        with pytest.raises(HlsFileError, match=r"Cannot read_files\(\) encrypted"):
            list(hls_file_with_key.read_files())

    def test_has_encryption_true(self, hls_file_with_key):
        assert hls_file_with_key._has_encryption is True

    def test_has_encryption_false(self, url):
        assert HlsFile(url)._has_encryption is False

    def test_clear_cache_includes_has_encryption(self, hls_file_with_key):
        _ = hls_file_with_key._has_encryption
        assert "_has_encryption" in hls_file_with_key.__dict__
        hls_file_with_key.clear_cache()
        assert "_has_encryption" not in hls_file_with_key.__dict__


class TestHlsFileExtensibility:
    def test_playlist_web_file_class_can_be_replaced(self):
        from types import SimpleNamespace

        from pyscraper import Cookie, CookieJar

        created = []

        class RecordingPlaylistFile:
            def __init__(self, url, session=None, headers=None, cookies=None, **kwargs):
                created.append(url)
                self.url = url
                self.response = None
                self.cookies = CookieJar(
                    [Cookie("playlist", "set", domain="cdn.example.com", path="/base")]
                )

            def __enter__(self):
                self.response = SimpleNamespace(url="https://cdn.example.com/base/index.m3u8")
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b"#EXTM3U\n#EXTINF:1,\nsegment.ts\n#EXT-X-ENDLIST\n"

        class CustomHlsFile(HlsFile):
            _web_file_class = RecordingPlaylistFile

        source_url = "https://EXAMPLE.com/Playlist.m3u8?Token=AbC"
        hls = CustomHlsFile(source_url)
        playlist = hls.m3u8_obj

        assert created == [source_url]
        assert playlist.segments[0].absolute_uri == "https://cdn.example.com/base/segment.ts"
        cookies = list(hls.cookies)
        assert [(c.name, c.value, c.domain, c.path) for c in cookies] == [
            ("playlist", "set", "cdn.example.com", "/base")
        ]

    def test_fetch_playlist_hook_mapping_cookies_bind_to_playlist_url(self, mocker):
        mocker.patch("pyscraper.hlsfile.core.WebFile", side_effect=AssertionError("WebFile used"))

        class MappingHlsFile(HlsFile):
            def _fetch_playlist(self, url):
                return (
                    "#EXTM3U\n#EXTINF:1,\nsegment.ts\n#EXT-X-ENDLIST\n",
                    url,
                    {"mapped": "yes"},
                )

        hls = MappingHlsFile("https://source.example/list.m3u8")
        _ = hls.m3u8_obj
        cookie = next(iter(hls.cookies))
        assert cookie.name == "mapped"
        assert cookie.domain == "source.example"
        assert cookie.host_only is True

    def test_fetch_playlist_hook_can_supply_cookies_without_web_file(self, mocker):
        from pyscraper import Cookie, CookieJar

        mocker.patch("pyscraper.hlsfile.core.WebFile", side_effect=AssertionError("WebFile used"))

        class FetchingHlsFile(HlsFile):
            calls = []

            def _fetch_playlist(self, url):
                self.calls.append(url)
                return (
                    "#EXTM3U\n#EXTINF:1,\nsegment.ts\n#EXT-X-ENDLIST\n",
                    "https://cdn.example.com/list/index.m3u8",
                    CookieJar([Cookie("fetched", "yes", domain="cdn.example.com")]),
                )

        hls = FetchingHlsFile("https://source.example/list.m3u8")
        playlist = hls.m3u8_obj

        assert FetchingHlsFile.calls == ["https://source.example/list.m3u8"]
        assert playlist.segments[0].absolute_uri == "https://cdn.example.com/list/segment.ts"
        assert [(c.name, c.value) for c in hls.cookies] == [("fetched", "yes")]

    def test_clear_cache_includes_inherited_and_subclass_cached_properties(self):
        from functools import cached_property

        class ParentHlsFile(HlsFile):
            @cached_property
            def parent_cache(self):
                return object()

        class ChildHlsFile(ParentHlsFile):
            @cached_property
            def child_cache(self):
                return object()

        hls = ChildHlsFile("https://example.com/a.m3u8")
        hls.__dict__["m3u8_obj"] = object()
        _ = hls.parent_cache
        _ = hls.child_cache

        hls.url = "https://example.com/b.m3u8"

        assert "m3u8_obj" not in hls.__dict__
        assert "parent_cache" not in hls.__dict__
        assert "child_cache" not in hls.__dict__
        assert hls.url == "https://example.com/b.m3u8"

    def test_default_fetcher_collects_cookies_when_retrieval_fails(self):
        from types import SimpleNamespace

        from pyscraper import Cookie, CookieJar

        class FailingPlaylistFile:
            def __init__(self, url, session=None, headers=None, cookies=None, **kwargs):
                self.cookies = CookieJar(
                    [Cookie("failed", "yes", domain="cdn.example.com", path="/")]
                )

            def __enter__(self):
                self.response = SimpleNamespace(url="https://cdn.example.com/list.m3u8")
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                raise RuntimeError("playlist read failed")

        class FailingHlsFile(HlsFile):
            _web_file_class = FailingPlaylistFile

        hls = FailingHlsFile("https://source.example/list.m3u8")
        with pytest.raises(RuntimeError, match="playlist read failed"):
            _ = hls.m3u8_obj

        assert [(c.name, c.value) for c in hls.cookies] == [("failed", "yes")]

    def test_clear_cache_keeps_non_cache_attributes(self):
        from functools import cached_property

        class CustomHlsFile(HlsFile):
            @cached_property
            def custom_cache(self):
                return 1

        hls = CustomHlsFile("https://example.com/a.m3u8")
        hls.manual_attribute = "keep"
        _ = hls.custom_cache

        hls.clear_cache()

        assert "custom_cache" not in hls.__dict__
        assert hls.manual_attribute == "keep"


class _FakeWebFile:
    def __init__(self, cookies=None):
        self._cookie_jar = coerce_cookie_jar(cookies)

    @property
    def cookies(self):
        return self._cookie_jar.copy()

    def _replace_cookie_jar(self, value):
        self._cookie_jar = coerce_cookie_jar(value)

    def __enter__(self):
        self._cookie_jar.add(Cookie(name="server", value="yes", domain="origin.example", path="/"))
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


@pytest.mark.skipif(HlsFile is None, reason="hls extra not installed")
class TestHlsCookies:
    def test_child_web_file_receives_cookie_jar_attributes(self, tmp_path):
        jar = CookieJar(
            [
                _cookie("sid", domain="origin.example", path="/hls", secure=True),
                _cookie("other", domain="cdn.example"),
            ]
        )
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=jar)
        hls.__dict__["_uri_to_local_name"] = {"https://origin.example/seg.ts": "seg.ts"}
        child = hls._make_resource_file("https://origin.example/seg.ts", tmp_path)

        by_name = {cookie.name: cookie for cookie in child.cookies}
        assert by_name["sid"].domain == "origin.example"
        assert by_name["sid"].path == "/hls"
        assert by_name["sid"].secure is True
        assert by_name["other"].domain == "cdn.example"
        child_jar = child.cookies
        child_jar.add(Cookie("extra", "1", domain="origin.example"))
        assert "extra" not in child.cookies.get_dict()
        assert "extra" not in hls.cookies.get_dict()

    def test_resource_cookies_propagate_between_requests(self):
        hls = HlsFile("https://origin.example/playlist.m3u8")
        fake = _FakeWebFile()
        with hls._open_resource(fake) as opened:
            assert opened.cookies.get_dict()["server"] == "yes"
        server = next(c for c in hls.cookies if c.name == "server")
        assert server.domain == "origin.example"

    def test_unbound_external_session_does_not_mark_resource_open(self):
        class UnboundFake(_FakeWebFile):
            session = object()

        fake = UnboundFake(cookies=[_cookie("stale")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("parent")])
        with hls._open_resource(fake):
            pass
        assert set(hls.cookies.get_dict()) == {"parent", "server"}

    def test_open_child_jar_is_merged_not_overwritten(self):
        class OpenFake(_FakeWebFile):
            response = object()

        fake = OpenFake(cookies=[_cookie("child")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("parent")])
        with hls._open_resource(fake):
            pass
        assert set(hls.cookies.get_dict()) == {"parent", "child", "server"}

    def test_deleted_resource_cookie_is_removed(self):
        class DeletingFake(_FakeWebFile):
            def __enter__(self):
                self._cookie_jar = CookieJar()
                return self

        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("old")])
        with hls._open_resource(DeletingFake()):
            pass
        assert hls.cookies.get_dict() == {}

    def test_closed_borrowed_session_resource_is_not_treated_as_open(self):
        class ClosedBorrowedFake(_FakeWebFile):
            def __init__(self, cookies=None):
                super().__init__(cookies)
                self.session = object()
                self._cookie_session = self.session
                self.response = None

            def __enter__(self):
                self._cookie_jar = CookieJar()
                return self

        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=[_cookie("old")])
        with hls._open_resource(ClosedBorrowedFake()):
            pass
        assert hls.cookies.get_dict() == {}

    def test_playlist_response_cookies_are_retained(self, mocker):
        content = b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nseg.ts\n#EXT-X-ENDLIST\n"

        class PlaylistFake(_FakeWebFile):
            def __init__(self, url, session=None, headers=None, cookies=None, **kwargs):
                super().__init__(cookies)
                self.url = url
                self.response = SimpleNamespace(url=url)

            def read(self, size=None):
                return content

        mocker.patch("pyscraper.hlsfile.core.WebFile", PlaylistFake)
        jar = CookieJar([_cookie("initial", domain="origin.example")])
        hls = HlsFile("https://origin.example/playlist.m3u8", cookies=jar)
        assert hls.m3u8_obj is not None

        by_name = {cookie.name: cookie for cookie in hls.cookies}
        assert set(by_name) >= {"initial", "server"}
        assert by_name["initial"].domain == "origin.example"
        assert by_name["server"].domain == "origin.example"
