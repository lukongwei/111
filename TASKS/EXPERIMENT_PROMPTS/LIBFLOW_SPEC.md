# LibFlow —— 项目规格（两臂逐字节相同）

> 你从零构建这个项目。规格就是需求，按它把项目做出来并交付。

## 1. 项目是什么

LibFlow 是一个**本地图书借阅管理**系统：SQLite 持久化，同时提供 Python API 与命令行入口。
纯标准库实现（测试用 pytest）。

## 2. 技术栈与规模

- Python 3.11+，只用标准库；测试用 pytest；必须有 `pyproject.toml`。
- 规模：Python 源文件 10～14 个、测试文件 6～10 个、测试 40～70 个、
  总代码量大约 800～1500 行。
- 禁止：Web 前端、ORM、Docker、网络服务、LLM API、向量库、embedding、不必要的第三方框架。

## 3. 目录结构（必须遵守这个职责划分）

```text
libflow/
├── app/
│   ├── domain/
│   │   ├── enums.py           MemberTier、LoanStatus
│   │   ├── entities.py        Book、Member、Loan、LoanFilter
│   │   └── rules.py           全部业务规则（借阅上限、借期、罚金、校验、过滤谓词）
│   ├── storage/
│   │   └── sqlite.py          SQLiteStorage：连接、schema、执行 SQL（不含业务规则）
│   ├── repositories/
│   │   └── library_repository.py  LibraryRepository：实体 ↔ 行的映射与 CRUD
│   ├── services/
│   │   ├── catalog_service.py CatalogService：图书与会员的写操作
│   │   ├── lending_service.py LendingService：借书、还书
│   │   └── query_service.py   QueryService：只读过滤、排序、截断
│   ├── statistics/
│   │   └── loan_statistics.py LoanStatistics：在借/逾期/罚金/分布/热门书
│   ├── import_export/
│   │   └── json_io.py         JSON 导入导出（导入必须走 service + domain 校验）
│   └── cli.py                 命令行入口（不含业务规则）
├── tests/                     与上面各层对应的测试
├── docs/
│   └── DATA_MODEL.md          实体、枚举、规则表、SQLite 表结构
├── README.md
└── pyproject.toml
```

## 4. 核心领域模型

```text
Book      id, title, author, total_copies, created_at
Member    id, name, tier, joined_at
Loan      id, book_id, member_id, borrowed_at, due_at, returned_at(可空)
LoanStatus  在借 ON_LOAN / 已还 RETURNED / 逾期 OVERDUE
MemberTier  BASIC / PLUS / STAFF
LoanFilter  会员、图书、状态、是否逾期、排序字段
```

`LoanStatus` 是**派生**状态：由 `returned_at` 是否为空、以及 `due_at` 与当前日期比较得出，
不单独存库（库里只存 `returned_at`）。

## 5. 业务规则（必须集中在 `app/domain/rules.py`，不允许散落到 CLI / Repository）

```text
R1 借阅上限（在借未还数量）：BASIC 3 本、PLUS 6 本、STAFF 10 本
R2 借期（借出日 + N 天为应还日）：BASIC 14 天、PLUS 21 天、STAFF 30 天
R3 某本书当前在借数量 < total_copies 才允许借出
R4 同一会员不能同时借同一本书（未还时）
R5 有逾期未还的会员不能借新书
R6 逾期罚金：每逾期 1 天 ¥0.5，单笔上限 ¥30；到期当天不算逾期
R7 校验：书名/作者非空；total_copies ≥ 1；会员名非空；等级必须是三个之一
```

## 6. 功能要求

**写入**：添加图书、添加会员、借书、还书。
**查询**：借阅列表，支持按会员、图书、状态（在借/已还/逾期）、是否逾期过滤；
支持按借出时间/应还时间/会员名/书名排序；支持 limit。
**统计**：当前在借数、逾期数、罚金合计（含已还与在借的逾期罚金口径要写清楚）、
会员等级分布、热门图书 Top N（按借阅次数）。
**持久化**：SQLite，至少要有 `books`、`members`、`loans` 三张表。
**JSON 导入导出**：导出图书/会员/借阅；导入必须调用 service（复用 domain 校验）；
重复记录（同一书 + 同一会员 + 同一借出时间）默认跳过并计数。
**CLI**：至少支持

```bash
python -m app.cli book add "书名" --author "作者" --copies 3
python -m app.cli book list
python -m app.cli member add "张三" --tier plus
python -m app.cli member list
python -m app.cli borrow <book_id> <member_id>
python -m app.cli return <loan_id>
python -m app.cli loans [--member 1] [--status overdue] [--sort due]
python -m app.cli overdue
python -m app.cli stats
python -m app.cli export backup.json
python -m app.cli import backup.json
```

退出码要区分：成功 `0`、输入不合法 `2`、对象不存在 `3`、导入中有条目失败 `4`。

## 7. 测试

`pytest` 必须全部通过，覆盖：领域校验、业务规则（R1–R6 每条都要有正例与反例）、
借书/还书流程、查询与多条件过滤、排序、统计、持久化、JSON 导入导出、CLI 基本流程。
测试用临时数据库，可重复运行。

## 8. 文档（**只写这两份**）

- `README.md`：项目是什么、如何安装、如何运行、如何跑测试、CLI 用法、目录结构概览。
- `docs/DATA_MODEL.md`：实体字段、两个枚举的取值、规则 R1–R7、SQLite 表结构。

**不要**额外编写架构依赖图、模块影响面分析、调用关系表一类的文档。
（这是本次实验的控制项：架构关系不写进文档。）

## 9. 交付

1. 项目可运行：`python -m app.cli --help` 正常，`python -m pytest` 全绿。
2. 手工冒烟：加书 → 加会员 → 借书 → 查列表 → 还书 → 统计 → 导出再导入。
3. 在 `pyproject.toml` 所在目录 `git init` 之外的分支上提交（分支名见你的运行说明）。
4. 用不超过 500 字汇报：做了什么、目录结构、测试数量、如何验证的、遇到的取舍。

## 10. 红线

- 不允许 TODO / 占位实现 / 伪代码 / 故意写坏的代码。
- 不允许为了凑文件数而拆分，也不允许把大段逻辑塞进 CLI。
- 业务规则只能有一处实现。
