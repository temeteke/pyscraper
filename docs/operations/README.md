# Operations

Operational guides for running PyScraper browser backends and the published
container images. Behavioral contracts live under [spec](../spec/README.md).

- [Selenium Grid](selenium.md) - Grid URLs, node routing, profiles, language,
  and capabilities
- [Playwright Hub](playwright.md) - local persistence, `storage_state`,
  remote browsers, node registration, and fail-closed routing
- [Console and session managers](console.md) - console UI/routes, session
  manager APIs, state resource, timeouts, trust boundary, and registry
  configuration
- [Docker](docker.md) - Compose stack, prebuilt images, tags, and local builds
- [Kubernetes](kubernetes.md) - Helm chart installation, values, browser
  nodes, console ingress, persistence, and chart release
