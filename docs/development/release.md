# Release

Versioning, release procedure, and changelog rules. For image tags and
registries, see [Docker operations](../operations/docker.md).

## Versioning

### Version Scheme

Follows SemVer (major.minor.patch).

| Bump | Criteria |
|------|----------|
| major | Incompatible API changes |
| minor | Backward-compatible feature additions |
| patch | Backward-compatible bug fixes |

### Tag Format

```
v<major>.<minor>.<patch>
```

Examples: `v1.0.0`, `v1.1.0`, `v2.0.0`

### Version Resolution

Resolved automatically by setuptools-scm from Git tags.
Not written to files; obtained at runtime via `pyscraper.__version__`.
Images that only `COPY` the sources cannot see `.git`: the release images
pass the CI-derived tag version via
`SETUPTOOLS_SCM_PRETEND_VERSION_FOR_PYSCRAPER`, and the devcontainer image
passes a placeholder (`0.0`) that its `postCreateCommand` later replaces with
the real version (the mounted workspace includes `.git`).

### Release Procedure

Keep `CHANGELOG.md` (the human-facing source of truth for breaking changes
and migration notes) up to date before cutting a release.

- Publishing happens only on a `vX.Y.Z` tag push whose commit is on the
  default branch; the workflow rejects tags from other branches. There is no
  manual publish path.
- **Tag a commit that contains the current workflow.** A tag push runs the
  workflow stored in the tagged commit (`release.yml` on current commits;
  older commits may use `docker.yml`), so tagging an older commit
  re-runs the publishing rules of that commit (older commits still push
  `latest` unconditionally and would move it backwards). Cut hotfixes from
  the tip of the default branch as a new patch release; do not tag commits
  from previous release lines.
- Release tags are immutable: never re-push or move one. Rebuild with current
  base images by cutting a patch release; re-running the failed jobs of an
  interrupted release is the only sanctioned overwrite.
- Builds push only `X.Y.Z`; a final job aliases `latest` and `X.Y` after every
  image published, and checks that both resolve to the released digest.
- The same run publishes the Helm chart after the images and channel moves.
  The chart version is taken from the tag (`helm package --version` /
  `--app-version`), so the release commit does not bump `Chart.yaml`. Empty
  pyscraper image tags follow the packaged appVersion; update the `tag` of
  the `images.selenium.hub`, `.chrome`, and `.firefox` entries in
  [`charts/pyscraper/values.yaml`](../../charts/pyscraper/values.yaml) only when
  those images change. Add a
  `## [X.Y.Z]` section to `CHANGELOG.md` in the release commit;
  `validate_release` fails without it and runs before any image build.
  Chart-only fixes use the next patch tag, not a separate chart release. Do
  not move a tag after a failed validation; cut a new patch tag.
- After the run, check the `Move latest and X.Y channels` job log: it prints
  one `moved ... -> X.Y.Z` line per image and registry. A release that moves
  both channels prints 36 lines (9 images x 2 registries x 2 channels); a
  patch release that is the newest in its minor but not overall moves only
  `X.Y` (18 lines), and a tag that is neither the newest overall nor the
  newest in its minor moves nothing (a notice is printed instead). A missing
  line means the image list in that job drifted from the build matrix.
  Confirm that `Publish Helm chart to GHCR` also succeeded; if only that job
  failed, use **Re-run failed jobs** to avoid rebuilding the images.
- Protect `v*` tags with a repository ruleset: no updates, no deletions, and
  restrict who may create tags (a tag on an old commit bypasses the rules
  above).

```bash
# Create a GitHub Release (creates tag + release notes + triggers the release workflow)
# gh CLI is pre-installed on GitHub Actions runners and in the devcontainer
gh release create v1.1.0 --generate-notes

# For a hotfix, cut a patch release from the default branch tip. Do not pass
# --target <old commit>: a tag on an older commit runs that commit's workflow.
gh release create v1.1.1 --generate-notes
```

### Changelog

`CHANGELOG.md` is the human-facing record of changes. Sections are numbered
by version without dates; the release date lives in the Git tag / GitHub
Release. The Python version is derived from the tag by setuptools-scm, and
the Helm chart is packaged with the same tag, so a release needs no
`Chart.yaml` version bump. The release commit must add a `## [X.Y.Z]`
CHANGELOG section (validated before images are built). When starting a new
cycle, add a `## [Unreleased]` section at the top.
