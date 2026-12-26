# Playwright Hub operations

Operational setup for local and remote Playwright browsers. For the shared
WebPage contract, see [WebPage specification](../spec/webpages.md).

Requires the optional Playwright extra: `pip install "pyscraper[playwright]"`.

`WebPagePlaywrightChromium`, `WebPagePlaywrightFirefox`, and
`WebPagePlaywrightWebKit` wrap Playwright. All three browsers share the
same stateless remote model; persistence is client-owned via
`storage_state`.

## Background: why storage_state (and not node-owned profiles)

Selenium and Playwright persist sessions differently, so pyscraper treats
them differently on purpose:

- Selenium: the node (browser side) owns a persistent profile
  (`profile`). A fixed Grid node keeps the profile
  volume and the client routes to it with `node=`. Persistence is closed
  on the node side.
- Playwright: `storage_state` (a JSON of cookies + localStorage) is read
  with `new_context(storage_state=...)` and written with
  `context.storage_state(path=...)`. It works for every browser and can
  be held client-side. So Playwright persistence is client-owned:
  Selenium = node-owned fixed profiles, Playwright = client-owned
  `storage_state`. The ownership is deliberately separated, never mixed.

CDP cannot provide the same for all browsers:

- `connect_over_cdp` is Chromium-only. Firefox/WebKit have no CDP, so a
  remote persistent profile cannot be built for them.
- Reusing a persistent context over CDP requires the node to expose CDP
  and the Hub to resolve `/json/version` into a websocket -- a
  Chromium-only special case inside the Hub.
- A shared default context (`contexts[0]`) cannot be owned by the
  client, complicates lifecycle flags, and cannot be shared by parallel
  sessions.

Therefore the Hub relays Playwright's standard `launch-server` (`ws://`)
for all browsers, nodes are stateless and interchangeable, persistence is
unified on `storage_state`, and the Hub stays a simple relay. This is why
remote persistence works the same way for Chromium, Firefox, and WebKit.

## Local persistence and storage_state

Local persistent profiles use `profile=`:

```python
from pyscraper import WebPagePlaywrightChromium

with WebPagePlaywrightChromium("https://example.com", profile="/path/to/profile") as web_page:
    for element in web_page.get("//a"):
        print(element.text)
```

Client-owned `storage_state` works locally and remotely for all three
browsers; the contract is in the
[WebPage specification](../spec/webpages.md#playwright-persistence-and-remote-browsers).
Pass it to load, then call `save_storage_state()` to persist:

```python
with WebPagePlaywrightChromium("https://example.com", storage_state="state.json") as web_page:
    ...
    web_page.save_storage_state("state.json")  # save to file
    state = web_page.save_storage_state()  # or get the dict back
```

`context_options` passes generic options (locale, timezone, viewport, etc.) to
persistent and regular context creation. Proxy precedence and the
`profile=` / `storage_state=` mutual exclusion are specified in
[WebPage specification](../spec/webpages.md#playwright-persistence-and-remote-browsers).

```python
with WebPagePlaywrightChromium(
    "https://example.com",
    context_options={"locale": "en-US"},
) as web_page:
    ...
```

## Remote browsers via the Hub

Two-port Hub: `4000` = websocket relay, `4001` = HTTP node registry at
`/register`/`/unregister`/`/nodes` (health at `/health`). `/nodes`
returns `{"nodes": [{"name", "browser", "ws_endpoint"}]}` and `/health`
returns `{"status": "ok", "nodes": <count>, "browsers": {<browser>:
<count>}}`. The Hub does not inspect the websocket path -- any path
works:

- Set `PLAYWRIGHT_CHROMIUM_URL=ws://playwright-hub:4000/ws` (and the
  `PLAYWRIGHT_FIREFOX_URL` / `PLAYWRIGHT_WEBKIT_URL` equivalents) to
  connect to the Playwright Hub
([`servers/playwright_hub.py`](../../servers/playwright_hub.py)). When
  `PLAYWRIGHT_*_URL` is not set the browser is launched locally (no Hub).
  Accepted URL schemes and routing rules are specified in
  [WebPage specification](../spec/webpages.md#playwright-persistence-and-remote-browsers).
- Nodes are stateless
  ([`servers/playwright_node.py`](../../servers/playwright_node.py) runs
  `launch-server` headed under Xvfb for every browser with
  `PLAYWRIGHT_BROWSER` / `PLAYWRIGHT_PORT` / `PLAYWRIGHT_NODE_NAME` /
  `PLAYWRIGHT_ADVERTISE_HOST` / `PLAYWRIGHT_HUB_URL` /
  `PLAYWRIGHT_HUB_REGISTER_INTERVAL`). The node waits up
  to `60`s (`LAUNCH_WAIT_TIMEOUT`, fixed) for `launch-server` to print
  its WS endpoint, then fails fast. Registration is a heartbeat: the
  node registers immediately, then re-sends the same `/register`
  payload every   `PLAYWRIGHT_HUB_REGISTER_INTERVAL` (default `10`s) on a
  background thread, forever. The first registration retries; periodic
  beats are single-attempt (the interval itself is the retry), so each
  beat stays well below the Hub TTL. Failures only log and continue,
  so a node started while the Hub is down registers once the Hub is
  reachable, and a Hub restart needs no node restart. An empty
  `PLAYWRIGHT_HUB_URL` disables registration; Hub traffic bypasses
  proxy env. Proxy env (`HTTPS_PROXY` preferred, `NO_PROXY` as
  bypass) is applied both when the node starts and when the client
  creates its context.
- The Hub prunes node entries not re-registered within
  `PLAYWRIGHT_HUB_NODE_TTL` (default `30`s), so a node that dies
  without `/unregister` stops receiving sessions. Pruning is lazy:
  stale entries are dropped on the next registry access (select,
  `/nodes`, `/health`). Keep `PLAYWRIGHT_HUB_NODE_TTL` at or above 3x
  the node interval so two missed beats never prune a live node.
  Both values require a restart to apply. Shutdown is ordered: the
  node joins its heartbeat thread before sending `/unregister`, so no
  registration can land after it and resurrect a dead entry.
- Display size: the noVNC desktop is the Xvfb screen, sized by
  `PLAYWRIGHT_SCREEN_WIDTH` / `PLAYWRIGHT_SCREEN_HEIGHT` (default
  `1280`/`720`, positive integers, fail fast; restart the node to
  apply, e.g. `1920`/`1080`). The default matches the default 16:9
  console tiles, so tiles show the desktop without side bars. The
  browser window follows the desktop: Chromium opens with
  the native window size (the manager passes `no_viewport` unless an
  emulated viewport is configured); Firefox and WebKit get a
  reduced-height default viewport computed from the desktop size so
  their outer windows land on the desktop. The Playwright node does not use
  `--start-maximized` because bare Xvfb has no window manager to honor it.
  This is the window size, not the page size: use `context_options`
  `viewport` (per console target or per client call) for the rendered
  page size.

Client-side remote behavior (headed execution, rejected `profile`, disposable
sessions) is specified in the
[WebPage specification](../spec/webpages.md#playwright-persistence-and-remote-browsers).
Because remote browsers run headed under Xvfb for noVNC observability, expect
higher CPU/memory use than headless operation.
