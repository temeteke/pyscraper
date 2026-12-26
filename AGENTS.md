# Agent Guide for PyScraper

PyScraper is a Python library for web scraping and file downloading with support for
HTTP requests (`requests`), browser automation (Selenium, Playwright), `curl`, and
HLS video downloads.

## Iron rules

1. **Unit tests are the default.** Run `pytest tests/` (fast, offline, mocked).
   Integration tests (`-m integration`) need network/browsers and are opt-in.
2. **Never hardcode test counts, line counts, or coverage numbers in docs.**
   They rot. Point at `pytest --collect-only -q` instead.
3. **Never hardcode file line numbers in docs.** They rot after refactors.
4. **Check `tests/conftest.py` before touching mocks.** Autouse fixtures mock
   HTTP/FFmpeg/user-agent/curl unless the test is marked `integration`.
5. **Use `@pytest.mark.integration` for network-dependent tests.**
6. **Keep docs in English.** Do not mix in other languages.

## Pointers

- **Behavioral specifications**: `docs/spec/` (`webpages`, `cookies`,
  `sessions`, `downloads`, `errors`)
- **Testing strategy**: `docs/development/testing.md`
- **Grid/Hub operation, Docker images**: `docs/operations/README.md`
- **Kubernetes / Helm charts**: `docs/operations/kubernetes.md`
- **Setup**: `docs/development/setup.md`
- **TDD and contributing**: `docs/development/contributing.md`
- **Release**: `docs/development/release.md`
- **Module responsibilities, design decisions**: `docs/development/architecture.md`
- **Mock infrastructure**: `tests/conftest.py`
- **Pytest config/markers**: `pyproject.toml`

## Common commands

```sh
pytest tests/                    # unit only (default)
pytest tests/ -m integration -v  # integration only
pytest tests/ -m "" -v           # all
pytest tests/test_webfile.py -v  # single file
pytest --collect-only -q         # test inventory
docker compose config --quiet    # validate compose files (no daemon required)
```

Run Compose lifecycle commands (`up`, `down`, `restart`, `build`) on the Docker
host. The Make targets enforce this with `guard-host`; the Dev Container is for
editing and tests, not stack management.

## Environment variables

- `INTEGRATION_TEST=1` - Force integration tests (alternative to `-m integration`)
- `SELENIUM_FIREFOX_URL`, `SELENIUM_CHROME_URL` - Selenium Grid URLs
- `PLAYWRIGHT_CHROMIUM_URL`, `PLAYWRIGHT_FIREFOX_URL`, `PLAYWRIGHT_WEBKIT_URL` - Playwright Hub URLs
- `PLAYWRIGHT_HUB_WS_URL` - Hub WebSocket URL used by the integration tests (set by the Dev Container)
- `SELENIUM_FIREFOX_PROFILE`, `SELENIUM_CHROME_PROFILE` - Legacy profile dirs (prefer `node=` for Grid profile nodes; `profile=` for local runs)
- `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY` - Proxy configuration

## Playwright v2 model (breaking since v2.0.0)

- Nodes are stateless `launch-server` workers (single `Dockerfile.playwright-node`
  + `PLAYWRIGHT_BROWSER` build-arg); no CDP, no node-owned profiles.
- Persistence is client-owned: `storage_state=` / `save_storage_state()`
  (all browsers). Selenium keeps node-owned profiles (`node=` routes to the
  profile host); never mix the two ownership models.
- Hub is fail-closed: missing/invalid/unknown launch headers are rejected
  (`1011 "no node available"`), never routed to another browser.
- Console at `http://pyscraper.localhost/` (dedicated `Dockerfile.console`
  image, published as `temeteke/pyscraper-console`): `/` tile overview
  plus `/view/<id>` single views and `/vnc/<id>/` raw noVNC per registry
  entry, and `/api/` proxied to the session managers
  (`playwright-session-manager` and `selenium-session-manager` on :8000
  for sessions/states; both published; the chart exposes them as
  Service :80). The
  console is registry-driven: `console/entrypoint.sh` validates
  `console/config.yaml` with `console/generate.jq` (jq; YAML via
  `yq-go`) and renders the nginx config (`/etc/nginx/conf.d/console.conf`)
  and the UI's target list (`/run/console/config.json`, served at
  `<base>/config.json`). `CONSOLE_RESOLVER` comes from `/etc/resolv.conf`
  (overridable) and `CONSOLE_UPSTREAM_SUFFIX` is explicit-only (empty by
  default, i.e. short service names). The registry has `ui` (columns /
  group_by / tile_min_width / tile_aspect), optional root `context_options`, and `targets`
  (label/framework/browser/node/group/context_options/storage_state.states/
  novnc). Session-manager requests take `browser` (renamed from `target`
  in v2.0.0, no alias); the `CONSOLE_*` overrides are documented in
  [Console operations](docs/operations/console.md).
- `playwright` client/node protocol pinned in `setup.cfg`,
  `Dockerfile.playwright-node`, `Dockerfile.playwright-session-manager`,
  and `Dockerfile.standalone`; keep in sync. The Hub's
  `websockets>=12.0,<14.0` pin lives in
  `Dockerfile.playwright-hub` and in the `setup.cfg` `console` extra
  (used by the Hub tests); keep the two in sync (legacy websockets API).
- Both session managers are FastAPI apps (Pydantic validation, Starlette
  default `{"detail": ...}` errors, auto-generated `/openapi.json` + `/docs`).
  Console pins live in `setup.cfg` (`console` extra) and both
  session-manager Dockerfiles (`ARG FASTAPI_VERSION` /
  `ARG UVICORN_VERSION`); keep them in sync (no pin test exists, so
  update all three together). `.github/workflows/tests.yml` installs the
  full test extras (including `console`), so it picks the `setup.cfg` pins up
  without its own literals. Note: `httpx` is test-only and lives in `setup.cfg` alone
  (not shipped in images).

## Before committing

```sh
pytest tests/ -v
```

All unit tests must pass. Docs-only changes need no test run, but keep
`docker compose config --quiet` green when touching compose files.

Chart changes need the Helm checks to stay green:

```sh
helm lint charts/pyscraper
helm template pyscraper charts/pyscraper -n pyscraper > /tmp/rendered.yaml
sh scripts/check-console-config.sh /tmp/rendered.yaml
helm package charts/pyscraper -d /tmp/dist \
  --version 0.0.0 --app-version 0.0.0
```

`scripts/check-console-config.sh` requires `yq` and `jq`. Helm templates are
excluded from the pre-commit `check-yaml` hook; the `chart` job in
`.github/workflows/tests.yml` runs the same validation.

Workflow actions in `.github/workflows/` are pinned to full commit SHAs with a
`# vX.Y.Z` comment; `.github/dependabot.yml` refreshes them weekly. Never
replace a SHA pin with a floating tag.

Runtime dependencies live in `setup.cfg` (`install_requires` plus the
`selenium`, `playwright`, `curl-cffi`, and `console` extras), which Dependabot's
pip ecosystem does not parse, so Python bumps are manual. `playwright`,
`fastapi`, `uvicorn`, and `websockets` are pinned in several files (or, for
`websockets`, capped because the Hub uses the legacy API) and must always be
bumped everywhere in one change. Playwright client versions are pinned in the
`setup.cfg` `[playwright]` extra and the Playwright Dockerfiles. Pre-commit
hook revisions in `.pre-commit-config.yaml` are refreshed weekly by Dependabot.

Selenium Grid image tags are pinned in
`charts/pyscraper/values.yaml` (`images.selenium.hub`, `.chrome`, and
`.firefox`) and in `compose.yaml` (`selenium-hub`, the default/profile nodes,
and `profile-volumes-init`); the chart source `version` / `appVersion` in
`charts/pyscraper/Chart.yaml` is only a base. The release workflow packages
the chart with the tag via `--version` / `--app-version`, and an empty
pyscraper image `tag` makes those images follow that appVersion. Update the
Selenium tags only when those images change.

Published image tags are immutable: `X.Y.Z` maps to one build per release
(except a repair re-run of an interrupted release, which republishes that
version). Only a `vX.Y.Z` tag push on the default branch publishes; build
jobs write only the `X.Y.Z` tags and the `move_channels` job aliases
`latest` / `X.Y` after every image published. The same run publishes the
Helm chart after the images and channel moves. The release commit must add a
`## [X.Y.Z]` CHANGELOG section; `validate_release` checks it and the packaged
chart before any image build. Never re-push or move a release tag: to
rebuild, cut a new patch release. Published Helm chart versions are immutable
too: cut the next patch tag instead of re-pushing the same version.
