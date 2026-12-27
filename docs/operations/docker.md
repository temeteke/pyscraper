# Docker operations

Local Compose stack, published images, and tag semantics.

You can use Docker to set up the development environment and run the application.
The repository includes a [`compose.yaml`](../../compose.yaml) file for the
stack and a [`compose.traefik.yaml`](../../compose.traefik.yaml) overlay for
local routing. The [`Makefile`](../../Makefile) combines both
files and creates the external `traefik` Docker network when needed. The
Traefik instance itself must also be attached to that network. For Dev
Container operation the Makefile adds the `.devcontainer/compose.yaml`
overlay (the `workspace` service); use the `devcontainer-*` Make targets from
the host to manage that three-file stack.

Run Compose lifecycle commands on the host. The Dev Container keeps Docker
access for reference targets (`ps`, `ps-all`, `logs`, `config`, `pull`) and
integration-test inspection, but starting or stopping the stack from inside the
container is not supported. `guard-host` enforces this for the Make targets.
Inside the Dev Container, `.devcontainer/compose.yaml` sets
`PLAYWRIGHT_HUB_WS_URL` for integration tests.

The default console URL is `http://pyscraper.localhost/`. Set
`TRAEFIK_HOST_SUFFIX=dev.localhost` in a repository-root `.env` file to
use `http://pyscraper.dev.localhost/` with a distinct local hostname namespace. Selenium and
Playwright Hub ports are intentionally not published to the host; add a
local override only in environments that require direct host access.

Selenium profile volumes are named volumes. On first mount Docker creates
them root-owned; the one-shot `profile-volumes-init` service runs on each
`docker compose up`, checks the volume root ownership, and chowns them to
`1200:1201` only when needed before the profile nodes start. Nested
root-owned files require a one-time manual `chown -R`. An `exited (0)`
status for that service is expected.

For Kubernetes, use the Helm chart in `charts/pyscraper`; see
[Kubernetes operations](kubernetes.md).

## Quick start (pull prebuilt images)

Prebuilt images are published to Docker Hub and GHCR by
[`.github/workflows/release.yml`](../../.github/workflows/release.yml) when a
`vX.Y.Z` tag is pushed (e.g. `v1.2.1`);
the same run publishes the Helm chart (including the console and both session
managers) after every image and channel move;
tags whose commit is not on the default branch are rejected. Image publishing
is two-phase: the build jobs push only the immutable `X.Y.Z` tags, and a final
job aliases `latest` (newest release overall) and `X.Y` (newest release of
that minor line) once every image has published. A failed build job therefore
leaves the channels untouched; a failure while aliasing can leave them split
between versions (see the recovery notes below). Always cut tags as `vX.Y.Z`:
short forms like `v1.2` still trigger the workflow but fail the version check:

| Image | Docker Hub | GHCR |
|-------|------------|------|
| App | `temeteke/pyscraper` | `ghcr.io/temeteke/pyscraper` |
| Standalone | `temeteke/pyscraper-standalone` | `ghcr.io/temeteke/pyscraper-standalone` |
| Playwright Chromium | `temeteke/pyscraper-playwright-chromium` | `ghcr.io/temeteke/pyscraper-playwright-chromium` |
| Playwright Firefox | `temeteke/pyscraper-playwright-firefox` | `ghcr.io/temeteke/pyscraper-playwright-firefox` |
| Playwright WebKit (amd64 only) | `temeteke/pyscraper-playwright-webkit` | `ghcr.io/temeteke/pyscraper-playwright-webkit` |
| Playwright Hub | `temeteke/pyscraper-playwright-hub` | `ghcr.io/temeteke/pyscraper-playwright-hub` |
| Console | `temeteke/pyscraper-console` | `ghcr.io/temeteke/pyscraper-console` |
| Playwright session manager | `temeteke/pyscraper-playwright-session-manager` | `ghcr.io/temeteke/pyscraper-playwright-session-manager` |
| Selenium session manager | `temeteke/pyscraper-selenium-session-manager` | `ghcr.io/temeteke/pyscraper-selenium-session-manager` |

Each image is tagged `X.Y.Z`. The newest release also carries `latest`, and
the newest release of each minor line also carries `X.Y`.

Tag semantics:

- `X.Y.Z` is immutable: one release is one commit and one build, so the tag
  identifies exactly the code that was released. Pin this tag (or its digest)
  when reproducibility matters. Re-running the failed jobs of an interrupted
  release republishes the `X.Y.Z` tag for those jobs; that repair is the only
  sanctioned overwrite, and it does not move the channels until the whole
  release succeeds.
- `X.Y` and `latest` are moving channels that move forward only: `X.Y` points
  at the newest release of that minor line, `latest` at the newest release
  overall. A tag that is not the newest overall moves `X.Y` only if it is the
  newest release of that minor; otherwise it moves neither. This assumes the
  tagged commit contains the current workflow: a tag on an older commit runs
  that commit's workflow, which may move `latest` unconditionally.
- Do not re-push or move a release tag. The images it produced are already
  published, and an older tag runs the workflow as it existed at that commit,
  so the immutability guarantees do not apply to it. To rebuild with current
  base images, cut a new patch release. Protect `v*` tags with a repository
  ruleset that blocks updates and deletions, and restricts who may create
  tags.
- There is no scheduled rebuild. Base-image security fixes reach the registry
  through a patch release (a patch bump with no code changes is enough): the
  rebuild then picks up current base images as a new immutable version.
- If a published release turns out to be broken, cut a patch release with the
  fix. The channels never move backwards, so there is no automatic rollback;
  the broken `X.Y.Z` images stay available for diagnosis.
- If a release build fails part-way, re-run only the failed jobs (a full
  re-run would rebuild images that are already published). The channel job
  runs after every image succeeds, so `latest` and `X.Y` stay put until the
  release is complete.
- If the channel job fails, re-run only the failed jobs; it is idempotent and
  re-resolves the tags before moving anything. A **cancelled** job cannot be
  retried that way (cancellation is not a failure): use "Re-run all jobs",
  which also republishes the `X.Y.Z` tags under the repair exception. Queued
  channel jobs can also be cancelled by a later release, so check the `moved`
  lines after a burst of tags.
- The channel job verifies that each alias resolves to the released digest.
  A mismatch means another writer moved the tag or the registry altered it;
  re-running is likely to hit the same mismatch. Inspect both tags with
  `docker buildx imagetools inspect`, then re-alias manually (log in to both
  registries first) with
  `docker buildx imagetools create --prefer-index=false -t <image>:latest <image>:X.Y.Z`,
  and confirm every image ends on the same digest. Images are aliased one by
  one, so a failure can leave the channels split between versions.

Notes:

- `compose.yaml` references the Docker Hub images, so no login is
  needed for public pulls. Every service published to a registry
  (including the console and both session managers) declares `image:`
  plus a `build:` section for local development, so `make pull` followed by
  `make up` runs all of them with no local build; `make build` rebuilds (and
  retags) the same names locally.
- The WebKit image is `linux/amd64` only (Playwright WebKit has no official
  arm64 Linux support); `compose.yaml` pins `platform: linux/amd64`
  for that service.
- The App and Standalone images install the `selenium`, `playwright`,
  `curl-cffi`, and `hls` extras, plus `ffmpeg` for HLS merging and `curl`
  for `pyscraper.webpage.curl.WebPage`.

```sh
# Fastest: pull published images, no local build
make pull
make up
```

## Build locally

```sh
make build
make up
```
