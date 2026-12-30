# JSONL Report Schema

One JSON object per line. One line per detected dependency. Lines are
independent — consumers should parse each line separately.

## Required fields

| Field | Type | Description |
|---|---|---|
| `name` | string | Variable or package name (e.g. `crowdsec_version`, `ansible`) |
| `current_version` | string\|null | Normalized version (e.g. `1.8.3`); `null` for digest/rolling; for composite tags, the base component only |
| `current_raw` | string | Raw value as found in the file (e.g. `v1.8.3`, `sha256:abc...`) |
| `file` | string | Repo-relative path (e.g. `ansible/collections/.../defaults/main.yaml`) |
| `line` | integer | Line number (1-indexed) |
| `ecosystem` | string | See ecosystem values below |
| `classification` | string | See classification values below |
| `suggestion` | string | Human-readable one-liner |

## Optional fields

| Field | Type | Description |
|---|---|---|
| `ansible_role` | string | Ansible role name (if applicable) |
| `upstream_url` | string\|null | URL checked for newer versions; `null` if no upstream source could be determined; for composite tags, the base component's upstream |
| `latest_version` | string\|null | Newest upstream version found |
| `latest_raw` | string\|null | Raw upstream tag (e.g. `v1.9.0`) |
| `breaking_changes` | object[] | List of `{"version": string, "description": string, "ref": string\|null}` objects; `ref` is the URL of the source release notes so the agent can fetch it when validating usage |
| `breaking_relevance` | string\|null | Agent-assessed impact on this repo's actual usage: `affected`, `not-affected`, or `unknown`; `null` when not assessed or no breaking changes documented |
| `changelog_url` | string\|null | URL of the changelog/release notes that was located and reviewed; `null` if none could be found or reviewed (record attempted-but-unfetchable URLs in `notes`) |
| `digest_pinned` | boolean | True if pinned by sha256 digest |
| `derived` | boolean | True if part of the pin is derived at build/packaging time (e.g. an embedded build timestamp) rather than assigned upstream; derived components are never compared |
| `rolling` | boolean | True if using a rolling tag (latest, stable, etc.) |
| `unpinned` | boolean | True if no version constraint at all |
| `partial` | boolean | True if only major version is pinned (e.g. `v7`) |
| `variant` | string\|null | Variant suffix (e.g. `alpine`, `slim`, `nginx`) |
| `prerelease` | boolean | True if current version is a pre-release |
| `version_scheme` | string | `semver`, `calver`, `composite`, `digest`, `rolling`, `major-only`, `range` |
| `repo_url` | string\|null | Upstream repository URL |
| `notes` | string\|null | Additional context or caveats |

## Ecosystem values

| Value | Meaning |
|---|---|
| `ansible-role` | Version variable in a role's `defaults/main.yaml` |
| `python` | Python package in `requirements*.txt` |
| `galaxy` | Ansible Galaxy collection dependency |
| `helm` | Helm chart version |
| `container` | Container image tag or digest |
| `kustomize` | Kustomize remote base URL |
| `task-hardcoded` | Hardcoded version in a task file URL |
| `meta` | Role meta dependency (e.g. `min_ansible_version`) |

## Classification values

| Value | Meaning | Suggested action |
|---|---|---|
| `patch` | Same major.minor, newer patch (plain semver only) | Suggest updating; verify via changelog |
| `minor` | Same major, newer minor (plain semver only) | Review changelog, suggest updating |
| `major` | New major version (plain semver only) | Suggest only; verify breaking status via changelog |
| `update` | Newer version in a non-semver scheme (calver, major-only, composite base without semver); no distance semantics | Majorless; assess risk via changelog |
| `stabilization` | Pre-release → same version stable | Suggest updating |
| `prerelease` | Newer pre-release available | Skip unless requested |
| `digest-stale` | Pinned digest differs from latest tag | Suggest re-pinning |
| `current` | Already at latest version | No action |
| `unknown` | Cannot determine update status | Manual review needed |
| `rolling` | Using a rolling tag (latest, etc.) | Suggest pinning |
| `unpinned` | No version constraint | Suggest pinning |
| `range-exceeded` | Newer version outside allowed range | Suggest widening range |

## Example lines

```jsonl
{"name":"crowdsec_version","current_version":"1.8.3","current_raw":"v1.8.3","file":"ansible/collections/ansible_collections/homelab/system/roles/crowdsec/defaults/main.yaml","line":3,"ecosystem":"ansible-role","ansible_role":"crowdsec","upstream_url":"https://github.com/crowdsecurity/crowdsec/releases","latest_version":"1.9.0","latest_raw":"v1.9.0","classification":"minor","breaking_changes":[],"changelog_url":"https://github.com/crowdsecurity/crowdsec/releases/tag/v1.9.0","version_scheme":"semver","repo_url":"https://github.com/crowdsecurity/crowdsec","suggestion":"crowdsec v1.8.3 → v1.9.0 (minor). No breaking changes found in changelog."}
{"name":"cap_gate_image_digest","current_version":null,"current_raw":"sha256:be50c89aecf070d43e13a0315c5a1cca4bbb0cb2dc7700dd92b40151ecca718e","file":"ansible/collections/ansible_collections/homelab/system/roles/cap/defaults/main.yaml","line":24,"ecosystem":"container","ansible_role":"cap","upstream_url":"https://github.com/tiagozip/cap/releases","latest_version":null,"classification":"digest-stale","digest_pinned":true,"version_scheme":"digest","repo_url":"https://github.com/tiagozip/cap","suggestion":"cap-gate image pinned by digest. Latest release tag is newer — verify and re-pin. Breaking status unknown: no changelog reviewed."}
{"name":"ingress_socket_proxy_version","current_version":null,"current_raw":"latest","file":"ansible/collections/ansible_collections/homelab/system/roles/ingress/defaults/main.yaml","line":62,"ecosystem":"ansible-role","ansible_role":"ingress","classification":"rolling","rolling":true,"version_scheme":"rolling","suggestion":"socket-proxy uses :latest tag. Pin to a specific version for reproducibility."}
{"name":"ingress_waf_version","current_version":"4.30.0","current_raw":"4.30.0-nginx-202611190211","file":"ansible/collections/ansible_collections/homelab/system/roles/ingress/defaults/main.yaml","line":29,"ecosystem":"ansible-role","ansible_role":"ingress","upstream_url":"https://github.com/coreruleset/coreruleset/releases","latest_version":"4.30.0","latest_raw":"v4.30.0","classification":"current","version_scheme":"composite","variant":"nginx","derived":true,"breaking_changes":[],"changelog_url":"https://github.com/coreruleset/coreruleset/releases","notes":"Composite tag (CRS version + web server + derived build timestamp). Base 4.30.0 compared against coreruleset releases; timestamp 202611190211 is derived at image build time and never compared — registry tags advance on rebuilds without upstream releases.","suggestion":"CRS base 4.30.0 is current. Derived build timestamp ignored; re-pin when the image is rebuilt if a fresh build is wanted."}
{"name":"remote_control_olivetin_version","current_version":"2025.7.29","current_raw":"2025.7.29","file":"ansible/collections/ansible_collections/homelab/system/roles/remote_control/defaults/main.yaml","line":2,"ecosystem":"ansible-role","ansible_role":"remote_control","upstream_url":"https://github.com/OliveTin/OliveTin/releases","latest_version":"2025.11.1","latest_raw":"2025.11.1","classification":"update","version_scheme":"calver","breaking_changes":[],"changelog_url":"https://github.com/OliveTin/OliveTin/releases","suggestion":"olivetin 2025.7.29 → 2025.11.1 (calver, majorless — no distance signal). No breaking changes found in changelog."}
{"name":"ansible","current_version":"12.3.0","current_raw":"ansible==12.3.0","file":"ansible/requirements.txt","line":6,"ecosystem":"python","upstream_url":"https://pypi.org/pypi/ansible/json","latest_version":"12.4.0","latest_raw":"12.4.0","classification":"minor","version_scheme":"semver","breaking_changes":[],"changelog_url":"https://github.com/ansible/ansible/releases","suggestion":"ansible 12.3.0 → 12.4.0 (minor). No breaking changes found in changelog."}
{"name":"k8s_redis_cluster_version","current_version":"7","current_raw":"v7","file":"ansible/collections/ansible_collections/homelab/system/roles/k8s_redis/defaults/main.yaml","line":6,"ecosystem":"ansible-role","ansible_role":"k8s_redis","classification":"unknown","partial":true,"version_scheme":"major-only","suggestion":"redis cluster version pinned to major only (v7). Cannot detect minor/patch updates. Consider pinning to full version."}
{"name":"k8s_ingress_traefik_version","current_version":"3.7.19","current_raw":"v3.7.19","file":"ansible/collections/ansible_collections/homelab/system/roles/k8s_ingress/defaults/main.yaml","line":5,"ecosystem":"ansible-role","ansible_role":"k8s_ingress","upstream_url":"https://github.com/traefik/traefik/releases","latest_version":"3.8.0","latest_raw":"v3.8.0","classification":"minor","breaking_changes":[{"version":"v3.8.0","description":"Removed deprecated flag --exampleflag (illustrative entry)","ref":"https://github.com/traefik/traefik/releases/tag/v3.8.0"}],"breaking_relevance":"unknown","changelog_url":"https://github.com/traefik/traefik/releases/tag/v3.8.0","version_scheme":"semver","repo_url":"https://github.com/traefik/traefik","suggestion":"traefik v3.7.19 → v3.8.0 (minor). 1 breaking change documented; fetch ref and assess usage before updating."}
```
