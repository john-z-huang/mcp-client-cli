# 服务配置

[安装客户端](installation.md)后，先为每个本地 MCP 服务登记一个服务 ID。命令行和 Python API 共用注册表。

## 注册并验证服务

只注册可信的可执行文件。将以下配置保存为 `server.json`，把 `command` 换成已安装服务的绝对路径，并根据需要填写启动参数 `args`。

```json
{
  "transport": "stdio",
  "command": "/absolute/path/to/mcp-server",
  "args": []
}
```

下面的命令用 `local` 作为服务 ID。先注册服务、查看协商结果并列出工具。

```bash
/bin/bash -c 'exec mcp_client_cli registry add local --file "$1"' _ 'server.json'
/bin/bash -c 'exec mcp_client_cli server info local'
/bin/bash -c 'exec mcp_client_cli request local tools/list'
```

从工具列表选择一个工具，将下方的 `lookup` 换成实际名称。先查看参数定义，若工具需要参数，请按[命令行用法](cli.md)传入。

```bash
/bin/bash -c 'exec mcp_client_cli request local tools/schema --json "$1"' _ '{"name":"lookup"}'
/bin/bash -c 'exec mcp_client_cli call local lookup'
```

## 常见服务示例

对于 uv tool 安装的服务，先用 `uv tool dir --bin` 查询可执行文件目录，把下表中命令的绝对路径填到 `command`。按上面的命令登记为各自的服务 ID。

| 服务 ID 示例 | 可执行文件 | `args` |
| --- | --- | --- |
| `serena` | `serena` | `["start-mcp-server", "--project-from-cwd", "--open-web-dashboard", "false"]` |
| `dev-agent-toolkit-tools` | `dev-agent-toolkit-tools` | `[]` |

按项目使用 Serena 时，可在配置中把 `cwd` 设为项目绝对路径。

## 管理注册表

默认注册表为 `$XDG_CONFIG_HOME/dev-agent-toolkit/mcp-servers.json`。未设置 `XDG_CONFIG_HOME` 时，客户端使用 `~/.config/dev-agent-toolkit/mcp-servers.json`。要使用独立文件，请在子命令前传入 `--registry <path>`。

`registry list` 列出服务 ID。`registry get` 显示启动配置。`registry update` 使用完整配置替换该项，`registry remove` 删除该项。

更新只影响新会话。删除会使旧会话拒绝尚未发出的请求。已经发出的请求可以完成，同名重新注册会得到新的身份。

已有注册表可直接读取。客户端忽略旧字段 `allowed_tools`、`env` 和 `env_vars`，并在下次写入注册表时移除这些字段。

## 工作目录和超时

`cwd` 可指定绝对工作目录，默认使用创建会话时的工作目录。下列时间均以秒为单位。

| 配置项 | 用途 | 默认值 |
| --- | --- | ---: |
| `startup_timeout` | 启动服务 | 15 |
| `request_timeout` | 执行请求 | 120 |
| `input_timeout` | 等待输入 | 60 |
| `idle_timeout` | 会话空闲，执行请求和等待输入期间暂停计时 | 60 |
| `max_session_age` | 会话总寿命 | 3600 |

协议版本选择和可选能力配置见[协议支持](protocol.md)。

## 服务环境发现

客户端先在基础 STDIO 环境中查找服务公布的只读工具 `get_mcp_environment`。支持此约定的服务应接受空参数，并在 MCP 工具响应的 `structuredContent` 中返回变量名。

```json
{
  "names": ["MY_SERVICE_TOKEN"]
}
```

发现工具须能在基础 STDIO 环境中完成查询。客户端从自己的进程环境读取声明的名称，跳过未设置的变量并保留已设置的空字符串。取到值时，客户端关闭初始连接并带着这些值启动处理请求的进程。服务未公布该工具或没有取到值时，客户端复用初始连接。变量值只供该下游进程使用，无需写入注册表。

`dev-agent-toolkit-tools` 的发现工具会返回 OpenAI 凭据、端点、重试和代理所需的变量名。持久会话从执行 `session open` 的进程继承环境。变量值变化后，开启新会话可让下游取到新值。

[返回文档目录](../README.md#文档)
