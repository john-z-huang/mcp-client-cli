# MCP Client CLI

在终端中使用 `mcp-client-cli` 命令，或在 Python 程序中导入 `mcp_client_protocol_wrap`，即可调用本地 MCP（Model Context Protocol）服务。安装 CLI 后仍可使用原有的 `mcp_client_cli` 和 `mcp_client` 导入方式。命令行工具和异步 Python API 都通过标准输入和输出（STDIO）与服务通信。客户端支持 macOS 和 Linux，要求 Python 3.11 或更高版本。

## 项目目标

可以按已注册的服务 ID 调用，也可以直接指定本地程序的名称或路径。客户端负责启动服务、协商协议和回收进程。需要反复使用相同的启动参数时，可以将它们保存到注册表，供命令行和 Python 程序共用。

## 核心功能

- **管理本地服务**，保存启动配置，由客户端在启动服务时按名称传递环境变量。
- **发现并调用工具**，查询服务能力和工具参数，读取资源、获取提示词和请求补全。
- **发现并读取 Skill**，通过 [Skills 扩展（SEP-2640）](docs/protocol.md#skills-扩展) 查询清单、浏览目录，并按需读取文件。参阅 [CLI 示例](docs/cli.md#按需查询-skill)和 [Python 示例](docs/python-api.md#查询-skill-和显式翻页)。
- **按需复用会话**，跨命令保留项目状态和分页游标。一次性调用结束后自动释放连接。
- **批量执行请求**，在同一连接中按顺序调用多个工具，将前一步的结果用作后续参数。
- **跟踪执行进度**，接收结构化结果和事件，按需补充输入、取消请求或查询异步任务状态。

## 文档

按[安装指南](docs/installation.md)安装 [CLI](packages/mcp-client-cli/README.md) 即可使用全部功能。CLI 直接依赖[协议实现包](packages/mcp-client-protocol-impl/README.md)和[客户端包装层](packages/mcp-client-protocol-wrap/README.md)。包装包通过私有依赖 [`mcp-servers-config`](packages/mcp-servers-config/README.md) 管理注册表。只需标准请求和 Skills、Tasks 扩展时，可以单独使用协议实现包。

| 想做什么 | 指南 |
| --- | --- |
| 安装、更新或迁移客户端 | [安装指南](docs/installation.md) |
| 直接运行或注册本地服务，配置启动参数和环境变量 | [服务配置](docs/servers.md) |
| 调用工具、复用会话、执行批处理和处理错误 | [命令行用法](docs/cli.md) |
| 从 Python 程序发起异步请求 | [Python API](docs/python-api.md) |
| 核对协议版本、传输方式和可选能力 | [协议支持](docs/protocol.md) |
| 运行测试、静态检查和构建发行包 | [开发与构建](docs/development.md) |
