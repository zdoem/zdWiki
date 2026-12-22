"""SDK-managed, stateless Streamable HTTP adapter over the existing services."""
import logging
from app import __version__
from copy import deepcopy
from anyio import to_thread
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from app.mcp.server import MCPServer, PROMPT_DEFINITIONS
from app.mcp.protocol import JSONRPCRequest
from app.mcp.tools import TOOL_DEFINITIONS, execute_tool
from app.mcp.resources import list_resources, read_resource
from app.security import identity

WRITE_TOOLS = {'learning_operation', 'compile_source', 'start_loop', 'update_loop', 'record_test_result', 'record_verification', 'propose_lesson'}
logger = logging.getLogger('zdwiki.mcp.http')


def create_manager():
    server = Server('zdwiki-mcp', version=__version__)

    def principal():
        return server.request_context.request.state.principal

    @server.list_tools()
    async def tools():
        user = principal()
        return [types.Tool.model_validate(t.model_dump()) for t in TOOL_DEFINITIONS
                if user.permits('write') or t.name not in WRITE_TOOLS]

    @server.call_tool()
    async def call(name: str, arguments: dict):
        user = principal()
        args = deepcopy(arguments)
        if (name in WRITE_TOOLS and not user.permits('write')) or (
            name == 'learning_operation' and args.get('operation') in ('approve', 'reject') and not user.permits('admin')):
            return types.CallToolResult(isError=True, content=[types.TextContent(type='text', text='PERMISSION_DENIED')])
        # Remote callers may not select arbitrary server-side filesystem paths.
        if args.get('project_file') or args.get('project_path'):
            return types.CallToolResult(isError=True, content=[types.TextContent(type='text', text='Remote project paths are not supported')])
        def run():
            marker = identity.set(user)
            try:
                result = execute_tool(name, args, read_only=not user.permits('write'))
                logger.info('MCP actor=%s tool=%s error=%s', user.id, name, result.isError)
                return types.CallToolResult.model_validate(result.model_dump())
            finally:
                identity.reset(marker)
        return await to_thread.run_sync(run)

    @server.list_resources()
    async def resources():
        return [types.Resource.model_validate(r.model_dump()) for r in await to_thread.run_sync(list_resources)]

    @server.read_resource()
    async def read(uri):
        result = await to_thread.run_sync(read_resource, str(uri))
        if not result:
            raise ValueError('Resource not found')
        return [ReadResourceContents(content=result.text, mime_type=result.mimeType)]

    @server.list_prompts()
    async def prompts():
        return [types.Prompt.model_validate(p.model_dump()) for p in PROMPT_DEFINITIONS]

    @server.get_prompt()
    async def prompt(name: str, arguments: dict | None):
        result = MCPServer(read_only=True).handle_request(JSONRPCRequest(id=1, method='prompts/get', params={'name':name, 'arguments':arguments or {}}))
        if result.error:
            raise ValueError('Prompt not found')
        return types.GetPromptResult.model_validate(result.result)

    # Host/Origin and authentication are enforced before this adapter by the
    # shared ASGI middleware. Stateless requests cannot inherit another token's session.
    return StreamableHTTPSessionManager(server, stateless=True, json_response=True,
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False))
