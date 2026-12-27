import os

from pyscraper.webpage.helpers import configure_no_proxy_for_remote
from pyscraper.webpage.selenium.base import SeleniumWebPage, logger, webdriver


class WebPage(SeleniumWebPage):
    """Web page access via Selenium WebDriver for Chrome.

    When ``SELENIUM_CHROME_URL`` is set, a remote WebDriver session is
    created against the Selenium Grid and any ``capabilities`` are included
    in the session request so Grid nodes can be matched by stereotype.

    ``capabilities`` is an arbitrary dict of extension capabilities. Keys
    that overlap with the dedicated arguments/environment
    (``page_load_strategy``, ``language``, ``profile``) are overridden by those
    settings. Reserved option keys such as ``goog:chromeOptions`` are not
    supported and must not be passed. ``proxy`` cannot be set via
    ``capabilities``; configure it with the ``HTTP_PROXY`` / ``HTTPS_PROXY`` /
    ``NO_PROXY`` environment variables. Unsupported capabilities are logged as
    warnings. The ``node`` argument is forwarded as the ``pyscraper:node``
    capability for Grid node routing. The ``language`` argument adds
    ``--lang=<language>`` to the Chrome launch options.
    """

    DEFAULT_URL = "chrome://new-tab-page"

    def _apply_dedicated_settings(self, options):
        super()._apply_dedicated_settings(options)
        if self.language:
            options.add_argument(f"--lang={self.language}")

    def _create_driver(self):
        options = webdriver.ChromeOptions()

        if url := os.environ.get("SELENIUM_CHROME_URL"):
            self._init_remote_options(options)

            options.add_argument("--start-maximized")
            if self.profile:
                if self.node:
                    logger.warning(
                        "profile= sends a client-side --user-data-dir; with node %r "
                        "this may override the node-owned profile (if any); omit it "
                        "for profile nodes",
                        self.node,
                    )
                options.add_argument(f"--user-data-dir={self.profile}")

            configure_no_proxy_for_remote(url)

            return webdriver.Remote(command_executor=url, options=options)
        else:
            self._apply_dedicated_settings(options)
            options.add_argument("--headless=new")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-gpu")
            if self.profile:
                options.add_argument(f"--user-data-dir={self.profile}")
            return webdriver.Chrome(options=options)
