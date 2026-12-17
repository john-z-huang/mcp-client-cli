# 命令行用法

## 查看版本

```bash
/bin/bash -c 'exec mcp-client-cli --version'
```

`--version` 以纯文本输出程序名、CLI 版本号、程序简介和构建时的完整 Git 提交哈希，然后以退出码 `0` 结束。它不连接 MCP 服务，也不需要本机安装 Git。构建时无法取得提交信息时，哈希显示为 `unknown`。

## 指定服务

`server info`、`request`、`call`、`batch` 和 `session open` 的 `<server>` 可以是已登记的服务 ID、`PATH` 中的命令名或可执行文件路径。详见[查找顺序和启动参数](servers.md#直接运行本地服务)。

## 调用工具和发送请求

`call <server> <tool>` 调用服务的工具。省略参数时使用空对象。重复传入 `--arg NAME VALUE` 可设置字符串参数，有数字、布尔值或嵌套对象时，用 `--json`、`--stdin` 或 `--file` 直接传入工具参数对象。直接启动程序时，`--server-args` 单独传给进程。

```bash
/bin/bash -c 'exec mcp-client-cli call serena get_current_config'
/bin/bash -c 'exec mcp-client-cli call serena get_symbols_overview --arg relative_path "$1"' _ 'src/app.py'
```

`request <server> <method>` 支持 MCP 请求以及 [`server/info` 和 `tools/schema` 两个客户端便利方法](protocol.md#客户端便利方法)。`call` 和 `request` 默认执行一次并回收连接及进程。加 `--session <id>` 可复用指定会话的下游连接。

## Serena 调用链分析

普通查询直接读取 `result.structuredContent.result` 中的符号。每项包含 `relative_path`、`name_path`，完整实现另有 `body` 和零基 `body_location`。CLI 不再附加第二份编号正文。需要分阶段验证调用链时，在显式会话中列出目标。已有会话可用 `chain add` 开始或追加。

```bash
/bin/bash -c 'exec mcp-client-cli session open serena --chain "$@"' _ '生成报表' '下载报表'
/bin/bash -c 'exec mcp-client-cli call serena initial_instructions --session "$1"' _ 'CLI_ID'
/bin/bash -c 'exec mcp-client-cli call serena find_symbol --session "$1" --json "$2"' _ 'CLI_ID' '{"relative_path":"src/report.py","name_path_pattern":"run","include_body":true}'
/bin/bash -c 'exec mcp-client-cli chain record "$@"' _ 'CLI_ID' '1' '写出报表并返回路径' '1=save(report)' '1=return path'
/bin/bash -c 'exec mcp-client-cli chain check "$1"' _ 'CLI_ID'
```

替换示例中的 ID、路径、目标和语句。打开会话后用 `result.session_id`，从手册确认项目。每次完整的 `find_symbol` 返回顶层 `chain.sources`，按符号数组顺序给出本会话的来源编号。同名文件和函数一起返回时，无正文项保留 `null`，有完整正文和有效位置的项仍可登记。一次性调用和批处理不参与跟踪。

`chain record ID 项号 结论 来源号=语句片段 …` 只接受在该来源中恰好命中一行的连续文本。每个参数单独加引号，避免传入敏感内容。可一次引用多个调用或返回，重新登记会替换该项全部证据。结果 `goals[].evidence[]` 包含文件、符号和一基 `line`。客户端验证位置和已登记项的覆盖情况，分析者需核实引用的语义以及原题是否有遗漏。

- 按 `next` 继续查下一个目标。用 `chain add ID 目标 …` 补项，`chain reopen ID 项号` 清除误记，`chain block ID 项号 原因` 标明外部阻塞。
- `chain check ID` 仅在所有目标已验证时返回 0。上例还缺第 2 项，会返回 1、`chain_incomplete` 和明细。检查 `result.pending` 与 `result.blocked`。未建表时报 `chain_missing`。
- 有待查项时普通 `session close ID` 会保留会话并报错。全部处理后关闭，受阻项仍为未完成。确需放弃时用 `session close ID --discard-chain`，不把放弃计为完成。
- 进度和正文仅在客户端会话进程内存中保留。成功切换项目会使旧来源失效。关闭、取消或超时回收会话时清空。有效进度操作刷新空闲时间，总寿命不变。最多 128 项、每项 32 处证据、2048 个来源、累计 8 MiB 符号数据。超过来源限制时保留已有证据，按 `chain.notice` 拆分会话。

## 临时传递环境变量

`server info`、`request`、`call`、`batch` 和 `session open` 支持重复指定 `--pass-env NAME`。客户端会将这些名称与[注册表的全局 `default_pass_env` 和服务的 `pass_env`](servers.md#启动时传递环境变量) 合并。若服务设置了 `no_default_pass_env: true`，则跳过全局列表。命令行指定的名称仅对本次启动生效。请先在调用环境中设置变量，命令行只填写变量名。

例如，在仓库根目录通过 Toolkit 从暂存区起草提交信息时，可以临时传递 OpenAI 凭据和端点。

```bash
/bin/bash -c 'exec mcp-client-cli call dev-agent-toolkit-tools generate_git_commit_message --pass-env OPENAI_API_KEY --pass-env OPENAI_BASE_URL --arg repo_path "$PWD"'
```

持久会话使用执行 `session open` 时的环境。复用会话时，`--session` 与 `--pass-env` 互斥。变量发生变化后，请重新打开会话。

## 复用会话和分页

`session open <server>` 返回 `session_id`，首次请求时启动 Server。用 `call` 或 `request` 加 `--session <id>` 时，须使用与打开会话时相同的注册表路径和 `<server>` 参数。也可以用 `session request <id> <method>` 直接向会话发送请求。

直接启动的会话在打开时确定程序路径和启动参数，后续注册同名服务不会改变该会话。请在 `session open` 时指定 `--server-args` 和 `--mode`，复用会话时不能更改这些选项。会话关闭或过期时，请求会返回会话错误。

使用 `session status <id>` 查看状态与待答输入，`session cancel <id>` 取消正在执行的请求，`session close <id>` 停止会话并回收进程。每个显式会话拥有独立的临时 Worker 与用户私有 Unix socket。请求进程断连时取消当前工作，空闲到期、总寿命到期或主动关闭时回收 Worker 及 Server。进程树回收覆盖 Server 和留在受管进程组的后代。

对 Serena，先执行 `session open serena`，随后在同一个 CLI 会话里调用 `initial_instructions`、`activate_project` 和需要该项目的工具。`activate_project` 的 `arguments.session` 使用 Serena 返回的会话标识，CLI 的 `--session` 使用 `session open` 返回的 `session_id`。

分页时也保留同一个 CLI 会话。以下示例从第一页的 `result.nextCursor` 取得游标，作为下一页请求的 `cursor`。

```bash
/bin/bash -c 'exec mcp-client-cli request local tools/list --session "$1"' _ '<session_id>'
/bin/bash -c 'exec mcp-client-cli request local tools/list --session "$1" --json "$2"' _ '<session_id>' '{"cursor":"<nextCursor>"}'
```

## 按需查询 Skill

先用 `server info` 核对 [Skills 能力](protocol.md#skills-扩展)。以下示例使用已登记的服务，也可以换成本地程序路径。知道入口 URI 时可直接调用 `skills/get`，需要正文时再向同一服务发送 `resources/read`。

```bash
/bin/bash -c 'exec mcp-client-cli request dev-agent-toolkit-tools skills/get --json "$1"' _ '{"uri":"skill://dev-agent-toolkit/SKILL.md"}'
/bin/bash -c 'exec mcp-client-cli request dev-agent-toolkit-tools resources/directory/read --json "$1"' _ '{"uri":"skill://dev-agent-toolkit/hooks"}'
/bin/bash -c 'exec mcp-client-cli request dev-agent-toolkit-tools resources/read --json "$1"' _ '{"uri":"skill://dev-agent-toolkit/hooks/index.md"}'
```

对支持分页的服务，在同一个会话中先取一页。假设第一页返回 `"nextCursor": ""`，第二条请求就传入空字符串。实际调用请使用该页返回的原值，省略 `nextCursor` 时停止。目录翻页时同时保留原目录的 `uri`。

```bash
/bin/bash -c 'exec mcp-client-cli request local skills/list --session "$1"' _ '<session_id>'
/bin/bash -c 'exec mcp-client-cli request local skills/list --session "$1" --json "$2"' _ '<session_id>' '{"cursor":""}'
```

## 用 JSON 执行多步调用

`batch <server>` 从 `--json`、`--stdin` 或 `--file` 读取步骤数组，在同一连接中按顺序执行，退出时关闭该连接。每步使用 `tool` 和可选的 `arguments`，或者使用 `method` 和可选的 `params`。

`bind` 将前面某一步返回的数据填入此步的参数。每个绑定的 `path` 以从零开始的步骤序号开头，从该步的 `result` 读取。用字符串访问对象字段，用从零开始的数字访问数组元素。绑定保留原来的 JSON 类型。设定 `between` 时，从文本中取第一个起始标记和其后第一个结束标记之间的内容。

例如，在已登记的 Serena 中切换到指定项目并查看活动配置。将 `project` 替换为目标项目的绝对路径。

```bash
/bin/bash -c 'exec mcp-client-cli batch serena --stdin' <<'JSON'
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

除 `--help` 和 `--version` 外，命令默认输出一个带 `schema_version` 的 JSON 结果。结果、错误和事件均以 UTF-8 写入标准输出，每行一条 JSON 记录。中文和 Emoji 直接显示，字符串中的换行符等仍按 JSON 规则转义。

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
