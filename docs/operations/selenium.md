# Selenium Grid operations

Operational setup and routing for Selenium Grid sessions. For the shared
WebPage contract, see [WebPage specification](../spec/webpages.md).

Requires the optional Selenium extra: `pip install "pyscraper[selenium]"`.

`pyscraper.webpage.selenium.firefox.WebPage` and
`pyscraper.webpage.selenium.chrome.WebPage` connect to a Selenium Grid when
`SELENIUM_FIREFOX_URL` / `SELENIUM_CHROME_URL` is set. Use the `node=`
argument to route a session to the Grid node that hosts a persistent
profile (the recommended way for fixed profiles):

```python
from pyscraper.webpage.selenium.firefox import WebPage

with WebPage(
    "https://example.com",
    node="firefox-profile",
) as web_page:
    for element in web_page.get("//a"):
        print(element.text)
```

The Compose profile nodes also supply their profile path in the node
stereotype. Pass `node="chrome-profile"` / `node="firefox-profile"` and omit
`profile=` for those sessions. A direct client that does not need a profile
should pass `node="default"`; otherwise Grid may select either the default or a
profile node.

Set `language=` to request a browser language. Firefox applies it to
`intl.accept_languages`; Chrome adds `--lang=<language>`:

```python
from pyscraper.webpage.selenium.chrome import WebPage as ChromeWebPage
from pyscraper.webpage.selenium.firefox import WebPage as FirefoxWebPage

with FirefoxWebPage(
    "https://example.com",
    language="en-US",
) as web_page:
    ...

with ChromeWebPage(
    "https://example.com",
    language="en-US",
) as web_page:
    ...
```

Any additional extension capability can also be passed via the
`capabilities` argument for custom Grid stereotypes:

```python
with WebPage(
    "https://example.com",
    capabilities={"profile:name": "fixed-profile"},
) as web_page:
    ...
```

The precedence rules for `node`, `capabilities`, `profile`, language and
reserved keys, plus local (non-Grid) execution, are specified in
[WebPage: Selenium routing and capabilities](../spec/webpages.md#selenium-routing-and-capabilities).
