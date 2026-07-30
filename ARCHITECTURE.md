# Architecture

HA Admin MCP is a self-hosted companion to Home Assistant. It has no shared
backend and no dependency on any project-operated infrastructure.

```text
                       user's AI client
                              |
              +---------------+---------------+
              |                               |
              v                               v
 Home Assistant official MCP            HA Admin MCP
 entities / state / control             automation administration
              |                               |
              v                               v
       user's Home Assistant <------ Home Assistant API
                                              |
                                              v
                              isolated ai_automations.yaml
                                      |               |
                                      v               v
                                  backups        JSONL audit
```

## Components

### MCP transport

The server uses the current Python MCP SDK's Streamable HTTP transport at
`/mcp`. The default host publication is `127.0.0.1:8765`; users may place their
own private network, reverse proxy or secure tunnel in front of it.

Every MCP protocol request requires the independent `MCP_CLIENT_TOKEN`.
Transport security validates Host and Origin headers using explicit
environment-configured allowlists. Responses are marked `no-store`.

The unauthenticated `/healthz` route returns only `{"status":"ok"}` for
container health checking. Detailed status is available through the
authenticated `ha_health` tool.

### Home Assistant client

HA Admin MCP uses `HA_TOKEN` only for its outbound Home Assistant REST and
WebSocket requests. This credential is separate from the incoming MCP client
credential.

The official Home Assistant MCP server remains independent. Users can configure
both MCP servers in one AI client.

### Isolated automation storage

Only the dedicated AI automation directory is mounted read/write at `/ha-ai`.
The container does not need access to:

- Home Assistant's normal `automations.yaml`
- `.storage`
- `secrets.yaml`
- the Home Assistant database
- the Docker socket
- the rest of the Home Assistant configuration

Home Assistant loads the separate file through a labelled automation include.

## Mutation transaction

```text
request
  |
  v
parse and structural validation
  |
  v
in-process async lock + filesystem lock
  |
  v
backup current bytes and metadata
  |
  v
write + fsync temporary file
  |
  v
atomic rename over live AI file
  |
  v
Home Assistant full configuration validation
  |
  +-- failure --> restore exact old bytes --> validate/reload restoration
  |
  +-- success --> reload automations --> wait for healthy Home Assistant
```

Rollback first backs up the current state, then follows the same validation and
reload gates.

Deletion performs best-effort cleanup of the exact deleted automation entity
through Home Assistant's entity-registry WebSocket command. This happens only
after the validated file transaction succeeds and cannot invalidate that
transaction.

## Trust boundaries

- The AI client is trusted only after its bearer token is verified.
- The MCP bearer token and Home Assistant bearer token are not interchangeable.
- Candidates are untrusted input and must pass structural and Home Assistant
  validation.
- Normal Home Assistant UI automations are outside the service's filesystem
  boundary.
- Backups and audit logs are persistent but contain sensitive automation
  configuration and should inherit restrictive host permissions.
- A reverse proxy or tunnel supplies transport encryption; it does not replace
  MCP-layer authentication.

## Container boundary

The supplied Compose configuration:

- runs as UID/GID 10001
- uses a read-only root filesystem
- mounts a small `noexec`, `nosuid`, `nodev` temporary filesystem
- drops all Linux capabilities
- enables `no-new-privileges`
- does not run privileged
- does not mount the Docker socket
- publishes to loopback by default

Users should preserve these controls when adapting the deployment.

## Future authentication

The static bearer verifier is a small replaceable module. A future release may
add standards-compliant OAuth for clients that require discovery and delegated
authorisation. OAuth is not implemented in this release.
