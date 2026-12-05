"""Generate a read-only module-boundary proposal from existing Workspace facts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE.common.config import load_config
from CORE.index import IndexDatabase
from CORE.kernel import WorkspaceKernel


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _markdown(result: dict[str, object]) -> str:
    summary = result["summary"]
    algorithm = result["algorithm"]
    limits = result["limits"]
    lines = [
        "# AI Workspace 模块边界建议",
        "",
        f"- 生成时间：{datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"- 项目：`{result['project_id']}`",
        "- 性质：只读建议，不写入语义层，不自动重构代码。",
        "",
        "## 算法与约束",
        "",
        f"- 方法：`{algorithm['name']}`",
        f"- 说明：{algorithm['description']}",
        f"- 分辨率：`{algorithm['resolution']}`",
        f"- 文件上限：`{limits['max_files_per_module']}`",
        f"- 目标行数：`{limits['target_lines_per_module']}`",
        f"- 硬行数上限：`{limits['max_lines_per_module']}`",
        f"- Token 上限：`{limits['max_tokens_per_module']}`",
        "",
        "## 汇总",
        "",
        f"- 文件节点：{summary['node_count']}",
        f"- 关系边：{summary['edge_count']}",
        f"- 建议模块：{summary['module_count']}",
        f"- 总行数：{summary['total_lines']}",
        f"- 估算 Token：{summary['estimated_tokens']}",
        f"- 模块度：{summary['modularity']}",
        f"- 平均内聚度：{summary['average_cohesion']}",
        f"- 平均耦合度：{summary['average_coupling']}",
        "",
        "## 建议模块",
        "",
    ]
    for module in result["modules"]:
        lines.extend([
            f"### {module['module_key']} · {module['suggested_name']}",
            "",
            f"- 职责：{module['responsibility']}",
            f"- 规模：{module['file_count']} 个文件 / {module['line_count']} 行 / 约 {module['estimated_tokens']} Token",
            f"- 内聚度：{module['cohesion']}；耦合度：{module['coupling']}",
            f"- 内部权重：{module['internal_weight']}；外部权重：{module['external_weight']}",
            f"- 超限：{'是' if module['over_limit'] else '否'}",
            "- 边界理由：",
        ])
        for reason in module["rationale"]:
            lines.append(f"  - {reason}")
        if module.get("existing_module_overlaps"):
            lines.append("- 与现有语义模块的重叠：")
            for overlap in module["existing_module_overlaps"]:
                lines.append(
                    f"  - {overlap['name']}（{overlap['module_id']}）：{overlap['overlap_files']} 个文件，{overlap['overlap_ratio']:.0%}"
                )
        lines.append("- 文件：")
        for item in module["files"]:
            lines.append(f"  - `{item['path']}`（{item['lines']} 行）")
        if module["evidence"]:
            lines.append("- 主要关系证据：")
            for evidence in module["evidence"]:
                lines.append(
                    f"  - `{evidence['source']}` ↔ `{evidence['target']}`："
                    f"{evidence['relations']}，权重 {evidence['weight']}"
                )
        lines.append("")
    warnings = result.get("warnings") or []
    if warnings:
        lines.extend(["## 警告", ""])
        for warning in warnings:
            lines.append(f"- {warning}")
        lines.append("")
    lines.extend([
        "## 如何落库",
        "",
        "本报告不会自动写入语义层。请人工确认 `goal_id`、模块名称、职责和边界理由后，使用 WorkspaceKernel 的 `declare_modules` 命令写入。",
        "",
        f"```text\n{_json(result['apply_hint'])}\n```",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Propose module boundaries from the existing Index graph")
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--paths", default="", help="逗号分隔的项目相对路径前缀，例如 CORE,DASHBOARD")
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--max-files", type=int, default=6)
    parser.add_argument("--target-lines", type=int, default=1500)
    parser.add_argument("--max-lines", type=int, default=2000)
    parser.add_argument("--max-tokens", type=int, default=30000)
    parser.add_argument("--resolution", type=float, default=1.0)
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    root = ROOT
    config = load_config(root)
    prefixes = [item.strip() for item in args.paths.split(",") if item.strip()] or None
    with IndexDatabase(config.index_database) as database:
        result = WorkspaceKernel(database).propose_modules(
            args.project_id,
            path_prefixes=prefixes,
            include_tests=args.include_tests,
            max_files_per_module=args.max_files,
            target_lines_per_module=args.target_lines,
            max_lines_per_module=args.max_lines,
            max_tokens_per_module=args.max_tokens,
            resolution=args.resolution,
        )

    text = _json(result) if args.json else _markdown(result)
    if args.output is not None:
        output = args.output if args.output.is_absolute() else root / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
        print(output)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
