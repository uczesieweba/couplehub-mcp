# CoupleHub MCP development
- GitHub main is the source of truth. Review the latest server.py before changes; preserve existing API contracts and authentication.
- Render runs the existing service couplehub-mcp. Do not create a replacement or change its public /sse connector URL, environment variables, credentials, database or transport without explicit approval.
- Keep /health (GET/HEAD) cheap: HTTP 200 OK, no upstream call and no MCP session. It verifies process liveness, not Hostido or database readiness. Never monitor uptime by opening /sse.
- Use the Validate CoupleHub MCP workflow; deploy only after its checks pass, and verify the live Render service and a read-only CoupleHub API call before declaring a deployment healthy.
- render.yaml defines branch, build and start commands, healthCheckPath and CI-gated auto deploy. Existing non-Blueprint dashboard settings must be synchronized separately; never create a duplicate service.
- Do not log tokens or modify Teddy. Website deployments belong in couplehub-dev.

- Memory tools are only registered on the OAuth-protected /mcp endpoint, never on the existing unauthenticated /sse. The protected endpoint includes the legacy tools for convenience. Require Auth0 scopes openid and memory:access, exact approved redirect URLs, stable domain-separated signing and encryption keys, and encrypted OAuth state on Hostido. Do not expose the server-to-server memory key. Missing or invalid auth config disables memory without disabling the existing legacy service.
