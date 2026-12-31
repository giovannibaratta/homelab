# Cilium Firewall — Blocked and Known Flows

Enforcement enabled 2026-12-29. All entries below are in **scream test**
status: no allow rules exist, traffic will be DROPPED. Monitor for breakage
and add allow rules if something important stops working.

Last updated: 2026-12-29

| Source | Destination | Port | Status | Last change |
|--------|-------------|------|--------|-------------|
| coder pods | All external (CloudFront, GitHub, home ISP, STUN, TEST-NET-3, SSDP) | various | scream test | 2026-12-29 |
| coder pods | cilium_host IPs | 1900, 5351/UDP | scream test | 2026-12-29 |
| trek pods | GitHub, Wikimedia, Hetzner, cloud VPS, Cloudflare | 443/TCP | scream test | 2026-12-29 |
| bookorbit pods | GitHub | 443/TCP | scream test | 2026-12-29 |
| grafana pods | Google | 443/TCP | scream test | 2026-12-29 |
| traefik (k8s) pods | GitHub, AWS | 443/TCP | scream test | 2026-12-29 |
| netbird exit/jump | 169.254.169.254 (cloud metadata) | 80/TCP | scream test | 2026-12-29 |
| netbird exit/jump | cilium_host IPs | 1900/UDP | scream test | 2026-12-29 |
| netbird exit/jump | cilium_host IPs | 5351/UDP | scream test | 2026-12-29 |
