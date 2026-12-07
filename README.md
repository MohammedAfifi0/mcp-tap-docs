# tap-docs-mcp

An [MCP](https://modelcontextprotocol.io) server that lets LLMs (Cursor,
Claude Desktop, Continue, etc.) search and read the
[Tap Payments developer documentation](https://developers.tap.company)
in real time.

The server distributes no third-party content. Only the list of doc
slugs is bundled. Pages are fetched live from `developers.tap.company`
the first time they're queried and cached in memory.

## Tools

| Tool | Description |
|------|-------------|
| `search_docs(query, limit=10, section?)` | Keyword search across the corpus; returns ranked snippets. |
| `get_doc(path)` | Full markdown for a page (e.g. `reference/tokens.md`). |
| `list_docs(section?)` | All pages (optionally filtered by section). |
| `list_sections()` | Section names with page counts. |

## Example

Ask your client "How do I save a card with Tap?". It can call
`search_docs("save card")`, then `get_doc` on the best match, and answer
from the live page.

## Install (pipx / uv)

```bash
pipx install git+https://github.com/MohammedAfifi0/mcp-tap-docs
# or:
uv tool install git+https://github.com/MohammedAfifi0/mcp-tap-docs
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

The repo also includes a `smithery.yaml` for hosting it on
[Smithery](https://smithery.ai).

## Why on-demand?

The corpus is Tap Payments' content, so the server fetches pages live
instead of redistributing them. The fetcher uses ReadMe's own SSR JSON
blob (`<script id="ssr-props">`), so no headless browser is needed.
The container stays small and cold-starts in under 2 seconds.

A small in-memory cache (per process) means subsequent calls for the
same page are instant.

## License

MIT. See `LICENSE`. Tap Payments' documentation content remains property
of Tap Payments.
