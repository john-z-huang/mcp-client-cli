# 命令行用法

以下示例使用[服务配置](servers.md)中登记的服务 ID。将示例中的服务名、工具名和路径替换为本地实际值。

## 调用工具和发送请求

`call <server> <tool>` 直接调用已登记服务的工具。省略参数时使用空对象。重复传入 `--arg NAME VALUE` 可设置字符串参数，有数字、布尔值或嵌套对象时，用 `--json`、`--stdin` 或 `--file` 直接传入工具参数对象。

```bash
/bin/bash -c 'exec mcp_client_cli call serena get_current_config'
/bin/bash -c 'exec mcp_client_cli call serena get_symbols_overview --arg relative_path "$1"' _ 'src/app.py'
```

在仓库根目录，可通过 Toolkit 从暂存区起草提交信息。服务 ID 使用本地登记的名称。

```bash
/bin/bash -c 'exec mcp_client_cli call dev-agent-toolkit-tools generate_git_commit_message --arg repo_path "$PWD"'
```

`request <server> <method>` 适用于直接发出 MCP 方法请求。`call` 和 `request` 默认执行一次并回收连接及进程。加 `--session <id>` 可复用指定会话的下游连接。

## 复用会话和分页

`session open <server>` 返回 `session_id`，首次请求时启动 Server。使用 `call` 或 `request` 加 `--session <id>` 发起后续请求，也可以用 `session request <id> <method>`。`--session` 要求与创建会话时使用同一注册表和服务 ID。会话关闭或过期时，请求会返回会话错误。

使用 `session status <id>` 查看状态与待答输入，`session cancel <id>` 取消正在执行的请求，`session close <id>` 停止会话并回收进程。每个显式会话拥有独立的临时 Worker 与用户私有 Unix socket。请求进程断连时取消当前工作，空闲到期、总寿命到期或主动关闭时回收 Worker 及 Server。进程树回收覆盖 Server 和留在受管进程组的后代。

对 Serena，先执行 `session open serena`，随后在同一个 CLI 会话里调用 `initial_instructions`、`activate_project` 和需要该项目的工具。`activate_project` 的 `arguments.session` 使用 Serena 返回的会话标识，CLI 的 `--session` 使用 `session open` 返回的 `session_id`。

分页时也保留同一个 CLI 会话。以下示例从第一页的 `result.nextCursor` 取得游标，作为下一页请求的 `cursor`。

```bash
/bin/bash -c 'exec mcp_client_cli request local tools/list --session "$1"' _ '<session_id>'
/bin/bash -c 'exec mcp_client_cli request local tools/list --session "$1" --json "$2"' _ '<session_id>' '{"cursor":"<nextCursor>"}'
```

## 用 JSON 执行多步调用

`batch <server>` 从 `--json`、`--stdin` 或 `--file` 读取步骤数组，在同一连接中按顺序执行，退出时关闭该连接。每步使用 `tool` 和可选的 `arguments`，或者使用 `method` 和可选的 `params`。

`bind` 将前面某一步返回的数据填入此步的参数。每个绑定的 `path` 以从零开始的步骤序号开头，从该步的 `result` 读取。用字符串访问对象字段，用从零开始的数字访问数组元素。绑定保留原来的 JSON 类型。设定 `between` 时，从文本中取第一个起始标记和其后第一个结束标记之间的内容。

例如，在已登记的 Serena 中切换到指定项目并查看活动配置。将 `project` 替换为目标项目的绝对路径。

```bash
/bin/bash -c 'exec mcp_client_cli batch serena --stdin' <<'JSON'
[
  {"tool":"initial_instructions"},
  {"tool":"activate_project","arguments":{"project":"/absolute/path/to/project"},
   "bind":{"session":{"path":[0,"content",0,"text"],"between":["Your Serena session id is `","`"]}}},
  {"tool":"get_current_config"}
]
JSON
```

分页也可以直接组成两步。在可分页的服务上，用 `[{"method":"tools/list"},{"method":"tools/list","bind":{"cursor":{"path":[0,"nextCursor"]}}}]` 获取前两页。

批处理先校验步骤结构和绑定来源。绑定的参数名必须与该步骤的固定参数不同。调用失败、字段缺失或文本标记不匹配时，结果保留已完成步骤，以及失败步骤和跳过数量。

## 输出和退出码

每条命令默认输出一个带 `schema_version` 的 JSON 结果。

| 退出码 | 含义 |
| --- | --- |
| `0` | 成功 |
| `1` | 操作失败 |
| `2` | CLI 参数、JSON 或配置输入错误 |
| `130` | 操作中断 |

`tools/call` 返回 `isError` 时保留原结果并附 `tool_error`。JSON-RPC 错误带 `rpc_code`。发出调用后断连或超时且结果无法得知时标记 `outcome_unknown`，应先核实下游状态再考虑重试。

## 事件和交互输入

将 `--events` 放在子命令前，客户端会以 JSON Lines 输出工具调用进度、通知、输入请求、Tasks 状态及最终结果。诊断信息写入 stderr。

显式会话需要提交输入时，从事件流或 `session status` 取得 `input_id`，再从另一个终端执行 `session respond <id>` 并提供 `{"input_id":"…","response":{"action":"accept","content":{"label":"示例"}}}`。使用 `decline` 或 `cancel` 可以拒绝或取消表单输入。

[返回文档目录](../README.md#文档)
