# MCP client configuration

HA Admin MCP uses Streamable HTTP at `/mcp` and requires:

```text
Authorization: Bearer <MCP_CLIENT_TOKEN>
```

Keep this credential separate from the Home Assistant token used by the server.

## Codex

Current Codex supports a Streamable HTTP URL and an environment variable
containing the bearer token:

```bash
export HA_ADMIN_MCP_TOKEN='your-mcp-client-token'
codex mcp add ha-admin-mcp \
  --url http://127.0.0.1:8765/mcp \
  --bearer-token-env-var HA_ADMIN_MCP_TOKEN
codex mcp list
```

Equivalent `~/.codex/config.toml`:

```toml
[mcp_servers.ha-admin-mcp]
url = "http://127.0.0.1:8765/mcp"
bearer_token_env_var = "HA_ADMIN_MCP_TOKEN"
```

For a user-operated remote deployment:

```toml
[mcp_servers.ha-admin-mcp]
url = "https://ha-admin.example.com/mcp"
bearer_token_env_var = "HA_ADMIN_MCP_TOKEN"
```

Codex reads the named environment variable when it starts. A protected launcher
or operating-system secret manager can populate it without storing the value in
`config.toml`.

## Generic client

Client configuration formats vary. The equivalent conceptual configuration is:

```json
{
  "mcpServers": {
    "ha-admin-mcp": {
      "url": "https://ha-admin.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ${HA_ADMIN_MCP_TOKEN}"
      }
    }
  }
}
```

Confirm that the client expands environment variables; some clients treat the
example string literally.

## Using both Home Assistant MCP servers

The two endpoints may be configured side by side:

```text
AI client
|
+-- Home Assistant official MCP
|      +-- discover entities
|      +-- read state and context
|      +-- normal control
|
+-- HA Admin MCP
       +-- preview and manage AI automations
       +-- validate configuration
       +-- back up and roll back
```

Use Home Assistant's own documentation to configure its official MCP server.
Do not point other users at somebody else's Home Assistant or HA Admin MCP
instance.

## Connection diagnostics

If initialisation fails:

1. Check `http://127.0.0.1:8765/healthz` locally.
2. Confirm the client sends the dedicated MCP bearer token.
3. Check `MCP_ALLOWED_HOSTS` for HTTP 421 responses.
4. Check `MCP_ALLOWED_ORIGINS` for HTTP 403 responses.
5. Confirm a reverse proxy preserves GET, POST, `Authorization`, `Accept`,
   `Content-Type` and MCP protocol headers.
6. Disable proxy caching and buffering for `/mcp`.

An authenticated GET can remain open as an event stream. This is normal
Streamable HTTP behaviour.
