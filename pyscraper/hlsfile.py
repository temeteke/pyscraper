import copy
import hashlib
import logging
import os
import shutil
from contextlib import contextmanager
from functools import cached_property
from inspect import getattr_static
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

from pyscraper.cookies.model import CookieInput, coerce_cookie_jar
from pyscraper.errors import ExceptionTranslator, PyscraperError
from pyscraper.session.requests import RequestsMixin
from pyscraper.utils import safe_file_name_from_url
from pyscraper.webfile import (
    FileIOBase,
    MyTqdm,
    WebFile,
    WebFileClientError,
    WebFileMixin,
)

_HLS_INSTALL_HINT = (
    "HLS support requires the optional 'hls' extra. "
    'Install it with: pip install "pyscraper[hls]"'
)

try:
    import ffmpy
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "ffmpy":
        raise
    raise ImportError(_HLS_INSTALL_HINT) from exc

try:
    import m3u8
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "m3u8":
        raise
    raise ImportError(_HLS_INSTALL_HINT) from exc

logger = logging.getLogger(__name__)


def _safe_basename(url):
    """Return a usable local filename for a URL basename."""
    return safe_file_name_from_url(url, "video")


def _apply_base_query_string(url, base_qs):
    """Append ``base_qs`` to ``url`` when it has no query string."""
    if base_qs:
        parsed = urlparse(url)
        if not parsed.query:
            return urlunparse(parsed._replace(query=base_qs))
    return url


def _validate_temp_directory(temp_directory, file_path):
    """Reject a scratch directory that ``shutil.rmtree`` must not remove.

    Raises ``ValueError`` for empty or whitespace-only values, ``.``, ``..``,
    the current working directory or its ancestors, the filesystem root, and the
    output file or its ancestors.
    """
    raw = str(temp_directory)
    if raw.rstrip("/\\").strip() in ("", ".", ".."):
        raise ValueError(f"Invalid temp_directory: {temp_directory!r}")
    resolved = Path(temp_directory).resolve()
    if resolved == resolved.parent:
        raise ValueError(f"Invalid temp_directory (filesystem root): {temp_directory!r}")
    cwd = Path.cwd().resolve()
    if resolved == cwd or resolved in cwd.parents:
        raise ValueError(
            f"Invalid temp_directory (current working directory or its ancestor): "
            f"{temp_directory!r}"
        )
    output = Path(file_path).resolve()
    if resolved == output or resolved in output.parents:
        raise ValueError(
            f"temp_directory {temp_directory!r} must not contain the output file {file_path!r}"
        )
    return Path(temp_directory)


class HlsFileError(PyscraperError):
    """Base class for HLS failures (e.g. encrypted streams).

    ``status_code`` is None for HLS-level failures. Segment download
    failures propagate as ``WebFile*`` errors carrying their own
    ``status_code``. No automatic transient/permanent classification
    is performed.
    """


class HlsFileMixin(WebFileMixin):
    def get_file_name(self):
        return str(Path(_safe_basename(self.url)).with_suffix(".mp4"))


class HlsFile(HlsFileMixin, RequestsMixin, FileIOBase):
    def __init__(
        self,
        url,
        headers: dict | None = None,
        cookies: CookieInput = None,
        session=None,
        directory=".",
        file_name=None,
        file_stem=None,
        file_suffix=None,
        timeout: int = 30,
        exception_translator: ExceptionTranslator | None = None,
    ):
        super().__init__()

        self.request_url = url
        self.request_headers = dict(headers) if headers else {}
        self._init_cookies(cookies)
        self.session = session
        self.timeout = timeout
        self.directory = directory
        self.file_name = file_name
        self.file_stem = file_stem
        self.file_suffix = file_suffix
        self.exception_translator = exception_translator
        self._base_query_string = ""

    @property
    def url(self):
        return self.request_url

    @url.setter
    def url(self, value):
        self.request_url = value
        self.position = 0
        self.clear_cache()

    @property
    def headers(self):
        return RequestsMixin.headers.fget(self)

    @headers.setter
    def headers(self, headers):
        RequestsMixin.headers.fset(self, headers)
        self.clear_cache()

    @property
    def directory(self):
        return WebFileMixin.directory.fget(self)

    @directory.setter
    def directory(self, directory):
        WebFileMixin.directory.fset(self, directory)
        self.__dict__.pop("web_files", None)

    @property
    def file_stem(self):
        return WebFileMixin.file_stem.fget(self)

    @file_stem.setter
    def file_stem(self, file_stem):
        WebFileMixin.file_stem.fset(self, file_stem)
        self.__dict__.pop("web_files", None)

    @property
    def file_name(self):
        return WebFileMixin.file_name.fget(self)

    @file_name.setter
    def file_name(self, file_name):
        WebFileMixin.file_name.fset(self, file_name)
        self.__dict__.pop("web_files", None)

    #: File class used to retrieve playlist documents. Subclasses can replace
    #: this without changing playlist resolution or cookie collection. ``None``
    #: resolves the current module-level :class:`WebFile` at call time.
    _web_file_class = None

    def _make_playlist_file(self, url):
        """Create the file object used to retrieve one playlist document."""
        file_class = self._web_file_class
        if file_class is None:
            file_class = WebFile
        return file_class(
            url,
            session=self.session,
            headers=self.request_headers,
            cookies=self.cookies,
            timeout=self.timeout,
            exception_translator=self.exception_translator,
        )

    def _replace_playlist_cookies(self, cookies, *, url=None):
        if cookies is None:
            return
        replacement = coerce_cookie_jar(cookies, url=url or self.request_url)
        with self._cookie_lock:
            self._cookie_jar.replace(replacement)

    def _fetch_playlist(self, url):
        """Retrieve a playlist and return ``(content, base_uri, cookies)``.

        ``content`` is normally ``bytes``. ``base_uri`` resolves relative
        playlist URIs. Returning a cookie jar lets the base implementation
        replace the current jar after a custom fetch; the default fetcher also
        collects cookies in ``finally`` so failures preserve session updates.
        Overrides are responsible for collecting their own cookie updates when
        they raise before returning.
        """
        web_file = self._make_playlist_file(url)
        try:
            with web_file as opened:
                content = opened.read()
                base_uri = opened.response.url
            return content, base_uri, None
        finally:
            try:
                self._replace_playlist_cookies(web_file.cookies, url=url)
            except Exception:
                logger.debug("Failed to collect playlist cookies", exc_info=True)

    def _close_operation_session(self):
        self._ensure_cookie_state()
        with self._cookie_lock:
            session = self.session
            owned = self._owned_session
            if session is not None and session is owned:
                try:
                    session.close()
                except Exception:
                    logger.debug("Failed to close operation session", exc_info=True)
            self.session = None
            self._cookie_session = None
            self._owned_session = None

    @contextmanager
    def _operation_session(self):
        if self.session is not None:
            yield self.session
            return
        self.open_session()
        try:
            yield self.session
        finally:
            self._close_operation_session()

    @cached_property
    def m3u8_obj(self):
        def get_best_playlist(url, visited):
            if url in visited:
                raise HlsFileError(f"Playlist variant cycle detected: {url}")
            if len(visited) >= 20:
                raise HlsFileError(f"Playlist variant depth limit exceeded: {url}")
            visited.add(url)
            content, base_uri, cookies = self._fetch_playlist(url)
            self._replace_playlist_cookies(cookies, url=url)
            if base_uri is None:
                base_uri = url
            if not isinstance(content, str):
                try:
                    content = content.decode()
                except UnicodeDecodeError as e:
                    raise HlsFileError(e) from e
            self._base_query_string = urlparse(base_uri).query
            try:
                m3u8_obj = m3u8.loads(content, uri=base_uri)
            except Exception as e:
                raise HlsFileError(e) from e
            if m3u8_obj.playlists:
                try:
                    best = sorted(m3u8_obj.playlists, key=lambda x: x.stream_info.bandwidth)[-1]
                except Exception as e:
                    raise HlsFileError(e) from e
                variant_url = _apply_base_query_string(best.absolute_uri, self._base_query_string)
                return get_best_playlist(variant_url, visited)
            elif m3u8_obj.segments:
                if any(
                    segment is None or not segment.absolute_uri for segment in m3u8_obj.segments
                ):
                    raise HlsFileError(f"Invalid playlist: segment without URI: {url}")
                return m3u8_obj
            else:
                raise HlsFileError(f"Empty playlist: {url}")

        with self._operation_session():
            return get_best_playlist(self.url, set())

    @cached_property
    def m3u8_content(self):
        return self.m3u8_obj.dumps()

    @cached_property
    def m3u8_content_url(self):
        output_lines = []
        for input_line in self.m3u8_content.split("\n"):
            if input_line.startswith("#"):
                output_lines.append(input_line)
            elif input_line:
                output_lines.append(urljoin(self.m3u8_obj.base_uri, input_line))
        return "\n".join(output_lines)

    @cached_property
    def _has_encryption(self):
        if any(k for k in self.m3u8_obj.keys if k and k.uri):
            return True
        if any(k for k in self.m3u8_obj.session_keys if k and k.uri):
            return True
        for segment in self.m3u8_obj.segments:
            if segment.key and segment.key.uri:
                return True
        return False

    def _stream_resource_uris(self):
        """Return playlist resource URIs in stream order.

        This ordered view may repeat init sections when the playlist switches
        back to a previous one; it is used by ``read()`` / ``read_files()``.
        Unreferenced ``EXT-X-MAP`` entries are ignored.
        """
        uris = []
        last_init_uri = None
        for segment in self.m3u8_obj.segments:
            if segment is None:
                continue
            init = segment.init_section
            if init and init.absolute_uri and init.absolute_uri != last_init_uri:
                uris.append(init.absolute_uri)
                last_init_uri = init.absolute_uri
            if segment.absolute_uri:
                uris.append(segment.absolute_uri)

        seen_keys = set()
        key_groups = [self.m3u8_obj.keys, self.m3u8_obj.session_keys]
        for keys in key_groups:
            for key in filter(None, keys):
                if key.uri and key.absolute_uri and key.absolute_uri not in seen_keys:
                    seen_keys.add(key.absolute_uri)
                    uris.append(key.absolute_uri)
        for segment in self.m3u8_obj.segments:
            key = segment.key
            if key and key.uri and key.absolute_uri and key.absolute_uri not in seen_keys:
                seen_keys.add(key.absolute_uri)
                uris.append(key.absolute_uri)
        return uris

    def _unique_resource_uris(self):
        """Yield each playlist resource URI once for local filename mapping."""
        seen = set()
        for uri in self._stream_resource_uris():
            if uri not in seen:
                seen.add(uri)
                yield uri

    @cached_property
    def _uri_to_local_name(self):
        ordered_uris = list(self._unique_resource_uris())

        basename_groups = {}
        for uri in ordered_uris:
            basename = _safe_basename(uri)
            basename_groups.setdefault(basename, []).append(uri)

        name_map = {}
        for basename, uris in basename_groups.items():
            if len(uris) == 1:
                name_map[uris[0]] = basename
            else:
                stem, ext = os.path.splitext(basename)
                for uri in uris:
                    h = hashlib.sha256(uri.encode()).hexdigest()[:8]
                    name_map[uri] = f"{stem}_{h}{ext}"
        return name_map

    @cached_property
    def m3u8_content_file_name(self):
        mapping = self._uri_to_local_name
        obj = copy.deepcopy(self.m3u8_obj)
        for init_section in obj.segment_map:
            if init_section.absolute_uri in mapping:
                init_section.uri = mapping[init_section.absolute_uri]
        for key in filter(None, obj.keys):
            if key.uri and key.absolute_uri in mapping:
                key.uri = mapping[key.absolute_uri]
        for key in filter(None, obj.session_keys):
            if key.uri and key.absolute_uri in mapping:
                key.uri = mapping[key.absolute_uri]
        for segment in obj.segments:
            if segment.init_section and segment.init_section.absolute_uri in mapping:
                segment.init_section.uri = mapping[segment.init_section.absolute_uri]
            if segment.key and segment.key.uri and segment.key.absolute_uri in mapping:
                segment.key.uri = mapping[segment.key.absolute_uri]
            if segment.absolute_uri in mapping:
                segment.uri = mapping[segment.absolute_uri]
        return obj.dumps()

    def _make_resource_file(self, absolute_uri, temp_directory):
        mapping = self._uri_to_local_name
        base_qs = getattr(self, "_base_query_string", "")
        return WebFile(
            _apply_base_query_string(absolute_uri, base_qs),
            headers=dict(self.request_headers),
            cookies=self.cookies,
            session=self.session,
            timeout=self.timeout,
            directory=temp_directory,
            file_name=mapping[absolute_uri],
            exception_translator=self.exception_translator,
        )

    @staticmethod
    def _resource_is_open(web_file):
        return getattr(web_file, "response", None) is not None

    def _prepare_resource_cookies(self, web_file):
        if self._resource_is_open(web_file):
            return False
        with self._cookie_lock:
            jar = self._refresh_cookie_jar().copy()
        web_file._replace_cookie_jar(jar)
        return True

    def _collect_resource_cookies(self, web_file, replaced):
        with self._cookie_lock:
            if replaced:
                self._cookie_jar.replace(web_file.cookies)
            else:
                self._cookie_jar.update(web_file.cookies)

    @contextmanager
    def _resource_cookie_scope(self, web_file):
        replaced = self._prepare_resource_cookies(web_file)
        try:
            yield
        finally:
            try:
                self._collect_resource_cookies(web_file, replaced)
            except Exception:
                logger.debug("Failed to collect resource cookies", exc_info=True)

    @contextmanager
    def _open_resource(self, web_file):
        with self._resource_cookie_scope(web_file):
            with web_file as opened:
                yield opened

    def _download_resource(self, web_file):
        with self._resource_cookie_scope(web_file):
            web_file.download()

    def _build_web_files(self, temp_directory):
        """Build stream-ordered resource files for reading."""
        return [
            self._make_resource_file(uri, temp_directory) for uri in self._stream_resource_uris()
        ]

    @cached_property
    def web_files(self):
        """Stream-ordered resource ``WebFile`` objects for :attr:`temp_directory`."""
        return self._build_web_files(self.temp_directory)

    @property
    def temp_directory(self):
        """Scratch directory for the playlist and segments.

        Defaults to ``directory / file_stem``, with an ``_hls`` suffix when that
        would collide with an extensionless output ``file_path``.
        """
        temp_directory = self.directory / self.file_stem
        if temp_directory == self.file_path:
            return self.directory / (self.file_stem + "_hls")
        return temp_directory

    @property
    def temp_file(self):
        """Temporary ffmpeg output path (default ``.<file_name>``)."""
        return self.file_path.with_name("." + self.file_path.name)

    def clear_cache(self):
        """Clear cached properties defined anywhere in the class hierarchy."""
        names = set()
        for cls in type(self).__mro__:
            for name, value in cls.__dict__.items():
                if isinstance(value, cached_property):
                    names.add(name)
        for name in names:
            if isinstance(getattr_static(type(self), name, None), cached_property):
                self.__dict__.pop(name, None)
        self._base_query_string = ""

    def _require_unencrypted(self, method):
        if self._has_encryption:
            raise HlsFileError(f"Cannot {method}() encrypted HLS stream.")

    @staticmethod
    def _read_to_eof(wf):
        chunks = []
        while chunk := wf.read():
            chunks.append(chunk)
        return b"".join(chunks)

    @staticmethod
    def _skip_bytes(wf, count):
        while count > 0:
            chunk = wf.read(min(count, 8192))
            if not chunk:
                break
            count -= len(chunk)
        return count

    def read(self, size=None):
        """
        Read the concatenated content of all playlist resources in order.

        For fMP4 playlists, EXT-X-MAP init sections are included before the
        segments that reference them, producing a logically complete byte stream.

        Args:
            size (int, optional): Number of bytes to read. If None, read all.

        Returns:
            bytes: Concatenated content of all playlist resources.
        """
        with self._operation_session():
            self._require_unencrypted("read")
            if size == 0:
                return b""
            if size is not None and size < 0:
                size = None
            chunks = []
            web_file_position = self.position
            remaining = size
            for web_file in self.web_files:
                with self._open_resource(web_file) as wf:
                    file_size = wf.size
                    if file_size is not None:
                        if web_file_position >= file_size:
                            web_file_position -= file_size
                            continue
                        if web_file_position:
                            wf.seek(web_file_position)
                            web_file_position = 0
                    elif web_file_position:
                        web_file_position = self._skip_bytes(wf, web_file_position)
                        if web_file_position:
                            continue
                    if remaining is None:
                        chunks.append(self._read_to_eof(wf))
                    else:
                        while remaining > 0:
                            chunk = wf.read(remaining)
                            if not chunk:
                                break
                            chunks.append(chunk)
                            remaining -= len(chunk)
                        if remaining == 0:
                            break
            total_chunk = b"".join(chunks)
            self.position += len(total_chunk)
            return total_chunk

    def read_files(self):
        """
        Yield the full content of each playlist resource in order.

        For fMP4 playlists, EXT-X-MAP init sections are yielded before the
        segments that reference them.

        Yields:
            bytes: Full content of each playlist resource.
        """
        with self._operation_session():
            self._require_unencrypted("read_files")
            for web_file in self.web_files:
                with self._open_resource(web_file) as wf:
                    yield self._read_to_eof(wf)

    def _prepare_download(
        self, directory, file_name, file_stem, file_suffix, temp_file, temp_directory
    ):
        """Apply naming overrides and validate call-local scratch paths."""
        self._apply_naming(directory, file_name, file_stem, file_suffix)
        resolved_temp_file = Path(temp_file) if temp_file is not None else self.temp_file
        resolved_temp_directory = _validate_temp_directory(
            temp_directory if temp_directory is not None else self.temp_directory,
            self.file_path,
        )
        return resolved_temp_file, resolved_temp_directory

    def _write_local_playlist(self, temp_directory):
        m3u8_file = temp_directory / Path(self.file_stem + ".m3u8")
        with m3u8_file.open("w", encoding="utf-8") as f:
            f.write(self.m3u8_content_file_name)
        return m3u8_file

    @staticmethod
    def _unique_download_files(web_files):
        """Return the unique-by-filename subset used for downloading."""
        unique_files = []
        seen_names = set()
        for web_file in web_files:
            if web_file.file_name in seen_names:
                continue
            seen_names.add(web_file.file_name)
            unique_files.append(web_file)
        return unique_files

    def _download_resources(self, temp_directory, progress_callback):
        web_files = self._unique_download_files(self._build_web_files(temp_directory))
        total_files = len(web_files)
        with MyTqdm(total=total_files, unit="file", dynamic_ncols=True) as pbar:
            for current_file, web_file in enumerate(web_files, start=1):
                self._download_resource(web_file)
                pbar.update(1)
                if progress_callback:
                    progress_callback(current_file, total_files)

    def _merge_resources(self, m3u8_file, temp_file):
        ff = ffmpy.FFmpeg(
            inputs={str(m3u8_file): "-allowed_extensions ALL -extension_picky 0"},
            outputs={str(temp_file): "-c copy"},
        )
        try:
            ff.run()
        except (ffmpy.FFRuntimeError, ffmpy.FFExecutableNotFoundError) as e:
            raise HlsFileError(e) from e

    def download(
        self,
        directory=None,
        file_name=None,
        file_stem=None,
        file_suffix=None,
        progress_callback=None,
        temp_file=None,
        temp_directory=None,
    ):
        """
        Download all playlist resources (init segments, media segments) and merge into a single file.

        Resources are processed in playlist order. For fMP4 playlists, EXT-X-MAP init
        sections are downloaded before the segments that reference them.

        Args:
            directory (str or Path, optional): Output directory.
            file_name (str, optional): Output file name.
            file_stem (str, optional): Output file stem.
            file_suffix (str, optional): Output file suffix.
            progress_callback (callable, optional):
                Callback function to notify download progress.
                Called as progress_callback(current_resource_count, total_resource_count)
                where:
                    current_resource_count (int): Number of resources downloaded so far.
                    total_resource_count (int): Total number of resources to download.
            temp_file (str or Path, optional):
                Override the ffmpeg merge output path. Defaults to ``.<file_name>``.
                The override is local to this call and does not mutate the
                instance; pass it to ``unlink(temp_file=...)`` to clean it up.
            temp_directory (str or Path, optional):
                Override the segment/playlist scratch directory. Defaults to
                ``directory / file_stem``. Local to this call; pass it to
                ``unlink(temp_directory=...)`` to clean it up.
        """
        resolved_temp_file, resolved_temp_directory = self._prepare_download(
            directory, file_name, file_stem, file_suffix, temp_file, temp_directory
        )

        if self.file_path.exists():
            self.logger.warning(f"{self.file_path} is already downloaded.")
            return self.file_path

        self.logger.info(f"Downloading {self.url} to {self.file_path}")

        self.directory.mkdir(parents=True, exist_ok=True)
        resolved_temp_directory.mkdir(parents=True, exist_ok=True)

        if resolved_temp_file.exists():
            resolved_temp_file.unlink()

        with self._operation_session():
            m3u8_file = self._write_local_playlist(resolved_temp_directory)
            self._download_resources(resolved_temp_directory, progress_callback)
            self._merge_resources(m3u8_file, resolved_temp_file)

        shutil.move(resolved_temp_file, self.file_path)

        shutil.rmtree(resolved_temp_directory)

        return self.file_path

    def unlink(self, temp_file=None, temp_directory=None):
        """Remove the merged file and the temporary file/directory.

        Args:
            temp_file (str or Path, optional): Temporary file to remove instead
                of the default :attr:`temp_file`.
            temp_directory (str or Path, optional): Temporary directory to remove
                instead of the default :attr:`temp_directory`.
        """
        resolved_temp_file = Path(temp_file) if temp_file is not None else self.temp_file
        resolved_temp_directory = _validate_temp_directory(
            temp_directory if temp_directory is not None else self.temp_directory,
            self.file_path,
        )

        super().unlink()
        resolved_temp_file.unlink(missing_ok=True)

        if resolved_temp_directory.exists():
            shutil.rmtree(resolved_temp_directory)

    def exists(self):
        """Check reachability of the first playlist resource only.

        For fMP4 this is the EXT-X-MAP init section, not necessarily a
        segment. Not a complete validity check for all segments.
        Returns False for empty or invalid playlists and 4xx client errors;
        connection, timeout, and other failures propagate.
        """
        with self._operation_session():
            try:
                web_file = self.web_files[0]
                with self._resource_cookie_scope(web_file):
                    return web_file.exists()
            except (IndexError, HlsFileError, WebFileClientError):
                return False
