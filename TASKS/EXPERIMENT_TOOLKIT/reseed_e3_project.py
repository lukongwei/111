"""为 E3 对照组重建一个干净的 ON 臂项目（新库 + 重放 E3-SETUP 语义层）。

背景：2026-12-06 13:47–13:53 另一个会话在 `P-000009` 上跑过一轮，11 个模块的
职责文本被改成"续借版本"，再用它当起点会污染对照。语义表是 append-only，
不能删；所以换一个新库、把 **E3-SETUP 当时的原始命令参数**重放一遍：
内容相同、ID 不同（与 E1 的做法一致）。

用法：

    python TASKS/EXPERIMENT_TOOLKIT/reseed_e3_project.py \
        --source-db C:\\dsh-lab\\e1\\ws\\index.sqlite3 \
        --api http://127.0.0.1:8803 \
        --root C:\\dsh-lab\\e1\\run-22-read-local \
        --name "E3b ON"

重放的不变量：3 goals / 11 modules / 22 implementations / 42 depends_on 边。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def http_post(api: str, path: str, payload: dict) -> dict:
    request = urllib.request.Request(
        api.rstrip("/") + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.loads(response.read().decode("utf-8"))
    if not body.get("ok"):
        raise RuntimeError(f"{path} 失败: {body.get('error')}")
    return body["data"]


def command(api: str, payload: dict) -> dict:
    return http_post(api, "/api/agent/command", payload)


def load_seed(source_db: Path, project_id: str) -> dict:
    connection = sqlite3.connect(source_db)
    connection.row_factory = sqlite3.Row
    goals = [
        {"title": row["title"], "description": row["description"]}
        for row in connection.execute(
            "SELECT g.title, g.description FROM semantic_goals g "
            "JOIN semantic_project_objects o ON o.object_id = g.goal_id "
            "WHERE o.project_id = ? AND o.object_type = 'goal' ORDER BY o.created_at, g.goal_id",
            (project_id,),
        )
    ]
    old_goal_ids = [
        row["object_id"] for row in connection.execute(
            "SELECT object_id FROM semantic_project_objects "
            "WHERE project_id = ? AND object_type = 'goal' ORDER BY created_at, object_id",
            (project_id,),
        )
    ]
    row = connection.execute(
        "SELECT parameters FROM workspace_commands "
        "WHERE project_id = ? AND operation = 'declare_modules' AND status = 'accepted' "
        "ORDER BY created_at LIMIT 1",
        (project_id,),
    ).fetchone()
    if row is None:
        raise RuntimeError("源库里找不到 declare_modules 的原始参数")
    modules = json.loads(row["parameters"])["modules"]
    connection.close()
    return {"goals": goals, "old_goal_ids": old_goal_ids, "modules": modules}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="重放 E3-SETUP 语义层到新库")
    parser.add_argument("--source-db", required=True)
    parser.add_argument("--api", default="http://127.0.0.1:8803")
    parser.add_argument("--root", required=True)
    parser.add_argument("--name", default="E3b ON")
    parser.add_argument("--actor", default="agent-on")
    args = parser.parse_args(argv[1:])

    seed = load_seed(Path(args.source_db), "P-000009")
    print(f"种子：{len(seed['goals'])} goals / {len(seed['modules'])} modules")

    project = http_post(args.api, "/api/console/projects", {"name": args.name, "root_path": args.root})
    pid = project.get("project_id") or (project.get("project") or {}).get("project_id")
    if not pid:
        raise RuntimeError(f"注册响应里没有 project_id: {project}")
    print("project:", pid)

    http_post(args.api, f"/api/console/projects/{pid}/scan", {})
    print("scan ok")
    http_post(args.api, f"/api/console/projects/{pid}/code", {})
    print("index ok")

    new_goal_ids = []
    for goal in seed["goals"]:
        result = command(args.api, {
            "actor": args.actor, "operation": "create_goal", "project_id": pid,
            "parameters": {"title": goal["title"], "description": goal["description"]},
            "reason": "E3B-SETUP: 重放 E3-SETUP 的原始语义层（内容同、ID 不同）",
        })
        new_goal_ids.append(result["target"])
    mapping = dict(zip(seed["old_goal_ids"], new_goal_ids))
    print("goals:", mapping)

    modules = []
    for module in seed["modules"]:
        entry = json.loads(json.dumps(module))  # 深拷贝
        entry["goal_id"] = mapping.get(entry.get("goal_id"), new_goal_ids[0])
        modules.append(entry)
    result = command(args.api, {
        "actor": args.actor, "operation": "declare_modules", "project_id": pid,
        "parameters": {"goal_id": new_goal_ids[0], "modules": modules},
        "reason": "E3B-SETUP: 重放 E3-SETUP 的 11 个模块与实现绑定",
    })
    print("modules declared:", result["target"])

    derived = command(args.api, {
        "actor": args.actor, "operation": "derive_module_relations", "project_id": pid,
        "parameters": {}, "reason": "E3B-SETUP: 按导入图派生依赖",
    })
    data = derived.get("data") or {}
    print("derived:", {k: data.get(k) for k in ("created_count", "retired_count", "reused_count")})

    print(json.dumps({"project_id": pid, "goals": new_goal_ids}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
