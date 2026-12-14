# 开发与构建

仓库根目录管理 uv 工作区、共享锁文件、开发工具和安装脚本。三个成员的依赖方向为 `mcp-client-cli` → `mcp-client-core` → `mcp-servers-config`。以下命令均在仓库根目录运行。

- [`packages/mcp-client-cli`](../packages/mcp-client-cli/README.md) 在 [arguments.py](../packages/mcp-client-cli/src/mcp_client_cli/arguments.py) 中解析参数和输入数据。[cli.py](../packages/mcp-client-cli/src/mcp_client_cli/cli.py) 将解析后的命令交给核心包，输出 JSON 结果和事件，设置退出码。包入口保留原有的 Python 导入方式。
- [`packages/mcp-client-core`](../packages/mcp-client-core/README.md) 在 [commands.py](../packages/mcp-client-core/src/mcp_client_core/commands.py) 中执行命令，负责注册表操作、协议通信、进程和会话管理、批处理及异步 Python API。核心包不依赖 CLI。
- [`packages/mcp-servers-config`](../packages/mcp-servers-config/README.md) 集中维护注册表格式、默认值和读写规则。它是私有依赖，请勿单独安装、发布或用于其他项目。

核心包通过 [Registry](../packages/mcp-client-core/src/mcp_client_core/registry.py) 管理服务并选择启动目标。[配置适配层](../packages/mcp-client-core/src/mcp_client_core/registry_file.py) 只引用 [`mcp_servers_config` 导出的接口](../packages/mcp-servers-config/src/mcp_servers_config/__init__.py)，并将配置错误转换成客户端错误。修改文件格式或校验规则时，从[配置实现](../packages/mcp-servers-config/src/mcp_servers_config/registry_file.py)及其专项测试入手。

## 测试与静态检查

根目录的测试入口会检查安装脚本和 Python 导入兼容性，并运行三个包的测试。CLI 和核心包共用[离线测试服务](../tests/fixtures/mcp_client_stdio.py)。

```bash
/bin/bash -c 'exec uv run --locked -- python -m unittest discover -s tests -v'
/bin/bash -c 'exec uv run --locked -- ruff check .'
/bin/bash -c 'exec uv run --locked -- ty check'
```

离线测试覆盖双版本工具和能力发现、分页、资源、提示词、补全、多轮输入、进度和取消、配置热更新、会话隔离、子进程回收，以及新版 Tasks 和订阅。

也可以在各自的隔离环境中运行测试。

```bash
/bin/bash -c 'exec uv run --locked --isolated --package mcp-client-cli -- python -m unittest discover -s packages/mcp-client-cli/tests -v'
/bin/bash -c 'exec uv run --locked --isolated --package mcp-client-core -- python -m unittest discover -s packages/mcp-client-core/tests -v'
/bin/bash -c 'exec uv run --locked --isolated --package mcp-servers-config -- python -m unittest discover -s packages/mcp-servers-config/tests -v'
```

## 构建发行包

```bash
/bin/bash -c 'exec uv build --managed-python --all-packages'
```

uv 将三个成员各自的源码包和 wheel 写入 `dist/`。更新核心包版本时，请同步修改 CLI 的依赖约束。更新配置模块版本时，请同步修改核心包的依赖约束。修改后刷新 `uv.lock`。分发 CLI 时请一起提供三个配套产物，参阅[安装本地 wheel](installation.md#安装本地-wheel)。

CLI 的[构建钩子](../packages/mcp-client-cli/hatch_build.py) 在构建时读取 Git `HEAD`。源码包中的 `GIT_COMMIT` 会随构建传入 wheel 的元数据，直接构建 wheel 和可编辑安装也会记录提交。[`--version`](cli.md#查看版本) 显示这次构建所用的提交，未提交的修改不会改变哈希。

[返回文档目录](../README.md#文档)
