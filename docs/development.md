# 开发与构建

仓库根目录管理 uv workspace、开发工具和安装脚本。工作区只有一个可安装的包 `mcp-client-cli`。以下命令均在仓库根目录运行。

- [`packages/mcp-client-cli`](../packages/mcp-client-cli/README.md) 提供 CLI 和异步 Python API，保留 `mcp_client` 兼容模块。客户端通过 [Registry](../packages/mcp-client-cli/src/mcp_client_cli/registry.py) 管理服务并选择启动目标。
- CLI 的私有模块 [`_servers_config`](../packages/mcp-client-cli/src/mcp_client_cli/_servers_config/registry_file.py) 集中维护注册表格式、默认值和读写规则。[`packages/mcp-servers-config`](../packages/mcp-servers-config/README.md) 保存该模块的说明和专项测试。

## 测试与静态检查

根目录的测试入口会运行安装脚本、CLI 和私有配置模块的测试。

```bash
/bin/bash -c 'exec uv run --locked -- python -m unittest discover -s tests -v'
/bin/bash -c 'exec uv run --locked -- ruff check .'
/bin/bash -c 'exec uv run --locked -- ty check'
```

离线测试覆盖双版本工具和能力发现、分页、资源、提示词、补全、多轮输入、进度和取消、配置热更新、会话隔离、子进程回收，以及新版 Tasks 和订阅。

也可以分别运行 CLI 和配置模块的测试。

```bash
/bin/bash -c 'exec uv run --locked --package mcp-client-cli -- python -m unittest discover -s packages/mcp-client-cli/tests -v'
/bin/bash -c 'exec uv run --locked -- python -m unittest discover -s packages/mcp-servers-config/tests -v'
```

## 构建发行包

```bash
/bin/bash -c 'exec uv build --managed-python --package mcp-client-cli'
```

uv 将 CLI 的源码包和 wheel 写入 `dist/`。两种产物都包含 `mcp_client_cli._servers_config`，安装时无需访问仓库中的配置源码。要在本地验证构建产物，请参阅[安装本地 wheel](installation.md#安装本地-wheel)。

[返回文档目录](../README.md#文档)
