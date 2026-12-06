"""SS14 GM adaptation of modelcontextprotocol/servers/src/git's typed server factory.

Upstream b502fd9fc711de7285977396db3b8a732d1c9f64; see UPSTREAM.md and LICENSE.upstream.
Domain tools replace Git operations; only the reference's stdio transport is retained.
"""
import argparse
import asyncio
import json
import logging
from pathlib import Path
import sys
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from bridge import GmBridge

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
CHANGE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True)
VERSION = '0.1.0'


def create_server(bridge=None):
    bridge = bridge or GmBridge()
    server = MCPServer('ss14-gm', title='SS14 GM tools', version=VERSION, log_level='WARNING',
        instructions='Use known procedures directly. Search returns cached references, never live targets/rights. '
        'Before changes read gm_status; provide its session, expected_server and a stable operation_id. '
        'Never repeat an uncertain action with a new ID: use gm_operation. Native receipts require effect verification. '
        'Generic observation/action tools cover native console, Toolshed, VV, UI, maps and resources. '
        'No automatic game launch/reconnect. Game authentication and permissions stay native.')

    async def invoke(function, *args, **kwargs):
        try:
            result = await asyncio.to_thread(function, *args, **kwargs)
            if isinstance(result, dict) and (result.get('state') in ('failed', 'unknown') or result.get('ok') is False):
                raise ToolError(json.dumps(result, ensure_ascii=False))
            return result
        except ToolError:
            raise
        except Exception as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=READ_ONLY, structured_output=True)
    async def gm_search(queries: Annotated[list[str], Field(min_length=1, max_length=8)],
                        kind: str = '', limit: Annotated[int, Field(ge=1, le=5)] = 3) -> dict[str, Any]:
        """Find compact GM recipes or exact entity/component/command references. Works with game closed; no execution. Numeric duration is a parameter, not another recipe."""
        return {'results': await invoke(bridge.search, queries, kind, limit)}

    @server.tool(annotations=READ_ONLY, structured_output=True)
    async def gm_status(process_id: int | None = None) -> dict[str, Any]:
        """Read fresh selected-client PID, server, session, actor and actual GM rights. Does not launch/reconnect. Pass explicit PID when several clients exist."""
        return await invoke(bridge.status, process_id)

    @server.tool(annotations=READ_ONLY, structured_output=True)
    async def gm_observe(operation: str, arguments: dict[str, Any] | None = None,
                         process_id: int | None = None) -> dict[str, Any]:
        """Call a native observation: capabilities, commands/completions, players/entities/entity, prototypes, vv.open/data/read/readMany/list/close, map.read, ui/bindings, files, observe/wait, operations/operation or screenshot. Read ss14gm://api for fields. Cached IDs/permissions are not authoritative."""
        result = await invoke(bridge.observe, operation, arguments, process_id)
        return {'result': result}

    @server.tool(annotations=CHANGE, structured_output=True)
    async def gm_action(operation: str, arguments: dict[str, Any], expected_server: str | None,
                        session: str, operation_id: str, process_id: int | None = None,
                        wait_ms: Annotated[int, Field(ge=0, le=30000)] = 3000) -> dict[str, Any]:
        """Submit one authorized native change: console/Toolshed, VV, placement, ui.act/input, files.reply, prototype.load/resources.upload or connection. Requires observed server/session and stable unique operation_id. A replay returns the original receipt; an uncertain outcome must be reconciled with gm_operation. Use gm_control for pause/cancel. Inspect effect after native dispatch."""
        return await invoke(bridge.action, operation, arguments, expected_server=expected_server,
                            session=session, operation_id=operation_id, process_id=process_id, wait_ms=wait_ms)

    @server.tool(annotations=CHANGE, structured_output=True)
    async def gm_batch(steps: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=32)],
                       expected_server: str | None, session: str, process_id: int | None = None) -> dict[str, Any]:
        """Run explicit native steps in order with one MCP call. Each needs operation/arguments; every change also needs a unique stable operation_id. No interpolation or arbitrary code. All step shapes are checked first; failure/pending/context change stops later steps. Do not retry with new IDs."""
        return await invoke(bridge.batch, steps, expected_server=expected_server, session=session, process_id=process_id)

    @server.tool(annotations=READ_ONLY, structured_output=True)
    async def gm_operation(operation_id: str, process_id: int | None = None) -> dict[str, Any]:
        """Reconcile a previous action/recipe by its original operation_id. Reads durable MCP and native receipts; never resends the change. Completed is a receipt state, not automatic proof of the world effect."""
        return await invoke(bridge.operation, operation_id, process_id)

    @server.tool(annotations=CHANGE, structured_output=True)
    async def gm_run_recipe(recipe_id: str, parameters: dict[str, Any], expected_server: str | None,
                            session: str, operation_id: str, process_id: int | None = None) -> dict[str, Any]:
        """Run a registered parameterized executor in one call. spawn.syndicate_bomb.timer accepts seconds: places one ordinary bomb at fresh cursor and verifies delay WITHOUT activation. Other mechanisms remain available through generic native tools. Requires observed context and stable ID; never auto-retry an unknown outcome."""
        return await invoke(bridge.recipe, recipe_id, parameters, expected_server=expected_server,
                            session=session, operation_id=operation_id, process_id=process_id)

    @server.tool(annotations=CHANGE, structured_output=True)
    async def gm_control(action: str, expected_server: str | None, session: str, operation_id: str,
                         target_operation_id: str | None = None, process_id: int | None = None) -> dict[str, Any]:
        """Pause/stop/resume automation, or cancel target_operation_id. Give this control request its OWN stable operation_id; cancellation separately targets the original native job ID. Does not undo completed game effects. Read fresh status after pause/resume for the new session."""
        return await invoke(bridge.control, action, expected_server=expected_server, session=session,
                            operation_id=operation_id, target_operation_id=target_operation_id, process_id=process_id)

    @server.resource('ss14gm://api', mime_type='text/markdown')
    def native_api() -> str:
        return (bridge.root / 'Tools/GmBridge/skill/ss14-gm-client/references/api.md').read_text(encoding='utf-8-sig')

    @server.resource('ss14gm://guide', mime_type='text/markdown')
    def guide() -> str:
        return Path(__file__).with_name('README.md').read_text(encoding='utf-8-sig')

    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-file', type=Path)
    parser.add_argument('--journal-dir', type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    # Adapted from upstream src/git/.../transport.py: retain its dual-era stdio loop only.
    asyncio.run(create_server(GmBridge(session_file=args.session_file, journal_dir=args.journal_dir)).run_stdio_async())


if __name__ == '__main__':
    main()
