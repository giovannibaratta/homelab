# Version Parsing Reference

Rules for normalizing version strings found in the repository into a
comparable form.

Provenance: plain semver follows semver.org, a real standard. Every other
scheme below — CalVer, composite tags, variant tags, major-only pins — has
no standard distance semantics. Those schemes are treated as
**majorless**: a newer version is classified `update`, and risk comes from
the changelog only. Detection patterns, stripping, and decomposition rules
below are our heuristics, not upstream standards.

## Semver

Standard `MAJOR.MINOR.PATCH`, optionally with `v` prefix and pre-release /
build metadata. semver.org defines the ordering and pre-release precedence.

```
v1.8.3           → major=1, minor=8,   patch=3,  pre=null,     raw="v1.8.3"
4.20.5           → major=4, minor=20,  patch=5,  pre=null,     raw="4.20.5"
0.83.2           → major=0, minor=83,  patch=2,  pre=null,     raw="0.83.2"
v4.0.0-rc.1      → major=4, minor=0,   patch=0,  pre="rc.1",   raw="v4.0.0-rc.1"
2.19.1           → major=2, minor=19,  patch=1,  pre=null,     raw="2.19.1"
```

Comparison: `(major, minor, patch, pre)` tuple. Pre-release versions sort
before the corresponding stable release. `1.0.0-rc.1 < 1.0.0`.

## CalVer

Calendar versioning: `YYYY.MM.DD` or `YYYY.MM.PATCH` or `YYYY.MM`.

```
2025.7.29        → year=2025, month=7,  day=29
2024.12.1        → year=2024, month=12, day=1
```

Detection heuristic (ours): first component is a 4-digit year (1900–2100
range).

calver.org explicitly states CalVer numbers carry no compatibility
semantics — there is no major/minor/patch concept to map onto. Do NOT treat
the year as a major version. A newer CalVer version is classified `update`
(majorless); risk is assessed from the changelog only.

## Composite / derived tags

A tag assembled from independent components, some of which are derived at
build time rather than assigned upstream. Verified example — the
owasp/modsecurity-crs image format
`<CRS version>-<web server>[-<os>]-<date>` (see the image's Docker Hub page
and the coreruleset/modsecurity-crs-docker repository):

```
4.30.0-nginx-202611190211
  4.30.0        base version (the CRS release — comparable; its upstream
                is coreruleset/coreruleset, not the image repository)
  nginx         variant (web server flavor — not version info)
  202611190211  derived build timestamp, YYYYMMDDHHMM (generated at image
                build time — not version info)
```

Rules:

- Decompose before comparing. Only the base version component is
  comparable, and its upstream may be a different project than the image
  repository.
- Never compare derived components. A newer build timestamp only means the
  image was rebuilt — registry "latest tag" comparisons always show newer
  tags for such images, even with zero upstream changes.
- Flag `derived: true` and set `version_scheme: "composite"`. Classify from
  the base comparison: plain semver base → normal distance classification;
  otherwise `update`.
- Decomposition is our heuristic; when it is unclear which component is
  the base, flag `unknown` rather than guessing.

## Variant tags

A version with a variant suffix indicating a different build flavor.

```
16.3-alpine       → base="16.3",   variant="alpine"
v1.2.3-slim       → base="1.2.3",  variant="slim"
v1.2.3-alpine3.18 → base="1.2.3",  variant="alpine3.18"
```

Strip the variant for comparison (our heuristic). If the base is plain
semver, the standard semver distance rules apply to the base. A different
variant of the same base version is not an update. If the base is not plain
semver, the result is `update`.

## Major-only pins

```
v7                → major=7, minor=null, patch=null  (partial: true)
16                → major=16, minor=null, patch=null (partial: true)
```

Minor/patch updates within the pinned line cannot be detected. Flag
`partial: true`. A newer upstream version is classified `update` with a
note that the pin is major-only; do not guess a distance.

## Digest-pinned

```
sha256:be50c89aecf070d43e13a0315c5a1cca4bbb0cb2dc7700dd92b40151ecca718e
quay.io/opstree/redis@sha256:c8c416029d230f98cd155898b634fc34306c2d3907d4a085e253234a1ba93a7f
```

No version information. Flag `digest_pinned: true`. To check for updates:

1. Identify the repository from the image name
2. Find the latest release tag from the upstream source
3. Fetch the manifest for that tag from the registry
4. Compare the digest

If the digests differ, classify as `digest-stale`. If they match, `current`.
(A factual comparison, not a versioning convention.)

## Rolling tags

```
latest
stable
edge
main
master
```

No version information. Flag `rolling: true`. Suggest pinning to a specific
version. Do not attempt comparison.

## Python version specifiers

```
package==1.3.0          → exact pin, compare directly
package>=1.0.0          → minimum bound; check if newer versions exist
package>=1.0.0,<2.0.0   → range; check if newer versions satisfy the range
package<6               → maximum bound only
package                  → unpinned; flag unpinned: true
```

For range specifiers, the update is only relevant if a newer version exists
that still satisfies the range. If a newer version exists outside the range,
flag it as `range-exceeded` — the pin may need widening.

## Ansible Galaxy version specs

```
">=9.2.0,<10.0.0"       → range
"v2.32.0"               → exact tag (git type)
"*"                     → any version (unpinned)
```

Same handling as Python specifiers.

## Pre-release handling

Pre-release ordering follows semver.org precedence.

When the current version is a pre-release (e.g. `v4.0.0-rc.1`):

- If upstream has the stable release of the same version → `stabilization`
- If upstream has a newer pre-release → `prerelease`
- If upstream has a newer stable → classify by semver diff

When the current version is stable:

- Ignore upstream pre-releases unless no stable exists
- If only pre-releases are newer → `prerelease` (skip by default)
