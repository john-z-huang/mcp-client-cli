# 安装指南

MCP Client CLI 支持 macOS 和 Linux，要求 Python 3.11 或更高版本。以下命令使用 uv 管理 Python 和命令行工具。根据源码来源选择一种安装方式即可。

## 从本地源码安装

在完整的仓库根目录运行[安装脚本](../scripts/install-to-uv-tool.py)。脚本通过 `uv tool install` 安装 [CLI](../packages/mcp-client-cli/README.md)，同步更新工作区内的 `mcp-client-core` 和 `mcp-servers-config`，然后运行 `mcp-client-cli --help` 验证安装。请保留三个成员的源码目录。

```bash
/bin/bash -c 'exec uv run --managed-python -- scripts/install-to-uv-tool.py'
```

修改源码后再次运行脚本即可更新安装，即使版本号没有变化。加 `--dry-run` 可预览安装和验证步骤，加 `--force` 可强制重装。

## 直接从 GitHub 安装

已安装 Git 和 uv 时，用 `subdirectory` 指定 CLI 的源码目录。uv 会从同一工作区解析核心包和配置包。

```bash
/bin/bash -c 'exec uv tool install --managed-python "$1"' _ 'git+https://github.com/john-z-huang/mcp-client-cli.git#subdirectory=packages/mcp-client-cli'
/bin/bash -c 'exec mcp-client-cli --help'
```

## 安装本地 wheel

[构建工作区发行包](development.md#构建发行包)后，在仓库根目录运行以下命令。CLI、核心包和配置包分别构建，需用两次 `--with` 提供配套的本地 wheel。已有安装时可在 `--managed-python` 后加 `--force`。

```bash
/bin/bash -c '
set -e
cli=$(uv version --short --package mcp-client-cli)
core=$(uv version --short --package mcp-client-core)
config=$(uv version --short --package mcp-servers-config)
exec uv tool install --managed-python \
  --with "dist/mcp_client_core-$core-py3-none-any.whl" \
  --with "dist/mcp_servers_config-$config-py3-none-any.whl" \
  "dist/mcp_client_cli-$cli-py3-none-any.whl"
'
```

## 迁移与 Python 导入

命令行入口已从 `mcp_client_cli` 更名为 `mcp-client-cli`。升级后，请把脚本和工具配置中的可执行程序名改为 `mcp-client-cli`。

默认配置目录已从 `~/.config/dev-agent-toolkit/` 改为 `~/.config/mcp-client-cli/`。如果已有注册表仍在旧目录，请先关闭旧会话，再将 `mcp-servers.json` 和已有的 `mcp-servers.json.lock` 移到新目录，保留原文件权限。目标已有注册表时，请先核对两份配置，避免覆盖。设置了 `XDG_CONFIG_HOME` 时，两个目录都位于该路径下。通过 `--registry` 指定的文件不受影响。

只使用 [Python API](python-api.md) 时，在调用方的 Python 环境中安装 `mcp-client-core` 和 `mcp-servers-config` 两个配套 wheel，然后导入 `mcp_client_core`。使用原有的 `mcp_client_cli` 或 `mcp_client` 顶层接口时，还需在同一环境中安装 CLI 的 wheel。原先位于 `mcp_client_cli.api`、`mcp_client_cli.registry` 等内部子模块的实现已迁至 `mcp_client_core`。

安装完成后，可[直接运行本地服务](servers.md#直接运行本地服务)或使用已有注册项[调用工具](cli.md)。

[返回文档目录](../README.md#文档)
