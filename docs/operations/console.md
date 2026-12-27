# Console and session managers

The browser console, both session managers, and the console registry.

## Console

Headed Playwright browsers run under Xvfb with x11vnc + noVNC bundled in
every node image; the Selenium nodes ship their own noVNC on the same
port. A single `console` service (dedicated
[`Dockerfile.console`](../../Dockerfile.console) image,
published as `temeteke/pyscraper-console`) is the unified entry point
at `http://pyscraper.localhost/`. The Kubernetes chart deploys the same
image and generates its target registry from the chart's `nodes` values.
The console is registry-driven: at start
[`console/entrypoint.sh`](../../console/entrypoint.sh) reads the target registry
([`console/config.yaml`](../../console/config.yaml)),
validates it, and renders the nginx config and the UI's target list from
it, resolving the DNS resolver from `/etc/resolv.conf` so the same image
adapts to its runtime environment (see
[Console configuration](#console-configuration)):

- `/` -- tile overview: one tile per registry target, laid out by
  `ui.group_by` (`none`, `framework`, or `group`), each a noVNC preview
  (connected only when the tile becomes visible) plus an open/closed
  status badge; click the browser name to open its full-size view where
  sessions are opened/closed/saved. `ui.columns` picks a responsive grid
  (`auto`) or a fixed column count.
- `/view/<id>` -- full-size view (`<id>` is the target id, e.g.
  `selenium-chrome` or `playwright-chromium`).
- `/vnc/<id>/` -- raw noVNC page for that target. The default
  `console/config.yaml` registry maps the compose browsers
  (`playwright-chromium`, `playwright-firefox`,
  `playwright-webkit`, `selenium-chrome`, `selenium-chrome-profile`,
  `selenium-firefox`, `selenium-firefox-profile`). The
  Selenium desktop is always visible; the browser appears once a Grid
  session starts. Password authentication is disabled on the nodes
  (`SE_VNC_NO_PASSWORD=true`). Selenium desktop size comes from
  `SE_SCREEN_WIDTH` / `SE_SCREEN_HEIGHT` (`1280`/`720` in
  [`compose.yaml`](../../compose.yaml) to match the default 16:9 console tiles).
  The trailing slash matters (noVNC resolves
  its assets relative to the page URL); `/vnc/<id>` without it is
  `301`-redirected to `/vnc/<id>/` by an explicit generated exact location.
  `/view` is not a route.
- `/config.json` -- the registry-derived target list the UI reads
  (`Cache-Control: no-store`; see below).
- `/api/playwright/*` -- proxied to the `playwright-session-manager`
  service (including `/api/playwright/states`); `/api/selenium/*` --
  to the `selenium-session-manager` service.

All paths sit under `CONSOLE_BASE_PATH` when it is set (empty by default,
i.e. the root; set it to e.g. `/console` to serve under a prefix, and `/`
then `308`-redirects there). `/healthz` stays at the root regardless, so
health checks do not depend on the base path.

Open a session from its full-size view (URL optional; selecting a state
prefills it), resolve challenges manually in the tile or full-size view,
then persist:

If no URL is given, the session opens on a blank page (Chrome shows
`data:,`): navigate manually inside noVNC afterwards.

- Playwright: the view offers a state selector plus a **Save** button
  when the target defines `storage_state`. The selector lists the
  configured `storage_state.states` (label shown, defaulting to the id;
  plus `(no state)`) and defaults to the first state; `?state=<id>`
  preselects one (an unknown id is ignored) and prefills the URL from
  that state. Open loads the selected id when its file exists and opens
  fresh otherwise (a state with no file yet can be created by Save; the
  view notes the fresh open). Save writes the current session to the
  selected id via `PUT /api/playwright/states/{id}`, and the selector is
  locked while a session is open so the load source and save target stay
  the same id. Closing a session opened with a selected state that was
  never saved asks for confirmation. Reload a saved state via `state_id=`
  in the API or `storage_state=` in client code. Client-side equivalent:

  ```python
  from pyscraper.webpage.playwright.chromium import WebPage

  with WebPage("https://example.com", node="chromium") as wp:
      ...  # resolve the challenge in the console meanwhile
      wp.save_storage_state("state.json")
  ```

  The `node` value above is the Compose Playwright node name
  (`PLAYWRIGHT_NODE_NAME`, e.g. `chromium`), not the Compose service name.
  In the Helm chart it is the `nodes` map key, for example
  `playwright-chromium`.

  Next time, load `storage_state="state.json"` to reuse the session.
- Selenium: sessions always open on a blank page or the given URL (no
  state restore; cookie persistence is a client-code concern).
  Selenium views accept ?url=<percent-encoded-URL> to prefill the URL field.

## Session managers

Two services (both FastAPI, published as
`temeteke/pyscraper-playwright-session-manager` and
`temeteke/pyscraper-selenium-session-manager`) open/close browser
sessions for the console UI without running
pyscraper client code:

- [`servers/playwright_session_manager.py`](../../servers/playwright_session_manager.py)
  (service `playwright-session-manager`, via
  [`Dockerfile.playwright-session-manager`](../../Dockerfile.playwright-session-manager)):
  sessions open via the Hub
  relay on a dedicated owner thread per session (Playwright's sync API
  is bound to its creating thread; close/save are dispatched to that
  thread), and are kept server-side with `{browser, node, worker}` (the
  worker owns `{browser, node, playwright_browser, context, page, pw}`);
  close releases the node-side browser. States are exposed as an id
  resource: `GET /api/playwright/states` lists
  `{"states": [{"id": ...}]}` (the `.json` stems in `SESSION_STATE_DIR`
  matching `^[a-z0-9-]+$`), `PUT /api/playwright/states/{id}`
  `{session_id}` creates/overwrites `SESSION_STATE_DIR/{id}.json` from
  that session, and `DELETE /api/playwright/states/{id}` removes it. A
  session loads a state with `POST /api/playwright/sessions
  {"state_id": "<id>"}`; an unknown id is `404` and a malformed id `422`.
  `context_options` on open accepts the registry allowlist
  (`locale`, `timezone_id`, `viewport`, `user_agent`, `color_scheme`,
  `device_scale_factor`, `has_touch`, `is_mobile`,
  `extra_http_headers`) and passes it to `new_context`; `storage_state`
  and `proxy` are rejected (`422`), as are unknown keys and
  stringly-typed values. When no `viewport`/`device_scale_factor`/
  `is_mobile` is given, the manager additionally passes
  `no_viewport` for Chromium so the session opens with the native
  window size instead of Playwright's 720p default (which would resize
  the headed window and leave the rest of the VNC desktop black).
  Firefox and WebKit instead get an explicit reduced-height default
  viewport computed from `PLAYWRIGHT_SCREEN_WIDTH/HEIGHT` (their launch
  size flags only size the startup window or don't exist, and their
  no-viewport fallbacks are smaller than the desktop), so a
  viewport-less session fills the desktop at any configured size. Keep
  the manager value in sync with the nodes; an explicitly emulated
  session resizes the window by design.
- [`servers/selenium_session_manager.py`](../../servers/selenium_session_manager.py)
  (service `selenium-session-manager`, via
  [`Dockerfile.selenium-session-manager`](../../Dockerfile.selenium-session-manager)):
  sessions open via
  the Grid REST API (`/wd/hub/session`) with an optional
  `pyscraper:node` stereotype; the window is maximized
  (`POST /session/{id}/window/maximize`) before the optional URL
  navigation so noVNC shows a full window. Maximize is best effort: a
  rejecting driver only leaves a warning in the manager log and the
  session continues unmaximized. A failed navigation still aborts the
  open with a compensating close; close deletes the
  Grid session. Grid
  response session ids are validated (alphanumeric plus hyphens,
  Selenium Grid 4 UUID shape); anything else is rejected. Both
  managers treat a malformed entry as `500` (Selenium re-validates the
  id with the same expression on close; Playwright duck-types the
  worker with `callable()` checks).
- Selenium per-node browser launch options (configured via manager env
  vars; restart the manager to apply): `SELENIUM_NODE_CHROME_OPTIONS` maps a node
  name to `{"args": [...], "excludeSwitches": [...]}` injected as
  `goog:chromeOptions` for `selenium-chrome` sessions on that node only;
  `SELENIUM_NODE_FIREFOX_OPTIONS` maps a node name to
  `{"args": [...], "prefs": {...}}` injected as `moz:firefoxOptions`
  for `selenium-firefox` sessions on that node only. When unset or
  blank the session request keeps its legacy shape
  (`browserName` plus the optional `pyscraper:node` stereotype). Scope:
  matching browser plus a node listed in the map; other nodes, nodeless
  sessions, and the other browser are unaffected, and `pyscraper:node`
  routing is preserved. In Compose, the Selenium console targets
  set `node: default` for the default nodes and `node: chrome-profile` /
  `node: firefox-profile` for the profile nodes, so these node-keyed options
  apply to console sessions. Firefox value-taking flags split across
  two tokens (e.g. `-width 1280`) are not supported: every arg must carry
  its own `-` prefix, so use the window maximize step instead for geometry.
  `--profile-directory` (a subdirectory selector inside the fixed
  user-data-dir) is allowed; picking another subdirectory changes what
  gets persisted. Merging: exact-duplicate entries are deduped
  order-preserving; distinct values sharing a flag prefix are both sent
  (e.g. two `--disable-blink-features=` values are left for Chrome to
  resolve). The manager itself sends no baseline args, so there is no
  manager-vs-configured conflict. Rejected at startup (fail-fast
  `SystemExit` with the reason on stderr, never a silent fallback):
  non-JSON values, non-object maps, node names outside
  `^[A-Za-z0-9._-]+$`, unknown option keys, blank arg/switch strings, flag prefix
  violations (`--` for Chrome, `-` for Firefox), `--user-data-dir`
  (Chrome) and profile selectors (`-profile`/`-profile=`, `-P`/`-P=`,
  `--profile`/`--profile=`) -- fixed profiles are owned by the
  node volume and `pyscraper:node` routing, and the manager never emits
  them. Note an empty option object (`{"node": {}}`) is skipped, not an
  error; only malformed values fail. Proxy separation: a browser proxy
  travels as a launch arg
  (e.g. `--proxy-server=http://proxy.example:3128`); Grid control
  traffic (create/maximize/navigate/close) bypasses proxy env via a
  `ProxyHandler({})` opener, and the manager never sends a `proxy`
  capability. Restart the manager to apply, e.g.
  `SELENIUM_NODE_CHROME_OPTIONS='{"chrome-profile": {"args":
  ["--disable-blink-features=AutomationControlled",
  "--proxy-server=http://proxy.example:3128"], "excludeSwitches":
  ["enable-automation"]}}' (commented example in `compose.yaml`; not
  enabled by default).
- Close is retryable: the entry is kept server-side until close
  succeeds, and a failed close returns `{"detail": ..., "retryable": true}`
  (HTTP 502) so the UI can retry without losing the handle.
- Recovery for a stuck session: there is no `?force` escape hatch.
  Restarting the owning manager container (`docker compose restart
  playwright-session-manager` / `selenium-session-manager`) only drops
  the in-memory handle; the underlying resource is left behind and must
  be released explicitly. For Selenium, delete the orphaned session
  against the Grid (`DELETE /wd/hub/session/<id>` or the Grid UI at
  `/ui`), or restart the Grid container. For Playwright, restart the
  node container (`docker compose restart` the node service) to drop the
  leftover browser. The manager's failure logs name the affected
  manager id (and, on a gone session, the Grid id).
- Request/response field names: the browser target is `browser` (renamed
  from `target` in v2.0.0; `target` is no longer accepted). Both managers
  echo the request `node` in list/open responses.
- Payload validation errors
  are `422` with Starlette's default `{"detail": ...}` shape (unknown
  browsers, blank or unknown fields, malformed JSON).
  Error detail messages are returned verbatim (raw backend errors
  included): the console runs on a closed compose network with trusted
  clients, so no fixed-message substitution, truncation, or body-size
  cap is applied to client requests. The Selenium manager still caps
  its own Grid response reads at 1 MiB (`GRID_READ_CAP`), which is a
  server-side self-protection, not a client-facing limit. See the trust
  boundary note in [Architecture](../development/architecture.md).
  Explicitly handled errors use the `{"detail": ...}` envelope
  (Starlette convention); uncaught exceptions fall back to Starlette's
  default plain-text `500`. Only the envelope shape is contractual, not
  the message wording. (The Hub registry is stdlib and keeps its own
  `{"error": ...}` shape; out of scope here.) Undefined method/path
  combinations are `404` (unknown path) or `405` (known path, wrong
  method). Both managers serve auto-generated `/openapi.json` + `/docs`.
- State files live in `SESSION_STATE_DIR` (`/data/sessions`, backed by
  the `session-states` compose volume shared with the host). The id
  resource is the supported interface: `GET /api/playwright/states`
  lists `{"states": [{"id": ...}]}` (only regular `.json` stems matching
  `^[a-z0-9-]+$`, at most 63 chars), `PUT
  /api/playwright/states/{id}` `{"session_id": ...}`
  creates/overwrites `{id}.json`, and `DELETE
  /api/playwright/states/{id}` removes it. Ids are resource names, not
  file names: the pattern excludes separators, and the id API manages
  regular files only -- a symlink is rejected (`422`) and excluded from
  the listing, so a link can never redirect a read or write outside the
  state dir. Operations are pinned to a directory FD opened once
  (`O_DIRECTORY | O_NOFOLLOW`), reads use `O_NOFOLLOW` plus an
  `fstat`-based regular-file check, and writes are atomic (sibling temp
  file + `os.replace`) while preserving the existing file mode. A path
  swapped after validation is therefore a hard error, not an escape. Ids
  are validated verbatim (no whitespace trimming): a padded or
  newline-bearing id is `422`. Loading a missing id is `404`; a state
  file whose JSON top level is not an object is `422`.
- **Curated selection is a UI property, not an API one.** The UI can
  only load/save the ids listed in the target's
  `storage_state.states`. The API accepts any canonical id: `state_id`
  on open and `PUT /api/playwright/states/{id}` are not
  registry-restricted. This compatibility allowance is intentionally
  narrower than the UI, and adding ids that are not in the registry is
  discouraged.
- `storage_state.states[].id` must be unique across targets because they
  share `SESSION_STATE_DIR`; this only prevents duplicate configuration
  entries. It is **not** an exclusivity or single-writer guarantee:
  different sessions can still PUT the same id.
- The console UI exposes Open/Close + URL, and (for Playwright targets
  with `storage_state`) a state selector plus Save driven by
  `storage_state.states`; the selector is locked while a session is open
  (the id chosen at Open is both the load source and the save target),
  and all of it goes through the same API (`curl` against `/api/...`
  above also works). The view starts fail-closed (Open disabled until the
  first session list succeeds) and keeps Open disabled whenever the
  latest session list fetch failed, so a session opened elsewhere cannot
  be duplicated. A 200 whose body has no `sessions` array (or entries
  without string `id`s) is treated the same as a fetch failure. Open,
  Close and Save are single-flight, a stale
  list response cannot unlock the UI, an Open result that is ambiguous
  (network error, 5xx, or a 2xx without an id) stays fail-closed until a
  list succeeds, and if more than one matching session exists the view
  stays fail-closed rather than guessing which one to act on. The one
  exception is Close for the session this page opened: its id came from
  its own Open response, so it stays available for cleanup even while the
  list is ambiguous.
- Timeouts: `PLAYWRIGHT_OPEN_TIMEOUT` (default `60`s, bounds each open
  phase -- Hub `connect` and `page.goto` separately; the opener waits up
  to `2 * OPEN_TIMEOUT + 10`s) / `PLAYWRIGHT_WORKER_TIMEOUT` (default
  `120`s for close/save replies). nginx `/api/` locations use `150`s
  (`proxy_read_timeout`); keep `proxy_read_timeout >
  2 * PLAYWRIGHT_OPEN_TIMEOUT + 10` and `> PLAYWRIGHT_WORKER_TIMEOUT`.
  On slow hosts (webkit startup), raise together, e.g. in `compose.yaml`:
  `PLAYWRIGHT_OPEN_TIMEOUT=90` / `PLAYWRIGHT_WORKER_TIMEOUT=150` with
  nginx `proxy_read_timeout 220s` (open wait `2*90+10=190`s + 30s headroom).
- Hub: `PLAYWRIGHT_NODE_CONNECT_TIMEOUT` (default `10`s for the outbound
  node websocket dial); Selenium manager: `SELENIUM_REQUEST_TIMEOUT`
  (default `30`s per Grid REST call; open issues up to 4 calls --
  create, maximize, navigate, compensating close -- so ~`120`s worst
  case, still well under the nginx `150`s above).
- Invalid numeric env values (including non-positive timeouts)
  fall back to defaults with a warning on stderr (managers, Hub); the
  node fails fast with an explicit error. Lifecycle messages
  (listening, node registration) go to stdout; warnings and
  request-processing failures go to stderr, matching uvicorn's defaults
  (startup/errors on stderr, access logs on stdout). `docker logs`
  merges both streams.
- Restart policies: `console` and both session managers use
  `restart: unless-stopped`. The Hub and nodes have none by design --
  nodes re-register on a heartbeat and the Hub prunes stale entries, so
  all recover without restarts.
- No authentication (closed compose network, local dev use only). The
  console is not published directly on a host port; access it through the
  local Traefik route.

## Console configuration

The console is registry-driven and not tied to a specific network setup.
At start `console/entrypoint.sh` reads the target registry, validates it,
and renders the nginx config and the UI's target list from it, and reads
`/etc/resolv.conf` to pick the nginx `resolver`, so the same image adapts
to the environment the container runs in (Docker's embedded DNS, an
internal resolver, etc.). Upstreams are addressed by short service name by
default; Compose relies on Docker DNS. The Helm chart sets
`CONSOLE_UPSTREAM_SUFFIX` to `.<namespace>.svc.<clusterDomain>` because nginx
does not use search domains. Set `CONSOLE_UPSTREAM_SUFFIX` explicitly for
other platforms.

The registry lives at `/etc/console/config.yaml` (YAML; `/etc/console/`
holds only this file, so a directory mount is safe). Override the path with
`CONSOLE_CONFIG_FILE`:

```yaml
ui:
  columns: auto          # auto (responsive) | 1-12 (fixed columns)
  group_by: none         # none | framework | group
  tile_min_width: 560    # tile minimum width in px (integer 160-1920)
  tile_aspect: "16:9"    # 4:3 | 16:9 | 16:10 | 5:4

context_options:         # optional Playwright defaults (root level)
  locale: en-US
  timezone_id: UTC
  viewport: { width: 1280, height: 1024 }

targets:
  - id: selenium-chrome              # URL/UI key (unique, ^[a-z0-9-]+$, <=63 chars)
    label: Chrome (default)          # shown in the UI (default: id)
    framework: selenium              # playwright | selenium
    browser: selenium-chrome         # known enum, must match framework
    node: default                    # optional node routing
    # group: chrome                  # optional (ui.group_by: group)
    novnc:
      host: selenium-chrome          # noVNC upstream (without the suffix; default: id)
      port: 7900                     # default 7900

  - id: selenium-chrome-profile
    label: Chrome (profile)
    framework: selenium
    browser: selenium-chrome
    node: chrome-profile
    novnc:
      host: selenium-chrome-profile
      port: 7900

  - id: playwright-chromium
    label: Chromium (Playwright)
    framework: playwright
    browser: playwright-chromium
    node: chromium
    context_options:                 # key-wise override of the root defaults
      viewport: { width: 1440, height: 900 }
    storage_state:                   # presence enables the state selector
      states:
        - id: chromium               # ^[a-z0-9-]+$, <=63, unique across targets
          label: Chromium            # default: id
          url: https://example.com/?q=1   # optional URL prefill
```

The console validates the registry at start (unique ids and
`(framework, browser, node)` tuples, known browser enum, label/host/port
shape, context options, ...) and refuses to start on any problem, printing
the offending target and reason. `framework` selects the session manager
and the `/api/<framework>/` namespace; `browser` is the target passed to it
(and re-validated by the manager). The default registry wires the seven
compose browsers; the Helm chart disables its Selenium profile nodes by
default.

`ui.columns` is `auto` (a responsive grid whose tile minimum width comes
from `ui.tile_min_width`) or an integer 1-12; `ui.group_by` is `none`,
`framework`, or `group` (targets without a group fall back to their
framework); `ui.tile_min_width` is an integer 160-1920 (px, default 560);
`ui.tile_aspect` is one of `4:3`, `16:9`, `16:10`, `5:4` (default `16:9`).
All four are optional. The default desktops are 16:9 (1280x720), matching
the default tiles; a 5:4/4:3 desktop shows side letterbox bars. The noVNC
stream itself always scales to fit.

`context_options` is Playwright-only and optional. Allowed keys: `locale`,
`timezone_id`, `viewport` (`{width, height}` positive integers),
`user_agent`, `color_scheme` (`light`/`dark`/`no-preference`),
`device_scale_factor` (positive number), `has_touch`, `is_mobile`, and
`extra_http_headers` (string-to-string mapping). Root values are merged
into each Playwright target key by key (target wins); nested values are
replaced as a whole (a target `viewport` or `extra_http_headers` does not
merge with the root one). The resolved value is exposed in
`<base>/config.json` and sent to the session manager on open. The console
has no authentication, so `config.json` is public to anyone who can reach
it: never put secrets in `states[].url` or in
`context_options.extra_http_headers` (for example `Authorization` or
`Cookie`). `storage_state` and `proxy` are rejected: persistence and proxy
routing are not context options.

`storage_state` is Playwright-only and optional; **presence enables** it
(booleans and an `enabled` key are rejected). `states[].id` must match
`^[a-z0-9-]+$` with at most 63 chars and be unique across **all** targets
(the state dir is shared); `label` defaults to the id; `url` is an
optional `http(s)` prefill (at most 2048 chars) shown in the view. The
legacy `storage_state.ids: [id, ...]` list is accepted and normalized to
states with explicit labels/URLs omitted (the label falls back to the id).

Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `CONSOLE_CONFIG_FILE` | `/etc/console/config.yaml` | target registry (YAML) |
| `CONSOLE_BASE_PATH` | empty (root) | serve the console under a path prefix (e.g. `/console`); `/` then `308`-redirects to it |
| `CONSOLE_RESOLVER` | first `nameserver` in `/etc/resolv.conf` | nginx `resolver` |
| `CONSOLE_UPSTREAM_SUFFIX` | empty (short service names; Helm sets `.<namespace>.svc.<clusterDomain>`) | FQDN suffix appended to the registry noVNC hosts and the session-manager names |
| `CONSOLE_SESSION_PORT` | `8000` | session-manager upstream port (the Helm chart exposes the Services on `80`) |
| `CONSOLE_PW_SESSION` | `playwright-session-manager` | `/api/playwright/*` (incl. `states`) |
| `CONSOLE_SE_SESSION` | `selenium-session-manager` | `/api/selenium/*` |

Session-manager and Hub containers use their own runtime environment:
`PLAYWRIGHT_HUB_WS` (Playwright manager Hub websocket URL),
`SELENIUM_HUB_URL` (Selenium manager Grid URL), `SESSION_STATE_DIR` (shared
state directory), `PLAYWRIGHT_OPEN_TIMEOUT` / `PLAYWRIGHT_WORKER_TIMEOUT`,
and `SELENIUM_REQUEST_TIMEOUT`; see [Selenium Grid](selenium.md),
[Playwright Hub](playwright.md), and the timeout notes above.

Advanced/test-only overrides (all paths stay inside the container):
`CONSOLE_GENERATE_JQ` (`/usr/share/console/generate.jq`, from
[`console/generate.jq`](../../console/generate.jq)), `CONSOLE_RUN_DIR`
(`/run/console`), `CONSOLE_NGINX_CONF` (`/etc/nginx/conf.d/console.conf`),
and `CONSOLE_RESOLV_CONF` (`/etc/resolv.conf`). The run dir must be
`/[A-Za-z0-9._/-]+` without empty, `.` or `..` segments and is rejected
before anything is created; the config file must hold exactly one YAML
document, which is rejected before `generated.json`, the nginx config, or
`config.json` is written (the debug-level intermediate `source.json` is
written beforehand).

An explicit `CONSOLE_UPSTREAM_SUFFIX` is applied verbatim (for example
`.example.internal`), so a deployment can pin the exact FQDN suffix it
needs. It is never derived from `/etc/resolv.conf` search domains, which
would break short service names on Docker's embedded DNS. For the Helm
chart's namespace/domain defaults, see
[Kubernetes operations](kubernetes.md#console-dns-and-upstreams).
`CONSOLE_PW_SESSION`, `CONSOLE_SE_SESSION`, and registry `novnc.host`
values must match `[A-Za-z0-9._-]+` and be resolvable by the environment's
DNS (underscores are accepted for compose service names, but strict DNS
resolvers may reject them).

The generated files are implementation details:
`/etc/nginx/conf.d/console.conf` (the full server config, replacing the
stock `default.conf`) and `/run/console/config.json` (served at
`<base>/config.json`). The generated server listens on both IPv4 and IPv6
(`listen [::]:80;`) so the image's `localhost` healthcheck also works
where `localhost` resolves to `::1`. The intermediate
`/run/console/source.json`
(yq output) and `/run/console/generated.json` (jq output) are kept for
debugging. When the platform mounts the root filesystem read-only, mount
writable volumes (e.g. `emptyDir`) at `/etc/nginx/conf.d`,
`/run/console`, `/var/cache/nginx`, and `/var/run`. Changing the registry
requires a restart (`docker compose restart console`); nginx is not
reloaded in place.
