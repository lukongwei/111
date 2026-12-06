# File Rules

## 文件访问

- 原始项目文件保留在项目目录中，Index 只保存定位所需的元数据和结构信息。
- Agent 不得调用 `os.walk()`、`open()` 或等价接口绕过 Gateway 读取任意路径。
- 该规则需要运行时边界配合；不可信 Agent 不得与 Index 在同一无限权限 Python 进程内运行。
- 系统文件、密钥、凭据、Token、私钥和环境变量文件默认属于受保护范围。
- 所有项目必须使用 Git。

## 文件身份

文件身份 ID 与物理路径分离。移动且内容 Hash 唯一匹配的文件保留稳定 ID。当前 Index schema 为版本 9；版本 2/3/4/5/6/7/8 只做结构补齐和版本提升，尚无通用历史迁移工具（v8→v9 例外：`semantic_relations` 加 `generation` 列并重建表，见 `CORE/index/database.py`）。

## 日志

Operation Log、Decision Log、Change Log 和 Token Audit 均采用 append-only 原则。Agent 不得静默改写历史记录。

