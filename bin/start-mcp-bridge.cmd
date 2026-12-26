@echo off
set "OPENCODE_BASE_URL=http://127.0.0.1:4096"
set "OPENCODE_TOOL_PROFILE=essential"
if not defined PERPL_MCP_PROXY_PORT set "PERPL_MCP_PROXY_PORT=8100"
"C:\Perpl_onprem\releases\mcp-proxy-venv\Scripts\mcp-proxy.exe" --port=%PERPL_MCP_PROXY_PORT% --host=127.0.0.1 --pass-environment -- "C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe" "C:\Perpl_onprem\releases\opencode-mcp\node_modules\opencode-mcp\dist\index.js" >> "C:\Perpl_onprem\logs\mcp-bridge.log" 2>&1
