---
name: ansible-role-writer
description: Rules for creating or modifying Ansible roles
---

# Ansible Role Writer

Rules for writing or changing roles in `ansible/collections/ansible_collections/homelab/`. When a rule and an existing role conflict, follow the rule and fix the role.

## Secrets and credentials

- Never give a secret variable a default in `defaults/main.yaml` — not `""`, not a placeholder. Leave it undefined; the value is injected at runtime by Ansible. Validate the presence of the value in the role: when the feature is enabled, `assert` the variable `is defined` and non-empty, with `no_log: true`.

- Roles must not reference the secret bundle or its internals (`secret_bundle`, `__secrets_bundle_dict`). The main playbook unpacks secrets into plain variables before roles run (`homelab.utils.render_variables`); roles only consume and validate those plain variables, e.g. `assert` that `foo is defined and foo is string and foo | trim | length > 0`.

- In Kubernetes, passwords and keys go in `Secret` resources, never in ConfigMaps or rendered manifests committed with values unless unavoidable.

## Deploy / undeploy lifecycle

- The role entrypoint (`tasks/main.yml`) always executes. Compute a summary fact at the top (`__<service>_any_enabled`), then import `deploy_<service>.yaml` and `undeploy_<service>.yaml` sequentially.
- Deploy files contain only install/start tasks, each block gated `when: deploy_<component> | bool`.
- Undeploy files contain only stop/remove tasks, gated `when: not (deploy_<component> | default(false) | bool)`. Undeploy must preserve evidence (logs, databases, credentials); never cascade-delete data PVCs.

## Kubernetes resources

- K8s access has two patterns. Roles imported in a `hosts: kube_control_plane` play (`install_kubernetes.yaml`): k8s tasks just use `run_once: true`. Roles imported in a per-host play (`setup_homelab.yaml`, `hosts: all`): wrap the k8s tasks in a block with `run_once: true` and `environment: K8S_AUTH_KUBECONFIG: /etc/kubernetes/admin.conf`.
- Very simple deployments: raw manifests via `kubernetes.core.k8s` with `definition: "{{ lookup('template', '...') | from_yaml_all }}"`.
- Medium-complex deployments, or when an upstream chart exists: prefer Helm via `kubernetes.core.helm` / `kubernetes.core.helm_repository` (as in `k8s_redis`, `k8s_registry_auth`). Import `homelab.utils.helm_cli` first to guarantee the helm CLI is installed (it also provides helm-diff, used by `k8s_ingress`).
- Persistence is delegated to the CNPG cluster provisioner: never define a `postgresql.cnpg.io/Cluster` in a role template. Add clusters to the `k8s_db_clusters` list in `install_kubernetes.yaml` (role `homelab.system.k8s_db`); the importing playbook passes the resulting service DNS name to the app role as a plain variable (e.g. `k8s_trek_db_host`), which the role validates as defined and non-empty — never default it in the role.
- shared/replicated file systems use the Piraeus/Linstor CSI classes — `piraeus-rwo-replicated` is the default for app PVCs, `piraeus-rwx-shared` for ReadWriteMany, `piraeus-rwo-async` for async replication.

## Role isolation

- Role files (defaults, tasks, templates, handlers) must not reference other roles, playbooks, or external provisioning in comments, task names, or fail messages. Document only what the role's own variables do. Values produced elsewhere (service DNS names, OIDC client credentials) arrive as plain variables passed in by the importing playbook; validate them as defined and non-empty, never default them in the role.

## Working rules

- Validate changes with `ansible-playbook -i inventory/home.yaml <playbook> --syntax-check`; for role task files, a temp playbook that `import_tasks` the role's `tasks/main.yaml` (static imports are parsed by `--syntax-check`). Delete the temp file afterwards.

## Pipes

- Always pipe booleans through `| bool` (e.g. `deploy_foo | default(false) | bool`) so the string `"false"` cannot evaluate truthy.
