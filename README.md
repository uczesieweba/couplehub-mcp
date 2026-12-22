# CoupleHub MCP Server

## Deploy to Render

1. Push this repo to GitHub
2. Go to render.com → New → Web Service
3. Connect your GitHub repo
4. Render auto-detects render.yaml and deploys
5. Your MCP server will be at: https://couplehub-mcp.onrender.com/sse

## Health checks

Use `https://couplehub-mcp.onrender.com/health` for uptime monitoring and Render's
health check path (`/health`). Both GET and HEAD return HTTP 200 immediately,
without opening an MCP session or calling the CoupleHub API. GET returns `OK`.
This checks that the server is responding; it does not check database availability.

After deploying, switch any existing uptime monitor from `/sse` to `/health`.
Keep ChatGPT and Claude connections on `/sse` as before.

## Optional browser keep-awake page

Open `https://couplehub-mcp.onrender.com/keep-awake` to send a `/health`
request immediately and every 15 minutes while the page is running between
08:00 and 20:00 Australia/Melbourne (DST aware). Automatic and manual probes
are disabled overnight, resuming after 08:00 if the page is still open and not
manually paused. Pause or close it when finished. It does not use credentials or probe the MCP connections. Browser
suspension, device sleep and the 15-minute idle threshold can still cause delays;
this does not fix OAuth or downstream API errors. Both free services in a workspace
share the free instance-hour allowance, so avoid running both continuously.

## Connect to ChatGPT

In ChatGPT settings → Connectors (or Tools) → Add MCP server:
- URL: https://couplehub-mcp.onrender.com/sse

## Connect to Claude Desktop

Install mcp-proxy, then add to claude_desktop_config.json:
```json
{
  "mcpServers": {
    "couplehub": {
      "command": "mcp-proxy",
      "args": ["https://couplehub-mcp.onrender.com/sse"]
    }
  }
}
```

## Available Tools

| Tool | What it does |
|------|-------------|
| get_recipes | List all recipes, filter by name or side dish |
| get_recipe | Full recipe with ingredients and instructions |
| create_recipe | Add a new recipe |
| rate_recipe | Rate a recipe 1-5 |
| get_meal_plan | Get week plan with entries and events |
| create_meal_plan | Create a new week shell |
| upsert_meal_entries | Set the week's meals |
| get_calendar_events | List calendar events by date range |
| create_calendar_event | Add a calendar event |
| delete_calendar_event | Delete a calendar event |
| get_grocery_list | Get grocery list for a meal plan |
| generate_grocery_list | Auto-generate grocery list from meal plan |
| get_ingredients | Search ingredients by name or category |
