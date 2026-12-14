# Python API

在调用方的 Python 环境中[安装项目](installation.md)，并在[服务注册表](servers.md)中登记服务。Python 包和命令行共用注册表及请求逻辑。

## 在同一会话中查询服务和工具

示例中的 `registry_path` 指向注册表文件，`local` 是已登记的服务 ID。调用 `await discover(registry_path)` 可取得服务信息和第一页工具列表。

```python
from mcp_client_cli import Registry, open_session


async def discover(registry_path):
    registry = Registry(registry_path)
    async with open_session(registry, "local") as session:
        info = await session.request("server/info")
        page = await session.request("tools/list")
        return info, page
```

## 主要接口

| 接口 | 用途 |
| --- | --- |
| `Registry` | 通过 `list`、`get`、`add`、`update` 和 `remove` 管理服务，写入配置时使用 `ServerConfig`。 |
| `execute`、`execute_batch` | 分别执行单次调用和批量调用。 |
| `open_session` | 创建可复用的会话，支持协程回调 `on_event` 和 `on_input`。 |
| `Session.request` | 发送请求并返回原协议结果。 |

协议和客户端错误通过带 `code` 的 `ClientError` 报告。调用方可以关闭会话，或取消正在等待请求的异步任务。可用的请求和交互能力取决于[协商的协议版本](protocol.md)。

[返回文档目录](../README.md#文档)
