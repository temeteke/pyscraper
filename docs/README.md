# PyScraper documentation

Start here for the documentation structure. Each topic has one canonical
place; other pages link to it rather than repeating details.

## Specifications

Behavioral contracts, public APIs, and edge cases.

- [WebPage specification](spec/webpages.md) - backends, lifecycle, routing,
  parsing, reachability
- [Cookie specification](spec/cookies.md) - canonical model, construction
  inputs, getters, transport ownership
- [Transport specification](spec/transport.md) - transport definition,
  transport-neutral session state, owned/borrowed sessions, adoption,
  factories, and cookie access
- [Downloads specification](spec/downloads.md) - temporary paths, cleanup,
  retries, filename resolution, safety guards
- [Error specification](spec/errors.md) - exception hierarchy, translation,
  status codes, unwrapped errors

## Operations

Deployment and runtime operation.

- [Operations overview](operations/README.md)
- [Selenium Grid](operations/selenium.md)
- [Playwright Hub](operations/playwright.md)
- [Console and session managers](operations/console.md)
- [Docker](operations/docker.md)
- [Kubernetes](operations/kubernetes.md)

## Development

Contributor workflows and internal design.

- [Development setup](development/setup.md)
- [Testing](development/testing.md)
- [Contributing](development/contributing.md) - TDD flow, conventions, PRs
- [Release](development/release.md) - versioning, tags, changelog
- [Architecture](development/architecture.md) - module responsibilities,
  design decisions, trust boundary

## Other

- [README](../README.md) - overview, installation, minimal usage
- [Changelog](../CHANGELOG.md) - release notes and breaking changes
