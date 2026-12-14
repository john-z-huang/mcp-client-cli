# 协议支持

客户端通过 STDIO 连接本地 MCP 服务。可用的请求和交互能力取决于双方协商的版本以及服务端声明。

## 协议支持矩阵

| STDIO 协议版本 | 连接和标准请求 | 交互与扩展 |
| --- | --- | --- |
| `2025-11-25` | `initialize`、`ping`、Tools、Resources、Prompts、Completion、旧版资源订阅和日志级别 | 进度、取消、服务端发起的 Elicitation、Roots 和 Sampling |
| `2026-07-28` | `server/discover`、逐请求版本与能力声明、Tools、Resources、Prompts、Completion、`subscriptions/listen` | 进度、取消、通过 MRTR 处理追加输入、Skills 查询与目录读取，可选 Tasks 轮询、输入和取消 |

## 版本协商与分页

默认 `mode` 为 `auto`。对需要旧版握手的服务可以设置 `legacy`。`server info` 展示实际协商的版本和服务端声明。`tools/list`、`resources/list`、`resources/templates/list` 和 `prompts/list` 接受 `cursor` 并保留 `nextCursor`。协议实现包 `mcp-client-protocol-impl` 每次只请求一页，直接提供协商属性、标准请求以及 Skills 和 Tasks 扩展。

## 客户端便利方法

CLI 和 `mcp-client-protocol-wrap` 提供两个本地方法。`server/info` 读取已协商的服务信息，`tools/schema` 逐页调用 `tools/list` 查找指定工具。客户端不会将这两个方法名发给服务。包装层还会在调用未知工具前查找其定义，并在收到工具列表变化通知时清空当前连接的工具名称缓存。

## Skills 扩展

客户端根据 `server/discover` 判断是否支持 [SEP-2640](https://modelcontextprotocol.io/extensions/skills/overview)，无需增加注册表配置。仅在协商为 `2026-07-28` 且服务端同时声明 `resources` 和 `extensions["io.modelcontextprotocol/skills"]` 时开放以下请求。扩展设置为 `{}` 时支持前两项。

| 方法 | 参数 | 返回内容 |
| --- | --- | --- |
| `skills/list` | 可选 `cursor` | 当前页 `skills`，可以为空或仅列出部分 Skill |
| `skills/get` | `uri` 指向 `SKILL.md` | 单个 `skill`，可直接查询未列出的入口 |
| `resources/directory/read` | 无末尾斜杠的目录 `uri`、可选 `cursor` | 当前页直接子项 `resources`，需声明 `directoryRead: true` |

三个方法都返回 `resultType: "complete"`、`ttlMs`、`cacheScope` 和服务提供的 `_meta`。分页请求只取一页。按 [MCP 分页规范](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/pagination)，下一页原样传回 `nextCursor`，包括空字符串。旧协议返回 `unsupported_method`，缺少能力返回 `unsupported_capability`，两种情况都不会发送扩展请求。服务端 JSON-RPC 错误码见 `rpc_code`。

按来源服务和入口 URI 区分同名或嵌套 Skill。客户端保留完整的 `frontmatter` 和 `resources`（静态文件清单或 `"dynamic"`），不会解析 `skill://` 主机的网络地址，也不会预取文件。宿主负责核对静态清单中的文件、原始字节数、摘要以及入口 YAML，管理授权、安装、激活和执行。目录结果不扩展已有授权。

## 可选能力

可选能力默认关闭，可以在[服务配置](servers.md)中按需启用。

- 将 `elicitation` 或 `sampling` 设为 `true` 后，使用 [Python 回调](python-api.md)或[显式 CLI 会话](cli.md#事件和交互输入)处理表单和 Sampling 应答。
- `roots` 指定允许公开的绝对路径。
- `tasks` 仅适用于双方声明支持 `io.modelcontextprotocol/tasks` 的新版连接。

旧版实验性 Tasks、其他协议版本和网络传输当前不在支持矩阵内。

[返回文档目录](../README.md#文档)
