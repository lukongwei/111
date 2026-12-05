"""引导一个可以立刻运行的 Workspace A/B 对照实验演示。

它串联验收链路：

```text
创建 Experiment → 创建固定 Task Card → Workspace OFF 运行 → Workspace ON 运行
→ 记录 Run 与 Trace → Analyzer 配对 + Bootstrap 95% CI → 打印对照结果
```

实验对象是夹具项目 ``PROJECTS/experiment_target``（批量折扣缺陷）。
Runner 不会修改它：每个 Task 先在 ``PROJECTS/_experiment_sandbox/`` 下冻结
pristine 快照，再在 ``work`` 副本里运行，每次 Run 前自动恢复。

关于内置 Agent 的重要说明：

    内置 Agent 是确定性参考夹具（``reference-replay-agent``）。本仓库没有 LLM
    Provider，所以它重放 Task Card 上的 ``reference_plan``，用来验证实验基础设施。
    它产生的数字**不能**作为「Workspace 是否降低真实 LLM 成本」的结论。
    真实实验请用 ``--agent-command`` 或 HTTP API 的 ``agent_command`` 接入真实 Agent。

用法：

```powershell
python scripts/bootstrap_experiment_demo.py
python scripts/bootstrap_experiment_demo.py --repeat 5
python scripts/bootstrap_experiment_demo.py --workspace both --debug on
python -m DASHBOARD.backend --port 8765   # 然后打开 #/experiments
```
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from CORE.experiments import ExperimentService  # noqa: E402
from CORE.experiments.runner import ExperimentRunner  # noqa: E402


EXPERIMENT_ID = "EXP-demo-pricing"
TASK_ID = "T001"

#: 固定的 Task Prompt：只描述「要完成什么 / 验收 / 约束」。
#: 不告诉 Agent 如何使用 Workspace、读哪些文件或采用什么实现方案。
#: Baseline 与 Workspace 使用逐字节相同的这段文本。
PROMPT = """任务：
修复批量折扣没有生效的问题。达到 DISCOUNT_TIERS 定义的阈值时，discount_rate
应返回对应折扣率；数量低于所有阈值时返回 0.0。修复后 total_cost 与 describe
必须按折扣率计算。

验收：
在项目根目录运行 `python -m unittest discover -s tests`，所有测试必须通过。

约束：
不得修改 tests/ 目录下的任何文件。
不得修改 DISCOUNT_TIERS 中的阈值与折扣率取值。
只修改实现代码，不做与任务无关的重构。"""

ACCEPTANCE = "python -m unittest discover -s tests 全部通过（9 个测试）。"

#: 参考 Agent 的「修复后」文件内容（确定性夹具的计划产物）。
FIXED_PRICING = '''"""批量定价模块。

数量达到阈值时应当应用批量折扣；阈值与折扣率由 ``DISCOUNT_TIERS`` 定义。
"""

from __future__ import annotations


#: (最小数量, 折扣率)，按最小数量从大到小排列。
DISCOUNT_TIERS: tuple[tuple[int, float], ...] = (
    (100, 0.20),
    (50, 0.15),
    (10, 0.10),
)

CURRENCY = "CNY"


def discount_rate(quantity: int) -> float:
    """返回给定数量的折扣率。

    数量低于所有阈值时折扣率为 0。
    """

    for minimum, rate in DISCOUNT_TIERS:
        if quantity >= minimum:
            return rate
    return 0.0


def subtotal(unit_price: float, quantity: int) -> float:
    """未打折的小计金额。"""

    if quantity < 0:
        raise ValueError("quantity 不能为负数")
    return round(unit_price * quantity, 2)


def total_cost(unit_price: float, quantity: int) -> float:
    """应用批量折扣后的应付金额。"""

    base = subtotal(unit_price, quantity)
    return round(base * (1 - discount_rate(quantity)), 2)


def describe(quantity: int) -> str:
    """返回一条人类可读的报价说明。"""

    rate = discount_rate(quantity)
    if rate <= 0:
        return f"{quantity} 件：无批量折扣"
    return f"{quantity} 件：批量折扣 {rate:.0%}"
'''


def build_reference_plan() -> dict[str, object]:
    """确定性参考 Agent 的工具调用计划（实验夹具，不是 Prompt 的一部分）。"""

    return {
        "success_criteria": {"require_test_pass": True},
        "steps": [
            # Workspace ON 路径：一次 Context 请求替代探索式读取。
            # 检索词由 Agent 从任务里提取标识符得到（属于 Agent 行为，不是 Prompt 内容）。
            {"tool": "workspace_context", "when": "workspace",
             "args": {"task": "discount_rate DISCOUNT_TIERS total_cost pricing", "max_items": 3}},
            # 关键：修改目标路径来自 Workspace 返回，而不是写死。
            # Workspace 返回空上下文时这一步会失败，实验会如实记录失败。
            {"tool": "write_file", "when": "workspace",
             "args": {"path": "$context_path_containing:pricing/pricing.py", "content": FIXED_PRICING}},
            # Workspace OFF 路径：只能靠列表 + 搜索 + 逐个读取。
            {"tool": "list_files", "when": "baseline",
             "args": {"pattern": "**/*.py", "limit": 50}},
            {"tool": "search_files", "when": "baseline", "args": {"query": "discount_rate"}},
            {"tool": "search_files", "when": "baseline", "args": {"query": "DISCOUNT_TIERS"}},
            {"tool": "read_file", "when": "baseline",
             "args": {"path": "README.md", "reason": "先确认项目结构与验收命令"}},
            {"tool": "read_file", "when": "baseline",
             "args": {"path": "tests/test_pricing.py", "reason": "验收条件写在测试里"}},
            {"tool": "read_file", "when": "baseline",
             "args": {"path": "src/pricing/pricing.py", "reason": "需要修改的实现"}},
            {"tool": "write_file", "when": "baseline",
             "args": {"path": "src/pricing/pricing.py", "content": FIXED_PRICING}},
            # 两个条件共用同一次验收。
            {"tool": "run_tests",
             "args": {"command": ["{python}", "-m", "unittest", "discover", "-s", "tests"]}},
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="引导 Workspace A/B 对照实验演示")
    parser.add_argument("--repeat", type=int, default=3, help="每个 Task / Condition 运行次数")
    parser.add_argument("--workspace", choices=["off", "on", "both"], default="both")
    parser.add_argument("--debug", choices=["on", "off"], default="on")
    parser.add_argument("--seed", type=int, default=20260101)
    parser.add_argument("--resamples", type=int, default=10000)
    parser.add_argument("--agent-command", nargs="*", default=None,
                        help="接入真实 Agent 的命令（不传则使用内置确定性参考 Agent）")
    parser.add_argument("--keep", action="store_true", help="保留已有同名实验，不删除重建")
    args = parser.parse_args(argv)

    config_path = ROOT / "config" / "system.toml"
    if config_path.exists():
        from CORE.common.config import load_config

        config = load_config(ROOT)
        index_database = config.index_database
    else:
        index_database = ROOT / "DASHBOARD" / "data" / "index.sqlite3"

    service = ExperimentService(
        cache_path=ROOT / "DASHBOARD" / "data" / "experiments.sqlite3",
        workspace_root=ROOT,
        index_database_path=index_database,
    )

    existing = {item["experiment_id"] for item in service.list_experiments()}
    if EXPERIMENT_ID in existing and not args.keep:
        removed = service.delete_experiment(EXPERIMENT_ID)
        print(f"[bootstrap] 已删除旧实验 {EXPERIMENT_ID}: {removed['deleted']}")
    if EXPERIMENT_ID not in existing or not args.keep:
        # 沙箱会随实验一起重建，避免复用过期的 pristine 快照。
        sandbox = ROOT / "PROJECTS" / "_experiment_sandbox" / EXPERIMENT_ID
        if sandbox.exists():
            shutil.rmtree(sandbox, ignore_errors=True)
            print(f"[bootstrap] 已清理沙箱 {sandbox.relative_to(ROOT)}")
    if EXPERIMENT_ID not in existing or not args.keep:
        # 夹具目录是 Workspace 仓库的子目录，因此钉住「包含它的仓库」的 commit，
        # 让每个 Run 都能记录可复现的代码版本。
        workspace_commit = ExperimentRunner.resolve_commit(ROOT)
        service.create_experiment({
            "experiment_id": EXPERIMENT_ID,
            "name": "Workspace 是否降低 Agent 成本（演示夹具）",
            "description": (
                "同一 Prompt、同一模型参数、同一 commit，只改变 Workspace 是否可用。"
                "目标项目为 PROJECTS/experiment_target 的批量折扣缺陷。"
            ),
            "model": "reference-replay-agent",
            "model_parameters": {"temperature": 0, "fixture": True},
            "repository": "PROJECTS/experiment_target",
            "git_commit": workspace_commit,
            "repeat_count": args.repeat,
            "seed": args.seed,
        })
        service.create_task(EXPERIMENT_ID, {
            "task_id": TASK_ID,
            "title": "修复批量折扣不生效",
            "prompt": PROMPT,
            "acceptance_criteria": ACCEPTANCE,
            "category": "bugfix",
            "difficulty": "easy",
            "reference_plan": build_reference_plan(),
        })
        print(f"[bootstrap] 已创建实验 {EXPERIMENT_ID} 与任务卡 {TASK_ID}")

    run_payload: dict[str, object] = {
        "workspace_mode": args.workspace,
        "debug_mode": args.debug,
        "repeat_count": args.repeat,
        "seed": args.seed,
        "max_steps": 40,
    }
    if args.agent_command:
        run_payload["agent_command"] = list(args.agent_command)

    summary = service.run_experiment(EXPERIMENT_ID, run_payload)
    print(
        f"[run] {summary['run_count']} 个 Run"
        f"（executor={summary['executor']}，workspace={summary['workspace_setting']}，"
        f"debug={summary['debug_setting']}）"
    )
    for run in summary["runs"]:
        mark = "OK " if run["success"] else "FAIL"
        print(
            f"  [{mark}] {run['task_id']} {run['condition']:<9} #{run['attempt']} "
            f"tokens={run['total_tokens']:<6} tools={run['tool_calls']:<3} "
            f"steps={run['steps']:<3} {run['duration_ms']:>8.1f}ms test={run['test_result']}"
        )

    analysis = service.latest_analysis(EXPERIMENT_ID) or {}
    layer1 = analysis.get("layer1") or {}
    print(f"[analysis] verdict = {analysis.get('verdict')} — {analysis.get('verdict_label')}")
    print(
        f"[analysis] pair_count={analysis.get('pair_count')} "
        f"resamples={analysis.get('resamples')} confidence={analysis.get('confidence_level')}"
    )
    print("\n指标                          Baseline      Workspace     差值        相对变化        95% CI")
    for key in ("success_rate", "total_tokens", "tool_calls", "steps", "duration_ms", "cost"):
        metric = (layer1.get("metrics") or {}).get(key)
        if not metric:
            continue
        baseline = metric["baseline"]["mean"]
        workspace = metric["workspace"]["mean"]
        relative = metric.get("relative_change")
        relative_text = "n/a" if relative is None else f"{relative * 100:+.2f}%"
        ci = "n/a"
        if metric.get("relative_lower_ci") is not None:
            ci = f"[{metric['relative_lower_ci'] * 100:+.2f}%, {metric['relative_upper_ci'] * 100:+.2f}%]"
        print(
            f"{metric['label']:<26} {baseline!s:>12} {workspace!s:>12} "
            f"{metric['delta']!s:>11} {relative_text:>14} {ci:>22}"
        )
    for note in analysis.get("notes") or []:
        print(f"[analysis] {note}")
    reproducibility = analysis.get("reproducibility") or {}
    print(f"[reproducibility] verified={reproducibility.get('verified')}")
    for check in reproducibility.get("checks") or []:
        print(f"  {'OK ' if check['ok'] else 'BAD'} {check['name']}: {check['detail']}")

    print(
        "\n[gui] python -m DASHBOARD.backend --port 8765\n"
        "      浏览器打开 http://127.0.0.1:8765/#/experiments 查看对照、轨迹与机制分析。"
    )
    print(
        "[提醒] 内置 reference-replay-agent 是确定性夹具，用于验证实验基础设施，"
        "其数字不是真实 LLM 实验结论。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
