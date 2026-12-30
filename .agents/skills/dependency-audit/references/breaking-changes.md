# Breaking Changes Detection

How to evaluate whether an update introduces breaking changes.

## Principle

The version-distance classification (`patch`, `minor`, `major`) never
determines breaking status by itself. A major bump is not necessarily
breaking — many projects bump majors for reasons that do not affect every
consumer — and projects with loose versioning discipline can introduce
breaking changes in minor or even patch releases. Breaking status is always
established from changelog evidence, and can be `unknown`.

## Procedure

For each dependency with a newer upstream version available (any of `patch`,
`minor`, `major`, `update`, `stabilization`, `digest-stale`):

### 1. Locate the changelog

Try these sources in order:

1. GitHub releases page: `https://github.com/<org>/<repo>/releases`
2. `CHANGELOG.md` in the repo root
3. `docs/` directory for upgrade/migration guides
4. Project website or documentation site
5. Web search: "<project> <version> breaking changes" or "<project> <version> migration guide"

### 2. Scan relevant release notes

For each version between current and latest (inclusive of latest, exclusive of
current), read the release notes and look for these section headers:

- "Breaking Changes"
- "Breaking"
- "Deprecations"
- "Deprecated"
- "Removed"
- "Migration"
- "Upgrade Notes"
- "Upgrading"
- "Backward Incompatible"
- "API Changes"

Also watch for these keywords in the release body:

- "no longer supports"
- "removed support for"
- "requires manual"
- "must be updated"
- "incompatible"
- "breaking"
- "migration required"
- "action required"

### 3. Major version specific checks

For `major` updates, additionally:

1. Look for a dedicated migration guide (often at `/docs/migration` or similar)
2. Check if configuration file formats changed
3. Check if CLI flags or API endpoints were renamed/removed
4. Check if default values changed
5. Check if dependencies on other services changed (e.g. minimum Kubernetes version)

These extra checks raise the depth of review for major updates; they do not
presume that a major update is breaking.

### 4. Record findings

Each breaking change finding is an object in the `breaking_changes` array:

- `version`: the release that introduces the change (e.g. `"v5.0.0"`)
- `description`: what changed (e.g. `"Removed support for Docker < 20.10"`)
- `ref`: URL of the release notes, changelog section, or migration guide the
  finding came from (`null` if only the general `changelog_url` is known).
  The calling agent fetches this when validating the change against actual
  usage, so capture it while scanning the release notes in step 2.

Example:

```json
[
  {
    "version": "v5.0.0",
    "description": "Removed support for Docker < 20.10",
    "ref": "https://github.com/org/repo/releases/tag/v5.0.0"
  },
  {
    "version": "v5.0.0",
    "description": "Config file moved from /etc/foo.conf to /etc/foo/foo.yaml",
    "ref": "https://github.com/org/repo/releases/tag/v5.0.0"
  },
  {
    "version": "v4.1.0",
    "description": "Deprecated --old-flag, removed in v5.0.0",
    "ref": "https://github.com/org/repo/releases/tag/v4.1.0"
  }
]
```

Breaking status is not stored as a separate field — consumers derive it
from `breaking_changes` and `changelog_url`:

- `breaking_changes` non-empty — breaking changes were found; each entry
  carries its `ref` URL
- `breaking_changes` empty and `changelog_url` non-null — the changelog was
  located and reviewed at that URL, and no breaking changes are mentioned
- `breaking_changes` empty and `changelog_url` null — no changelog could be
  found or reviewed; breaking status is **unknown**. **Do not guess** —
  unknown means neither "safe" nor "breaking", only that there is not
  enough information. If a changelog URL was identified but could not be
  fetched or reviewed, leave `changelog_url` null and record the attempted
  URL in `notes`.

## Infrastructure-specific evaluation

This section is guidance for the calling agent, not a wiring specification.
If the agent has direct access to the servers/hosts where the software runs
— through whatever mechanism its environment provides (SSH, an automation
or inventory tool, a cluster API, or similar) — it should use that access,
strictly read-only, to validate each documented breaking change against
actual usage and record a verdict per breaking change:

- `affected` — the deployment uses the affected feature, or relies on a
  default that changed; the breaking change applies and needs migration
  work before updating
- `not-affected` — positive evidence the feature is not used: the flag,
  endpoint, or feature appears nowhere in repo configuration and, where
  checked, in rendered/running config
- `unknown` — usage could not be established either way; do not guess

Checks to perform:

1. **Currently running version**: what version is actually deployed on the
   hosts? (May differ from the repo pin if manual updates were done.)
2. **Configuration usage**: search the repo's configuration for the
   affected flag, path, or feature first (in an Ansible repo: role
   `defaults/`, `tasks/`, `templates/`, inventory group_vars, playbooks;
   adapt to the repo's own layout). Note the asymmetry: for a removed flag
   or endpoint, absence everywhere means `not-affected`; for a changed
   default value, absence of an explicit setting means `affected`. When
   repo search is inconclusive and host access is available, inspect
   rendered/running config on the hosts (read-only).
3. **Dependent services**: does anything else in the deployment depend on
   this service's API or behavior that would break?

If the agent has no host access, host-dependent checks degrade to `unknown`
and the report should say so. Repo-only evidence can still support
`affected` (the feature is configured in the repo) and sometimes
`not-affected` (the feature is absent from all repo configuration).

