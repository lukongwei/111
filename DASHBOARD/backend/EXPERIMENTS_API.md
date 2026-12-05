# 实验系统 HTTP API 契约

所有路径都在 `/api/console/experiments` 下，返回统一信封：

```json
{"ok": true, "data": { ... }}
{"ok": false, "error": "错误说明"}
```

错误码：`400` 参数无效 / `403` 权限 / `404` 资源不存在 / `500` 服务器内部错误。

实验与调试数据存放在独立的 Debug Cache（默认 `<Index 数据库同目录>/experiments.sqlite3`），
不写入正式工程状态数据库。

---

## 读取

```text
GET  /api/console/experiments
```

返回 `{"defaults": {...}, "summary": {...}, "experiments": [...]}`。

- `defaults`：Workspace 根目录、Index 数据库路径、Debug Cache 路径、沙箱目录、工作区 commit、
  可选模型、`workspace_modes`、`debug_modes`、默认 repeat/resamples/confidence、
  参考夹具说明与 TODO 列表。
- `summary`：`cache_path`、`cache_schema_version`、`experiment_count`、`run_count`、
  `trace_event_count`、`index_database`、`index_projects`。
- `experiments[]`：实验定义 + `counts`（tasks / runs / trace_events / analyses）+
  `latest_analysis`（analysis_id / created_at / verdict / verdict_label）。

```text
GET  /api/console/experiments/defaults
GET  /api/console/experiments/summary
GET  /api/console/experiments/{experiment_id}
GET  /api/console/experiments/{experiment_id}/analysis
GET  /api/console/experiments/{experiment_id}/analyses
GET  /api/console/experiments/{experiment_id}/reproducibility
GET  /api/console/experiments/{experiment_id}/tasks
GET  /api/console/experiments/{experiment_id}/tasks/{task_id}
GET  /api/console/experiments/{experiment_id}/tasks/{task_id}/runs
GET  /api/console/experiments/{experiment_id}/runs
GET  /api/console/experiments/{experiment_id}/runs/{run_id}
GET  /api/console/experiments/{experiment_id}/runs/{run_id}/trace?limit=
GET  /api/console/experiments/{experiment_id}/export?no_trace=
```

说明：

- `{experiment_id}` 返回实验定义、Task Card 列表、`counts` 与完整 `latest_analysis`
  （包含 `layer1`、`layer2`、`reproducibility`、`trace_fingerprint`）。
- `/analysis` 在没有分析结果时返回 `404`；GUI 使用 `{experiment_id}` 里的 `latest_analysis`。
- `/analyses` 返回该实验的全部分析历史（只追加，不覆盖）。
- `/reproducibility` 返回受控变量校验：`verified`、`checks[]`、`prompt_hashes`、`experiment`。
- `/tasks` 返回 `{"tasks": [...配对对照...], "task_cards": [...]}`。
- `/tasks/{task_id}` 返回 `{"task", "runs", "comparison", "prompt_hashes"}`。
- `/runs?task_id=` 可按 Task 过滤；`{run_id}` 全局唯一。
- `/trace?limit=`（1–5000，默认全部）返回 `{"run_id", "condition", "task_id",
  "debug_enabled", "event_count", "events": [...]}`。Debug OFF 的 Run 返回 `event_count = 0`。
- `/export` 返回完整实验数据（experiment / tasks / runs / analyses / trace_events /
  trace_fingerprint），默认包含原始 Trace；加 `no_trace=1` 可只导出元数据。

---

## 写入

```text
POST /api/console/experiments
```

```json
{
  "experiment_id": "可选，默认自动生成 EXP-xxxx",
  "name": "必填",
  "description": "",
  "model": "reference-replay-agent",
  "model_parameters": {"temperature": 0,
                       "input_price_per_mtok": 1.0,
                       "output_price_per_mtok": 2.0},
  "repository": "PROJECTS/experiment_target",
  "git_commit": "可选；提供后运行前必须与仓库 HEAD 一致",
  "workspace_conditions": ["baseline", "workspace"],
  "repeat_count": 1,
  "seed": 0
}
```

```text
POST /api/console/experiments/{experiment_id}/tasks
```

```json
{
  "task_id": "可选，默认自动生成 T-xxxx",
  "title": "必填",
  "prompt": "必填：实验真正发送给 Agent 的任务文本",
  "acceptance_criteria": "python -m unittest discover -s tests 全部通过",
  "repository": "可选，默认继承实验",
  "commit": "可选，默认继承实验",
  "category": "bugfix",
  "difficulty": "easy",
  "reference_plan": {"steps": [{"tool": "list_files", "args": {"pattern": "**/*.py"}}]}
}
```

`reference_plan` 只是内置参考夹具使用的实验配置，**不是 Prompt 的一部分**，
永远不会发送给 Agent；真实 Agent 会忽略它。

```text
POST /api/console/experiments/{experiment_id}/run
```

```json
{
  "workspace_mode": "off | on | both",
  "debug_mode": "on | off",
  "repeat_count": 3,
  "seed": 20260101,
  "max_steps": 40,
  "task_ids": ["T001"],
  "agent_command": ["python", "my_agent.py"],
  "command_timeout": 300,
  "reset_workspace": true,
  "refresh_snapshot": false
}
```

- `workspace_mode = both` 时，对每个 Task 依次运行 `Baseline × N` 与 `Workspace × N`，
  并自动建立配对关系；运行结束后自动执行 Analyzer。
- 唯一自变量是 Workspace 是否可用；`workspace_mode` / `debug_mode` 都必须是结构化枚举，
  非法值返回 `400`。
- `agent_command` 为空时使用内置确定性参考 Agent；提供时按 `SubprocessAgent` 协议运行。
- 返回：`{"experiment_id", "workspace_setting", "debug_setting", "repeat_count",
  "conditions", "task_count", "pinned_commit", "source_repository", "executor",
  "run_count", "runs": [...], "analysis": {...}}`。

```text
POST /api/console/experiments/{experiment_id}/analyze
```

```json
{"resamples": 10000, "confidence": 0.95, "seed": 20260101, "statistic": "mean"}
```

返回新的 `AnalysisResult`（只追加；重复分析会保留历史）。

```text
POST /api/console/experiments/{experiment_id}/delete
```

删除该实验的全部实验数据（Task / Run / Trace / Analysis）。
这是唯一允许移除原始 Trace 的路径；Analyzer 使用的只读连接物理上无法执行删除。
返回 `{"experiment_id", "deleted": {"tasks", "runs", "trace_events", "analyses"}}`。

---

## 子进程 Agent 协议

`agent_command` 启动的进程通过环境变量获得：

```text
EXPERIMENT_TASK_FILE     任务包 JSON 路径（输入）
EXPERIMENT_RESULT_FILE   结果 JSON 路径（输出）
EXPERIMENT_RUN_ID / EXPERIMENT_CONDITION
WORKSPACE_ENABLED        1 / 0
DEBUG_ENABLED            1 / 0
```

任务包字段：`run_id, task_id, prompt, condition, workspace_enabled, project_id, work_root,
model, model_parameters, seed, max_steps, tools, created_at`。

结果文件：

```json
{
  "success": true,
  "failure_reason": "",
  "test_result": "passed",
  "steps": 7,
  "tool_calls": 9,
  "input_tokens": 1200,
  "output_tokens": 300,
  "final_message": "",
  "changed_files": ["src/app.py"],
  "trace": [
    {"event_type": "RunStarted", "source": "agent", "payload": {}, "duration_ms": null}
  ]
}
```

`success` / `failure_reason` / `changed_files` 的权威来源仍是运行器：
`changed_files` 由 Runner 在 Run 前后对工作副本做内容哈希对比得出，
结果文件里的同名字段不会被采信。

TODO：子进程的工具权限目前只有应用层声明（环境变量），没有 OS 级强制。
