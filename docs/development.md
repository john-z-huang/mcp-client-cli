# 开发与构建

在 Git 仓库根目录运行以下命令。测试和静态检查使用 `uv.lock` 锁定的项目环境。

## 测试与静态检查

```bash
/bin/bash -c 'exec uv run --locked -- python -m unittest discover -s tests -v'
/bin/bash -c 'exec uv run --locked -- ruff check .'
/bin/bash -c 'exec uv run --locked -- ty check'
```

离线测试覆盖双版本工具和能力发现、分页、资源、提示词、补全、多轮输入、进度和取消、配置热更新、会话隔离、子进程回收，以及新版 Tasks 和订阅。

## 构建发行包

```bash
/bin/bash -c 'exec uv build --managed-python'
```

uv 将源码包和 wheel 写入 `dist/`。要在本地验证构建产物，请参阅[安装本地 wheel](installation.md#安装本地-wheel)。

[返回文档目录](../README.md#文档)
