import mimetypes
import shutil
from contextvars import ContextVar
from functools import partial
from pathlib import Path

import requests
import urllib3.exceptions

from pyscraper.cookies.http_headers import mark_cookie_attributes
from pyscraper.cookies.model import CookieInput
from pyscraper.errors import ExceptionTranslator
from pyscraper.session.requests import RequestsMixin

from .base import FileIOBase, MyTqdm, WebFileMixin
from .errors import (
    WebFileClientError,
    WebFileConnectionError,
    WebFileConnectTimeoutError,
    WebFileError,
    WebFileProxyError,
    WebFileReadTimeoutError,
    WebFileRedirectError,
    WebFileRequestError,
    WebFileRequestTimeoutError,
    WebFileSeekError,
    WebFileServerError,
    WebFileSSLError,
)
from .naming import _file_name_from_content_disposition
from .range import _is_encoded_response, _parse_content_range

_READ_CHUNK_SIZE = 8192
_SUPPRESS_AUTO_RAISE_FOR_STATUS = ContextVar(
    "pyscraper_webfile_suppress_auto_raise_for_status", default=False
)


def _response_url(response):
    url = getattr(response, "url", None)
    return url if isinstance(url, str) else None


def _response_status_error(response):
    status_code = getattr(response, "status_code", None)
    url = _response_url(response)
    if status_code is not None and 400 <= status_code < 500:
        return WebFileClientError(f"HTTP {status_code}", status_code=status_code, url=url)
    if status_code is not None and 500 <= status_code < 600:
        return WebFileServerError(f"HTTP {status_code}", status_code=status_code, url=url)
    return None


def _translate_request_exception(exc):
    exceptions = requests.exceptions
    if isinstance(exc, exceptions.ConnectTimeout):
        return WebFileConnectTimeoutError(exc)
    if isinstance(exc, exceptions.SSLError):
        return WebFileSSLError(exc)
    if isinstance(exc, exceptions.ProxyError):
        return WebFileProxyError(exc)
    if isinstance(exc, exceptions.ReadTimeout):
        return WebFileReadTimeoutError(exc)
    if isinstance(exc, exceptions.Timeout):
        return WebFileRequestTimeoutError(exc)
    if isinstance(exc, exceptions.TooManyRedirects):
        return WebFileRedirectError(exc)
    if isinstance(exc, exceptions.ConnectionError):
        return WebFileConnectionError(exc)
    if isinstance(exc, exceptions.RequestException):
        return WebFileRequestError(exc)
    return None


def _translate_urllib3_exception(exc):
    exceptions = urllib3.exceptions
    if isinstance(exc, exceptions.ResponseNotChunked):
        return WebFileError(exc)
    if isinstance(exc, exceptions.SSLError):
        return WebFileSSLError(exc)
    if isinstance(exc, exceptions.ProxyError):
        return WebFileProxyError(exc)
    # NameResolutionError and NewConnectionError subclass ConnectTimeoutError.
    if isinstance(exc, exceptions.NameResolutionError):
        return WebFileConnectionError(exc)
    if isinstance(exc, exceptions.NewConnectionError):
        return WebFileConnectionError(exc)
    if isinstance(exc, exceptions.ConnectTimeoutError):
        return WebFileConnectTimeoutError(exc)
    if isinstance(exc, exceptions.ReadTimeoutError):
        return WebFileReadTimeoutError(exc)
    if isinstance(exc, exceptions.TimeoutError):
        return WebFileRequestTimeoutError(exc)
    if isinstance(exc, exceptions.MaxRetryError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, Exception):
            translated = _translate_urllib3_exception(reason)
            if isinstance(translated, WebFileRequestError):
                return translated
        return WebFileConnectionError(exc)
    if isinstance(
        exc,
        (
            exceptions.ProtocolError,
            exceptions.IncompleteRead,
            exceptions.InvalidChunkLength,
        ),
    ):
        return WebFileConnectionError(exc)
    return WebFileError(exc)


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
        raise_for_status: bool = True,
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
        self._raise_for_status = raise_for_status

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

    def raise_for_status(self):
        """Raise a response-status exception for 4xx/5xx responses.

        Does nothing for 2xx/3xx responses and leaves the response open.
        """
        if self.response is None:
            raise WebFileError("Response is not opened.")
        error = _response_status_error(self.response)
        if error is not None:
            raise error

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
            self._raise_translated(e, _translate_request_exception(e))

        try:
            self.logger.debug("Response Headers: " + str(self.response.headers))
            mark_cookie_attributes(self.response, self.session.cookies)
        except BaseException:
            self._close_response_after_open_failure()
            raise

        if self._raise_for_status and not _SUPPRESS_AUTO_RAISE_FOR_STATUS.get():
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
        response = exc.response
        status_code = response.status_code if response is not None else None
        url = _response_url(response) if response is not None else None
        if status_code is not None and 400 <= status_code < 500:
            return WebFileClientError(exc, status_code=status_code, url=url)
        if status_code is not None and 500 <= status_code < 600:
            return WebFileServerError(exc, status_code=status_code, url=url)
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

        ``urllib3`` failures are translated by category: TLS, proxy, timeout,
        connection, and mid-stream protocol failures become the corresponding
        ``WebFileRequestError`` / ``WebFileConnectionError`` subclasses, and
        other ``urllib3`` errors (response decoding, response-format misuse,
        pool state) become the base ``WebFileError``. Exceptions outside the
        ``urllib3.exceptions.HTTPError`` hierarchy propagate unchanged.
        """
        if self.response is None:
            raise WebFileError("Response is not opened.")

        try:
            chunk = self.response.raw.read(size)
        except urllib3.exceptions.HTTPError as e:
            self._raise_translated(e, _translate_urllib3_exception(e))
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

        Returns True for 2xx/3xx and False for 4xx/5xx responses; transport
        failures propagate. An already-open response is inspected without
        refetching and is left open. Automatic status checking and status
        translator mapping are bypassed for this check. This is a reachability
        check only, not a validity check.
        """
        if self.response is None:
            token = _SUPPRESS_AUTO_RAISE_FOR_STATUS.set(True)
            try:
                with self as wf:
                    return self._exists_response_status(wf.response)
            finally:
                _SUPPRESS_AUTO_RAISE_FOR_STATUS.reset(token)
        return self._exists_response_status(self.response)

    @staticmethod
    def _exists_response_status(response):
        return response.status_code < 400
