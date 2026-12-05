# Logs

## 运行日志

- `LOGS/runtime/application.jsonl`：结构化运行日志，一行一个 JSON。
- 业务审计事实仍保存在 SQLite：`operation_log`、`token_audit`、`decision_log`、`change_log`、`workspace_events`、实验 `trace_events`。
- 默认轮转：5 MB，保留 5 份。
- 查看接口：`GET /api/system/logs?limit=100&level=INFO&component=http`。
- 浏览器入口：系统 → 运行日志。
