# Optional remote and private access

HA Admin MCP does not require remote access. Its secure default is:

```text
http://127.0.0.1:8765/mcp
```

Every remote deployment belongs to and is operated by its user. The project
does not provide a central endpoint.

## Preferred patterns

In increasing order of exposure:

1. Local host only.
2. SSH local forwarding.
3. Tailscale or another private VPN.
4. Trusted LAN/private DNS.
5. HTTPS reverse proxy or secure tunnel.

Do not expose raw TCP port 8765 directly to the public internet.

## Private LAN

Bind to a specific trusted LAN address where possible:

```dotenv
MCP_PUBLISH_HOST=192.0.2.10
MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*,home-server.local:*,192.0.2.10:*
MCP_ISSUER_URL=http://home-server.local:8765
```

`192.0.2.10` is a documentation-only address. Use the host's real private
address and apply host firewall rules. Plain HTTP is suitable only on a network
whose trust model permits it.

## HTTPS reverse proxy

For a user-operated endpoint such as:

```text
https://ha-admin.example.com/mcp
```

configure:

```dotenv
MCP_ISSUER_URL=https://ha-admin.example.com
MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*,ha-admin.example.com
MCP_ALLOWED_ORIGINS=http://127.0.0.1:*,http://localhost:*,https://ha-admin.example.com
```

The proxy must:

- terminate valid HTTPS
- forward to `http://127.0.0.1:8765`
- preserve the original Host header
- preserve `Authorization`, `Accept`, `Content-Type` and MCP headers
- allow GET and POST at `/mcp`
- support long-lived streaming responses
- disable caching and response buffering
- use suitable read and idle timeouts

Restrict the public route to `/mcp` when practical so `/healthz` remains local.

## Cloudflare Tunnel example

Cloudflare Tunnel is one optional transport. A typical user-managed ingress
rule is conceptually:

```yaml
ingress:
  - hostname: ha-admin.example.com
    path: ^/mcp$
    service: http://127.0.0.1:8765
  - service: http_status:404
```

Preserve existing ingress rules and their final fallback. Remotely managed
tunnels should be changed through that user's Cloudflare dashboard or API;
locally managed tunnels should use their supported configuration workflow.

Do not enable an interactive Cloudflare Access flow unless the intended MCP
client supports it. The MCP bearer token remains the application's primary
authentication.

## Other tunnels

Other HTTPS tunnels can work if they preserve Streamable HTTP semantics and do
not cache or buffer the MCP route. Evaluate each provider's authentication,
privacy and streaming behaviour before use.

## Verification

Test through the actual remote hostname:

- unauthenticated `/mcp` returns 401
- an invalid bearer token returns 401
- the correct token completes MCP initialisation
- `tools/list` works
- an authenticated GET can establish its event stream
- the certificate validates
- the origin port remains private

Never put the bearer token directly into shared shell history or diagnostic
output.
