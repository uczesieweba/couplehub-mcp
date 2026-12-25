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

## Shared keep-awake tab

Leave one tab open at https://couplehub-mcp.onrender.com/keep-awake for
Teddy and CoupleHubMemory. Close old tabs first. Each service gets a fresh
random interval of 12–14 minutes between starts. Automatic and manual checks
pause from midnight until 6 am Australia/Melbourne, including daylight saving.
Use Pause to stop both services until you select Resume. Browser suspension
and device sleep can delay the next request. Missed checks are never replayed.

The tab checks only the two public health endpoints without credentials.
It does not check OAuth or database availability. A visible HTTP 429 delays
that service at least until its next scheduled check and honours a longer
Retry-After. Browser storage on this origin shares check times and pause state
across tabs. The dashboard works in a single tab even if storage is blocked.

Open **Response details** for the request time, duration, expected value,
HTTP status, selected headers and the first 65,536 characters of the body.
If the browser blocks a response, the report shows the browser error instead.
Failed checks expand automatically. The most recent failure stays in the
report after recovery until the tab is reloaded or closed. **Copy details**
copies the report without another request. The tab keeps response data in
memory only. Review any unexpected content before sharing it.

Both services share Render's 750 free instance hours. Keeping both awake
for 18 hours every day would use about 1,116 hours in a 31-day month.
[Check actual usage in Render](https://dashboard.render.com/billing#included-usage).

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
