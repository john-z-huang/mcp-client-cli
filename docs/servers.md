# 服务配置

[安装客户端](installation.md)后，可以直接运行可信的本地 STDIO MCP 服务，也可以按服务 ID 使用已保存的启动配置。命令行和 Python API 使用相同的查找规则。

## 直接运行本地服务

可用 `registry list` 查看已登记的服务 ID。传入不含 `/` 的名称时，客户端优先使用同名注册项，找不到该项时才在 `PATH` 中查找可执行文件。传入绝对路径或 `./`、`../` 等相对路径会跳过服务 ID 匹配，仍会读取注册表中的全局环境变量配置。直接运行不会创建或修改注册表。

```bash
/bin/bash -c 'exec mcp_client_cli registry list'
/bin/bash -c 'exec mcp_client_cli request dev-agent-toolkit-tools tools/list'
/bin/bash -c 'exec mcp_client_cli server info "$1"' _ './my-mcp-server'
/bin/bash -c 'exec mcp_client_cli call "$1" lookup --arg query "$2"' _ '/absolute/path/to/mcp-server' 'example'
```

需要解释器或子命令时，用 `--server-args` 传入由字符串组成的 JSON 数组。每个元素作为一个启动参数原样传递，客户端不会用 Shell 解析。直接运行默认使用当前目录和 `auto` 协议模式。需要旧版握手时加 `--mode legacy`。

```bash
/bin/bash -c 'exec mcp_client_cli request python3 tools/list --server-args "$1"' _ '["-m","my_mcp_server","--stdio"]'
/bin/bash -c 'exec mcp_client_cli server info "$1" --server-args "$2" --mode legacy' _ '/absolute/path/to/serena' '["start-mcp-server","--project-from-cwd","--open-web-dashboard","false"]'
```

`--server-args` 和 `--mode` 仅用于直接启动。已登记的服务使用保存的 `args` 和 `mode`。如果同名注册项存在，想临时指定启动参数，请传入程序路径。注册表读取失败或已登记服务启动失败时，客户端会报告错误，不会改用同名程序。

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

对于 uv tool 安装的服务，可用 `uv tool dir --bin` 查询可执行文件目录。如果希望保存启动配置，把下表中命令的绝对路径填到 `command`，按上面的命令登记为各自的服务 ID。

| 服务 ID 示例 | 可执行文件 | `args` |
| --- | --- | --- |
| `serena` | `serena` | `["start-mcp-server", "--project-from-cwd", "--open-web-dashboard", "false"]` |
| `dev-agent-toolkit-tools` | `dev-agent-toolkit-tools` | `[]` |

按项目使用 Serena 时，可在配置中把 `cwd` 设为项目绝对路径。

## 管理注册表

默认注册表为 `~/.config/mcp-client-cli/mcp-servers.json`。设置 `XDG_CONFIG_HOME` 后，客户端使用 `$XDG_CONFIG_HOME/mcp-client-cli/mcp-servers.json`。要使用独立文件，请在子命令前传入 `--registry <path>`。

`registry list` 列出服务 ID。`registry get` 显示补全默认值后的服务配置。`registry update` 使用完整配置替换该项，`registry remove` 删除该项。

新增、更新或删除服务时，客户端会从整份注册表中省略与默认值相同的配置项，包括显式填写的默认值和空的全局 `default_pass_env`。文件始终保留 `version`、`servers` 和已注册服务的 `identity`。只读查询不会改写文件。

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

## 启动时传递环境变量

客户端在启动服务前从自己的进程环境读取变量。除 SDK 的基础 STDIO 环境外，客户端会合并以下三处指定的变量名。

| 配置位置 | 生效范围 |
| --- | --- |
| 注册表顶层的 `default_pass_env` | 免注册调用和未关闭默认传递的已注册服务 |
| 单个服务配置的 `pass_env` | 按该服务 ID 启动的进程 |
| 命令行 [`--pass-env NAME`](cli.md#临时传递环境变量) | 仅本次启动 |

例如，要让所有服务继承三个代理变量，请在 `mcp-servers.json` 的顶层添加 `default_pass_env`，与 `version`、`servers` 同级。下面是新建文件的示例，已有文件请保留原来的 `servers` 内容。

```json
{
  "version": 1,
  "default_pass_env": ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"],
  "servers": {}
}
```

文件不存在、未配置 `default_pass_env` 或将其设为 `[]` 时，客户端不额外传递全局变量。修改后新会话生效，已打开的会话继续使用原配置。指定 `--registry` 时只读取所选文件中的默认项。

### 为某个服务关闭全局默认项

在 `servers.<服务 ID>.config` 内将 `no_default_pass_env` 设为布尔值 `true`，该服务就会跳过 `default_pass_env`。设为 `false` 或省略该字段时，继续合并全局默认项。不要给布尔值加引号。

例如，在上面的全局代理配置下，以下服务只继承三个代理变量中的 `HTTPS_PROXY`。

```json
{
  "command": "/absolute/path/to/mcp-server",
  "no_default_pass_env": true,
  "pass_env": ["HTTPS_PROXY"]
}
```

如果 `pass_env` 为空且没有指定 `--pass-env`，该服务只获得 SDK 的基础 STDIO 环境。临时显式指定的 `--pass-env` 仍然生效。此开关仅在按注册 ID 调用时生效，直接指定程序路径会跳过该服务的配置。

### 为服务补充变量

仅个别服务需要的凭据应放在该服务的 `pass_env` 名单中。例如，以下服务配置允许 Toolkit 使用 OpenAI 凭据、端点和重试设置，并保留代理绕过规则。

```json
{
  "command": "/absolute/path/to/dev-agent-toolkit-tools",
  "pass_env": [
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_TIMEOUT_MAX_RETRIES",
    "NO_PROXY"
  ]
}
```

从旧版升级时，原先依赖服务声明的变量需要显式指定。已有配置可在保留其他字段的基础上加入 `pass_env`，再用 `registry update` 提交完整配置。临时使用时也可通过 [`--pass-env`](cli.md#临时传递环境变量) 补充，不会改写注册表。

名称区分大小写。需要小写代理变量时，请显式列出对应名称。客户端跳过未设置的变量，保留已设置的空字符串。三处均只接受变量名，请勿填写密钥值或 `NAME=value`。仅将凭据传给可信服务。

[返回文档目录](../README.md#文档)
