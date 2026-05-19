"""
Tap Payments documentation MCP server.

Distributes only URLs/slugs (no third-party content). The server fetches
Tap's live documentation on demand and caches it in memory.

Two transports are supported:

  * stdio (default)         — local install, point your MCP client's
                              `command` at `python -m tap_docs_mcp`.
  * streamable-http         — hosted deployments (Smithery, etc.).
                              Enable with `TAP_DOCS_MCP_TRANSPORT=http`
                              or `--transport http` on the command line.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .fetcher import TapFetcher, Page
from .slugs import SLUGS

# ---------------------------------------------------------------------------

mcp = FastMCP("tap-docs")
fetcher = TapFetcher()

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}")


def _tokenize(s: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(s)]


def _score_against(page: Page, terms: list[str]) -> tuple[float, list[int]]:
    """Cheap BM25-ish score."""
    if not terms:
        return 0.0, []
    score = 0.0
    positions: list[int] = []
    haystack = page.markdown.lower() if page.markdown else ""
    title_tokens = set(_tokenize(page.title or page.slug))
    path_tokens = set(_tokenize(f"{page.section}/{page.slug}"))

    for term in terms:
        if term in title_tokens:
            score += 5.0
        if term in path_tokens:
            score += 3.0
        if haystack:
            n = haystack.count(term)
            if n:
                score += 1.0 + 0.3 * min(n, 20)
                idx = haystack.find(term)
                if idx != -1:
                    positions.append(idx)

    if haystack and all(haystack.count(t) > 0 for t in terms):
        score += 2.0
    return score, positions


def _snippet(text: str, positions: list[int], radius: int = 160) -> str:
    if not text:
        return ""
    if not positions:
        return re.sub(r"\s+", " ", text[:240]).strip()
    pos = min(positions)
    start = max(0, pos - radius)
    end = min(len(text), pos + radius)
    snip = text[start:end].strip()
    if start > 0:
        snip = "..." + snip
    if end < len(text):
        snip = snip + "..."
    return re.sub(r"\s+", " ", snip)


# --- tools ------------------------------------------------------------------

@mcp.tool(
    annotations=ToolAnnotations(
        title="Search Tap Payments docs",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
async def search_docs(
    query: Annotated[
        str,
        Field(
            description=(
                "Natural-language or keyword query to search across all Tap "
                "Payments documentation pages. Examples: 'create a charge', "
                "'apple pay web sdk', 'test card numbers', 'webhook signature', "
                "'recurring payments mada'."
            ),
            min_length=1,
        ),
    ],
    limit: Annotated[
        int,
        Field(
            description="Maximum number of ranked results to return.",
            ge=1,
            le=25,
            default=10,
        ),
    ] = 10,
    section: Annotated[
        Optional[str],
        Field(
            description=(
                "Optional section filter. Use 'reference' for API endpoint "
                "pages, 'docs' for guides, or 'update/docs' for SDK update "
                "notes. Omit for all sections."
            ),
            default=None,
        ),
    ] = None,
) -> str:
    """
    Search the live Tap Payments developer documentation and return ranked
    snippets. Lazily fetches and caches pages on first call.
    """
    if not query.strip():
        return "Empty query."
    limit = max(1, min(int(limit), 25))
    terms = _tokenize(query)

    universe = [s for s in SLUGS if (not section or s[0] == section)]

    # Fast pre-rank using title/slug only (no I/O) to choose what to fetch.
    pre: list[tuple[float, str, str]] = []
    for sec, slug in universe:
        synthetic = Page(section=sec, slug=slug, url="", title=slug.replace("-", " "))
        s, _ = _score_against(synthetic, terms)
        pre.append((s, sec, slug))
    pre.sort(key=lambda t: t[0], reverse=True)

    # Fetch all candidates with any title-match plus a head of the universe
    # so we still answer queries whose words never appear in titles.
    to_fetch_set: set[tuple[str, str]] = set()
    for s, sec, slug in pre:
        if s > 0:
            to_fetch_set.add((sec, slug))
    head = [(sec, slug) for _, sec, slug in pre[: max(40, limit * 4)]]
    to_fetch_set.update(head)

    await asyncio.gather(
        *(fetcher.get(sec, slug) for sec, slug in to_fetch_set),
        return_exceptions=True,
    )

    # Score everything we have cached (after fetch)
    scored: list[tuple[float, list[int], Page]] = []
    for sec, slug in universe:
        page = fetcher.cached(sec, slug)
        if page is None or page.error or not page.markdown:
            continue
        s, positions = _score_against(page, terms)
        if s > 0:
            scored.append((s, positions, page))
    scored.sort(key=lambda t: t[0], reverse=True)
    top = scored[:limit]

    if not top:
        return f"No matches for: {query}"

    out = [f"Found {len(top)} result(s) for: {query}", ""]
    for rank, (score, positions, p) in enumerate(top, 1):
        out.append(f"### {rank}. {p.title}")
        out.append(f"- path: `{p.rel_path}`")
        out.append(f"- source: {p.url}")
        out.append(f"- score: {score:.1f}")
        out.append("")
        out.append(_snippet(p.markdown, positions))
        out.append("")
    return "\n".join(out)


@mcp.tool(
    annotations=ToolAnnotations(
        title="Get Tap Payments doc page",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
async def get_doc(
    path: Annotated[
        str,
        Field(
            description=(
                "Path to a Tap Payments documentation page. Accepts any of: "
                "'reference/tokens.md', 'reference/tokens', 'docs/get-started', "
                "or a full URL like 'https://developers.tap.company/reference/tokens'."
            ),
            min_length=1,
        ),
    ],
) -> str:
    """
    Return the full markdown content of a Tap documentation page, with a
    title header and the original source URL.
    """
    section, slug = _resolve(path)
    if not section:
        return f"Unknown doc path: {path!r}"
    page = await fetcher.get(section, slug)
    if page.error:
        return f"Failed to fetch {page.url}: {page.error}"
    header = f"# {page.title}\n\n_Source: {page.url}_\n\n"
    return header + (page.markdown or "(empty page)")


@mcp.tool(
    annotations=ToolAnnotations(
        title="List Tap Payments doc pages",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
async def list_docs(
    section: Annotated[
        Optional[str],
        Field(
            description=(
                "Optional section filter: 'reference', 'docs', or 'update/docs'. "
                "Omit to list every page."
            ),
            default=None,
        ),
    ] = None,
) -> str:
    """List every Tap Payments documentation page, optionally restricted to a section."""
    items = [s for s in SLUGS if (not section or s[0] == section)]
    if not items:
        return "No documents."
    out = [f"{len(items)} document(s):", ""]
    for sec, slug in sorted(items):
        out.append(f"- `{sec}/{slug}.md` — https://developers.tap.company/{sec}/{slug}")
    return "\n".join(out)


@mcp.tool(
    annotations=ToolAnnotations(
        title="List Tap Payments doc sections",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def list_sections() -> str:
    """List top-level Tap Payments documentation sections with page counts."""
    counts: dict[str, int] = {}
    for sec, _ in SLUGS:
        counts[sec] = counts.get(sec, 0) + 1
    out = ["Sections:", ""]
    for sec, n in sorted(counts.items()):
        out.append(f"- `{sec}` ({n} pages)")
    return "\n".join(out)


# --- helpers ----------------------------------------------------------------

def _resolve(path: str) -> tuple[Optional[str], Optional[str]]:
    """
    Map a user-supplied path to (section, slug).
    Accepts:
        reference/tokens.md
        reference/tokens
        docs/get-started
        https://developers.tap.company/reference/tokens
    """
    s = path.strip()
    if s.startswith("http"):
        m = re.match(r"https?://developers\.tap\.company/(.+?)/?$", s)
        if not m:
            return None, None
        s = m.group(1)
    s = s.removesuffix(".md")
    # Two-segment paths win first: "update/docs/checkout-sdk-ios"
    for sec, slug in SLUGS:
        if s == f"{sec}/{slug}":
            return sec, slug
    # Allow callers to pass just the slug if it's unambiguous
    matches = [pair for pair in SLUGS if pair[1] == s]
    if len(matches) == 1:
        return matches[0]
    return None, None


# --- entrypoint -------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Tap Payments docs MCP server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "http", "streamable-http", "sse"),
        default=os.environ.get("TAP_DOCS_MCP_TRANSPORT", "stdio"),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8000")),
        help="Port for HTTP transports.",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("HOST", "0.0.0.0"),
        help="Bind host for HTTP transports.",
    )
    args = parser.parse_args()

    transport = args.transport
    if transport == "http":
        transport = "streamable-http"

    if transport in ("streamable-http", "sse"):
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        # FastMCP defaults to allowing only localhost (DNS-rebinding guard).
        # Hosted deployments sit behind a reverse proxy whose Host header is
        # the public domain, so relax the allowlist when running over HTTP.
        try:
            from mcp.server.transport_security import TransportSecuritySettings
            mcp.settings.transport_security = TransportSecuritySettings(
                enable_dns_rebinding_protection=False,
                allowed_hosts=["*"],
                allowed_origins=["*"],
            )
        except Exception:
            # Older FastMCP versions don't have this knob; ignore.
            pass
        mcp.run(transport=transport)
    else:
        mcp.run()  # stdio


if __name__ == "__main__":
    main()
