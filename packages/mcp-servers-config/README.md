# mcp-servers-config 私有模块

配置模块只随 `mcp-client-cli` 发行，没有独立的安装入口、版本或构建产物。应用程序请使用 `mcp_client_cli` 导出的 `Registry` 和 `ServerConfig`。

## 开发和测试

本目录保存配置模块的说明和专项测试。修改注册表格式或读写逻辑时，请编辑 CLI 内的 [registry_file.py](../mcp-client-cli/src/mcp_client_cli/_servers_config/registry_file.py)。从仓库根目录运行测试。

```bash
/bin/bash -c 'exec uv run --locked -- python -m unittest discover -s packages/mcp-servers-config/tests -v'
```

## 读取和编辑

省略路径时优先使用 `$XDG_CONFIG_HOME/mcp-client-cli/mcp-servers.json`，未设置时使用 `~/.config/mcp-client-cli/mcp-servers.json`。文件不存在时读取返回空配置，不会创建文件。

`read_registry` 每次返回新的 `RegistryData` 快照。`data.servers` 按服务 ID 保存 `RegisteredServer`，每项包含 `identity` 和 `ServerConfig`。调用 `data.for_launch(entry.config)` 可取得应用默认环境变量名单后的配置。配置中只填写变量名。

`edit_registry` 在文件锁内读取最新配置，正常退出时校验、精简默认值并原子替换文件。读取失败、配置无效或编辑过程抛出异常时，原文件保持不变。调用方可以捕获 `ConfigError` 并检查其 `code`。
