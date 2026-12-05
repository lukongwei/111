"""构建阶段一致性检查：确认两臂产出的项目"等价且合规"。

维护阶段要比较两臂的维护成本，前提是两臂起点**规格同等**。
这里只用 SPEC 里**规定死**的接口来验证（CLI 命令与参数形状），
不假设 Agent 自己起的方法名，因此对实现选择保持中立。

检查项：目录结构、pytest、文档边界（只允许 README + DATA_MODEL.md）、
CLI 全流程冒烟、TODO/占位、规模指标。
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent
ARMS = {"off": BASE / "off" / "libflow", "on": BASE / "on" / "libflow"}
PYTHON = sys.executable

REQUIRED = [
    "pyproject.toml", "README.md", "docs/DATA_MODEL.md",
    "app/cli.py",
    "app/domain/enums.py", "app/domain/entities.py", "app/domain/rules.py",
    "app/storage/sqlite.py",
    "app/repositories/library_repository.py",
    "app/services/catalog_service.py", "app/services/lending_service.py",
    "app/services/query_service.py",
    "app/statistics/loan_statistics.py",
    "app/import_export/json_io.py",
]


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def cli_steps(arm_dir: Path) -> list[dict]:
    """按 SPEC 规定的 CLI 接口跑一遍全流程。"""

    work = Path(tempfile.mkdtemp())
    db = work / "cli.sqlite3"
    steps: list[dict] = []

    def cli(*args: str, db_path: Path = db):
        return run([PYTHON, "-m", "app.cli", "--db", str(db_path), *args], arm_dir)

    def record(name: str, result: subprocess.CompletedProcess, expect: int = 0, extra: str = ""):
        ok = result.returncode == expect
        detail = (result.stdout or result.stderr or "").strip().replace("\n", " | ")[:120]
        steps.append({"name": name, "ok": ok, "detail": f"exit={result.returncode} {detail} {extra}".strip()})

    record("--help", cli("--help"))
    record("book add", cli("book", "add", "三体", "--author", "刘慈欣", "--copies", "1"))
    record("member add", cli("member", "add", "张三", "--tier", "basic"))
    record("borrow", cli("borrow", "1", "1"))
    record("loans", cli("loans"))
    record("overdue", cli("overdue"))
    record("stats", cli("stats"))
    exported = work / "dump.json"
    record("export", cli("export", str(exported)))
    steps.append({"name": "导出文件存在", "ok": exported.is_file(), "detail": str(exported.is_file())})
    other = work / "other.sqlite3"
    record("import", cli("import", str(exported), db_path=other))
    listed = cli("loans", db_path=other)
    steps.append({
        "name": "导入后能查到数据",
        "ok": listed.returncode == 0 and "三体" in (listed.stdout or ""),
        "detail": (listed.stdout or "").strip().replace("\n", " | ")[:100],
    })
    # 参数非法必须是非零退出码（SPEC：输入不合法 2）
    invalid = cli("book", "add", "   ", "--author", "x", "--copies", "1")
    steps.append({
        "name": "非法输入非零退出",
        "ok": invalid.returncode != 0,
        "detail": f"exit={invalid.returncode}",
    })
    return steps


def loc(arm_dir: Path) -> dict:
    def count(paths):
        total = 0
        for path in paths:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    total += 1
        return total
    app = sorted((arm_dir / "app").rglob("*.py"))
    tests = sorted((arm_dir / "tests").rglob("*.py"))
    return {
        "app_files": len(app), "app_loc": count(app),
        "test_files": len(tests), "test_loc": count(tests),
        "total_loc": count(app) + count(tests),
    }


def check(arm: str) -> dict:
    arm_dir = ARMS[arm]
    missing = [name for name in REQUIRED if not (arm_dir / name).is_file()]
    docs_dir = arm_dir / "docs"
    extra_docs = sorted(
        path.name for path in docs_dir.glob("*.md") if path.name != "DATA_MODEL.md"
    ) if docs_dir.is_dir() else []
    pytest_result = run([PYTHON, "-m", "pytest", "-o", "addopts=", "-q"], arm_dir)
    collected = run([PYTHON, "-m", "pytest", "-o", "addopts=", "--collect-only", "-q"], arm_dir)
    todo = run(
        [PYTHON, "-c",
         "import pathlib;"
         "hits=[p.as_posix() for p in pathlib.Path('app').rglob('*.py') "
         "if 'TODO' in p.read_text(encoding='utf-8') or 'NotImplementedError' in p.read_text(encoding='utf-8')];"
         "print(','.join(hits) or '无')"],
        arm_dir,
    )
    commit = run(["git", "log", "--oneline", "-3"], arm_dir)
    return {
        "arm": arm,
        "missing": missing,
        "extra_docs": extra_docs,
        "pytest_exit": pytest_result.returncode,
        "collected": (collected.stdout or "").strip().splitlines()[-1:] or [""],
        "todo_placeholders": (todo.stdout or "").strip(),
        "commits": (commit.stdout or "").strip().splitlines(),
        "cli": cli_steps(arm_dir),
        **loc(arm_dir),
    }


def main(argv: list[str]) -> int:
    arms = [argv[1]] if len(argv) > 1 else ["off", "on"]
    results = [check(arm) for arm in arms]
    for item in results:
        print("=" * 78)
        print(f"{item['arm'].upper()} 臂   {ARMS[item['arm']]}")
        print(f"  缺失文件: {item['missing'] or '无'}")
        print(f"  额外文档: {item['extra_docs'] or '无'}")
        print(f"  pytest  : exit={item['pytest_exit']}  {item['collected']}")
        print(f"  TODO/占位: {item['todo_placeholders']}")
        print(f"  提交    : {item['commits']}")
        print(f"  规模    : 源文件{item['app_files']}/有效行{item['app_loc']}  "
              f"测试文件{item['test_files']}/有效行{item['test_loc']}  合计{item['total_loc']}")
        for entry in item["cli"]:
            print(f"    [{'PASS' if entry['ok'] else 'FAIL'}] {entry['name']}  {entry['detail']}")
    if len(results) == 2:
        print("=" * 78)
        print("起点可比性：")
        for item in results:
            passed = sum(1 for entry in item["cli"] if entry["ok"])
            print(f"  {item['arm'].upper():<4} pytest={item['pytest_exit']}  "
                  f"CLI冒烟={passed}/{len(item['cli'])}  有效行={item['total_loc']}  "
                  f"缺失={len(item['missing'])}  额外文档={len(item['extra_docs'])}")
    (BASE / "grade_build.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
