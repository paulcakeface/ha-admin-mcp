# Security policy

## Supported versions

This is an early release. Security fixes are applied to the current `0.1.x`
line on the `main` branch.

## Reporting a vulnerability

Use GitHub's **Security → Report a vulnerability** private reporting flow for
this repository.

Do not disclose a vulnerability publicly until a fix is available. Do not put
real tokens, private URLs, automation contents, logs or household information
in a GitHub Issue. If a credential was exposed, revoke or rotate it before
reporting the surrounding problem.

Include:

- affected commit or version
- deployment shape
- reproduction steps using placeholders
- security impact
- suggested mitigation, if known

## Deployment guidance

HA Admin MCP provides privileged automation-administration tools. A compromised
client credential may allow an attacker to create, enable, trigger or delete
AI-managed automations.

Operators should:

- generate a strong random `MCP_CLIENT_TOKEN` of at least 32 bytes
- keep `MCP_CLIENT_TOKEN` separate from `HA_TOKEN`
- protect `.env` with restrictive host permissions
- use HTTPS for access beyond a trusted private host
- keep port 8765 bound to loopback unless a deliberate private-network design
  requires otherwise
- avoid direct public exposure of the raw MCP port
- configure exact Host and Origin allowlists
- preserve the non-root, read-only and dropped-capability container controls
- mount only the dedicated AI automation directory
- never mount `/var/run/docker.sock`
- protect backups and audit logs as sensitive Home Assistant data
- back up Home Assistant configuration before installation
- review an automation before enabling it
- rotate both credentials if either may have entered logs, shell history or
  public source control

A reverse proxy, VPN or tunnel provides a network path. It does not replace the
MCP server's bearer authentication.

## Security boundaries

The project is designed not to read or modify Home Assistant's normal
`automations.yaml`. That boundary depends on deploying the supplied dedicated
mount rather than the complete Home Assistant configuration directory.

The unauthenticated health endpoint contains only process liveness. Detailed
Home Assistant status and file information require authenticated MCP access.

Static bearer authentication is the current mechanism. OAuth and delegated
authorisation are not implemented in this release.
