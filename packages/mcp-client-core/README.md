# MCP Client Core

`mcp-client-core` 提供异步 Python API，负责服务注册与查找、进程管理、MCP 协议通信、批处理和跨进程会话。它通过工作区私有依赖 `mcp-servers-config` 读写注册表，可在未安装 CLI 的环境中运行。

从 `mcp_client_core` 导入 `Registry`、`ServerConfig`、`Session`、`execute`、`execute_batch`、`open_session` 和 `ClientError`。命令行入口通过 [commands.py](src/mcp_client_core/commands.py) 提交已经解析的命令并接收执行结果和事件。

在仓库根目录运行隔离测试。

```bash
/bin/bash -c 'exec uv run --locked --isolated --package mcp-client-core -- python -m unittest discover -s packages/mcp-client-core/tests -v'
```
