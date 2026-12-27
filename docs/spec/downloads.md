# Downloads specification

Behavior of `WebFile` (HTTP) and `HlsFile` (HLS).

Implementation: [`pyscraper/webfile/`](../../pyscraper/webfile) and
[`pyscraper/hlsfile/`](../../pyscraper/hlsfile).

`WebFile` is available in the core install. `HlsFile` and `HlsFileError`
require the optional `hls` extra (`pip install "pyscraper[hls]"`); `HlsFile`
also requires an `ffmpeg` executable on `PATH`.

`WebFile` and `HlsFile` download to a temporary path and move the
result to the final `file_path` only once the transfer completes. The move uses
`shutil.move`: a rename on the same filesystem, and copy + delete across
filesystems (a failed cross-filesystem copy can leave a partial output file).
URL-derived basenames that are empty, `.`, `..`, or contain control characters
fall back to `download` for `WebFile` (`video` for `HlsFile`).
`download()` creates the output directory when needed and returns the final
`file_path`, including when the file already exists. Response-derived names
(`Content-Disposition` and `Content-Type` suffix fallback) are resolved after
opening the response and retained as the instance's resolved file name so
returned paths, repeated downloads, and `unlink()` stay consistent.

Both classes accept `headers`, `cookies`, `session`, `timeout`, `directory`,
`file_name`, `file_stem`, `file_suffix`, and `exception_translator`. `WebFile`
also accepts `raise_for_status: bool = True`: automatic status checking remains
on by default for compatibility and can be disabled with
`raise_for_status=False`. `WebFile.raise_for_status()` can be called manually;
it raises `WebFileClientError` / `WebFileServerError` (with `status_code` and
`url`) for 4xx/5xx, does nothing for 2xx/3xx, raises `WebFileError` when the
response is not open, and does not close the response. Automatic checking still
passes exceptions raised by the response object's `raise_for_status()`
(including custom Response subclasses) to the translator while preserving the
standard `requests.HTTPError` default mapping. Prefer
keyword arguments: `WebFile` positions `timeout` before `directory`, while
`HlsFile` positions `directory` before `timeout`. `HlsFile` passes those
transport settings to playlist, segment, and key requests.

## Temporary paths

| Class | Temporary path | Default |
| --- | --- | --- |
| `WebFile.temp_file` | Partial download | `<file_path>.part` |
| `HlsFile.temp_file` | ffmpeg merge output | `.<file_name>` (same directory as the output) |
| `HlsFile.temp_directory` | Segment/playlist scratch directory | `<directory>/<file_stem>` (or `<directory>/<file_stem>_hls` if that equals the output path) |

## Overriding temporary paths

`WebFile.download()` accepts `temp_file=`. `HlsFile.download()` accepts both
`temp_file=` and `temp_directory=`.

- Overrides are **local to the call**: the override is not stored on the
  instance, so `WebFile.temp_file`, `HlsFile.temp_file`, and
  `HlsFile.temp_directory` never reflect it. (Other naming arguments such as
  `directory` / `file_name` do update the instance, as before.)
- Values are used literally (no `~` expansion).
- Relative overrides resolve against the current working directory, not
  `directory`.
- A `temp_file` parent directory is not created automatically; `HlsFile`
  creates the `temp_directory` (including parents).
- `HlsFile` builds its segment `WebFile`s from the resolved `temp_directory`,
  so an earlier `exists()` call cannot pin a stale directory.

## Cleaning up

`unlink()` removes the final file and the default temporary paths. To remove a
custom path, pass the same value to `unlink()`:

```python
web_file.download(temp_file="partial.bin")
web_file.unlink(temp_file="partial.bin")

hls_file.download(temp_directory="scratch")
hls_file.unlink(temp_directory="scratch")
```

## Seeking

`WebFile.seek(offset)` requires an open response (`WebFileError` if not open).
Once open, it requires `Accept-Ranges: bytes`, a known total size, and
`0 <= offset < size`; otherwise it raises `WebFileSeekError`. A no-op seek
(`offset == current position`) returns without reopening. A positive offset
reopens with a request-scoped `Range: bytes=<offset>-`; offset 0 clears any
previous seek range and reopens. The seek range is applied per request and is
not written into the configured or session headers. If reopening or closing
the previous response fails, the previous seek range state is restored and the
response is cleared. A positive-offset reopen must return HTTP 206 with a
matching `Content-Range` start; otherwise the new response is closed and
`WebFileSeekError` is raised. Positive-offset seeks on non-identity
`Content-Encoding` responses (either before or after the Range reopen) raise
`WebFileSeekError`. A fresh `open()` closes
any existing response,
and `open()` / changing `url` reset the position and seek range so a new
request starts from offset 0 without a `Range` header.

## HLS resource ordering

`HlsFile` processes the resources referenced by the playlist in stream order:
`EXT-X-MAP` init sections before the segments that reference them (including
when the playlist switches back to a previously used init section), then
segments, then encryption keys. `EXT-X-MAP` entries not referenced by any
segment are not fetched or included in `read()` / `exists()` / `download()`.
`read()` reproduces repeated init sections in stream order, while `download()`
fetches each resource file once. `read()`, `read(size)`, and `read_files()`
handle short reads within a resource before advancing to the next one; a
negative `size` reads like `None`.
Changing `headers`, `directory`, `file_stem`,
or `file_name` invalidates affected cached resource views; changing `url` also
resets the stream position.

## Failures and retrying

A failed `download()` normally leaves its scratch files behind so the failure
can be inspected: `WebFile` keeps the `<file_path>.part` partial file (removed
when the downloaded size exceeds the expected size), and `HlsFile` keeps the
`temp_directory` segment/playlist tree. Neither call retries automatically on
failure.

- `WebFile.download()` resumes from an existing `.part` file when the server
  supports range requests and returns the requested range; otherwise (including
  HTTP 416 responses) the partial file is discarded and the transfer restarts.
  A `.part` file already
  at the expected complete size is verified and moved without re-downloading.
- `HlsFile.download()` uses the resolved `temp_directory` as scratch space.
  After a failure, the scratch tree is kept for inspection; retrying with the
  same arguments may reuse completed resources already present there. Reuse
  of scratch files is an implementation detail, not a stability guarantee.
  Call `unlink()` to remove scratch files when a clean retry is required.
- Failures surface as `WebFileError` / `HlsFileError` (both under the common
  `PyscraperError` base), so a retry loop can catch `PyscraperError`. See the
  [error specification](errors.md).
- A malformed `Content-Length` / `Content-Range` header also surfaces as
  `WebFileError` (the original `ValueError` is chained for non-integers),
  so `download()` failures stay catchable as `WebFileError`. Negative
  values are malformed too. A missing or blank header, a 206 response
  without `Content-Range`, or an unknown complete-length (`*`) means the
  size is unknown; a 206 `Content-Length` is not treated as the total size.
  An initial 206 response with an unknown total size, or with a non-identity
  `Content-Encoding`, is rejected instead of saving a partial body as the
  complete file.

## Recommended pattern

`exists()` answers reachability only (first resource, 2xx/3xx `True`,
4xx/5xx `False`). It cannot distinguish "unreachable" from "broken playlist":
an empty or invalid playlist also yields `False`. Connection failures
propagate. Call `download()` to surface the real cause as
`HlsFileError` / `WebFileError`:

```python
if not hls_file.exists():
    ...  # 4xx/5xx or invalid/empty playlist; skip quietly
try:
    hls_file.download()
except (WebFileError, HlsFileError):
    ...  # playlist/segment/merge failure; inspect scratch files
```

## `temp_directory` safety guard

`HlsFile.download()` removes `temp_directory` with `shutil.rmtree`, so a
`temp_directory` that is any of the following is rejected with `ValueError`.
`HlsFile.unlink()` applies the same guard.

- empty or whitespace-only, `.`, `..`
- the current working directory or one of its ancestors
- the filesystem root
- the output file itself or one of its ancestors

Paths are compared after `resolve()` (symlinks and `..` normalized):
case-sensitive on POSIX and case-insensitive on Windows. Case-insensitive POSIX
filesystems (e.g. default macOS APFS) are not distinguished.

## Content-Disposition filename resolution

`WebFile.get_file_name()` resolves the output name in this order:

1. `filename*` (RFC 5987): `charset'language'percent-encoded`, decoded with the
   declared charset (UTF-8 when the charset is omitted).
2. `filename` (quoted or unquoted; `;`-separated trailing parameters are not
   consumed).
3. A previously resolved download name retained on the instance (when no
   response is open; an open response uses its own headers/URL first).
4. The URL basename.

Directory components (both `/` and `\`) are stripped, so
`filename="C:\dir\a.mp4"` yields `a.mp4`. Empty, whitespace-only, `.`, `..`, or
values containing control characters are rejected, and each candidate falls
through to the next source: a rejected or malformed `filename*` (no `'`
separator at all, invalid percent-encoding, or undecodable charset) is skipped
in favour of `filename`, and `filename` falls back to the URL basename. A
single `'` with an omitted language (e.g. `UTF-8'a%20b.mp4`) is accepted; an
empty charset defaults to UTF-8.

`HlsFile` ignores `Content-Disposition` (it uses the URL stem plus a fixed
`.mp4` suffix; an empty URL basename falls back to `video.mp4`).

## Progress callbacks

- `WebFile.download()` calls `progress_callback(current_bytes, total_bytes)`.
- `HlsFile.download()` calls
  `progress_callback(completed_resources, total_resources)`.
