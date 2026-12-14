# Python API

按[安装指南](installation.md#迁移与-python-导入)选择依赖。直接使用 MCP 协议时导入 `mcp_client_protocol_impl`。需要注册表、工具自动发现、批处理或会话管理时导入 `mcp_client_protocol_wrap`。安装 CLI 后，原有的 `mcp_client_cli` 和 `mcp_client` 顶层导入也可继续使用。

## 直接建立协议连接

```python
from mcp_client_protocol_impl import ClientOptions, StdioParameters, connect


async def discover_protocol():
    server = StdioParameters(command="./my-mcp-server", args=[])
    async with connect(server, options=ClientOptions()) as client:
        page = await client.request("tools/list")
        return client.protocol_version, client.server_capabilities, page
```

`StdioParameters` 接受 `command`、`args`、`cwd` 和 `env`。连接由 SDK 直接启动，调用方自行确定启动参数与环境。可通过 `ClientOptions` 设置 `mode`、`roots`、`elicitation`、`sampling`、`tasks` 和 `input_timeout`。回调 `on_event`、`on_input` 直接传给 `connect`。

通过 `client.server_info` 和 `client.instructions` 读取服务声明。列表请求每次返回一页，后续请求应在同一连接中传回 `nextCursor`。协议连接支持 [Skills 和 Tasks 扩展](protocol.md)。调用工具前可先查询对应的工具列表，以便 SDK 校验返回值。

## 在同一会话中查询服务和工具

包装层与 CLI 共用[服务查找规则](servers.md#直接运行本地服务)。`execute`、`execute_batch` 和 `open_session` 都接受服务 ID、命令名或可执行文件路径。下面的示例直接启动本地程序，取得服务信息和第一页工具列表。未创建注册表文件时也可以调用。换用已登记的服务时，把路径换成服务 ID 即可。

```python
from mcp_client_protocol_wrap import Registry, open_session


async def discover():
    async with open_session(Registry(), "./my-mcp-server") as session:
        info = await session.request("server/info")
        page = await session.request("tools/list")
        return info, page
```

## 查询 Skill 和显式翻页

`execute`、`Session.request` 和批处理共用[三个扩展方法](protocol.md#skills-扩展)。以下函数只在调用方请求下一页时继续，保留每一页的缓存字段和元数据。空列表也可能带有下一页游标。

```python
async def pages(session, method, **params):
    while True:
        page = await session.request(method, params)
        yield page
        if page.get("nextCursor") is None:
            break
        params["cursor"] = page["nextCursor"]


async def browse():
    async with open_session(Registry(), "dev-agent-toolkit-tools") as session:
        async for page in pages(session, "skills/list"):
            print(page["skills"])
        async for page in pages(
            session, "resources/directory/read", uri="skill://dev-agent-toolkit"
        ):
            print(page["resources"])
```

也可以按 URI 查询未列出的 Skill。`resolve_skill_uri` 从该入口所在的根目录解析相对引用，支持 `skill://` 和其他资源 URI。下面仅演示传输，使用文件前还需由宿主核验内容并取得适用授权。

```python
from mcp_client_protocol_wrap import resolve_skill_uri


async def read_hook():
    async with open_session(Registry(), "dev-agent-toolkit-tools") as session:
        entry = "skill://dev-agent-toolkit/SKILL.md"
        result = await session.request("skills/get", {"uri": entry})
        uri = resolve_skill_uri(result["skill"]["uri"], "hooks/index.md")
        return await session.request("resources/read", {"uri": uri})
```

## 包装层主要接口

| 接口 | 用途 |
| --- | --- |
| `Registry` | 通过 `list`、`get`、`add`、`update` 和 `remove` 管理服务，写入配置时使用 `ServerConfig`。 |
| `execute`、`execute_batch` | 分别执行单次调用和批量调用。 |
| `open_session` | 创建可复用的会话，支持协程回调 `on_event` 和 `on_input`。 |
| `Session.request` | 发送请求并返回原协议结果。 |

直接启动时，可通过 `server_args=["-m", "my_mcp_server"]` 传递启动参数，通过 `mode="legacy"` 选择旧版握手。已登记的服务使用保存的配置。

可在 `ServerConfig` 中保存 `pass_env`，并通过 `no_default_pass_env=True` 让该服务跳过全局默认项。也可在 `execute`、`execute_batch` 或 `open_session` 中传入 `pass_env=["MY_SERVICE_TOKEN"]` 临时补充。客户端在首次请求启动服务时读取当前进程的环境，详见[启动时传递环境变量](servers.md#启动时传递环境变量)。

协议和客户端错误通过带 `code` 的 `ClientError` 报告。调用方可以关闭会话，或取消正在等待请求的异步任务。可用的请求和交互能力取决于[协商的协议版本](protocol.md)。

[返回文档目录](../README.md#文档)
