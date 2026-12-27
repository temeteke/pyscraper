import re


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
