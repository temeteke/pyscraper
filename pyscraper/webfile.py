import logging
import mimetypes
import re
import shutil
import sys
from functools import partial
from pathlib import Path
from urllib.parse import unquote

import requests
import urllib3.exceptions
from tqdm import tqdm

from pyscraper.cookies.http_headers import mark_cookie_attributes
from pyscraper.cookies.model import CookieInput
from pyscraper.errors import ExceptionTranslator, PyscraperError
from pyscraper.session.requests import RequestsMixin
from pyscraper.utils import URLComparisonMixin, safe_file_name_from_url

logger = logging.getLogger(__name__)


_READ_CHUNK_SIZE = 8192


def _parse_content_range(value):
    match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", value.strip(), re.IGNORECASE)
    if not match:
        raise ValueError(f"Invalid Content-Range: {value!r}")
    start = int(match.group(1))
    end = int(match.group(2))
    total_text = match.group(3)
    if end < start:
        raise ValueError(f"Invalid Content-Range range: {value!r}")
    if total_text == "*":
        return start, end, None
    total = int(total_text)
    if end >= total:
        raise ValueError(f"Invalid Content-Range total: {value!r}")
    return start, end, total


def _is_encoded_response(response):
    headers = getattr(response, "headers", None)
    if not headers:
        return False
    value = headers.get("Content-Encoding", "")
    if not isinstance(value, str):
        return bool(value)
    encodings = [part.strip().lower() for part in value.split(",") if part.strip()]
    return any(encoding != "identity" for encoding in encodings)


_HEXDIGITS = set("0123456789abcdefABCDEF")


def _parse_header_params(value):
    """Split a header value into its ``;``-separated parameters.

    Handles both quoted and unquoted parameter values. Inside a quoted string only
    ``\\"`` and ``\\\\`` are treated as escapes, so Windows-style backslashes in a
    value such as ``filename="C:\\dir\\a.mp4"`` are preserved. A leading disposition
    type (a token without ``=``) is skipped, so headers that consist of parameters
    only are handled too. Returns ``None`` when a quoted value is left unterminated.
    """
    params = []
    length = len(value)
    i = 0

    while i < length:
        if value[i] == ";":
            i += 1
        while i < length and value[i] in " \t":
            i += 1
        if i >= length:
            break

        name_start = i
        while i < length and value[i] not in "=;":
            i += 1
        name = value[name_start:i].strip().lower()

        if i >= length or value[i] != "=":
            # Disposition type or a stray token without a value; skip it.
            continue

        i += 1
        while i < length and value[i] in " \t":
            i += 1

        param_value = ""
        if i < length and value[i] == '"':
            i += 1
            chars = []
            closed = False
            while i < length:
                char = value[i]
                if char == '"':
                    closed = True
                    i += 1
                    break
                if char == "\\" and i + 1 < length and value[i + 1] in '"\\':
                    i += 1
                    char = value[i]
                chars.append(char)
                i += 1
            if not closed:
                return None
            param_value = "".join(chars)
            while i < length and value[i] != ";":
                i += 1
        else:
            value_start = i
            while i < length and value[i] != ";":
                i += 1
            param_value = value[value_start:i].strip()

        if name:
            params.append((name, param_value))

    return params


def _has_invalid_percent_encoding(value):
    index = value.find("%")
    while index != -1:
        if index + 3 > len(value) or any(
            c not in _HEXDIGITS for c in value[index + 1 : index + 3]
        ):
            return True
        index = value.find("%", index + 3)
    return False


def _decode_extended_value(value):
    """Decode an RFC 5987/6266 ``ext-value`` (``charset'language'pct-encoded``).

    Returns ``None`` for values that are not ext-values (no ``'`` separator),
    carry an invalid percent-encoding, or fail to decode.
    """
    if "'" not in value:
        return None
    charset, _, rest = value.partition("'")
    charset = charset or "UTF-8"
    _, separator, remainder = rest.partition("'")
    encoded = remainder if separator else rest
    if _has_invalid_percent_encoding(encoded):
        return None
    try:
        return unquote(encoded, encoding=charset, errors="strict")
    except (LookupError, UnicodeDecodeError):
        return None


def _basename(value):
    return value.replace("\\", "/").rsplit("/", 1)[-1]


def _is_valid_file_name(name):
    if not name.strip() or name in (".", ".."):
        return False
    return not any(ord(char) < 32 or ord(char) == 127 for char in name)


def _file_name_from_content_disposition(content_disposition):
    """Resolve a filename from a Content-Disposition header value.

    ``filename*`` takes precedence over ``filename``. Returns ``None`` when no
    usable value is present, letting the caller fall back to the URL basename.
    """
    params = _parse_header_params(content_disposition)
    if params is None:
        return None
    extended = next((v for k, v in params if k == "filename*"), None)
    plain = next((v for k, v in params if k == "filename"), None)

    for raw, is_extended in ((extended, True), (plain, False)):
        if raw is None:
            continue
        value = _decode_extended_value(raw) if is_extended else raw
        if value is None:
            continue
        name = _basename(value)
        if _is_valid_file_name(name):
            return name
    return None


class MyTqdm(tqdm):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("file", sys.stderr)
        if "disable" not in kwargs:
            if hasattr(kwargs["file"], "isatty") and not kwargs["file"].isatty():
                kwargs["disable"] = True
            elif logger.getEffectiveLevel() > logging.INFO:
                kwargs["disable"] = True
            else:
                kwargs["disable"] = False

        super().__init__(*args, **kwargs)


class FileIOBase:
    def __init__(self):
        self.logger = logging.getLogger(".".join([__name__, self.__class__.__name__]))
        self.position = 0

    def seek(self, position: int) -> int:
        """Move the file pointer to a new position."""
        self.position = position
        return position

    def tell(self) -> int:
        """Return the current file pointer position."""
        return self.position


class WebFileError(PyscraperError):
    """Base class for WebFile failures.

    ``status_code`` carries the HTTP status when the failure originates
    from an HTTP response (see ``open_response``), otherwise None.
    """


class WebFileConnectionError(WebFileError):
    """A connection-level failure while requesting or reading a file.

    Request and read timeouts are included; the original exception is
    preserved as ``__cause__``.
    """


class WebFileClientError(WebFileError):
    """The server returned a 4xx client-error status.

    Attributes:
        status_code: The HTTP status code from the response.
    """


class WebFileServerError(WebFileError):
    """The server returned a 5xx server-error status.

    Attributes:
        status_code: The HTTP status code from the response.
    """


class WebFileSeekError(WebFileError):
    """A range-request seek was refused or is out of range."""


class WebFileMixin(URLComparisonMixin):
    def get_file_name(self):
        return safe_file_name_from_url(self.url, "download")

    def _apply_naming(self, directory, file_name, file_stem, file_suffix):
        self.directory = directory
        self.file_name = file_name
        self.file_stem = file_stem
        self.file_suffix = file_suffix

    @property
    def directory(self):
        if not getattr(self, "_directory", None):
            self._directory = Path(".")
        return self._directory

    @directory.setter
    def directory(self, directory):
        if directory:
            if isinstance(directory, Path):
                self._directory = directory
            elif isinstance(directory, str):
                self._directory = Path(directory)

    @property
    def file_stem(self):
        if file_name := getattr(self, "_file_name", None):
            return Path(file_name).stem
        if file_stem := getattr(self, "_file_stem", None):
            return file_stem
        return Path(self.get_file_name()).stem

    @file_stem.setter
    def file_stem(self, file_stem):
        if file_stem:
            self._file_stem = file_stem

    @property
    def file_suffix(self):
        if file_name := getattr(self, "_file_name", None):
            return Path(file_name).suffix
        if file_suffix := getattr(self, "_file_suffix", None):
            return file_suffix
        return Path(self.get_file_name()).suffix

    @file_suffix.setter
    def file_suffix(self, file_suffix):
        if file_suffix:
            self._file_suffix = file_suffix

    @property
    def file_name(self):
        if file_name := getattr(self, "_file_name", None):
            return file_name
        else:
            return self.file_stem + self.file_suffix

    @file_name.setter
    def file_name(self, file_name):
        if file_name:
            self._file_name = file_name

    @property
    def file_path(self):
        return Path(self.directory, self.file_name)

    def unlink(self):
        try:
            self.file_path.unlink()
        except FileNotFoundError:
            pass


class WebFile(WebFileMixin, RequestsMixin, FileIOBase):
    def __init__(
        self,
        url: str,
        headers: dict | None = None,
        cookies: CookieInput = None,
        session: requests.Session = None,
        timeout: int = 30,
        directory: str = ".",
        file_name: str = None,
        file_stem: str = None,
        file_suffix: str = None,
        exception_translator: ExceptionTranslator | None = None,
    ):
        self.response = None

        super().__init__()

        self.logger.debug(url)

        self.request_url = url
        self.request_headers = dict(headers) if headers else {}
        self._init_cookies(cookies)
        self.session = session
        self._seek_range = None
        self._resolved_file_name = None
        self.timeout = timeout
        self.directory = directory
        self.file_name = file_name
        self.file_stem = file_stem
        self.file_suffix = file_suffix
        self.exception_translator = exception_translator

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    @property
    def url(self):
        if self.response is None:
            return self.request_url
        else:
            return self.response.url

    @url.setter
    def url(self, url):
        self.request_url = url
        self._seek_range = None
        self._resolved_file_name = None
        self.position = 0

        # Reopen response if it was already opened
        if self.response is not None:
            self.close_response()
            self.open_response()

    @property
    def size(self) -> int | None:
        """Return the total file size, or None when it is unknown.

        The ``Content-Range`` complete-length is used when present, otherwise
        ``Content-Length``. The result is ``None`` when both are absent or
        blank, when a 206 response lacks ``Content-Range`` (its
        ``Content-Length`` is only the partial body length), or when the
        complete-length is ``*`` (unknown, per RFC 9110). A blank
        ``Content-Range`` does not fall back to ``Content-Length``.

        Raises:
            WebFileError: The response is not opened, or the size header is
                not a non-negative integer. A malformed header is
                server-origin, so it is wrapped instead of leaking
                ``ValueError``.
        """
        if self.response is None:
            raise WebFileError("Response is not opened.")

        headers = self.response.headers
        raw_range = headers.get("Content-Range")
        content_range = (raw_range or "").strip()
        content_length = (headers.get("Content-Length") or "").strip()

        if content_range:
            header_name = "Content-Range"
            try:
                _, _, total = _parse_content_range(content_range)
            except ValueError:
                tail = content_range.split("/")[-1].strip()
                try:
                    int(tail)
                except ValueError as e:
                    raise WebFileError(f"Invalid {header_name} header: {tail!r}") from e
                raise WebFileError(f"Invalid {header_name} header: {content_range!r}") from None
            return total
        elif raw_range is not None or self.response.status_code == 206:
            return None
        elif content_length:
            header_name = "Content-Length"
            value = content_length
        else:
            return None

        try:
            size = int(value)
        except ValueError as e:
            raise WebFileError(f"Invalid {header_name} header: {value!r}") from e
        if size < 0:
            raise WebFileError(f"Invalid {header_name} header: {value!r}")
        return size

    def get_file_name(self):
        """Resolve the output filename.

        Prefers the ``Content-Disposition`` ``filename*`` parameter (RFC 5987),
        then ``filename``. While a response is open, the URL basename/headers
        are used for remaining fallbacks; after close, a previously resolved
        download name is retained before falling back to the URL basename.
        """
        if self.response is not None:
            if content_disposition := self.response.headers.get("Content-Disposition"):
                if file_name := _file_name_from_content_disposition(content_disposition):
                    return file_name
            return super().get_file_name()
        if file_name := getattr(self, "_resolved_file_name", None):
            return file_name
        return super().get_file_name()

    @property
    def file_suffix(self):
        if file_name := getattr(self, "_file_name", None):
            return Path(file_name).suffix
        if file_suffix := getattr(self, "_file_suffix", None):
            return file_suffix
        # Prioritize URL extension if present
        if url_suffix := Path(self.get_file_name()).suffix:
            return url_suffix
        # Fallback to Content-Type when URL has no extension
        if self.response:
            content_type = self.response.headers.get("Content-Type", "")
            media_type = content_type.split(";", 1)[0].strip()
            if extension := mimetypes.guess_extension(media_type):
                return extension
        return ""

    @file_suffix.setter
    def file_suffix(self, file_suffix):
        if file_suffix:
            self._file_suffix = file_suffix

    @property
    def temp_file(self):
        """Temporary path used while downloading (default ``<file_path>.part``)."""
        return self.file_path.with_name(self.file_path.name + ".part")

    def _translate_exception(self, exc, default):
        if self.exception_translator is not None:
            custom = self.exception_translator(exc, default)
            if custom is not None:
                return custom
        return default

    def _raise_translated(self, exc, default):
        translated = self._translate_exception(exc, default)
        if translated is None or translated is exc:
            raise
        raise translated from exc

    def _open_request_kwargs(self):
        kwargs = {"stream": True, "timeout": self.timeout}
        if self._seek_range is not None:
            kwargs["headers"] = {"Range": self._seek_range or None}
        return kwargs

    def open_response(self):
        self.logger.debug("Getting {}".format(self.request_url))
        self.logger.debug("Request Headers: " + str(self.session.headers))

        # Make a GET request to the URL
        # Order matters: ConnectionError/Timeout/HTTPError subclass RequestException.
        try:
            self.response = self.session.get(self.request_url, **self._open_request_kwargs())
        except Exception as e:
            if isinstance(e, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
                translated = WebFileConnectionError(e)
            elif isinstance(e, requests.exceptions.RequestException):
                translated = WebFileError(e)
            else:
                translated = None
            self._raise_translated(e, translated)

        try:
            self.logger.debug("Response Headers: " + str(self.response.headers))
            mark_cookie_attributes(self.response, self.session.cookies)
        except BaseException:
            self._close_response_after_open_failure()
            raise

        try:
            self.response.raise_for_status()
        except requests.exceptions.HTTPError as e:
            self.close()
            self._raise_translated(e, self._status_error_default(e))
        except Exception as e:
            self._close_response_after_open_failure()
            self._raise_translated(e, None)
        except BaseException:
            self._close_response_after_open_failure()
            raise

        try:
            self.response.raw.decode_content = True
        except BaseException:
            self._close_response_after_open_failure()
            raise

    def _close_response_after_open_failure(self):
        try:
            self.close_response()
        except Exception:
            self.logger.debug("Failed to close response after open failure", exc_info=True)

    @staticmethod
    def _status_error_default(exc):
        if not isinstance(exc, requests.exceptions.HTTPError):
            return None
        status_code = exc.response.status_code if exc.response is not None else None
        if status_code is not None and 400 <= status_code < 500:
            return WebFileClientError(exc, status_code=status_code)
        if status_code is not None and 500 <= status_code < 600:
            return WebFileServerError(exc, status_code=status_code)
        return WebFileError(exc, status_code=status_code)

    def close_response(self):
        if self.response is not None:
            try:
                self.response.close()
            finally:
                self.response = None

    def open(self):
        self._seek_range = None
        self.position = 0
        if self.response is not None:
            self.close_response()
        try:
            self.open_session()
            self.open_response()
        except Exception:
            self._abort_open_session()
            raise
        return self

    def close(self):
        try:
            self.close_response()
        finally:
            self.close_session()

    def read(self, size=None):
        """Read and return contents.

        urllib3 residue is translated by category: connection setup, timeout,
        and mid-stream protocol failures become ``WebFileConnectionError``,
        and other urllib3 errors (response decoding, response-format misuse,
        pool state) become the base ``WebFileError``. Exceptions outside the
        ``urllib3.exceptions.HTTPError`` hierarchy propagate unchanged.
        """
        if self.response is None:
            raise WebFileError("Response is not opened.")

        try:
            chunk = self.response.raw.read(size)
        except urllib3.exceptions.ResponseNotChunked as e:
            # Subclasses ProtocolError, but signals response-format misuse
            # (and is a ValueError), not a broken connection.
            self._raise_translated(e, WebFileError(e))
        except (
            # Also covers NameResolutionError; NewConnectionError is a
            # TimeoutError via ConnectTimeoutError.
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.TimeoutError,
            urllib3.exceptions.ProtocolError,
            urllib3.exceptions.MaxRetryError,
            urllib3.exceptions.SSLError,
            urllib3.exceptions.ProxyError,
            urllib3.exceptions.IncompleteRead,
            urllib3.exceptions.InvalidChunkLength,
        ) as e:
            self._raise_translated(e, WebFileConnectionError(e))
        except urllib3.exceptions.HTTPError as e:
            # DecodeError, PoolError, LocationValueError, generic HTTPError...
            self._raise_translated(e, WebFileError(e))
        if chunk:
            self.position += len(chunk)
        return chunk

    def seek(self, offset: int):
        if self.response is None:
            raise WebFileError("Response is not opened.")

        # check the server supports range requests
        accept_ranges = self.response.headers.get("Accept-Ranges") or ""
        if "bytes" not in {
            token.strip().lower() for token in accept_ranges.split(",") if token.strip()
        }:
            raise WebFileSeekError("Server does not support range requests.")

        # check if offset is within range
        total = self.size
        if total is None:
            raise WebFileSeekError("Cannot seek when the file size is unknown.")
        if offset < 0 or offset >= total:
            raise WebFileSeekError(f"Offset {offset} is out of range. File size is {total}.")

        if offset == self.position:
            return self.position
        if offset > 0 and _is_encoded_response(self.response):
            raise WebFileSeekError("Cannot seek within a compressed response.")

        self._ensure_cookie_state()
        with self._cookie_lock:
            previous_range = self._seek_range
            self._seek_range = f"bytes={offset}-" if offset else ""
            try:
                # Reopen response with the seek Range override
                self.close_response()
                self.open_response()
                if offset:
                    self._validate_seek_response(self.response, offset)
            except Exception:
                self._seek_range = previous_range
                if self.response is not None:
                    try:
                        self.close_response()
                    except Exception:
                        self.logger.debug(
                            "Failed to close response after seek failure", exc_info=True
                        )
                raise

        return super().seek(offset)

    @staticmethod
    def _validate_seek_response(response, offset):
        if _is_encoded_response(response):
            raise WebFileSeekError("Cannot seek within a compressed response.")
        if response.status_code != 206:
            raise WebFileSeekError(
                f"Server ignored Range request for offset {offset} "
                f"(status {response.status_code})."
            )
        content_range = (response.headers.get("Content-Range") or "").strip()
        try:
            start, _, _ = _parse_content_range(content_range)
        except ValueError:
            start = None
        if start != offset:
            raise WebFileSeekError(
                f"Server returned an unexpected Content-Range for offset {offset}: "
                f"{content_range!r}"
            )

    def _has_explicit_download_name(self):
        return bool(getattr(self, "_file_name", None)) or (
            bool(getattr(self, "_file_stem", None)) and bool(getattr(self, "_file_suffix", None))
        )

    def _resume_offset(self, wf, resolved_temp_file):
        """Return the resume offset for a partial download (0 when unresumable)."""
        if _is_encoded_response(wf.response):
            resolved_temp_file.unlink(missing_ok=True)
            return 0
        if not resolved_temp_file.exists():
            return 0
        downloaded_file_size = resolved_temp_file.stat().st_size
        try:
            wf.seek(downloaded_file_size)
        except WebFileSeekError:
            resolved_temp_file.unlink()
            self._reopen_after_resume_failure(wf)
            return 0
        except WebFileClientError as e:
            if e.status_code != 416:
                raise
            resolved_temp_file.unlink()
            self._reopen_after_resume_failure(wf)
            return 0
        return downloaded_file_size

    @staticmethod
    def _reopen_after_resume_failure(wf):
        if wf.response is None:
            wf.open()

    def _download_known_size(self, wf, resolved_temp_file, progress_callback):
        # Capture the total before seeking: the ranged response may not
        # report it (e.g. "Content-Range: bytes N-M/*").
        expected_size = wf.size
        if (
            not _is_encoded_response(wf.response)
            and expected_size is not None
            and resolved_temp_file.exists()
            and resolved_temp_file.stat().st_size == expected_size
        ):
            if progress_callback:
                progress_callback(expected_size, expected_size)
            self._verify_size(wf, resolved_temp_file, expected_size)
            return
        downloaded_file_size = self._resume_offset(wf, resolved_temp_file)

        with MyTqdm(
            total=expected_size,
            initial=downloaded_file_size,
            unit="B",
            unit_scale=True,
            dynamic_ncols=True,
        ) as pbar:
            with resolved_temp_file.open("ab") as f:
                current_size = downloaded_file_size
                for chunk in iter(partial(wf.read, _READ_CHUNK_SIZE), b""):
                    f.write(chunk)
                    pbar.update(len(chunk))
                    current_size += len(chunk)
                    if progress_callback:
                        progress_callback(current_size, expected_size)
                if expected_size == 0 and progress_callback:
                    progress_callback(0, 0)

        self._verify_size(wf, resolved_temp_file, expected_size)

    def _verify_size(self, wf, resolved_temp_file, expected_size):
        """Check the downloaded size against the pre-seek expected size."""
        if _is_encoded_response(wf.response):
            return
        if expected_size is None:
            return
        actual = resolved_temp_file.stat().st_size
        wf.logger.debug(f"Comparing file size {actual} {expected_size}")
        if actual > expected_size:
            resolved_temp_file.unlink()
            raise WebFileError(
                "Downloaded file size is larger than expected. Removed downloaded file."
            )
        elif actual < expected_size:
            raise WebFileError("Downloaded file size is smaller than expected.")

    def _download_unknown_size(self, wf, resolved_temp_file, progress_callback):
        with resolved_temp_file.open("wb") as f:
            current_size = 0
            for chunk in iter(partial(wf.read, _READ_CHUNK_SIZE), b""):
                f.write(chunk)
                current_size += len(chunk)
                if progress_callback:
                    progress_callback(current_size, None)

    def download(
        self,
        directory=None,
        file_name=None,
        file_stem=None,
        file_suffix=None,
        progress_callback=None,
        temp_file=None,
    ):
        """
        Download the file from the web and save it locally.

        Args:
            directory (str or Path, optional): Output directory.
            file_name, file_stem, file_suffix (str, optional): Output file naming options.
            progress_callback (callable, optional):
                Callback function to notify download progress.
                Called as progress_callback(current_size, total_size)
                where:
                    current_size (int): Number of bytes downloaded so far.
                    total_size (int or None): Total number of bytes to download (None if unknown).
            temp_file (str or Path, optional):
                Override the temporary path used for the partial download.
                Defaults to ``<file_path>.part`` when omitted. The override is
                local to this call and does not mutate the instance; pass it to
                ``unlink(temp_file=...)`` to clean it up.
        """

        self._apply_naming(directory, file_name, file_stem, file_suffix)
        if self._has_explicit_download_name():
            self._resolved_file_name = self.file_path.name
            if self.file_path.exists():
                self.logger.warning(f"{self.file_path} is already downloaded.")
                return self.file_path
        self.directory.mkdir(parents=True, exist_ok=True)

        with self as wf:
            final_path = wf.file_path
            self._resolved_file_name = final_path.name
            if final_path.exists():
                self.logger.warning(f"{final_path} is already downloaded.")
                return final_path

            resolved_temp_file = Path(temp_file) if temp_file is not None else wf.temp_file
            self.logger.info(f"Downloading {self.url} to {final_path}")

            size = wf.size
            if wf.response.status_code == 206 and size is None:
                raise WebFileError("Cannot determine the total size of a partial response.")
            if wf.response.status_code == 206 and _is_encoded_response(wf.response):
                raise WebFileError("Cannot download a partial response with Content-Encoding.")
            if size is not None:
                self._download_known_size(wf, resolved_temp_file, progress_callback)
            else:
                self._download_unknown_size(wf, resolved_temp_file, progress_callback)

            wf.logger.debug("Removing temporary file")
            shutil.move(resolved_temp_file, final_path)

        return final_path

    def unlink(self, temp_file=None):
        """Remove the downloaded file and its temporary file.

        Args:
            temp_file (str or Path, optional): Temporary path to remove instead
                of the default :attr:`temp_file`.
        """
        super().unlink()
        resolved_temp_file = Path(temp_file) if temp_file is not None else self.temp_file
        resolved_temp_file.unlink(missing_ok=True)

    def exists(self):
        """Check reachability with a GET request.

        Returns False for 4xx client errors; other failures propagate,
        including 5xx server errors carrying ``status_code``. This is a
        reachability check only, not a validity check.
        """
        if self.response is None:
            try:
                with self as wf:
                    return self._exists_response_status(wf.response)
            except WebFileClientError:
                return False
        return self._exists_response_status(self.response)

    @staticmethod
    def _exists_response_status(response):
        status_code = response.status_code
        if status_code < 400:
            return True
        if status_code < 500:
            return False
        raise WebFileServerError(f"HTTP {status_code}", status_code=status_code)
