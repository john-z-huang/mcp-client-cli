# MCP Client Protocol Impl

`mcp-client-protocol-impl` 基于 MCP Python SDK 提供异步 STDIO 连接、版本协商、标准请求、交互回调及 Skills 和 Tasks 扩展。它可以独立安装，无需 CLI、注册表或其他工作区包。

```python
from mcp_client_protocol_impl import ClientOptions, StdioParameters, connect


async def list_tools(command: str):
    server = StdioParameters(command=command)
    async with connect(server, options=ClientOptions(mode="auto")) as client:
        return client.protocol_version, await client.request("tools/list")
```

每次列表请求只取一页。通过连接属性读取协商信息。需要按名称跨页查找工具、进程监督或会话复用时，请使用 `mcp-client-protocol-wrap`。

在仓库根目录运行隔离测试。

```bash
/bin/bash -c 'exec uv run --locked --isolated --package mcp-client-protocol-impl -- python -m unittest discover -s packages/mcp-client-protocol-impl/tests -v'
```
