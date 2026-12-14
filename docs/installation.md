# 安装指南

MCP Client CLI 支持 macOS 和 Linux，要求 Python 3.11 或更高版本。以下命令使用 uv 管理 Python 和命令行工具。根据源码来源选择一种安装方式即可。

## 从本地源码安装

在完整的仓库根目录运行[安装脚本](../scripts/install-to-uv-tool.py)。脚本通过 `uv tool install` 安装 [CLI](../packages/mcp-client-cli/README.md) 并同步更新工作区内的配置依赖，然后运行 `mcp-client-cli --help` 验证安装。请保留两个成员的源码目录，勿单独安装或使用 `mcp-servers-config`。

```bash
/bin/bash -c 'exec uv run --managed-python -- scripts/install-to-uv-tool.py'
```

修改源码后再次运行脚本即可更新安装，即使版本号没有变化。加 `--dry-run` 可预览安装和验证步骤，加 `--force` 可强制重装。

## 直接从 GitHub 安装

已安装 Git 和 uv 时，用 `subdirectory` 指定 CLI 的源码目录。uv 会从同一工作区解析私有配置依赖。

```bash
/bin/bash -c 'exec uv tool install --managed-python "$1"' _ 'git+https://github.com/john-z-huang/mcp-client-cli.git#subdirectory=packages/mcp-client-cli'
/bin/bash -c 'exec mcp-client-cli --help'
```

## 安装本地 wheel

[构建工作区发行包](development.md#构建发行包)后，在仓库根目录运行以下命令。CLI 的 wheel 不包含配置模块源码，需用 `--with` 同时提供配套的本地 wheel。已有安装时可在 `--managed-python` 后加 `--force`。

```bash
/bin/bash -c 'cli=$(uv version --short --package mcp-client-cli) && config=$(uv version --short --package mcp-servers-config) && exec uv tool install --managed-python --with "dist/mcp_servers_config-$config-py3-none-any.whl" "dist/mcp_client_cli-$cli-py3-none-any.whl"'
```

## 迁移与 Python 导入

命令行入口已从 `mcp_client_cli` 更名为 `mcp-client-cli`。升级后，请把脚本和工具配置中的可执行程序名改为 `mcp-client-cli`。Python 导入名仍为 `mcp_client_cli`。

默认配置目录已从 `~/.config/dev-agent-toolkit/` 改为 `~/.config/mcp-client-cli/`。如果已有注册表仍在旧目录，请先关闭旧会话，再将 `mcp-servers.json` 和已有的 `mcp-servers.json.lock` 移到新目录，保留原文件权限。目标已有注册表时，请先核对两份配置，避免覆盖。设置了 `XDG_CONFIG_HOME` 时，两个目录都位于该路径下。通过 `--registry` 指定的文件不受影响。

使用 [Python API](python-api.md) 时，在调用方的 Python 环境中一并安装两个配套 wheel，然后导入 `mcp_client_cli`。原有的 `mcp_client` 导入路径仍可使用。

安装完成后，可[直接运行本地服务](servers.md#直接运行本地服务)或使用已有注册项[调用工具](cli.md)。

[返回文档目录](../README.md#文档)
