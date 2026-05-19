"""End-to-end test: spawn the server over stdio and call its tools."""

import asyncio
import os
import sys
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tap_docs_mcp"],
        env={
            **os.environ,
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
        },
    )
    async with AsyncExitStack() as stack:
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()

        tools = await session.list_tools()
        print("Tools:", [t.name for t in tools.tools])
        print()

        print("--- list_sections ---")
        r = await session.call_tool("list_sections", {})
        print(r.content[0].text)
        print()

        print("--- search_docs('testing keys', section=reference, limit=2) ---")
        r = await session.call_tool(
            "search_docs",
            {"query": "testing keys", "section": "reference", "limit": 2},
        )
        print(r.content[0].text[:1500])
        print()

        print("--- get_doc('reference/tokens') (first 600 chars) ---")
        r = await session.call_tool("get_doc", {"path": "reference/tokens"})
        print(r.content[0].text[:600])
        print("...")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
