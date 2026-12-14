# 协议支持

客户端通过 STDIO 连接本地 MCP 服务。可用的请求和交互能力取决于双方协商的版本以及服务端声明。

## 协议支持矩阵

| STDIO 协议版本 | 连接和标准请求 | 交互与扩展 |
| --- | --- | --- |
| `2025-11-25` | `initialize`、`ping`、Tools、Resources、Prompts、Completion、旧版资源订阅和日志级别 | 进度、取消、服务端发起的 Elicitation、Roots 和 Sampling |
| `2026-07-28` | `server/discover`、逐请求版本与能力声明、Tools、Resources、Prompts、Completion、`subscriptions/listen` | 进度、取消、通过 MRTR 处理追加输入，可选 Tasks 轮询、输入和取消 |

## 版本协商与分页

默认 `mode` 为 `auto`。对需要旧版握手的服务可以设置 `legacy`。`server info` 展示实际协商的版本和服务端声明。`tools/list`、`resources/list`、`resources/templates/list` 和 `prompts/list` 接受 `cursor` 并保留 `nextCursor`，`tools/schema` 会翻页寻找指定工具。

## 可选能力

可选能力默认关闭，可以在[服务配置](servers.md)中按需启用。

- 将 `elicitation` 或 `sampling` 设为 `true` 后，使用 [Python 回调](python-api.md)或[显式 CLI 会话](cli.md#事件和交互输入)处理表单和 Sampling 应答。
- `roots` 指定允许公开的绝对路径。
- `tasks` 仅适用于双方声明支持 `io.modelcontextprotocol/tasks` 的新版连接。

旧版实验性 Tasks、其他协议版本和网络传输当前不在支持矩阵内。

[返回文档目录](../README.md#文档)
