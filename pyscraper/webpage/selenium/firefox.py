import os

from pyscraper.webpage.helpers import configure_no_proxy_for_remote
from pyscraper.webpage.selenium.base import SeleniumWebPage, webdriver


class WebPage(SeleniumWebPage):
    """Web page access via Selenium WebDriver for Firefox.

    When ``SELENIUM_FIREFOX_URL`` is set, a remote WebDriver session is
    created against the Selenium Grid and any ``capabilities`` are included
    in the session request so Grid nodes can be matched by stereotype.

    ``capabilities`` is an arbitrary dict of extension capabilities. Keys
    that overlap with the dedicated arguments/environment (``page_load_strategy``,
    ``language``, ``profile``) are overridden by those settings. Reserved option
    keys such as ``moz:firefoxOptions`` are not supported and must not be passed.
    ``proxy`` cannot be set via ``capabilities``; configure it with the
    ``HTTP_PROXY`` / ``HTTPS_PROXY`` / ``NO_PROXY`` environment variables.
    Unsupported capabilities are logged as warnings. The ``node`` argument
    is forwarded as the ``pyscraper:node`` capability so a Selenium Grid can
    route the session to the node that hosts the matching persistent profile.
    The ``language`` argument sets ``intl.accept_languages``.
    """

    DEFAULT_URL = "about:home"

    def _apply_dedicated_settings(self, options):
        super()._apply_dedicated_settings(options)

        if self.language:
            options.set_preference("intl.accept_languages", self.language)

    def _configure_remote_options(self, options):
        self._init_remote_options(options)
        if self.profile:
            options.add_argument("-profile")
            options.add_argument(self.profile)

    def _create_local_driver(self, options):
        self._apply_dedicated_settings(options)
        options.add_argument("-headless")
        if self.profile:
            # Preserve the legacy constructor fallback for older Selenium.
            try:
                options.profile = webdriver.FirefoxProfile(self.profile)
            except Exception:
                return webdriver.Firefox(
                    options=options,
                    firefox_profile=webdriver.FirefoxProfile(self.profile),
                )
        return webdriver.Firefox(options=options)

    def _create_driver(self):
        options = webdriver.FirefoxOptions()
        if url := os.environ.get("SELENIUM_FIREFOX_URL"):
            self._configure_remote_options(options)
            configure_no_proxy_for_remote(url)
            return webdriver.Remote(command_executor=url, options=options)
        return self._create_local_driver(options)
