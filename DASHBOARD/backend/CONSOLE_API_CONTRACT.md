# Workspace Console API Contract (frozen for parallel work)

All console endpoints are under `/api/console/...` and return:

- success: `{"ok": true, "data": ...}`
- error: HTTP 400/404/500 and `{"ok": false, "error": "简体中文错误"}`

The server uses UTF-8 JSON (`ensure_ascii=false`). The browser never calls SQLite or reads project files directly.

## Projects and code browser

| Method | Path | Body / query | `data` payload |
| --- | --- | --- | --- |
| GET | `/api/console/projects` | - | `{"projects": [ProjectView]}` |
| POST | `/api/console/projects` | `{name, root_path}` | `{"project": {...}, "status": {...}}` |
| GET | `/api/console/projects/{pid}/status` | - | `{"status": {...}, "counts": {...}}` |
| POST | `/api/console/projects/{pid}/scan` | - | `{"scan": {...}, "status": {...}}` |
| POST | `/api/console/projects/{pid}/code` | - | `{"index": {...}, "status": {...}, "counts": {...}}` |
| GET | `/api/console/projects/{pid}/files` | `include_deleted=0/1` | `{"files": [...]}` |
| GET | `/api/console/projects/{pid}/symbols` | `query`, `limit` | `{"symbols": [...]}` |
| GET | `/api/console/projects/{pid}/search` | `query`, `mode=text/name/path/metadata`, `limit` | `{"results": [...]}` |
| GET | `/api/console/projects/{pid}/module-proposals` | `paths`, `include_tests`, `max_files`, `target_lines`, `max_lines`, `max_tokens`, `resolution` | read-only module-boundary proposal |
| GET | `/api/console/projects/{pid}/uml` | `max_nodes` | Chinese UML view models: semantic trace, module components, file dependencies |
| POST | `/api/console/projects/{pid}/modules/{mid}/tasks` | `{actor, task_text, max_items?}` | `{"task": ModuleTask}` |
| GET | `/api/console/module-tasks/{task_id}` | - | `{"task": ModuleTask}` |
| POST | `/api/console/module-tasks/{task_id}/evidence` | evidence fields | `{"evidence": ModuleEvidence}` |
| POST | `/api/console/module-tasks/{task_id}/complete` | `{actor, evidence_summary?}` | `{"checkpoint": ModuleCheckpoint}` |
| GET | `/api/console/projects/{pid}/module-checkpoints` | `limit` | `{"checkpoints": [...]}` |
| POST | `/api/console/module-checkpoints/{checkpoint_id}/decision` | `{actor, decision, reason}` | `{"checkpoint": decision result}` |
| GET | `/api/console/projects/{pid}/objects/{object_id}` | - | `{object, relations, symbols, content, semantic}` |

`ProjectView` includes `project_id,name,root_path,created_at,updated_at,status,counts`.
`status` includes the existing IndexService.status fields plus active/deleted counts.
`counts` includes `files,symbols,relations`.
`object_detail` must go through `ContextGateway` for object description/relations/read. `semantic` is optional but present when a semantic implementation is connected.

## Semantic layer

All semantic endpoints require `project_id` even where the underlying semantic object is project-scoped.

| Method | Path | Body / query | `data` payload |
| --- | --- | --- | --- |
| GET | `/api/console/projects/{pid}/semantic/search` | `query`, `limit` | `{"results": [SemanticHit]}` |
| GET | `/api/console/projects/{pid}/semantic/objects` | `type=problem|goal|module|implementation` | `{"objects": [...]}` |
| POST | `/api/console/projects/{pid}/semantic/problems` | problem fields | `{"object": {...}}` |
| POST | `/api/console/projects/{pid}/semantic/goals` | `{title,description,provenance?}` | `{"object": {...}}` |
| POST | `/api/console/projects/{pid}/semantic/modules` | module fields + `primary_goal_id` | `{"object": {...}}` |
| POST | `/api/console/projects/{pid}/semantic/tags` | `{object_type,object_id,tag,rationale,provenance,actor}` | `{"tag": {...}}` |
| PUT | `/api/console/projects/{pid}/semantic/tags/{tag_id}` | `{tag,rationale,provenance,actor}` | `{"tag": {...}}` |
| GET | `/api/console/projects/{pid}/semantic/tags` | `object_type`, `object_id` | `{"tags": [...]}` |
| POST | `/api/console/projects/{pid}/semantic/annotations` | annotation fields + actor | `{"annotation_id": n, "annotation": {...}}` |
| PUT | `/api/console/projects/{pid}/semantic/annotations/{annotation_id}` | `meaning,rationale,provenance,actor,trigger,gap,response` | `{"annotation": {...}}` |
| GET | `/api/console/projects/{pid}/semantic/annotations` | `object_type`, `object_id` | `{"annotations": [...]}` |
| POST | `/api/console/projects/{pid}/semantic/relations` | relation fields + actor | `{"relation": {...}}` |
| GET | `/api/console/projects/{pid}/semantic/relations` | `object_type`, `object_id` | `{"relations": [...]}` |
| GET | `/api/console/projects/{pid}/semantic/history` | `object_type`, `object_id` | `{"history": [...]}` |
| GET | `/api/console/projects/{pid}/semantic/drift` | - | `{"drift": [...]}` |
| GET | `/api/console/projects/{pid}/semantic/modules/{mid}/meaning` | - | `ModuleMeaning` |
| GET | `/api/console/projects/{pid}/semantic/goals/{gid}/modules` | - | `{"goal": {...}, "modules": [...], "implementations": [...], "tags": [...], "annotations": [...], "history": [...]}` |
| GET | `/api/console/projects/{pid}/semantic/problems/{problem_id}/chain` | - | `{"problem": {...}, "goals": [...], "modules": [...], "implementations": [...]}` |
| GET | `/api/console/projects/{pid}/semantic/modules/{mid}/problem-chain` | - | `{"module": {...}, "primary_goal": {...}, "goals": [...], "problems": [...], "implementations": [...]}` |

`SemanticHit` shape: `{object_type, object_id, title, score, reason, snippet, module_id?}`.
`ModuleMeaning` shape: `{module, primary_goal, goals, tags, annotations, relations, problem_chain, history, implementations, review_required}`.
Tag rows include `tag_id,object_type,object_id,tag,rationale,provenance,actor,state,created_at,updated_at`.
Annotation rows include the existing semantic_annotations columns plus `actor` (map `created_by`) and `review_required`.
Relations include existing `semantic_relations` columns.

## Context and system

| Method | Path | Body / query | `data` payload |
| --- | --- | --- | --- |
| POST | `/api/console/projects/{pid}/context` | `{task, max_items}` | raw `ContextPackage`: `{task,project_id,items,total_tokens}` |
| GET | `/api/system/overview` | - | database/project/file/symbol/relation/semantic/audit/scan/gateway counters |
| GET | `/api/system/health` | - | `{"issues": [...], "counts": {...}}` |
| GET | `/api/system/audit` | `limit` | `{"operations": [...], "tokens": [...], "decisions": [...], "changes": [...]}` |
| GET | `/api/system/logs` | `limit`, `level?`, `component?` | `{"logs": [JSONL event...], "path": "..."}` |
| GET | `/api/system/status` | - | `{"workspace": {...}, "database": {...}, "projects": [...]}` |

All Chinese UI text is supplied by the frontend. API error strings may be Chinese or technical; frontend must render them in an error region and also provide a Chinese fallback.