# tap-docs-mcp

An [MCP](https://modelcontextprotocol.io) server that lets LLMs (Cursor,
Claude Desktop, Continue, etc.) search and read the
[Tap Payments developer documentation](https://developers.tap.company)
in real time.

The server distributes **no third-party content** — only the list of doc
slugs is bundled. Pages are fetched live from `developers.tap.company`
the first time they're queried and cached in memory.

## Tools

| Tool | Description |
|------|-------------|
| `search_docs(query, limit=10, section?)` | Keyword search across the corpus; returns ranked snippets. |
| `get_doc(path)` | Full markdown for a page (e.g. `reference/tokens.md`). |
| `list_docs(section?)` | All pages (optionally filtered by section). |
| `list_sections()` | Section names with page counts. |

## Hosted (zero install)

Add this to your MCP client config — Cursor / Claude Desktop / Continue:

```json
{
  "mcpServers": {
    "tap-docs": {
      "url": "https://server.smithery.ai/@MohammedAfifi0/mcp-tap-docs/mcp"
    }
  }
}
```

(Exact URL is shown on the Smithery deployment page once connected.)

## Local install (pipx / uv)

```bash
pipx install tap-docs-mcp
# or:
uv tool install tap-docs-mcp
```

Then point your MCP client at it:

```json
{
  "mcpServers": {
    "tap-docs": {
      "command": "tap-docs-mcp"
    }
  }
}
```

## Run from source

```bash
git clone https://github.com/MohammedAfifi0/mcp-tap-docs
cd mcp-tap-docs
pip install -e .

# stdio (for local MCP clients):
tap-docs-mcp

# HTTP (for hosted deployments):
tap-docs-mcp --transport http --port 8000
```

## Docker

```bash
docker build -t tap-docs-mcp .
docker run -p 8000:8000 tap-docs-mcp
# server is now reachable at http://localhost:8000/mcp
```

## Why on-demand?

The corpus is Tap Payments' content, so the server fetches pages live
instead of redistributing them. The fetcher uses ReadMe's own SSR JSON
blob (`<script id="ssr-props">`), which means no headless browser is
required — the container stays small and cold-starts in <2 s.

A small in-memory cache (per process) means subsequent calls for the
same page are instant.

## License

MIT — see `LICENSE`. Tap Payments' documentation content remains property
of Tap Payments.
