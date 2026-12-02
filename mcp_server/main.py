from fastmcp import FastMCP
from tools.tools import mcp_tools

mcp = FastMCP("MCP server for goatAI")

mcp.mount(mcp_tools)

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8100)