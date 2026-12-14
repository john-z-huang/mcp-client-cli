# MCP Client CLI

`mcp-client-cli` 提供本地 STDIO MCP 服务的命令行工具和异步 Python API。支持 macOS 和 Linux，需要 Python 3.11 或更高版本。客户端通过工作区私有依赖 `mcp-servers-config` 读写和校验 `mcp-servers.json`。请按仓库安装指南安装 CLI，无需单独安装配置模块。

在仓库根目录可直接运行工作区中的客户端。

```bash
/bin/bash -c 'exec uv run --locked --package mcp-client-cli -- mcp-client-cli --help'
/bin/bash -c 'exec uv run --locked --package mcp-client-cli -- mcp-client-cli registry list'
```

Python 用户可从 `mcp_client_cli` 导入 `Registry`、`ServerConfig`、`open_session` 和 `execute`。发行包也保留 `mcp_client` 兼容入口。

完整的安装和调用示例见[仓库文档](https://github.com/john-z-huang/mcp-client-cli#文档)。
