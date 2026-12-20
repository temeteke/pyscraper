import re
from contextlib import nullcontext
from urllib.parse import urlsplit

from .core import default_cookie_path, normalize_host
from .session_store import resolve_http_cookie_jar


def _get_set_cookie_headers(response):
    raw_headers = getattr(getattr(response, "raw", None), "headers", None)
    if raw_headers is not None and hasattr(raw_headers, "getlist"):
        try:
            values = raw_headers.getlist("Set-Cookie")
        except Exception:
            values = None
        if isinstance(values, (list, tuple)) and all(isinstance(v, str) for v in values):
            if values:
                return list(values)
    headers = getattr(response, "headers", None)
    if headers is not None:
        get_list = getattr(headers, "get_list", None)
        if callable(get_list):
            try:
                values = get_list("set-cookie")
            except Exception:
                values = None
            if (
                isinstance(values, (list, tuple))
                and values
                and all(isinstance(v, str) for v in values)
            ):
                return list(values)
        if hasattr(headers, "get"):
            value = headers.get("Set-Cookie")
            if isinstance(value, str) and value:
                return re.split(r",\s*(?=[^;,=]+=)", value)
            if isinstance(value, (list, tuple)):
                return [v for v in value if isinstance(v, str)]
    return []


def _strip_quotes(value):
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return value


def _parse_set_cookie_header(header):
    parts = str(header).split(";")
    if not parts:
        return None
    first = parts[0]
    if "=" not in first:
        return None
    name, value = first.split("=", 1)
    name = name.strip()
    if not name:
        return None
    attributes = {}
    for part in parts[1:]:
        if "=" in part:
            key, attr_value = part.split("=", 1)
            attributes[key.strip().lower()] = _strip_quotes(attr_value)
        else:
            attributes[part.strip().lower()] = True
    return name, value.strip(), attributes


def _cookie_values_equal(left, right):
    def normalize(value):
        value = str(value).strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        return value

    return normalize(left) == normalize(right)


def _mark_cookie_attributes_from_response(response, jar):
    jar = resolve_http_cookie_jar(jar)
    if response is None or jar is None:
        return
    history = getattr(response, "history", None)
    if not isinstance(history, (list, tuple)):
        history = []
    responses = list(history) + [response]
    lock = getattr(jar, "_cookies_lock", None)
    with lock if lock is not None else nullcontext():
        for resp in responses:
            resp_url = getattr(resp, "url", "") or ""
            parsed_url = urlsplit(resp_url)
            host = normalize_host(parsed_url.hostname)
            for header in _get_set_cookie_headers(resp):
                parsed = _parse_set_cookie_header(header)
                if parsed is None:
                    continue
                name, value, attributes = parsed
                domain_attr = attributes.get("domain")
                path_attr = attributes.get("path")
                if isinstance(path_attr, str) and path_attr:
                    expected_path = path_attr
                else:
                    expected_path = default_cookie_path(parsed_url.path or "/")
                expected_domain = (
                    normalize_host(str(domain_attr).lstrip("."))
                    if isinstance(domain_attr, str) and domain_attr
                    else host
                )
                for cookie in jar:
                    if cookie.name != name:
                        continue
                    if cookie.path != expected_path:
                        continue
                    if not _cookie_values_equal(cookie.value, value):
                        continue
                    cookie_domain = normalize_host((cookie.domain or "").lstrip("."))
                    if cookie_domain != expected_domain:
                        continue
                    is_domain_cookie = bool(
                        (cookie.domain or "").startswith(".")
                        or getattr(cookie, "domain_specified", False)
                        or getattr(cookie, "domain_initial_dot", False)
                    )
                    if isinstance(domain_attr, str) and domain_attr:
                        if not is_domain_cookie:
                            continue
                    elif is_domain_cookie:
                        continue
                    rest = getattr(cookie, "_rest", None)
                    if not isinstance(rest, dict):
                        continue
                    if "httponly" in attributes:
                        rest["HttpOnly"] = True
                    else:
                        rest.pop("HttpOnly", None)
                    same_site = attributes.get("samesite")
                    if isinstance(same_site, str) and same_site.strip():
                        rest["SameSite"] = same_site.strip()
                    else:
                        rest.pop("SameSite", None)
