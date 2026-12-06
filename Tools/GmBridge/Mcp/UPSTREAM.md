# Reference implementation

Base: https://github.com/modelcontextprotocol/servers

Pinned upstream commit: `b502fd9fc711de7285977396db3b8a732d1c9f64`.

Adapted from `src/git/src/mcp_server_git/server.py` (typed MCPServer factory, decorators, annotations, ToolError handling) and `src/git/src/mcp_server_git/transport.py` (`run_stdio_async`, supporting both protocol eras). Git functionality and the HTTP transport were replaced with our domain adapter; GitPython is not required. The reference repository was cloned to `.artifacts/mcp-reference-servers` for inspection.

The complete upstream license notice, including the current licensing-transition statement, is preserved verbatim in `LICENSE.upstream`. This does not replace the enclosing SS14 project's license.

SDK: official `mcp==2.3.0`, matching the upstream Git server's `mcp>=2.3,<3` dependency. Dependencies run in a separate environment; no global Python package replacement.
