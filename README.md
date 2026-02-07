## MCP Client (Python)

This repo contains a minimal MCP client (`client.py`) and two local MCP servers you can run to verify the client end-to-end:
- `demo_server.py` (echo/add)
- `weather.py` (Open-Meteo)

### Setup

1. Create `.env` with your Anthropic key:

```bash
echo "ANTHROPIC_API_KEY=your-api-key-goes-here" > .env
```

2. Install dependencies:

```bash
uv sync
```

### Run the demo server with the client

```bash
uv run client.py demo_server.py
```

### Run the weather server with the client (offline mode)

If you do not have Anthropic credits, use `--offline` and call the tool directly:

```bash
uv run client.py weather.py --offline
```

Example query:

```
get_weather location=London units=metric
```

### Web UI (Claude-like)

Start the web app:

```bash
uv run uvicorn web_app:app --reload
```

Open `http://127.0.0.1:8000` in your browser.

Use the absolute path to your server script (e.g. `weather.py`) and click **Connect**.

### Git Automation Server (PRs + Fixes)

This MCP server exposes git automation tools (create branch, apply patch, run commands, commit, push, open PR).

Start it:

```bash
uv run git_automation_server.py
```

Example offline usage with the MCP client:

```bash
uv run client.py git_automation_server.py --offline
```

Then run:

```
repo_status {"repo_path": "/Users/ashutoshkumarsingh/MCP Clieny/demo-app"}
```

### Web UI + Git Automation

1. Export your GitHub token:

```bash
export GITHUB_TOKEN="your_token_here"
```

2. Start the web app:

```bash
uv run python -m uvicorn web_app:app --reload --port 8001
```

3. In the web UI:
   - Connect to `git_automation_server.py`
   - Fill the automation form
   - Click **Auto PR**

If offline mode is enabled, auto-fix is skipped and checks must pass.

### Notes

- Do not use placeholder paths like `path/to/server.py`. The file must exist.
- If you connect to your own server, pass the absolute path, e.g.:

```bash
uv run client.py /Users/ashutoshkumarsingh/your/server.py
```
