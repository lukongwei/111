"""Deterministic import, containment, test and basic call relations."""

from __future__ import annotations

import ast
from pathlib import Path
import sqlite3
from typing import Iterable


class RelationIndexer:
    """Build relations from Python AST and indexed project paths."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def index_project(self, project_id: str, root: Path) -> dict[str, int]:
        files = self._active_files(project_id)
        self.connection.execute("DELETE FROM relations WHERE project_id = ?", (project_id,))
        return {"relations": self._build(project_id, root, files)}

    def index_files(self, project_id: str, root: Path, files) -> dict[str, int]:
        """只为给定文件重建关系（增量路径）。

        调用方必须先调用 ``drop_for`` 删掉受影响的关系（包括指向这些文件旧符号的
        反向调用关系），否则会残留悬空关系。
        """

        return {"relations": self._build(project_id, root, files)}

    def drop_for(
        self, project_id: str, file_ids: Iterable[str], symbol_ids: Iterable[str]
    ) -> int:
        """删除以给定文件/符号为源或目标的全部关系。"""

        identifiers = list(dict.fromkeys([*map(str, file_ids), *map(str, symbol_ids)]))
        if not identifiers:
            return 0
        placeholders = ",".join("?" for _ in identifiers)
        cursor = self.connection.execute(
            f"DELETE FROM relations WHERE project_id = ? AND "
            f"(source_id IN ({placeholders}) OR target_id IN ({placeholders}))",
            (project_id, *identifiers, *identifiers),
        )
        return cursor.rowcount

    def _active_files(self, project_id: str) -> list[sqlite3.Row]:
        return self.connection.execute(
            "SELECT file_id, current_path, file_name FROM files "
            "WHERE project_id = ? AND status = 'active' ORDER BY current_path",
            (project_id,),
        ).fetchall()

    def _build(self, project_id: str, root: Path, files) -> int:
        all_files = self._active_files(project_id)
        by_module: dict[str, str] = {}
        by_suffix: dict[str, set[str]] = {}
        for file in all_files:
            module_parts = Path(file["current_path"]).with_suffix("").parts
            module = ".".join(module_parts)
            by_module[module] = file["file_id"]
            for index in range(len(module_parts)):
                suffix = ".".join(module_parts[index:])
                if suffix:
                    by_suffix.setdefault(suffix, set()).add(file["file_id"])
        symbols_by_name: dict[str, list[str]] = {}
        symbol_owner: dict[str, str] = {}
        for row in self.connection.execute(
            "SELECT symbol_id, name, file_id FROM symbols WHERE project_id = ?", (project_id,)
        ).fetchall():
            symbols_by_name.setdefault(str(row["name"]), []).append(str(row["symbol_id"]))
            symbol_owner[str(row["symbol_id"])] = str(row["file_id"])
        relation_count = 0
        for file in files:
            path = root / Path(file["current_path"])
            if path.suffix != ".py":
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, SyntaxError):
                continue
            target_ids: set[str] = set()
            # 导入绑定：本地名 → (目标文件, 目标符号名或 None)。
            # 有了它，调用边才能按"这个名字到底绑到谁"来连，
            # 而不是按裸名在全项目里撞运气。
            import_bindings: dict[str, tuple[str, str | None]] = {}
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        target = self._find_target(alias.name, by_module, by_suffix)
                        if not target:
                            continue
                        local = alias.asname or alias.name.split(".")[0]
                        import_bindings[local] = (
                            target,
                            None if alias.asname else alias.name.split(".")[-1],
                        )
                        if target != file["file_id"]:
                            relation_count += self._insert(
                                project_id, "file", file["file_id"], "imports", "file", target
                            )
                            target_ids.add(target)
                    continue
                if isinstance(node, ast.ImportFrom):
                    base = self._resolve_import_from(node, file["current_path"])
                    if base:
                        names.append(base)
                        names.extend(f"{base}.{alias.name}" for alias in node.names)
                    else:
                        names.extend(alias.name for alias in node.names)
                    module_file = self._find_target(base, by_module, by_suffix) if base else None
                    if module_file:
                        for alias in node.names:
                            if alias.name == "*":
                                continue
                            import_bindings[alias.asname or alias.name] = (module_file, alias.name)
                for name in names:
                    target = self._find_target(name, by_module, by_suffix)
                    if target and target != file["file_id"]:
                        relation_count += self._insert(
                            project_id, "file", file["file_id"], "imports", "file", target
                        )
                        target_ids.add(target)
            if file["file_name"].startswith("test_") or file["file_name"].endswith("_test.py"):
                for target in target_ids:
                    relation_count += self._insert(
                        project_id, "file", file["file_id"], "tests", "file", target
                    )

            source_symbols = self.connection.execute(
                "SELECT symbol_id, name FROM symbols WHERE file_id = ?", (file["file_id"],)
            ).fetchall()
            for symbol in source_symbols:
                symbol_row = self.connection.execute(
                    "SELECT start_line, end_line FROM symbols WHERE symbol_id = ?",
                    (symbol["symbol_id"],),
                ).fetchone()
                relation_count += self._index_calls(
                    project_id, file, symbol, tree, symbols_by_name, symbol_owner,
                    symbol_row, import_bindings,
                )
            for symbol in source_symbols:
                relation_count += self._insert(
                    project_id, "file", file["file_id"], "contains", "symbol", symbol["symbol_id"]
                )
        return relation_count

    @staticmethod
    def _resolve_import_from(node: ast.ImportFrom, current_path: str) -> str:
        module = node.module or ""
        if not node.level:
            return module
        package_parts = list(Path(current_path).with_suffix("").parts[:-1])
        keep = len(package_parts) - (node.level - 1)
        if keep < 0:
            return ""
        parts = package_parts[:keep]
        if module:
            parts.extend(module.split("."))
        return ".".join(parts)

    @staticmethod
    def _find_target(
        name: str,
        by_module: dict[str, str],
        by_suffix: dict[str, set[str]],
    ) -> str | None:
        if not name:
            return None
        if name in by_module:
            return by_module[name]
        candidates = by_suffix.get(name)
        if candidates and len(candidates) == 1:
            return next(iter(candidates))
        return None

    def _index_calls(
        self, project_id, file, symbol, tree, symbols_by_name, symbol_owner,
        symbol_row, import_bindings: dict[str, tuple[str, str | None]],
    ) -> int:
        """按**导入绑定**解析调用目标，不再按裸名全项目匹配。

        解析规则：

        - ``name(...)``：先看本地名是否绑到某个导入（``from X import name`` 或 ``import name``），
          再退回"本文件内定义的同名符号"；
        - ``base.attr(...)``：``base`` 若是导入的模块 → 目标文件里的 ``attr``；
          否则退回"本文件内的同名方法"（``self.helper()`` 这类）。

        解析不到就不连边——宁可少一条边，也不要一条假边把 impact 撑成全项目。
        """

        file_id = str(file["file_id"])
        count = 0

        def same_name_in(owner_file: str | None, name: str) -> list[str]:
            return [
                symbol_id for symbol_id in symbols_by_name.get(name, ())
                if owner_file is None or symbol_owner.get(symbol_id) == owner_file
            ]

        for node in ast.walk(tree):
            if symbol_row and not (
                symbol_row["start_line"] <= getattr(node, "lineno", 0) <= symbol_row["end_line"]
            ):
                continue
            if not isinstance(node, ast.Call):
                continue
            candidates: list[str] = []
            func = node.func
            if isinstance(func, ast.Name):
                name = func.id
                binding = import_bindings.get(name)
                if binding:
                    target_file, symbol_name = binding
                    candidates.extend(same_name_in(target_file, symbol_name or name))
                candidates.extend(same_name_in(file_id, name))
            elif isinstance(func, ast.Attribute):
                attribute = func.attr
                base = func.value.id if isinstance(func.value, ast.Name) else None
                binding = import_bindings.get(base) if base else None
                if binding:
                    candidates.extend(same_name_in(binding[0], attribute))
                candidates.extend(same_name_in(file_id, attribute))
            for target in dict.fromkeys(candidates):
                count += self._insert(
                    project_id, "symbol", symbol["symbol_id"], "calls", "symbol", target
                )
        return count

    def _insert(self, project_id, source_type, source_id, relation_type, target_type, target_id) -> int:
        cursor = self.connection.execute(
            "INSERT OR IGNORE INTO relations(project_id, source_type, source_id, relation_type, "
            "target_type, target_id) VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, source_type, source_id, relation_type, target_type, target_id),
        )
        return cursor.rowcount
