# interest_tracker

`interest_tracker` 是用于验收 AI Workspace 检索、Python AST、关系扩展、Context Engine 和 LLM 上下文质量的中小型示例项目。它不是生产系统，只使用 Python 3.11+ 标准库。

## 项目结构

```text
interest_tracker/
├── src/interest_tracker/
│   ├── main.py          CLI 入口
│   ├── config.py        配置与运行参数
│   ├── models.py        领域模型
│   ├── parser.py        文本解析与标签提取
│   ├── scoring.py       兴趣评分与衰减
│   ├── recommender.py   候选排序和推荐解释
│   ├── service.py       用例编排
│   ├── storage.py       JSONL 持久化
│   ├── utils.py         时间、文本和 ID 工具
│   ├── filters.py       相邻过滤逻辑
│   ├── reports.py       汇总报告
│   ├── importers.py     示例数据导入
│   ├── validators.py    输入校验
│   ├── queries.py       复合查询与分组
│   ├── similarity.py    词汇相似度与关系扩展
│   ├── timeline.py      事件时间线分析
│   ├── workflows.py     批量导入与 Context 工作流
│   ├── profiles.py      兴趣画像
│   ├── metrics.py       质量指标
│   ├── weights.py       评分权重
│   ├── benchmarks.py    检索基准与 Context 质量评估
│   └── __init__.py
├── tests/               单元测试
└── data/                本地运行数据目录
```

## 核心数据流

```text
CLI -> Service -> Parser -> Models -> Scoring -> Recommender -> Storage
```

`service.py` 编排创建条目、分析文本、计算分数、生成推荐、查询相似条目、构造 Context Package 和保存记录；`main.py` 只负责 CLI 参数与输出。

`benchmarks.py` 可以在不调用真实 LLM 的情况下运行一组检索问题，检查 Context 是否包含预期词项、是否被截断、推荐结果是否稳定，并导出 JSON 供 GPT 复查。

## 基本使用

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m interest_tracker.main --help
python -m interest_tracker.main add --title "Python AST" --text "Learn AST parsing and code indexing" --tags python,ai
python -m interest_tracker.main recommend --limit 5
python -m interest_tracker.main report
python -m interest_tracker.main profile
python -m interest_tracker.main metrics
python -m interest_tracker.main query --text "Python context"
python -m interest_tracker.main events
python -m interest_tracker.main similar <item-id>
python -m interest_tracker.main context "Explain Python indexing"
python -m interest_tracker.main benchmark --output data/benchmark.json
```

默认数据写入 `data/interests.jsonl`，也可以通过 `--data-file` 指定其他路径。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试覆盖 Parser、Scoring、Recommender、Service、Storage、查询、相似关系、事件时间线、Context Package、工作流、报告和 CLI 的关键行为。

## 设计边界

- 不使用网络服务、数据库服务器、异步框架或第三方库。
- JSONL 只用于让存储行为可观察、可重建，不模拟生产数据库。
- 推荐算法是可解释的确定性规则，不代表真实个性化推荐系统。
- 本项目服务于 AI Workspace 验收，不修改 AI Workspace 本身。
