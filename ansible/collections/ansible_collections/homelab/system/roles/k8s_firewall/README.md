# k8s_firewall

Central home for cluster-wide Cilium network policies. Ships the
discovery default-deny used to map real pod flows before any enforcement,
plus the always-on infrastructure allow rules every pod relies on.

## Always-on allow rules

Three CiliumClusterwideNetworkPolicies, applied unconditionally on every
run (no enable flag — these are permanent infrastructure, not optional
components):

| Policy | Rule | Covers |
|--------|------|--------|
| `dns-egress` | all pods → entity `host`, port 53 UDP+TCP | Pod → node-local DNS cache (VIP 169.254.25.10 is a host-level address) |
| `host-ingress` | entity `host` → all pods, all ports | Same-node: kubelet probes, host reverse proxy forwarding (NAT via cilium_host), node-local DNS → coredns :53, cilium health :4240, same-node apiserver → webhooks :9443 |
| `remote-node-ingress` | entity `remote-node` → all pods, ports 53/8000/9443 only | Cross-node: node-local DNS → coredns :53, host reverse proxy → k8s ingress traefik :8000, apiserver → webhooks :9443 |

Pod-to-pod traffic is deliberately **not** allowed by these rules — it is
governed by per-application policies. ICMP health pings are not
policy-evaluated by Cilium and need no rule.

These are allow rules: they have no effect while `discovery-deny-all` is
applied (explicit deny overrides allow) or while `policyAuditMode` is
enabled (nothing is enforced).

## Discovery window (no enforcement)

Prerequisites, applied by re-running Kubespray with this inventory — the
values live in `inventory/group_vars/k8s_cluster/k8s-net-cilium.yml` under
`cilium_extra_values`, which Kubespray's cilium role renders into the helm
release:

- `hubble.enabled: true` — flow observability (identities, verdicts).
- `policyAuditMode: true` — agent-wide: would-be drops are allowed and
  logged as Hubble `AUDIT` verdicts. Nothing enforces while this is on.

Apply with your usual Kubespray run, e.g.:

    ansible-playbook --become -i inventory/home.yaml \
      ~/.ansible/collections/ansible_collections/kubernetes_sigs/kubespray/playbooks/cluster.yml

Do not edit the `cilium-config` ConfigMap directly: Kubespray renders it
and manual edits drift on the next run. A quick `kubectl edit cm cilium-config`
+ `rollout restart ds/cilium` works for a temporary window, but keep
group_vars as the source of truth.

Per-policy audit mode does not exist in Cilium (cilium/cilium#40621) — audit
mode is agent-wide, so it suspends enforcement of every policy, including
`traefik-ingress-isolation`.

### Enable the discovery deny-all

Set `k8s_firewall_discovery_deny_all: true` (role default is `false`, override
in inventory or with `-e`) and run:

    ansible-playbook -i inventory/home.yaml install_kubernetes.yaml --tags k8s-firewall

The role applies `discovery-deny-all` — a CiliumClusterwideNetworkPolicy
selecting all pod endpoints with explicit ingress/egress deny from/to entity
`all`.

### Verify

    export KUBECONFIG=/etc/kubernetes/admin.conf
    kubectl -n kube-system exec ds/cilium -- cilium status     # expect "Hubble: Enabled"
    kubectl -n kube-system get cm cilium-config -o yaml | grep -E 'enable-hubble|policy-audit-mode'
    kubectl get ccnp                                           # discovery-deny-all present
    kubectl -n kube-system exec ds/cilium -- hubble observe --verdict AUDIT --last 20

### Capture the flow matrix

Stream would-be drops to a file for the observation window — at least 72h,
ideally a full week so backup schedules and weekly jobs appear:

    kubectl -n kube-system exec ds/cilium -- hubble observe --verdict AUDIT -o jsonpb -f > /tmp/audit-flows.jsonl

Flows to expect and later allow: kubelet probes (entity `host`), DNS to
coredns, apiserver to webhooks (entity `kube-apiserver`), monitoring scrapes
(namespace `monitoring` — Prometheus also polls `/.cap/check` on the ingress),
CNPG operator to DB pods, intra-namespace replication, the host Traefik to
k8s ingress path, cap gate events, VPN clients.

Spot-check individual flows without waiting for traffic:

    kubectl -n kube-system exec ds/cilium -- cilium policy trace \
      --src-k8s-pod trek/<pod> --dst-k8s-pod cnpg-clusters/trek-db-1 --dport 5432/TCP

### Rollback

Set `k8s_firewall_discovery_deny_all: false` and re-run the tag (removes the
policy), and/or set `policyAuditMode: false` in `k8s-net-cilium.yml` and
re-run Kubespray (restores enforcement of existing policies such as
`traefik-ingress-isolation`).

### Before enabling enforcement

- Delete `discovery-deny-all` first: its explicit deny rules override allows,
  so leaving it in place would block the per-namespace allows.
- Turn `policyAuditMode` off — it is agent-wide and suspends enforcement of
  every policy, including ones already rolled out.
- Roll out default-deny + allows one namespace at a time; namespaces without
  policies stay open, so each step is independently reversible.
