# Home Assistant MCP Integration

This document describes connecting a Home Assistant instance to Turnstone via the
`ha_mcp_tools` MCP server, for operators on the shared fleet.

## Overview

Home Assistant (HA) exposes an MCP server through the `ha_mcp_tools` custom
component (HA-MCP — Manage Home Assistant with AI; v9.5.0 as of 2026-12-18). The component
runs an in-process **FastMCP** server that lets an AI agent control HA — querying
states, firing services, editing config, reading logs. Turnstone connects to this
server as an MCP tool provider.

**HA server:** 10.27.119.100, HA Core 2026.12.2 (login: `homeassistant-mcp`; no
SSH — accessible via MCP and a file share at `/mnt/ha-config`, local copy at
`/home/ai-user/ha-config-backup` on the container host).

## What the component does

The `ha_mcp_tools` entry (stored in `/mnt/ha-config/.storage/core.config_entries`
under domain `ha_mcp_tools`) runs an in-process HTTP MCP server:

- **Bind:** `0.0.0.0:9584` (default; configurable via the component config flow's
  `server_port` option)
- **Endpoint:** `http://10.27.119.100:9584/<secret_path>` — the secret path is the
  MCP session path. It is per-entry and stored in the `secret_path` field of the
  `ha_mcp_tools` entry on the HA host. **Treat the value as a secret; do not put it
  in version control or shared memory.**

The server authenticates each request against an issued token (the entry has
`webhook_auth = "ha_auth"`). For a trusted LAN setup, plain URL access to the
secret path works without OAuth.

## Turnstone wiring

MCP servers are configured in `config.toml` (see
[architecture](architecture.md#configuration-sources)). The file lives at
`/opt/docker-compose/turnstone/workspace/turnstone-config/config.toml` on the
container host and is mounted into node containers at `/workspace`.

Add the server under `[mcp.servers.<name>]` (the name must be unique and must not
contain `__`):

```toml
[mcp.servers.ha]
url = "http://10.27.119.100:9584/<secret_path>"
type = "streamable-http"
```

A URL-only entry is treated as Streamable HTTP, so `type` is optional; include it
for clarity. Existing entries in the file use the same shape (see the
`[mcp.servers.loki-rag]` entry).

## Reload

Turnstone reads MCP config at process start. After editing `config.toml`,
restart the node processes to pick up the new server, or use the console
`POST /v1/api/admin/mcp-servers/reload` endpoint (see
[api-reference](api-reference.md#mcp-servers)) which triggers a cluster-wide
`reconcile_sync()` so nodes add/remove/reconnect without restart.

## Verifying the connection

- A plain HTTP `GET` to the endpoint returning **405 Method Not Allowed is
  healthy** — the streamable-http endpoint expects POST with MCP protocol
  frames. A **404** means the listener is down: verify the HA `ha_mcp_tools`
  integration is enabled and running.
- End-to-end check: POST an MCP `initialize` frame to the endpoint, then
  `tools/call` with `ha_get_overview`. Verified 2026-12-18: the server
  responded with HA Core 2026.12.2 status and `ha-mcp` v9.5.0, and accepts
  stateless tool calls (no session ID required).
- After connecting, the MCP tools appear in the agent's tool list with the naming
  `mcp__<server-name>__<tool>` (e.g. `mcp__ha__ha_get_overview`, when the entry
  is named `ha`). Use the console MCP tab / tool search to discover them.

## Caveats

- **No SSH to HA.** The host is reachable only via the MCP connection and the
  file share. Management actions that require shell access (e.g. restarting the
  integration) must go through the MCP tools or the HA UI.
- **OAuth mode exists.** The component supports `ha_auth` and `oauth_user` modes.
  For LAN/trusted use, plain URL is sufficient; for remote or per-user access,
  configure OAuth (see [mcp-oauth.md](mcp-oauth.md)). The component's config
  entry also carries a separate `mcp_server` entry ("All LLM APIs").
- **Secret rotation.** If the `secret_path` or the entry is regenerated, update the
  Turnstone config URL to match.
