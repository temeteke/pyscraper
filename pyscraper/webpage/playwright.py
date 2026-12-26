import contextlib
import functools
import json
import logging
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from threading import RLock
from urllib.parse import urlsplit

import lxml.etree
import lxml.html

from pyscraper.cookies.model import (
    CookieInput,
    CookieJar,
    coerce_cookie_jar,
)
from pyscraper.webpage.base import (
    WebPage,
    WebPageBrowserError,
    WebPageElement,
    WebPageError,
    WebPageTimeoutError,
    _get_env_anycase,
    configure_no_proxy_for_remote,
    dump_with_scroll_screenshots,
    merge_url_params,
)

_PLAYWRIGHT_INSTALL_HINT = (
    "Playwright support requires the optional 'playwright' extra. "
    'Install it with: pip install "pyscraper[playwright]"'
)

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
except ImportError as exc:
    if (exc.name or "").split(".")[0] != "playwright":
        raise
    raise ImportError(_PLAYWRIGHT_INSTALL_HINT) from exc

logger = logging.getLogger(__name__)


def _translate_playwright_error(e):
    """Translate a Playwright failure into the matching ``WebPage*`` error."""
    # Type check (not message match): TimeoutError subclasses Error.
    if isinstance(e, PlaywrightTimeoutError):
        return WebPageTimeoutError(e)
    return WebPageBrowserError(e)


def _wrap_playwright_errors(func):
    """Decorate a page operation with ``WebPage*`` translation."""

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        self._ensure_open()
        try:
            return func(self, *args, **kwargs)
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    return wrapper


@dataclass
class RequestEntry:
    """Record of a single HTTP request and its corresponding response.

    Attributes:
        url: Request URL
        method: HTTP method (GET, POST, etc.)
        status: HTTP status code (None before response is received)
        request_headers: Request headers
        response_headers: Response headers (None before response is received)
        resource_type: Resource type (document, xhr, media, fetch, etc.)
        timestamp: Time the request was captured (epoch seconds)
    """

    url: str
    method: str
    status: int | None
    request_headers: dict
    response_headers: dict | None
    resource_type: str
    timestamp: float


class PlaywrightWebPageElement(WebPageElement):
    def __init__(self, locator, page=None, owner=None):
        self._locator = locator
        self._page = page
        self._owner = owner

    @property
    def lxml_html(self):
        try:
            return lxml.html.fromstring(self.html)
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e
        except lxml.etree.ParserError as e:
            raise WebPageError(e) from e

    @property
    def html(self):
        try:
            return self._locator.evaluate("el => el.outerHTML")
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    @property
    def inner_html(self):
        try:
            return self._locator.inner_html()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    @property
    def inner_text(self):
        try:
            return self._locator.inner_text()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def wait(self, xpath, timeout=10):
        kwargs = {"state": "attached"}
        if timeout:
            kwargs["timeout"] = timeout * 1000
        try:
            self._locator.locator(f"xpath={xpath}").first.wait_for(**kwargs)
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def get(self, xpath, timeout=0):
        if timeout:
            self.wait(xpath, timeout)
        try:
            popup_page = self._page or self._locator.page
            locators = self._locator.locator(f"xpath={xpath}").all()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e
        return [
            PlaywrightWebPageElement(loc, page=popup_page, owner=self._owner) for loc in locators
        ]

    def click(self, timeout=0):
        kwargs = {}
        if timeout:
            kwargs["timeout"] = timeout * 1000
        try:
            self._locator.click(**kwargs)
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def mouse_over(self):
        try:
            self._locator.hover()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def scroll(self, block="start", inline="nearest"):
        try:
            self._locator.evaluate(
                "(el, args) => el.scrollIntoView({block: args.block, inline: args.inline})",
                {"block": block, "inline": inline},
            )
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    @contextlib.contextmanager
    def switch(self):
        try:
            handle = self._locator.element_handle()
            frame = handle.content_frame()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e
        if not frame:
            raise WebPageError("Element is not an iframe")
        original_page = self._page
        owner = self._owner
        original_owner_page = owner._page if owner is not None else None
        self._page = frame
        if owner is not None:
            owner._page = frame
        try:
            yield
        finally:
            if self._page is frame:
                self._page = original_page
            if owner is not None and owner._page is frame:
                owner._page = original_owner_page


class WebPagePlaywright(WebPage, ABC):
    DEFAULT_URL = "about:blank"

    @property
    @abstractmethod
    def _browser_name(self):
        pass

    def __init__(
        self,
        url=None,
        params: dict | None = None,
        encoding=None,
        cookies: CookieInput = None,
        headless: bool = True,
        profile: str | None = None,
        node: str | None = None,
        storage_state: str | os.PathLike | dict | None = None,
        context_options: dict | None = None,
    ):
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._root_page = None
        self._storage_state_imported = False
        self._headless = headless
        self.profile = profile
        self.node = node
        if profile is not None and storage_state is not None:
            raise ValueError("profile and storage_state cannot be used together")
        self._storage_state = storage_state
        self._context_options = dict(context_options or {})
        self._persistent = False
        if not url:
            url = self.DEFAULT_URL
        self._cookie_jar = coerce_cookie_jar(cookies, url=url)
        self._cookie_lock = RLock()
        super().__init__(url, params=params, encoding=encoding)

    def _launch_options_header(self) -> dict:
        """Build the ``x-playwright-launch-options`` header for the Hub.

        Includes ``browser`` so the Hub can select a same-browser node when
        ``node`` is not specified, and ``node`` for explicit routing to a
        named node. The Hub is fail-closed: missing or unknown values are
        rejected instead of falling back to another browser.
        """
        options = {"headless": self._headless, "browser": self._browser_name}
        if self.node is not None:
            options["node"] = self.node
        return options

    def _ensure_open(self):
        if self._page is None:
            raise WebPageError("Page is not opened yet")

    @property
    def url(self):
        if self._page is None:
            return self.request_url
        try:
            return self._page.url
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    @url.setter
    def url(self, url):
        if self._page is not None:
            raise WebPageError("Cannot change url while the page is open; close it first")
        self.request_url = url

    @property
    def html(self):
        self._ensure_open()
        try:
            return self._page.content()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def _harvest_browser_cookies(self):
        if self._context is None:
            return
        try:
            raw_cookies = self._context.cookies()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e
        # A Playwright context returns all its cookies, so it is the
        # authoritative snapshot (including updates and deletions).
        self._cookie_jar.replace(CookieJar.from_playwright(raw_cookies))

    @property
    def cookies(self):
        """Return a detached canonical copy of the current browser cookies."""
        with self._cookie_lock:
            self._harvest_browser_cookies()
            return self._cookie_jar.copy()

    @property
    def user_agent(self):
        self._ensure_open()
        try:
            return self._page.evaluate("navigator.userAgent")
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def wait(self, xpath, timeout=10):
        self._ensure_open()
        kwargs = {"state": "attached"}
        if timeout:
            kwargs["timeout"] = timeout * 1000
        try:
            self._page.wait_for_selector(f"xpath={xpath}", **kwargs)
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    def get(self, xpath, timeout=0):
        self._ensure_open()
        if timeout:
            self.wait(xpath, timeout)
        try:
            locators = self._page.locator(f"xpath={xpath}").all()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e
        return [PlaywrightWebPageElement(loc, page=self._page, owner=self) for loc in locators]

    def click(self, xpath, timeout=10):
        self._ensure_open()
        kwargs = {"timeout": timeout * 1000} if timeout else {}
        try:
            locator = self._page.locator(f"xpath={xpath}")
            locator.click(**kwargs)
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e

    @_wrap_playwright_errors
    def move_to(self, xpath):
        self._page.locator(f"xpath={xpath}").hover()

    @contextlib.contextmanager
    def switch_to_frame(self, xpath):
        self._ensure_open()
        try:
            locator = self._page.locator(f"xpath={xpath}")
            src = locator.get_attribute("src")
            handle = locator.element_handle()
            frame = handle.content_frame()
        except PlaywrightError as e:
            raise _translate_playwright_error(e) from e
        if not frame:
            raise WebPageError("Element is not an iframe")
        original_page = self._page
        self._page = frame
        try:
            yield src
        finally:
            if self._page is frame:
                self._page = original_page

    @_wrap_playwright_errors
    def go(self, url, params: dict | None = None):
        target = merge_url_params(url, params)
        self._page_for_navigation().goto(target)

    def _page_for_navigation(self):
        return self._root_page if self._root_page is not None else self._page

    @_wrap_playwright_errors
    def forward(self):
        self._page_for_navigation().go_forward()

    @_wrap_playwright_errors
    def back(self):
        self._page_for_navigation().go_back()

    @_wrap_playwright_errors
    def refresh(self):
        self._page_for_navigation().reload()

    @_wrap_playwright_errors
    def execute_script(self, script):
        return self._page.evaluate(script)

    @_wrap_playwright_errors
    def execute_async_script(self, script):
        return self._page.evaluate_async(script)

    @_wrap_playwright_errors
    def dump(self, file_stem=None):
        html = self.html
        scroll_height = self._page.evaluate("document.body ? document.body.scrollHeight : 0")
        root_page = self._page_for_navigation()
        viewport = root_page.viewport_size
        inner_height = viewport["height"] if viewport else 0
        return dump_with_scroll_screenshots(
            html,
            file_stem,
            scroll_height,
            inner_height,
            lambda scroll: self._page.evaluate(f"window.scrollTo(0, {scroll})"),
            lambda path: root_page.screenshot(path=path),
        )

    def _proxy_settings(self) -> dict:
        # HTTPS_PROXY takes precedence over HTTP_PROXY, matching the original
        # (pre-refactor) precedence in _setup_proxy_context.
        server = _get_env_anycase("HTTPS_PROXY") or _get_env_anycase("HTTP_PROXY")
        bypass = _get_env_anycase("NO_PROXY")
        if not server:
            # NO_PROXY on its own is not a proxy configuration, and Playwright
            # rejects a proxy dict without a server.
            return {}
        settings: dict = {"server": server}
        if bypass:
            settings["bypass"] = bypass
        return settings

    def _setup_proxy_context(self):
        if self._context is not None:
            return
        kwargs = dict(self._context_options)
        if proxy := self._proxy_settings():
            kwargs["proxy"] = proxy
        if self._storage_state is not None:
            kwargs["storage_state"] = self._storage_state
        self._context = self._browser.new_context(**kwargs)

    @_wrap_playwright_errors
    def save_storage_state(self, path: str | os.PathLike | None = None) -> dict:
        """Save the current browser context's storage state.

        Follows the Playwright convention: when ``path`` is omitted the
        storage state dict is returned; when given, Playwright writes its
        JSON to the path and the dict is still returned. The internal
        context itself is never exposed.
        """
        return self._context.storage_state(path=path)

    def open(self):
        from playwright.sync_api import sync_playwright

        logger.debug("Getting {}".format(self.request_url))

        try:
            if any(
                handle is not None
                for handle in (
                    self._playwright,
                    self._browser,
                    self._context,
                    self._page,
                    self._root_page,
                )
            ):
                self._close(harvest=True)
            with self._cookie_lock:
                self._playwright = sync_playwright().start()
                self._start_browser()
                self._setup_proxy_context()
                if not self._storage_state_imported:
                    merged = CookieJar.from_playwright(self._context.cookies())
                    for cookie in self._cookie_jar:
                        merged.add(cookie)
                    self._cookie_jar.replace(merged)
                    self._storage_state_imported = True

                cookie_list = self._cookie_jar.to_playwright_cookies(url=self.request_url)
                self._context.clear_cookies()
                if cookie_list:
                    self._context.add_cookies(cookie_list)
                self._page = self._context.new_page()
                self._root_page = self._page
                self._page.goto(self.request_url)

            return self
        except PlaywrightError as e:
            self._abort_open()
            raise _translate_playwright_error(e) from e
        except Exception:
            self._abort_open()
            raise

    def _abort_open(self):
        """Release partial state after a failed ``open()`` without raising."""
        # close() itself can raise when handles are half-initialized;
        # swallow those so the original failure keeps its traceback.
        try:
            self._close(harvest=False)
        except Exception:
            logger.debug("Failed to clean up after open() failure", exc_info=True)
        finally:
            self._playwright = None
            self._browser = None
            self._context = None
            self._page = None
            self._root_page = None
            self._persistent = False

    def _close(self, harvest=True):
        # Ownership model: a local persistent context
        # (launch_persistent_context) owns its browser via context.browser,
        # so browser.close() is redundant after context.close(). For
        # non-persistent local and remote (stateless launch-server) sessions
        # the browser must be closed explicitly to release the node-side
        # browser process.
        with self._cookie_lock:
            try:
                if self._context is not None:
                    if harvest:
                        try:
                            self._harvest_browser_cookies()
                        except Exception:
                            logger.debug(
                                "Failed to read cookies before closing context", exc_info=True
                            )
                    try:
                        self._context.close()
                    finally:
                        self._context = None
            finally:
                try:
                    if self._browser is not None and not self._persistent:
                        self._browser.close()
                finally:
                    self._browser = None
                    self._page = None
                    self._root_page = None
                    self._persistent = False
                    if self._playwright is not None:
                        try:
                            self._playwright.stop()
                        finally:
                            self._playwright = None

    def close(self):
        self._close(harvest=True)

    def _start_browser(self):
        browser = getattr(self._playwright, self._browser_name)
        if remote_url := os.environ.get(f"PLAYWRIGHT_{self._browser_name.upper()}_URL"):
            scheme = urlsplit(remote_url).scheme.lower()
            if scheme not in ("ws", "wss"):
                raise WebPageError(
                    f"PLAYWRIGHT_{self._browser_name.upper()}_URL must be a ws:// or "
                    "wss:// launch-server URL (CDP over http/https was removed in v2.0.0)"
                )
            if self.profile is not None:
                raise ValueError(
                    "profile cannot be used with a remote Playwright connection; "
                    "use storage_state= instead"
                )
            configure_no_proxy_for_remote(remote_url)
            options = self._launch_options_header()
            self._browser = browser.connect(
                remote_url,
                headers={"x-playwright-launch-options": json.dumps(options)},
            )
        elif self.profile is not None:
            kwargs = dict(self._context_options)
            kwargs.pop("headless", None)
            kwargs.pop("user_data_dir", None)
            if proxy := self._proxy_settings():
                kwargs["proxy"] = proxy
            self._context = browser.launch_persistent_context(
                user_data_dir=self.profile,
                headless=self._headless,
                **kwargs,
            )
            self._browser = self._context.browser
            self._persistent = True
        else:
            self._browser = browser.launch(headless=self._headless)

    def capture(self, filter_url=None):
        """Start a network request capture session on the open page.

        Args:
            filter_url: Function that takes a URL and returns True if the request
                       should be captured. If None, all requests are captured.

        Returns:
            A CaptureSession to be used as a context manager.

        Raises:
            WebPageError: If the page is not open.
        """
        self._ensure_open()
        return CaptureSession(self, filter_url)


class WebPagePlaywrightChromium(WebPagePlaywright):
    _browser_name = "chromium"


class WebPagePlaywrightFirefox(WebPagePlaywright):
    _browser_name = "firefox"


class WebPagePlaywrightWebKit(WebPagePlaywright):
    _browser_name = "webkit"


class CaptureSession:
    """Capture network requests from a Playwright page within a scope.

    Use as a context manager. All network requests that occur inside the
    ``with`` block are captured and accessible via ``requests``.

    Call ``stop()`` or exit the ``with`` block to remove event listeners.
    The captured ``requests`` list is preserved after stopping.

    Examples::

        cap = CaptureSession(page)
        with cap:
            page.goto("https://example.com")
        for req in cap.requests:
            print(req.url, req.status)
    """

    def __init__(self, wp, filter_url=None):
        self._wp = wp
        self._filter_url = filter_url
        self.requests: list[RequestEntry] = []
        self._request_map: dict = {}
        self._attached = False
        self._stopped = False
        self._page = None

    def _attach(self):
        if self._attached or self._stopped:
            return
        page = self._wp._root_page or self._wp._page
        if page is None:
            raise WebPageError("Page is not opened yet")
        self._page = page
        self._attached = True
        self._req_handler = self._on_request
        self._res_handler = self._on_response
        page.on("request", self._req_handler)
        page.on("response", self._res_handler)

    def stop(self):
        """Stop capturing and remove event listeners.

        Idempotent — safe to call multiple times.
        The ``requests`` list is preserved after stopping.
        """
        if self._stopped:
            return
        self._stopped = True
        page = self._page
        if page is not None and self._attached:
            req_h = getattr(self, "_req_handler", None)
            res_h = getattr(self, "_res_handler", None)
            if req_h:
                page.remove_listener("request", req_h)
            if res_h:
                page.remove_listener("response", res_h)
        self._request_map.clear()

    def __enter__(self):
        self._attach()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()

    def _on_request(self, request):
        if self._filter_url is not None and not self._filter_url(request.url):
            return
        entry = RequestEntry(
            url=request.url,
            method=request.method,
            status=None,
            request_headers=dict(request.headers),
            response_headers=None,
            resource_type=request.resource_type,
            timestamp=time.time(),
        )
        self.requests.append(entry)
        self._request_map[request] = entry

    def _on_response(self, response):
        entry = self._request_map.pop(response.request, None)
        if entry is None:
            return
        entry.status = response.status
        entry.response_headers = dict(response.headers)
