"""Analyzer：读取 Debug Cache，生成 AnalysisResult。

两层分析严格分离：

第一层（盲测）只回答：**实验条件变化是否导致 Agent 成本变化？**
    对每个 Task 做 Baseline ↔ Workspace 配对比较，输出 Success Rate、
    Token、Tool Calls、Steps、Wall Time、Cost 的均值/中位数/标准差/方差/分布，
    以及差值、相对变化和 Bootstrap 95% 置信区间。

第二层（机制）只在第一层发现差异后再回答：**Workspace 如何影响 Agent 行为？**
    从原始 Trace 统计 Files Read / Search Calls / Context Requests /
    Tool Calls / Errors / Recovery / Tests 等行为量的变化。

原则：

- Analyzer 不预设「Workspace 一定更好」。
- Analyzer 只读取 Debug Cache，不修改原始 Trace：它只能拿到 ``TraceReader``
  （SQLite ``mode=ro`` + ``PRAGMA query_only``，且不提供任何写方法）。
- 成功率与成本分开处理；「成本下降但成功率下降」必须标记为
  ``Efficiency Gain With Success Regression``，不得称为优化。
- 第一版只使用 Bootstrap 置信区间，不自行发明统计方法。
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Any, Iterable, Sequence

from .cache import TraceReader
from .models import (
    LAYER1_METRICS,
    METRIC_LABELS,
    VERDICT_LABELS,
    AnalysisResult,
    Condition,
    EventType,
    Verdict,
    new_id,
    utc_now,
)


ANALYZER_VERSION = "v0.1"
DEFAULT_RESAMPLES = 10000
DEFAULT_CONFIDENCE = 0.95
DEFAULT_SEED = 20260101

#: 指标方向：越低越好，还是越高越好。
METRIC_DIRECTION = {
    "success_rate": "higher_is_better",
    "input_tokens": "lower_is_better",
    "output_tokens": "lower_is_better",
    "total_tokens": "lower_is_better",
    "tool_calls": "lower_is_better",
    "steps": "lower_is_better",
    "duration_ms": "lower_is_better",
    "cost": "lower_is_better",
    "cost_per_success": "lower_is_better",
    "tokens_per_success": "lower_is_better",
    "steps_per_success": "lower_is_better",
    "tool_calls_per_success": "lower_is_better",
    "context_requests": "lower_is_better",
    "context_tokens": "lower_is_better",
    "files_read": "lower_is_better",
    "search_calls": "lower_is_better",
    "repeated_reads": "lower_is_better",
    "files_changed": "lower_is_better",
    "errors": "lower_is_better",
    "recovery_attempts": "lower_is_better",
    "tests": "lower_is_better",
    "test_failures": "lower_is_better",
    "test_retries": "lower_is_better",
}

PAIRING_STRATEGY = "同一 Task 内按 attempt 顺序配对：第 i 次 Baseline ↔ 第 i 次 Workspace"


# ----------------------------------------------------------------------
# 统计工具
# ----------------------------------------------------------------------
def percentile(sorted_values: Sequence[float], q: float) -> float:
    """线性插值分位数。"""

    if not sorted_values:
        raise ValueError("percentile 需要非空样本")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    position = q * (len(sorted_values) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(sorted_values[lower])
    weight = position - lower
    return float(sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * weight)


def statistic_of(values: Sequence[float], name: str = "mean") -> float:
    if not values:
        raise ValueError("statistic 需要非空样本")
    if name == "median":
        return percentile(sorted(float(item) for item in values), 0.5)
    if name == "mean":
        return sum(float(item) for item in values) / len(values)
    raise ValueError(f"不支持的统计量: {name}")


def descriptive(values: Sequence[float]) -> dict[str, Any]:
    """样本的描述统计与分布。"""

    numbers = sorted(float(item) for item in values)
    if not numbers:
        return {
            "n": 0, "mean": None, "median": None, "stdev": None, "variance": None,
            "min": None, "max": None, "sum": 0.0, "distribution": [],
            "q1": None, "q3": None,
        }
    count = len(numbers)
    mean = sum(numbers) / count
    variance = sum((item - mean) ** 2 for item in numbers) / count if count else 0.0
    return {
        "n": count,
        "mean": _round(mean),
        "median": _round(percentile(numbers, 0.5)),
        "stdev": _round(math.sqrt(variance)),
        "variance": _round(variance),
        "min": _round(numbers[0]),
        "max": _round(numbers[-1]),
        "sum": _round(sum(numbers)),
        "q1": _round(percentile(numbers, 0.25)),
        "q3": _round(percentile(numbers, 0.75)),
        "distribution": [_round(item) for item in numbers],
    }


def bootstrap_pair_difference(
    baseline: Sequence[float],
    workspace: Sequence[float],
    resamples: int = DEFAULT_RESAMPLES,
    confidence: float = DEFAULT_CONFIDENCE,
    seed: int = DEFAULT_SEED,
    statistic: str = "mean",
) -> dict[str, Any]:
    """对配对差值做 Bootstrap 置信区间。

    - ``delta = statistic(Workspace) - statistic(Baseline)``（配对后）
    - ``relative_change = delta / statistic(Baseline)``
    - 置信区间来自对配对样本的 resampling（percentile 方法）
    """

    if len(baseline) != len(workspace):
        raise ValueError("配对样本长度必须一致")
    pairs = [(float(base), float(work)) for base, work in zip(baseline, workspace)]
    if not pairs:
        raise ValueError("没有可配对的样本")
    if resamples < 100:
        raise ValueError("resamples 必须 >= 100")
    if not 0.5 <= confidence < 1.0:
        raise ValueError("confidence 必须在 [0.5, 1.0) 之间")

    differences = [work - base for base, work in pairs]
    base_values = [base for base, _ in pairs]
    work_values = [work for _, work in pairs]

    delta = statistic_of(differences, statistic)
    base_stat = statistic_of(base_values, statistic)
    relative = None if base_stat == 0 else delta / base_stat

    generator = random.Random(seed)
    count = len(pairs)
    boot_delta: list[float] = []
    boot_relative: list[float] = []
    for _ in range(resamples):
        indices = [generator.randrange(count) for _ in range(count)]
        sampled_differences = [differences[index] for index in indices]
        sampled_delta = statistic_of(sampled_differences, statistic)
        boot_delta.append(sampled_delta)
        sampled_base = statistic_of([base_values[index] for index in indices], statistic)
        if sampled_base != 0:
            boot_relative.append(sampled_delta / sampled_base)

    boot_delta.sort()
    boot_relative.sort()
    alpha = 1.0 - confidence
    lower = percentile(boot_delta, alpha / 2)
    upper = percentile(boot_delta, 1 - alpha / 2)
    relative_lower = percentile(boot_relative, alpha / 2) if boot_relative else None
    relative_upper = percentile(boot_relative, 1 - alpha / 2) if boot_relative else None

    return {
        "n_pairs": count,
        "statistic": statistic,
        "resamples": resamples,
        "confidence_level": confidence,
        "baseline": descriptive(base_values),
        "workspace": descriptive(work_values),
        "delta": _round(delta),
        "relative_change": _round(relative) if relative is not None else None,
        "effect": _round(relative) if relative is not None else _round(delta),
        "lower_ci": _round(lower),
        "upper_ci": _round(upper),
        "relative_lower_ci": _round(relative_lower) if relative_lower is not None else None,
        "relative_upper_ci": _round(relative_upper) if relative_upper is not None else None,
        "bootstrap_delta_mean": _round(statistic_of(boot_delta, "mean")),
        "p_delta_below_zero": _round(
            sum(1 for value in boot_delta if value < 0) / len(boot_delta)
        ),
        "significant_decrease": upper < 0,
        "significant_increase": lower > 0,
        "ci_excludes_zero": upper < 0 or lower > 0,
    }


def bootstrap_ratio_of_sums(
    pairs: Sequence[tuple[float, float, float, float]],
    resamples: int = DEFAULT_RESAMPLES,
    confidence: float = DEFAULT_CONFIDENCE,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """派生指标（每个成功任务）的 Bootstrap 置信区间。

    每个配对贡献 ``(baseline_value, baseline_success, workspace_value, workspace_success)``；
    条件指标是「取值总和 / 成功数」。resampling 在配对层面进行，因此同时反映
    分子和成功率的不确定性。
    """

    if not pairs:
        raise ValueError("没有可配对的样本")

    def ratio(sample: Sequence[tuple[float, float, float, float]], index: int) -> float | None:
        value = sum(item[index] for item in sample)
        success = sum(item[index + 1] for item in sample)
        return None if success <= 0 else value / success

    baseline = ratio(pairs, 0)
    workspace = ratio(pairs, 2)
    delta = None if baseline is None or workspace is None else workspace - baseline
    relative = None if not baseline or delta is None else delta / baseline

    generator = random.Random(seed)
    boot_delta: list[float] = []
    boot_relative: list[float] = []
    for _ in range(resamples):
        sample = [pairs[generator.randrange(len(pairs))] for _ in range(len(pairs))]
        base = ratio(sample, 0)
        work = ratio(sample, 2)
        if base is None or work is None:
            continue
        difference = work - base
        boot_delta.append(difference)
        if base != 0:
            boot_relative.append(difference / base)

    boot_delta.sort()
    boot_relative.sort()
    alpha = 1.0 - confidence
    return {
        "n_pairs": len(pairs),
        "resamples": resamples,
        "confidence_level": confidence,
        "baseline": _round(baseline) if baseline is not None else None,
        "workspace": _round(workspace) if workspace is not None else None,
        "delta": _round(delta) if delta is not None else None,
        "relative_change": _round(relative) if relative is not None else None,
        "effect": _round(relative) if relative is not None else (
            _round(delta) if delta is not None else None
        ),
        "lower_ci": _round(percentile(boot_delta, alpha / 2)) if boot_delta else None,
        "upper_ci": _round(percentile(boot_delta, 1 - alpha / 2)) if boot_delta else None,
        "relative_lower_ci": _round(percentile(boot_relative, alpha / 2)) if boot_relative else None,
        "relative_upper_ci": _round(percentile(boot_relative, 1 - alpha / 2)) if boot_relative else None,
        "significant_decrease": bool(boot_delta) and percentile(boot_delta, 1 - alpha / 2) < 0,
        "significant_increase": bool(boot_delta) and percentile(boot_delta, alpha / 2) > 0,
        "ci_excludes_zero": bool(boot_delta) and (
            percentile(boot_delta, 1 - alpha / 2) < 0 or percentile(boot_delta, alpha / 2) > 0
        ),
    }


# ----------------------------------------------------------------------
# 受控变量校验
# ----------------------------------------------------------------------
def verify_controlled_variables(reader: TraceReader, experiment_id: str) -> dict[str, Any]:
    """验证 Baseline 与 Workspace 之间只有 Workspace 一个自变量变化。"""

    experiment = reader.experiment(experiment_id)
    tasks = {task["task_id"]: task for task in reader.tasks(experiment_id)}
    runs = reader.runs(experiment_id)

    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. 同一 Task Prompt
    mismatched_prompts = []
    for run in runs:
        task = tasks.get(run["task_id"])
        if task is None:
            continue
        if run["prompt_hash"] and run["prompt_hash"] != task["prompt_hash"]:
            mismatched_prompts.append(run["run_id"])
    add(
        "prompt_identical",
        not mismatched_prompts,
        "Baseline 与 Workspace 使用同一段 Task Prompt"
        if not mismatched_prompts
        else f"以下 Run 的 prompt_hash 与 Task Card 不一致: {mismatched_prompts}",
    )

    # 2. 同一 Model
    models = {run["model"] for run in runs}
    add("model_identical", len(models) <= 1, f"model = {sorted(models)}")

    # 3. 同一 Model Parameters
    parameter_shapes = {
        str(sorted((run.get("model_parameters") or {}).items())) for run in runs
    }
    add(
        "model_parameters_identical",
        len(parameter_shapes) <= 1,
        "所有 Run 使用同一组 model_parameters" if len(parameter_shapes) <= 1
        else f"出现 {len(parameter_shapes)} 组不同的 model_parameters",
    )

    # 4. 同一 Git Commit
    commits = {str(run.get("git_commit")) for run in runs}
    add(
        "git_commit_identical",
        len(commits) <= 1,
        f"git_commit = {sorted(commits)}" if len(commits) <= 1
        else f"commit 不一致: {sorted(commits)}",
    )

    # 5. 同一运行环境
    environments = {
        str((run.get("environment") or {}).get("python_version"))
        + "|" + str((run.get("environment") or {}).get("platform"))
        for run in runs
    }
    add("environment_identical", len(environments) <= 1, f"python/platform = {sorted(environments)}")

    # 6. 唯一自变量是 Workspace
    conditions = {run["condition"] for run in runs}
    add(
        "only_workspace_varies",
        conditions <= {item.value for item in Condition},
        f"出现的条件: {sorted(conditions)}；唯一自变量是 Workspace 是否可用",
    )

    # 7. 同一实验的 Run 都来自同一次实验参数配置
    repeat_counts = {run.get("seed") for run in runs}
    add(
        "seed_recorded",
        all(run.get("seed") is not None for run in runs),
        f"记录的 seed 取值: {len(repeat_counts)} 个",
    )

    return {
        "verified": all(check["ok"] for check in checks),
        "checks": checks,
        "prompt_hashes": {
            task_id: sorted({
                run["prompt_hash"] for run in runs if run["task_id"] == task_id
            }) for task_id in tasks
        },
        "experiment": {
            "experiment_id": experiment["experiment_id"],
            "model": experiment["model"],
            "git_commit": experiment.get("git_commit"),
            "repository": experiment.get("repository"),
            "workspace_conditions": experiment.get("workspace_conditions"),
        },
    }


# ----------------------------------------------------------------------
# Analyzer
# ----------------------------------------------------------------------
@dataclass
class AnalyzerConfig:
    resamples: int = DEFAULT_RESAMPLES
    confidence: float = DEFAULT_CONFIDENCE
    seed: int = DEFAULT_SEED
    statistic: str = "mean"

    def as_dict(self) -> dict[str, Any]:
        return {
            "resamples": self.resamples,
            "confidence_level": self.confidence,
            "seed": self.seed,
            "statistic": self.statistic,
        }


class Analyzer:
    """只读分析器。构造参数是 TraceReader，物理上无法修改原始 Trace。"""

    def __init__(self, reader: TraceReader, config: AnalyzerConfig | None = None) -> None:
        self.reader = reader
        self.config = config or AnalyzerConfig()

    # ------------------------------------------------------------------
    def analyze(self, experiment_id: str) -> AnalysisResult:
        experiment = self.reader.experiment(experiment_id)
        tasks = self.reader.tasks(experiment_id)
        runs = self.reader.runs(experiment_id)
        pairs, unpaired = _build_pairs(runs)

        result = AnalysisResult(
            analysis_id=new_id("A"),
            experiment_id=experiment_id,
            analyzer_version=ANALYZER_VERSION,
            resamples=self.config.resamples,
            confidence_level=self.config.confidence,
            seed=self.config.seed,
            task_count=len(tasks),
            paired_task_count=len({task_id for task_id, _, _ in pairs}),
            pair_count=len(pairs),
            run_count=len(runs),
            trace_fingerprint=self.reader.trace_fingerprint(experiment_id),
            reproducibility=verify_controlled_variables(self.reader, experiment_id),
        )

        if not pairs:
            result.status = "insufficient_data"
            result.verdict = Verdict.INSUFFICIENT_DATA.value
            result.verdict_label = VERDICT_LABELS[result.verdict]
            result.notes = [
                "没有可配对的 Run：每个 Task 需要同时具有 Baseline 与 Workspace 运行。",
                f"未配对的任务: {unpaired}" if unpaired else "",
                "请在「运行实验」中选择 Workspace = BOTH，并保证 repeat_count >= 1。",
            ]
            result.notes = [note for note in result.notes if note]
            result.layer1 = {"metrics": {}, "derived": {}, "per_task": [], "pairing": {
                "strategy": PAIRING_STRATEGY, "pairs": 0, "unpaired_tasks": unpaired}}
            result.layer2 = self._empty_layer2()
            return result

        result.layer1 = self._layer1(experiment_id, tasks, pairs, unpaired)
        verdict, label, notes = _verdict(result.layer1)
        result.verdict = verdict.value
        result.verdict_label = label
        result.notes = notes
        result.layer2 = self._layer2(experiment_id, runs)
        return result

    # ------------------------------------------------------------------
    # 第一层：盲测
    # ------------------------------------------------------------------
    def _layer1(
        self,
        experiment_id: str,
        tasks: list[dict[str, Any]],
        pairs: list[tuple[str, dict[str, Any], dict[str, Any]]],
        unpaired: list[str],
    ) -> dict[str, Any]:
        metrics: dict[str, Any] = {}
        for metric in LAYER1_METRICS:
            baseline_values = [_metric_value(baseline_run, metric) for _, baseline_run, _ in pairs]
            workspace_values = [_metric_value(workspace_run, metric) for _, _, workspace_run in pairs]
            comparison = bootstrap_pair_difference(
                baseline_values, workspace_values,
                resamples=self.config.resamples,
                confidence=self.config.confidence,
                seed=self.config.seed,
                statistic=self.config.statistic,
            )
            unit = "ratio" if metric == "success_rate" else (
                "ms" if metric == "duration_ms" else "count"
            )
            comparison.update({
                "name": metric,
                "label": METRIC_LABELS.get(metric, metric),
                "unit": unit,
                "direction": METRIC_DIRECTION.get(metric, "lower_is_better"),
            })
            if metric == "success_rate":
                comparison["delta_percentage_points"] = _round(comparison["delta"] * 100)
                comparison["baseline_percent"] = _round(
                    (comparison["baseline"]["mean"] or 0) * 100
                )
                comparison["workspace_percent"] = _round(
                    (comparison["workspace"]["mean"] or 0) * 100
                )
            metrics[metric] = comparison

        derived: dict[str, Any] = {}
        for name, key, success_key in (
            ("cost_per_success", "cost", "success"),
            ("tokens_per_success", "total_tokens", "success"),
            ("steps_per_success", "steps", "success"),
            ("tool_calls_per_success", "tool_calls", "success"),
        ):
            ratio_pairs = [
                (
                    _metric_value(baseline_run, key), _metric_value(baseline_run, success_key),
                    _metric_value(workspace_run, key), _metric_value(workspace_run, success_key),
                )
                for _, baseline_run, workspace_run in pairs
            ]
            comparison = bootstrap_ratio_of_sums(
                ratio_pairs,
                resamples=self.config.resamples,
                confidence=self.config.confidence,
                seed=self.config.seed + 1,
            )
            comparison.update({
                "name": name,
                "label": METRIC_LABELS.get(name, name),
                "unit": "per_success",
                "direction": METRIC_DIRECTION.get(name, "lower_is_better"),
            })
            derived[name] = comparison

        per_task = []
        for task in tasks:
            task_id = task["task_id"]
            baseline_runs = [run for rid, run, _ in pairs if rid == task_id]
            workspace_runs = [run for rid, _, run in pairs if rid == task_id]
            if not baseline_runs:
                per_task.append({
                    "task_id": task_id,
                    "title": task["title"],
                    "pair_count": 0,
                    "unpaired": True,
                    "baseline": None,
                    "workspace": None,
                })
                continue
            entry: dict[str, Any] = {
                "task_id": task_id,
                "title": task["title"],
                "pair_count": len(baseline_runs),
                "unpaired": False,
                "baseline": {
                    "success_rate": descriptive([
                        _metric_value(run, "success_rate") for run in baseline_runs
                    ]),
                    **{
                        metric: descriptive([_metric_value(run, metric) for run in baseline_runs])
                        for metric in ("total_tokens", "tool_calls", "steps", "duration_ms", "cost")
                    },
                },
                "workspace": {
                    "success_rate": descriptive([
                        _metric_value(run, "success_rate") for run in workspace_runs
                    ]),
                    **{
                        metric: descriptive([_metric_value(run, metric) for run in workspace_runs])
                        for metric in ("total_tokens", "tool_calls", "steps", "duration_ms", "cost")
                    },
                },
                "delta": {},
                "relative_change": {},
                "ci": {},
                "success": {
                    "baseline": _mean_bool([run["success"] for run in baseline_runs]),
                    "workspace": _mean_bool([run["success"] for run in workspace_runs]),
                    "delta": _round(
                        _mean_bool([run["success"] for run in workspace_runs])
                        - _mean_bool([run["success"] for run in baseline_runs])
                    ),
                },
            }
            for metric in ("total_tokens", "tool_calls", "steps", "duration_ms", "cost"):
                comparison = bootstrap_pair_difference(
                    [_metric_value(run, metric) for run in baseline_runs],
                    [_metric_value(run, metric) for run in workspace_runs],
                    resamples=min(self.config.resamples, 2000),
                    confidence=self.config.confidence,
                    seed=self.config.seed,
                    statistic=self.config.statistic,
                )
                entry["delta"][metric] = comparison["delta"]
                entry["relative_change"][metric] = comparison["relative_change"]
                entry["ci"][metric] = {
                    "lower": comparison["lower_ci"],
                    "upper": comparison["upper_ci"],
                    "relative_lower": comparison["relative_lower_ci"],
                    "relative_upper": comparison["relative_upper_ci"],
                }
            per_task.append(entry)

        return {
            "generated_at": utc_now(),
            "statistic": self.config.statistic,
            "resamples": self.config.resamples,
            "confidence_level": self.config.confidence,
            "metrics": metrics,
            "derived": derived,
            "per_task": per_task,
            "pairing": {
                "strategy": PAIRING_STRATEGY,
                "pairs": len(pairs),
                "paired_tasks": sorted({task_id for task_id, _, _ in pairs}),
                "unpaired_tasks": unpaired,
            },
        }

    # ------------------------------------------------------------------
    # 第二层：机制
    # ------------------------------------------------------------------
    def _layer2(self, experiment_id: str, runs: list[dict[str, Any]]) -> dict[str, Any]:
        per_run = []
        for run in runs:
            events = self.reader.events(run["run_id"])
            per_run.append(_mechanism_metrics(run, events))

        conditions: dict[str, dict[str, Any]] = {}
        for condition in (Condition.BASELINE.value, Condition.WORKSPACE.value):
            sample = [item for item in per_run if item["condition"] == condition]
            conditions[condition] = {
                "run_count": len(sample),
                "metrics": {
                    key: descriptive([float(item.get(key) or 0) for item in sample])
                    for key in _MECHANISM_KEYS
                } if sample else {},
            }

        deltas: dict[str, Any] = {}
        for key in _MECHANISM_KEYS:
            baseline = conditions[Condition.BASELINE.value]["metrics"].get(key, {}).get("mean")
            workspace = conditions[Condition.WORKSPACE.value]["metrics"].get(key, {}).get("mean")
            if baseline is None or workspace is None:
                continue
            difference = workspace - baseline
            deltas[key] = {
                "baseline": _round(baseline),
                "workspace": _round(workspace),
                "delta": _round(difference),
                "relative_change": _round(difference / baseline) if baseline else None,
                "direction": METRIC_DIRECTION.get(key, "lower_is_better"),
            }

        chain = [
            {"stage": key, **deltas[key]}
            for key in (
                "context_requests", "context_tokens", "workspace_objects_retrieved",
                "files_read", "search_calls", "repeated_reads", "tool_calls", "steps",
                "total_tokens", "duration_ms",
            )
            if key in deltas
        ]
        return {
            "generated_at": utc_now(),
            "note": (
                "机制分析，用于解释第一层观察到的差异；不得与第一层盲测混淆，"
                "也不主张因果关系。"
            ),
            "conditions": conditions,
            "deltas": deltas,
            "chain": chain,
            "per_run": per_run,
        }

    def _empty_layer2(self) -> dict[str, Any]:
        return {
            "generated_at": utc_now(),
            "note": "没有可配对 Run，未进行机制分析。",
            "conditions": {},
            "deltas": {},
            "chain": [],
            "per_run": [],
        }


# ----------------------------------------------------------------------
# 机制指标
# ----------------------------------------------------------------------
_MECHANISM_KEYS = (
    "context_requests",
    "context_tokens",
    "context_items",
    "workspace_objects_retrieved",
    "workspace_access_denied",
    "files_read",
    "file_read_events",
    "direct_file_reads",
    "gateway_file_reads",
    "repeated_reads",
    "search_calls",
    "files_changed",
    "tool_calls",
    "steps",
    "total_tokens",
    "duration_ms",
    "errors",
    "recovery_attempts",
    "tests",
    "test_failures",
    "test_retries",
)


def _mechanism_metrics(run: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """从一个 Run 的原始 Trace 统计可观测行为量。"""

    read_paths: dict[str, int] = {}
    workspace_objects: set[str] = set()
    tool_counts: dict[str, int] = {}
    errors = 0
    recovery_attempts = 0
    seen_error = False
    tests = 0
    test_failures = 0
    test_retries = 0
    first_failure_seen = False
    context_requests = 0
    context_tokens = 0
    context_items = 0
    denied = 0
    changed: set[str] = set()
    direct_reads = 0
    gateway_reads = 0
    search_calls = 0

    for event in events:
        event_type = event["event_type"]
        payload = event.get("payload") or {}
        if event_type == EventType.CONTEXT_REQUESTED.value:
            context_requests += 1
        elif event_type == EventType.CONTEXT_RETURNED.value:
            context_tokens += int(payload.get("total_tokens") or 0)
            context_items += int(payload.get("item_count") or 0)
            for item in payload.get("items") or []:
                if isinstance(item, dict) and item.get("id"):
                    workspace_objects.add(str(item["id"]))
        elif event_type == EventType.WORKSPACE_ACCESS_DENIED.value:
            denied += 1
        elif event_type == EventType.FILE_READ.value:
            path = str(payload.get("path") or "")
            if path:
                read_paths[path] = read_paths.get(path, 0) + 1
            if payload.get("via") == "workspace-gateway":
                gateway_reads += 1
            else:
                direct_reads += 1
        elif event_type == EventType.FILE_CHANGED.value:
            if payload.get("path"):
                changed.add(str(payload["path"]))
        elif event_type == EventType.TOOL_CALL_STARTED.value:
            tool = str(payload.get("tool") or "")
            tool_counts[tool] = tool_counts.get(tool, 0) + 1
            arguments = payload.get("arguments") or {}
            if tool == "search_files":
                search_calls += 1
            elif tool == "workspace_request" and str(arguments.get("op")) == "search":
                search_calls += 1
            if seen_error:
                recovery_attempts += 1
                seen_error = False
        elif event_type == EventType.TOOL_CALL_FINISHED.value:
            if payload.get("tool") == "list_files":
                continue
        elif event_type == EventType.TEST_STARTED.value:
            tests += 1
            if first_failure_seen:
                test_retries += 1
        elif event_type == EventType.TEST_FINISHED.value:
            if not payload.get("ok"):
                test_failures += 1
                first_failure_seen = True
        elif event_type == EventType.ERROR.value:
            errors += 1
            seen_error = True

    return {
        "run_id": run["run_id"],
        "task_id": run["task_id"],
        "condition": run["condition"],
        "attempt": run.get("attempt"),
        "success": bool(run.get("success")),
        "context_requests": context_requests,
        "context_tokens": context_tokens,
        "context_items": context_items,
        "workspace_objects_retrieved": len(workspace_objects),
        "workspace_access_denied": denied,
        "files_read": len(read_paths),
        "file_read_events": sum(read_paths.values()),
        "direct_file_reads": direct_reads,
        "gateway_file_reads": gateway_reads,
        "repeated_reads": sum(count - 1 for count in read_paths.values() if count > 1),
        "search_calls": search_calls,
        "files_changed": len(changed),
        "tool_calls": int(run.get("tool_calls") or 0),
        "tool_breakdown": tool_counts,
        "steps": int(run.get("steps") or 0),
        "total_tokens": int(run.get("total_tokens") or 0),
        "duration_ms": float(run.get("duration_ms") or 0.0),
        "errors": errors,
        "recovery_attempts": recovery_attempts,
        "tests": tests,
        "test_failures": test_failures,
        "test_retries": test_retries,
        "trace_event_count": int(run.get("trace_event_count") or 0),
        "debug_enabled": bool((run.get("debug_config") or {}).get("enabled")),
    }


# ----------------------------------------------------------------------
# 配对与结论
# ----------------------------------------------------------------------
def _build_pairs(
    runs: list[dict[str, Any]],
) -> tuple[list[tuple[str, dict[str, Any], dict[str, Any]]], list[str]]:
    """按 Task 分组，并在同一 Task 内按 attempt 顺序配对。"""

    grouped: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for run in runs:
        bucket = grouped.setdefault(run["task_id"], {"baseline": [], "workspace": []})
        condition = run["condition"]
        if condition in bucket:
            bucket[condition].append(run)
    pairs: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    unpaired: list[str] = []
    for task_id in sorted(grouped):
        baseline = sorted(grouped[task_id]["baseline"], key=lambda item: item.get("attempt") or 0)
        workspace = sorted(grouped[task_id]["workspace"], key=lambda item: item.get("attempt") or 0)
        if not baseline or not workspace:
            unpaired.append(task_id)
            continue
        for index in range(min(len(baseline), len(workspace))):
            pairs.append((task_id, baseline[index], workspace[index]))
    return pairs, unpaired


def _metric_value(run: dict[str, Any], metric: str) -> float:
    if metric == "success_rate":
        return 1.0 if run.get("success") else 0.0
    value = run.get(metric)
    if value is None:
        return 0.0
    return float(value)


def _mean_bool(values: Iterable[Any]) -> float:
    items = [1.0 if item else 0.0 for item in values]
    return sum(items) / len(items) if items else 0.0


def _verdict(layer1: dict[str, Any]) -> tuple[Verdict, str, list[str]]:
    """第一层结论：先看成功率，再看成本，最后看每次成功成本。"""

    metrics = layer1.get("metrics") or {}
    success = metrics.get("success_rate")
    tokens = metrics.get("total_tokens")
    notes: list[str] = []
    if not success or not tokens:
        return (
            Verdict.INSUFFICIENT_DATA,
            VERDICT_LABELS[Verdict.INSUFFICIENT_DATA.value],
            ["缺少成功率或 Token 指标，无法给出结论。"],
        )

    success_regressed = bool(success.get("significant_decrease"))
    success_improved = bool(success.get("significant_increase"))
    cost_improved = bool(tokens.get("significant_decrease"))
    cost_worse = bool(tokens.get("significant_increase"))

    notes.append(
        f"成功率变化 {success['delta_percentage_points']:+.2f} 个百分点"
        f"（95% CI {_percent(success.get('relative_lower_ci'))} ~ {_percent(success.get('relative_upper_ci'))}）"
    )
    notes.append(
        f"总 Token 相对变化 {_percent(tokens.get('relative_change'))}"
        f"（95% CI {_percent(tokens.get('relative_lower_ci'))} ~ {_percent(tokens.get('relative_upper_ci'))}）"
    )

    if cost_improved and success_regressed:
        verdict = Verdict.EFFICIENCY_GAIN_WITH_SUCCESS_REGRESSION
        notes.append(
            "Workspace 降低了成本但降低了成功率：这不能称为优化，"
            "必须按「Efficiency Gain With Success Regression」报告。"
        )
    elif cost_improved and not success_regressed:
        verdict = Verdict.COST_REDUCTION
        notes.append("成功率未出现显著退化，成本下降。结论仅限本次实验条件。")
    elif success_improved and not cost_worse:
        verdict = Verdict.SUCCESS_IMPROVEMENT
    elif cost_worse and success_regressed:
        verdict = Verdict.REGRESSION
    elif cost_worse:
        verdict = Verdict.COST_REGRESSION
    else:
        verdict = Verdict.NO_SIGNIFICANT_CHANGE
        notes.append("95% 置信区间均跨过 0，未观察到显著差异。")
    return verdict, VERDICT_LABELS[verdict.value], notes


def _percent(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:+.2f}%"


def _round(value: Any, digits: int = 6) -> Any:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return value
