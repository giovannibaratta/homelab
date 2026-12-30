# Upstream Sources Reference

How to check each ecosystem for newer versions.

## GitHub Releases

Most common source. The repo URL is usually discoverable from:

- A comment in the code base around the defined version
- The image repository name (e.g. `ghcr.io/zitadel/zitadel` → `github.com/zitadel/zitadel`)
- The URL in a task file (e.g. `releases/download/v2.10.7/`)

**Method**: Fetch `https://github.com/<org>/<repo>/releases/latest` and parse
the tag from the redirect URL, or fetch the releases page and find the newest
tag. Alternatively use the API: `https://api.github.com/repos/<org>/<repo>/releases/latest`.

**Mapping registry**: image→repo mappings live in `registry.json` in this skill directory.
The calling agent reads it before
resolving any image repository and maintains it over time (rules below).

Registry format (JSON):

```json
{
  "version": 1,
  "mappings": {
    "ghcr.io/zitadel/zitadel": { "repo": "zitadel/zitadel" },
    "ghcr.io/tiagozip/cap-gate": {
      "repo": "tiagozip/cap",
      "tag_prefix": "gate@",
      "notes": "Cap Gate component of the Cap monorepo; releases tagged gate@*"
    }
  }
}
```

- Keys are image repositories as written in the repo's configuration. A key
  ending in `/*` matches any image under that prefix (e.g. `netbirdio/*`).
- `repo` (required): the GitHub `org/repo` that publishes the releases.
- `tag_prefix` (optional): for monorepos that tag components separately
  (e.g. `gate@`); when set, only tags starting with the prefix count as
  versions of this component.
- `notes` (optional): caveats — fork vs upstream, namespace differences,
  composite-tag bases.

Lookup and maintenance rules:

1. Look up the image repository in the registry first: exact match, then
   `/*` prefix match.
2. If not found, resolve the mapping using the discovery methods above
   (codebase comments, image name, task-file URLs) plus the image's registry
   page, the project's docs site, or a web search for "<image name> github".
3. If resolved with confidence, record the new entry in the registry so
   future audits find it automatically. Whether the agent may write the
   registry is wiring, not guidance — like host access, the calling agent
   decides and enforces write permissions. If writes are not permitted,
   include the proposed entry in the report instead. Never add unconfirmed
   mappings to the registry.
4. If the mapping cannot be confirmed, do not guess: record `upstream_url`
   as `null`, classify as `unknown`, and note what was tried in `notes`.

## Helm Charts

Chart versions are independent of the application versions they package.

**Method**: Fetch the chart repository's `index.yaml` and find the newest
version entry. Common Helm repos:

| Chart | Repo URL |
|---|---|
| `traefik` | `https://traefik.github.io/charts/index.yaml` |
| `kube-prometheus-stack` | `https://prometheus-community.github.io/helm-charts/index.yaml` |
| `redis-operator` | Check the operator's docs |
| `piraeus-operator` | Check the operator's docs |

The `index.yaml` is a YAML file with an `entries:` map. Each entry has a list
of versions with `version` and `appVersion` fields.

## PyPI

**Method**: Fetch `https://pypi.org/pypi/<package>/json` and read
`info.version` for the latest stable, or iterate `releases:` keys for all
versions.

## Ansible Galaxy

**Method**: Fetch `https://galaxy.ansible.com/api/v3/plugin/ansible/content/published/collections/index/<namespace>/<name>/versions/`
for collection versions.

For Git-based collection deps (e.g. kubespray), check the Git repo's tags
directly.

## Container Registries

### Docker Hub

**Method**: Fetch `https://hub.docker.com/v2/repositories/<org>/<repo>/tags?page_size=100`
and parse the `results:` list. Each tag has a `name`, `last_updated`, and
`digest` field.

### GHCR (GitHub Container Registry)

Usually tracks GitHub releases. Check the GitHub repo's releases first. For
digest comparison, the GitHub Packages API or the registry token flow can be
used, but this is complex — prefer checking GitHub releases and noting the
digest for manual verification.

### Quay.io

**Method**: Fetch `https://quay.io/api/v1/repository/<org>/<repo>/tag/` and
parse the `tags:` list.

### LSCR (LinuxServer.io)

Tracks the upstream app version. Check the LinuxServer GitHub repo or the
image's GitHub repo for version tags.

## Generic fallback

When no specific API is known:

1. Search the web for "<package name> latest version" or "<package name> releases"
2. Find the canonical changelog or releases page
3. Parse the newest version from the page

Always record the `upstream_url` that was actually checked so the report is
auditable.
