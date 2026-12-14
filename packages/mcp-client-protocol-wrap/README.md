# MCP Client Protocol Wrap

`mcp-client-protocol-wrap` 基于 `mcp-client-protocol-impl` 提供注册表、进程监督、工具发现、批处理和跨进程会话。它通过工作区私有依赖 `mcp-servers-config` 读写注册表，可在未安装 CLI 的环境中运行。

```python
from mcp_client_protocol_wrap import Registry, open_session


async def lookup(server: str, tool: str):
    async with open_session(Registry(), server) as session:
        return await session.request("tools/schema", {"name": tool})
```

公共接口还包括 `ClientError`、`ServerConfig`、`Session`、`execute`、`execute_batch` 和 `resolve_skill_uri`。命令行入口通过 [commands.py](src/mcp_client_protocol_wrap/commands.py) 提交命令并接收执行结果和事件。

在仓库根目录运行隔离测试。

```bash
/bin/bash -c 'exec uv run --locked --isolated --package mcp-client-protocol-wrap -- python -m unittest discover -s packages/mcp-client-protocol-wrap/tests -v'
```
