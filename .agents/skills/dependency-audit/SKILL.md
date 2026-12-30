---
name: dependency-audit
description: Scan a repository for pinned dependency versions, check upstream for updates, classify update impact, and emit a JSONL report. Covers Ansible roles, Python requirements, Galaxy collections, Helm charts, container images, and kustomize remote bases. Handles non-semver versioning (calver, composite tags, digest-pinned, rolling tags) as majorless. Use when asked to audit dependencies, check for updates, or find outdated versions.
user-invocable: true
---

# Dependency Audit

Scan the repository for all pinned dependency versions, check each against its
upstream source for newer releases, classify the update impact, and emit a
JSONL report. This skill is **read-only** — it never edits files, never runs
deploy commands, never commits. Output is advisory only.

## Phase 1: Discover pinned versions

Search these locations, in order:

### 1a. Ansible role defaults

File pattern: `**/roles/*/defaults/main.y*ml`

Look for variables matching these suffixes:

- `_version` — semantic or calver version string (e.g. `crowdsec_version: v1.8.3`)
- `_image_digest` — sha256 digest pin (e.g. `cap_gate_image_digest: "sha256:..."`)
- `_chart_version` — Helm chart version (e.g. `k8s_ingress_traefik_chart_version: "42.0.0"`)
- `_image` — full image reference, may include `@sha256:` digest or `:tag`
- `_repository` — image repository (pair with the adjacent `_version` or `_digest`)

Skip variables that are clearly not version pins: `_enabled`, `_tags`, `_url`,
`_namespace`, `_name`, `_port`, etc. When a `_version` variable has a comment
above it containing a URL, record that URL as possible upstream source hint.

### 1b. Python requirements

File pattern: `**/requirements*.txt`

Parse each line:

- `package==X.Y.Z` — exact pin
- `package>=X.Y` — minimum bound
- `package<X.Y` — maximum bound
- `package` (no specifier) — unpinned, flag as `unpinned: true`

### 1c. Ansible Galaxy collection dependencies

File pattern: `**/galaxy.yml` — the `dependencies:` map
File pattern: `**/requirements.y*ml` — the `collections:` list

Version specs can be: exact (`v2.32.0`), range (`>=9.2.0,<10.0.0`), `*`, or
`type: git` with a `version:` tag.

### 1d. Kustomize remote bases

File pattern: `**/kustomization.y*ml` — look in `resources:` for URLs
containing `/releases/download/<tag>/` or `?ref=<tag>`.

### 1e. Hardcoded versions in task files

File pattern: `**/roles/*/tasks/*.y*ml`

Search for URLs containing version tags:

- `releases/download/vX.Y.Z/`
- `releases/download/<prefix>-vX.Y.Z/`
- `raw.githubusercontent.com/<org>/<repo>/vX.Y.Z/`

Also search for `image:` lines in task files where the tag is a bare literal
(not a `{{ var }}` template). These are harder to track — flag them as
`source: "task-hardcoded"` so the agent knows they need manual attention.

### 1f. Meta dependencies

File pattern: `**/roles/*/meta/main.y*ml` — `min_ansible_version` and
`dependencies:` list.

## Phase 2: Parse and normalize versions

Read `references/version-parsing.md` for the full normalization rules. Summary:

| Format             | Example                     | Handling                                                        |
| ------------------ | --------------------------- | --------------------------------------------------------------- |
| Semver             | `v1.8.3`, `4.20.5`          | Strip `v` prefix, parse MAJOR.MINOR.PATCH (semver.org standard) |
| Semver pre-release | `v4.0.0-rc.1`               | Semver with prerelease tag (semver.org precedence)              |
| CalVer             | `2025.7.29`                 | No distance semantics (calver.org disclaims them); newer → `update` |
| Composite tag      | `4.30.0-nginx-202611190211` | Decompose: base + variant + derived timestamp; compare base only |
| Major-only         | `v7`                        | Cannot determine minor/patch; flag `partial: true`; newer → `update` |
| Variant tag        | `16.3-alpine`               | Strip variant (our heuristic); base keeps semver semantics if plain semver |
| Digest             | `sha256:abc...`             | No version info; flag `digest_pinned: true`                     |
| `latest`           | `latest`                    | Rolling tag; flag `rolling: true`                               |
| Python range       | `>=1.0.0,<2.0.0`            | Parse bounds; check if newer satisfies range                    |

## Phase 3: Check upstream for newer versions

Read `references/upstream-sources.md` for per-ecosystem lookup strategies.
Summary:

| Ecosystem       | Upstream source                      | Method                           |
| --------------- | ------------------------------------ | -------------------------------- |
| GitHub release  | `github.com/<org>/<repo>/releases`   | Fetch latest release tag via web |
| Helm chart      | Chart repo `index.yaml`              | Fetch and parse YAML             |
| PyPI            | `pypi.org/pypi/<pkg>/json`           | Fetch JSON, read `info.version`  |
| Ansible Galaxy  | `galaxy.ansible.com/api/...`         | Fetch collection metadata        |
| Container image | Registry tags API or GitHub releases | Match repo to release source     |
| Docker Hub      | `hub.docker.com/v2/repositories/...` | Fetch tags list                  |
| GHCR            | GitHub releases or packages API      | Usually same repo as releases    |
| Quay.io         | Quay API or GitHub releases          | Usually same repo as releases    |

When a defaults file has a comment with a URL (e.g. `# Available versions
https://github.com/traefik/traefik-helm-chart/releases`), prefer that URL as
the upstream source but validate that it is the correct reference.

For digest-pinned images: look up the repository's latest release tag, then
check if the digest corresponds to an older tag. If the registry supports it,
compare the digest against the current latest tag's digest.

For `latest` tags: flag as `rolling: true` — there is no version to compare.
Suggest pinning to a specific version.

For composite tags: resolve the upstream of the base version component,
which may be a different project than the image repository (e.g. the
owasp/modsecurity-crs tag base is the CRS version, released in
coreruleset/coreruleset). Never compare derived components such as embedded
build timestamps.

Resolve image→repo mappings through the registry first, and maintain it per
the rules in `references/upstream-sources.md` (lookup, resolve unknown
mappings, record confirmed new entries).

## Phase 4: Classify update impact

For each dependency with a newer upstream version available:

| Change                           | Classification     | Action                               |
| -------------------------------- | ------------------ | ------------------------------------ |
| Same major, newer minor/patch    | `patch` or `minor` | Suggest updating                     |
| New major version                | `major`            | Suggest only; verify via Phase 5     |
| Pre-release → stable             | `stabilization`    | Suggest updating                     |
| Stable → newer pre-release       | `prerelease`       | Skip unless asked                    |
| Non-semver scheme, newer version | `update`           | Majorless; assess risk via changelog |
| Digest differs from latest tag   | `digest-stale`     | Suggest re-pinning                   |
| No newer version                 | `current`          | No action                            |
| Cannot determine                 | `unknown`          | Flag for manual review               |

`classification` describes version distance only, not risk. A major bump is
not necessarily breaking, and a patch release can occasionally introduce
breaking changes in projects with loose versioning discipline. Never infer
breaking status from the classification — Phase 5 determines it from
changelog evidence, and it can be `unknown`.

Distance classifications (`patch` / `minor` / `major`) are assigned only
when the version is plain semver. Every other scheme is **majorless**: a
newer version is classified `update` and carries no distance signal.

## Phase 5: Check for breaking changes

Breaking status is determined empirically from upstream release notes, never
inferred from the version bump. For each dependency with a newer upstream
version available (classifications `patch`, `minor`, `major`, `update`,
`stabilization`, `digest-stale`), read `references/breaking-changes.md` and
follow the lookup procedure:

1. Fetch the upstream changelog / releases page
2. Look for sections labeled "Breaking Changes", "Deprecations", "Migration",
   "Upgrade Notes", "Removed"
3. For major updates, also check for a dedicated migration guide
4. Record each finding in the `breaking_changes` field as an object with
   `version`, `description`, and `ref` (URL of the release notes or changelog
   section it came from), so the calling agent can fetch the source when
   validating actual usage

Breaking status is not stored as a separate field — it is derived from
`breaking_changes` and `changelog_url`:

- `breaking_changes` non-empty — the changelog documents breaking changes
  between the current and latest version; each entry carries its `ref` URL
- `breaking_changes` empty and `changelog_url` non-null — the changelog was
  located and reviewed at that URL, and mentions no breaking changes
- `breaking_changes` empty and `changelog_url` null — no changelog could be
  found or reviewed; breaking status is **unknown**. Do not guess in either
  direction: unknown means neither "safe" nor "breaking", only that there is
  not enough information. If a changelog URL was identified but could not be
  fetched or reviewed, leave `changelog_url` null and record the attempted
  URL in `notes`.

## Phase 6: Emit JSONL report

Read `references/jsonl-schema.md` for the full schema. One JSON object per
line, one line per detected dependency. Write to the path specified by the
caller (default: stdout).

Each line must contain at minimum:

- `name`: variable or package name
- `current_version`: normalized version string
- `current_raw`: raw value as found in the file
- `file`: relative path to the file
- `line`: line number
- `ecosystem`: one of `ansible-role`, `python`, `galaxy`, `helm`, `container`, `kustomize`, `task-hardcoded`
- `upstream_url`: URL checked for newer versions (or `null` if no upstream source could be determined)
- `latest_version`: newest upstream version (or `null`)
- `classification`: one of `patch`, `minor`, `major`, `update`, `stabilization`, `prerelease`, `digest-stale`, `current`, `unknown`, `rolling`, `unpinned`, `range-exceeded`
- `breaking_changes`: list of `{version, description, ref}` objects (empty if none found); `ref` is the source URL for the agent to fetch
- `changelog_url`: URL of the changelog that was located and reviewed (or `null` if none)
- `suggestion`: human-readable one-liner

## Non-semver handling rules

Provenance: only plain semver follows an actual standard (semver.org:
ordering and pre-release precedence). CalVer is explicitly not semver —
calver.org states its version numbers carry no compatibility semantics.
Every non-plain-semver scheme below is therefore treated as
**majorless**: a newer version is classified `update`, and risk is assessed
from the changelog only.

- **CalVer** (`YYYY.MM.DD` or `YYYY.MM.PATCH`): no major/minor/patch
  semantics. A newer version is `update`, regardless of year boundaries.
- **Composite tags** (`4.30.0-nginx-202611190211`): a mix of independent
  components — base version, variant, and a derived build timestamp.
  Decompose before comparing: only the base version is comparable, against the base
  component's own upstream (which may differ from the image repository).
  Never compare the derived timestamp — images are rebuilt without
  upstream releases, so a newer timestamp alone is not an update. Flag
  `derived: true`, set `version_scheme: "composite"`, and classify from the
  base comparison (plain semver base → normal distance, otherwise `update`).
- **Digest-pinned**: no version to compare. Look up the repo's latest
  release, then check if the pinned digest matches the latest tag's image
  digest. If the registry API allows, fetch the manifest for the latest tag
  and compare. Classify as `digest-stale` if different, `current` if same.
- **Rolling tags** (`latest`, `stable`, `edge`): flag as `rolling: true`.
  Suggest pinning to a specific version. Do not attempt version comparison.
- **Major-only pins** (`v7`, `16`): flag as `partial: true`. Minor/patch
  updates within the pinned line cannot be detected; a newer upstream
  version is `update` with a note that the pin is major-only.
- **Variant tags** (`16.3-alpine`, `v1.2.3-slim`): strip the variant suffix
  (our heuristic) and compare the base. If the base is plain semver,
  standard semver distance applies; otherwise the result is `update`. A
  newer variant of the same base is not an update.
- **Pre-release tags** (`v4.0.0-rc.1`): plain semver with a pre-release
  component, so semver.org precedence applies. Moving from pre-release to
  stable of the same version is `stabilization`. Moving to a newer
  pre-release is `prerelease`.

## What this skill does NOT do

- Does not edit any files
- Does not run `ansible-playbook` or any deploy command
- Does not create commits
- Does not push to remotes
- Does not install or upgrade anything on remote hosts

The output is a JSONL report. A separate agent or the user decides what to do
with it.
