# MCP Client CLI

`mcp-client-cli` 提供本地 STDIO MCP 服务的命令行入口。它解析命令行参数和 JSON 输入，通过 `mcp-client-protocol-wrap` 执行命令，使用 `mcp-client-protocol-impl` 的统一错误类型，再输出结果和事件并设置退出码。支持 macOS 和 Linux，需要 Python 3.11 或更高版本。

在仓库根目录可直接运行工作区中的客户端。

```bash
/bin/bash -c 'exec uv run --locked --package mcp-client-cli -- mcp-client-cli --help'
/bin/bash -c 'exec uv run --locked --package mcp-client-cli -- mcp-client-cli --version'
/bin/bash -c 'exec uv run --locked --package mcp-client-cli -- mcp-client-cli registry list'
```

从 `mcp_client_protocol_wrap` 导入高层异步 API，或从 `mcp_client_protocol_impl` 导入 `connect` 直接建立协议连接。安装 CLI 后仍可从 `mcp_client_cli` 或 `mcp_client` 导入 `Registry`、`ServerConfig`、`open_session` 和 `execute` 等公开接口。

完整的安装和调用示例见[仓库文档](https://github.com/john-z-huang/mcp-client-cli#文档)。
