"""Smoke test: live fetch a couple of Tap pages and verify content lands."""

import asyncio
import sys

from tap_docs_mcp.fetcher import TapFetcher


async def main() -> int:
    f = TapFetcher()
    try:
        for sec, slug in (
            ("reference", "tokens"),
            ("reference", "testing-cards"),
            ("docs", "get-started"),
        ):
            page = await f.get(sec, slug)
            head = (page.markdown or "")[:120].replace("\n", " ")
            print(
                f"[{sec}/{slug}]  title={page.title!r}  "
                f"md_len={len(page.markdown)}  error={page.error}"
            )
            print(f"  excerpt: {page.excerpt!r}")
            print(f"  head:    {head!r}")
            print()
            if page.error or len(page.markdown) < 200:
                return 1
    finally:
        await f.aclose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
