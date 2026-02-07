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

### Notes

- Do not use placeholder paths like `path/to/server.py`. The file must exist.
- If you connect to your own server, pass the absolute path, e.g.:

```bash
uv run client.py /Users/ashutoshkumarsingh/your/server.py
```
