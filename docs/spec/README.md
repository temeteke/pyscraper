# Specifications

Behavioral contracts for PyScraper. These documents define what the public API
guarantees, including edge cases and error behavior, and are the source of
truth for the topics below.

- [WebPage](webpages.md) - backend classes, lifecycle, routing, parsing, and
  reachability
- [Cookies](cookies.md) - `Cookie` / `CookieJar` model, inputs, getters, and
  transport ownership
- [Transport](transport.md) - transport definition, transport-neutral session
  state, lifecycle, owned vs borrowed sessions, cookie access, factories,
  adoption, and extension points
- [Downloads](downloads.md) - `WebFile` / `HlsFile` temporary paths,
  cleanup, retries, filename resolution, and safety guards
- [Errors](errors.md) - exception hierarchy, translation rules, status codes,
  and what is deliberately not wrapped

Operational procedures live under [operations](../operations/README.md);
contributor workflows, design rationale, and architecture live under
[development architecture](../development/architecture.md).
