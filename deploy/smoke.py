"""HTTP/SDK smoke test against a running deployment, using an isolated read token."""
import argparse
import asyncio
from pathlib import Path
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def check(url, token, api_only=False, full_web=False):
    async with httpx.AsyncClient() as client:
        assert (await client.get(url+'/ready')).status_code == 200
        if not api_only:
            assert (await client.get(url+'/')).status_code == 200
        assert (await client.get(url+'/api/knowledge')).status_code == (200 if full_web else 401)
        if full_web:
            login = await client.get(url+'/auth/login')
            assert login.status_code == 303 and login.headers['location'] == '/'
        for path in ('/mcp', '/mcp/'):
            assert (await client.post(url+path, headers={'Origin': url}, json={})).status_code == 401
        assert (await client.post(url+'/api/loops', json={}, headers={'Authorization':'Bearer '+token})).status_code == 403
    for suffix in ('/mcp', '/mcp/'):
        async with streamablehttp_client(url+suffix, headers={'Authorization':'Bearer '+token}) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert 'search_knowledge' in {t.name for t in tools.tools}
                assert 'start_loop' not in {t.name for t in tools.tools}
                result = await session.call_tool('zdwiki_status', {})
                assert not result.isError, result
                await session.list_resources()
                await session.list_prompts()
    print('PASS: web, readiness, REST authentication, read-only permissions, SDK MCP at both paths')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:8080')
    parser.add_argument('--token-file', type=Path, required=True)
    parser.add_argument('--api-only', action='store_true')
    parser.add_argument('--full-web', action='store_true')
    args = parser.parse_args()
    asyncio.run(check(args.url.rstrip('/'), args.token_file.read_text().strip(), args.api_only, args.full_web))
