# Weather Forecast MCP Server + Agent

## Overview

This project builds a weather-forecast MCP (Model Context Protocol) server and wires it
to a Databricks agent so the agent can answer natural-language weather questions using
real, live data instead of guessing. It follows the same architectural pattern as the
Day 3 reference repo (`databricks-lakebase-app-day-3`, which used Alpaca Markets
paper-trading as its example) — an MCP server exposing tools, a broker module isolating
all HTTP/parsing logic, and an agent that calls the server as an external tool.

## Architecture

```
User question
     |
     v
Agent (Databricks App, agent_server/)
     | calls tools over MCP (streamable-HTTP)
     v
mcp-weather-server (Databricks App, mcp_server/)
     | weather_mcp_server.py — thin @mcp.tool wrappers
     v
weather_broker.py — all HTTP calls + response parsing
     |
     v
Open-Meteo API (geocoding + forecast, no API key)
```

Two separate Databricks Apps are deployed:
- **`mcp-weather-server`** — the MCP tool server itself.
- **`agent-weather`** — the exported Agent Bricks agent (built in AI Playground, then
  exported to a standalone Databricks App via "Export to Databricks Apps").

The `mcp-` prefix on the MCP server's app name is required — Databricks' Custom MCP
Server tool picker in Playground / Agent Bricks only discovers apps whose names start
with `mcp-`.

## Weather API + Auth

**Open-Meteo** (`open-meteo.com`) — chosen because it requires no signup and no API key,
so there's nothing to store as a Databricks secret. Two endpoints are used:
- Geocoding endpoint — resolves a free-text location (e.g. "Chicago, IL") to
  latitude/longitude.
- Forecast endpoint — returns current conditions and multi-day forecast data
  (temperature, humidity, wind, precipitation probability) for those coordinates.

Since no key is required, `weather_broker.py` has no secret-fetching logic — all requests
go straight to the public Open-Meteo endpoints.

## MCP Tools

All three tools live in `mcp_server/weather_mcp_server.py` and are thin wrappers around
`mcp_server/weather_broker.py`, which owns all `requests` calls and response parsing —
no raw HTTP logic sits inside the `@mcp.tool` functions themselves.

### `get_current_weather(location: str)`
Returns current conditions for a location: resolved location name, temperature (°C),
humidity (%), wind speed (km/h), and a plain-text conditions description.

### `get_forecast(location: str, days: int)`
Returns a multi-day forecast: resolved location, and per-day temperature high/low,
precipitation probability, and conditions, for the requested number of days ahead.

### `predict_umbrella_needed(location: str, days_ahead: int)`
The judgment-call tool. Pulls the forecast for the target day and applies a simple
threshold: **umbrella recommended if precipitation probability > 40%.** Returns the
resolved location, target date, precipitation probability, a boolean recommendation,
and a `reasoning` string explaining the threshold applied — so the tool shows its work
rather than just echoing raw numbers.

### Error handling

`weather_broker.py` raises a `WeatherError` on any failure (unresolvable location, API
timeout/outage, malformed response). Tool functions catch this and return a clean error
message rather than letting a stack trace propagate to the agent — so a bad location
results in a sensible "I couldn't resolve that location" rather than a crash.

## Agent System Prompt

The agent (configured in AI Playground, then exported) uses the following guardrails:

- Always call a tool to get real weather data before answering — never state a
  temperature, forecast, or precipitation chance from memory or assumption.
- Use `get_current_weather` for "what's the weather now" style questions,
  `get_forecast` for multi-day outlook questions, and `predict_umbrella_needed` for
  yes/no recommendation questions (umbrella, rain, jacket, etc.).
- If a location can't be resolved or a tool call fails, say so plainly and ask the user
  to clarify or try a different location, rather than guessing or fabricating a result.
- Keep answers grounded strictly in the tool's returned JSON — don't add unstated
  qualifiers, dates, or numbers that didn't come back from the tool call.

## Setup / How to Run

1. **Deploy the MCP server**
   - Push `mcp_server/` (`weather_broker.py`, `weather_mcp_server.py`, `app.yaml`,
     `requirements.txt`) to a Databricks Workspace folder.
   - Deploy it as a Databricks Custom App named starting with `mcp-` (e.g.
     `mcp-weather-server`) — this naming is required for later tool discovery.
   - Confirm it's running: visiting `<app-url>/mcp` in a browser should return a
     JSON-RPC response (a "Client must accept text/event-stream" message is expected and
     confirms the server is alive — a raw browser GET isn't a valid MCP client request).

2. **Test tools in AI Playground**
   - Open Playground, pick a tools-capable model.
   - Tools → Add tool → Custom MCP Server → select the deployed `mcp-` app.
   - Ask a few weather questions and confirm each tool is actually being called (not
     hallucinated) and returns real Open-Meteo data.
   - Add the system prompt above once tool calls are confirmed working.

3. **Export the agent as its own Databricks App**
   - Get code → Export to Databricks Apps.
   - Name the app (e.g. `agent-weather`), set an MLflow experiment for trace storage.
   - Note: the exported scaffold's `pyproject.toml` (under `agent_server/` /
     `agent-openai-agents-sdk/`) may resolve `mcp` to a v2.x release that's incompatible
     with the generated agent code (`ImportError: cannot import name
     'GetSessionIdCallback' from 'mcp.client.streamable_http'`). Fix by explicitly
     pinning `mcp>=1.10.0,<2.0.0` in `pyproject.toml`'s `dependencies` list, then
     redeploy.
   - After deploying, allow a minute or two for the frontend build (`npm build`) to
     finish before hitting the app URL — early requests during that window return
     `503 Service Unavailable`, which resolves once the build completes.

4. **Verify end-to-end**
   - Open the deployed agent app's URL and ask a real weather question — confirm it
     calls the MCP tools and returns a grounded, correct answer.

## Demonstrated Q&A

Three natural-language questions tested against the agent (screenshots in
`screenshots/`):

1. **"What's the current weather in Chicago?"** → called `get_current_weather`,
   returned real temperature/humidity/wind/conditions for Chicago, IL.
2. **"Will it rain in Austin tomorrow?"** → called `predict_umbrella_needed`, returned
   0% precipitation probability, correctly recommending no umbrella with reasoning.
3. **"Should I bring an umbrella in Chicago this weekend?"** → called
   `predict_umbrella_needed`, returned 34% precipitation probability (below the 40%
   threshold), correctly recommending no umbrella with reasoning.

All three show the agent calling the correct tool for the question type and grounding
its final answer entirely in the tool's returned data.

## Known Limitations / Future Improvements

- **Location resolution is geocoding-only**: relies entirely on Open-Meteo's geocoding
  endpoint; ambiguous city names (e.g. "Springfield" without a state) may resolve to an
  unexpected location rather than prompting the user to disambiguate.
- **Single umbrella threshold**: `predict_umbrella_needed` uses a fixed 40%
  precipitation-probability cutoff; a stretch improvement would let the threshold vary
  by season or be user-configurable.
- **No severe weather alerts**: stretch goals (alerts, historical lookups, multi-city
  comparison) were not implemented in this pass.
- **No dashboard**: the optional `dashboard/` app showing recent agent queries was not
  built.
- **Exported agent scaffold dependency bug**: the `mcp` version pin fix documented above
  is a workaround for a bug in Databricks' own Playground-to-App export generator, not
  something introduced by this project's own code — worth re-checking on future exports
  in case Databricks fixes the generator's default pin.
