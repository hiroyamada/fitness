#!/usr/bin/env bash
# MCP server entry point on the home server, run over SSH by Claude Code / Claude Desktop:
#   claude mcp add overload -- ssh -T user@your-server overload/app/mcp.sh
export OVERLOAD_DB_URL="sqlite:///$HOME/overload/data/overload.db"
exec "$HOME/overload/venv/bin/overload-mcp"
