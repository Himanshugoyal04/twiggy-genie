"""Connect to the official Streamable HTTP MCP server and exercise read tools."""
import asyncio
import json
import os
import sys

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    token=os.getenv('TWIGGY_TEST_TOKEN') or (sys.argv[1] if len(sys.argv)>1 else '')
    if not token:
        raise SystemExit('Set TWIGGY_TEST_TOKEN or pass the token as the first argument.')
    url=os.getenv('TWIGGY_MCP_URL','http://127.0.0.1:8001/mcp')
    async with httpx2.AsyncClient(headers={'Authorization':'Bearer '+token}) as http:
        async with streamable_http_client(url,http_client=http) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                tools=await session.list_tools()
                names=[tool.name for tool in tools.tools]
                result=await session.call_tool('view_cart',{})
                report={'endpoint':url,'tool_count':len(names),'required_tools_present':all(n in names for n in ('search_restaurants','get_menu','add_to_cart','view_cart','preview_order','place_order','track_order','cancel_order')),'view_cart_is_error':result.is_error,'view_cart_result':result.structured_content}
                print(json.dumps(report,indent=2,ensure_ascii=False))
                if result.is_error or not report['required_tools_present']:
                    raise SystemExit('MCP smoke check failed; inspect the result above.')


if __name__=='__main__':
    asyncio.run(main())
