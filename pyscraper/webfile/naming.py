from urllib.parse import unquote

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
