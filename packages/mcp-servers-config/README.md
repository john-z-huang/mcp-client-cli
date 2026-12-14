# mcp-servers-config 私有模块

**仅供 MCP 客户端内部使用，请勿单独安装、发布或在其他项目中直接引用。** 应用程序请使用 `mcp_client_protocol_wrap` 导出的 `Registry` 和 `ServerConfig`。

本模块是 uv 工作区成员，有独立的依赖声明和构建产物。`mcp-client-protocol-wrap` 通过工作区依赖引用它。模块只依赖 Pydantic 和 Python 标准库，可以独立运行专项测试。

## 开发和测试

注册表格式、默认值和读写逻辑集中在 [registry_file.py](src/mcp_servers_config/registry_file.py)。[模块入口](src/mcp_servers_config/__init__.py) 导出供包装层使用的接口。从仓库根目录运行隔离测试。

```bash
/bin/bash -c 'exec uv run --locked --isolated --package mcp-servers-config -- python -m unittest discover -s packages/mcp-servers-config/tests -v'
```

## 读取和编辑

省略路径时优先使用 `$XDG_CONFIG_HOME/mcp-client-cli/mcp-servers.json`，未设置时使用 `~/.config/mcp-client-cli/mcp-servers.json`。文件不存在时读取返回空配置，不会创建文件。

`read_registry` 每次返回新的 `RegistryData` 快照。`data.servers` 按服务 ID 保存 `RegisteredServer`，每项包含 `identity` 和 `ServerConfig`。调用 `data.for_launch(entry.config)` 可取得应用默认环境变量名单后的配置。配置中只填写变量名。

`edit_registry` 在文件锁内读取最新配置，正常退出时校验、精简默认值并原子替换文件。读取失败、配置无效或编辑过程抛出异常时，原文件保持不变。调用方可以捕获 `ConfigError` 并检查其 `code`。
