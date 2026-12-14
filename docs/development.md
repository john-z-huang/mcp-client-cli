# 开发与构建

仓库根目录管理 uv 工作区、共享锁文件、开发工具和安装脚本。工作区包含两个成员，依赖方向为 `mcp-client-cli` → `mcp-servers-config`。以下命令均在仓库根目录运行。

- [`packages/mcp-client-cli`](../packages/mcp-client-cli/README.md) 提供 CLI 和异步 Python API，保留 `mcp_client` 兼容模块。客户端通过 [Registry](../packages/mcp-client-cli/src/mcp_client_cli/registry.py) 管理服务并选择启动目标。
- [`packages/mcp-servers-config`](../packages/mcp-servers-config/README.md) 集中维护注册表格式、默认值和读写规则。它是私有依赖，请勿单独安装、发布或用于其他项目。

CLI 的[适配层](../packages/mcp-client-cli/src/mcp_client_cli/registry_file.py) 只引用 [`mcp_servers_config` 导出的接口](../packages/mcp-servers-config/src/mcp_servers_config/__init__.py)，并将配置错误转换成客户端错误。配置模块不依赖 CLI。修改文件格式或校验规则时，从[配置实现](../packages/mcp-servers-config/src/mcp_servers_config/registry_file.py)及其专项测试入手。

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
/bin/bash -c 'exec uv run --locked --isolated --package mcp-servers-config -- python -m unittest discover -s packages/mcp-servers-config/tests -v'
```

## 构建发行包

```bash
/bin/bash -c 'exec uv build --managed-python --all-packages'
```

uv 将两个成员各自的源码包和 wheel 写入 `dist/`。CLI 的 wheel 只声明对配置模块的依赖。更新配置模块版本时，请同步修改 CLI 的版本约束并刷新 `uv.lock`。分发时请一起提供配套产物，参阅[安装本地 wheel](installation.md#安装本地-wheel)。

[返回文档目录](../README.md#文档)
