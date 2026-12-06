"""Workspace Kernel command value objects and operation constants."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


COMMAND_OPERATIONS = (
    "create_goal",
    "update_goal",
    "delete_goal",
    "create_module",
    "update_module",
    "delete_module",
    "create_implementation",
    "bind_implementation",
    "create_relation",
    "declare_module",
    "declare_modules",
    "derive_module_relations",
    "change_ownership",
    "transfer_project_ownership",
    "record_file_change",
    "record_file_changes",
    "sync_after_commit",
)

WRITE_OPERATIONS = COMMAND_OPERATIONS
COMMAND_STATUSES = ("accepted", "rejected")

#: 命令信封：每次调用都要带的字段。放在能力说明里，避免 Agent 靠试错发现。
COMMAND_ENVELOPE = {
    "actor": "调用方标识（自报，不是身份认证；决定所有权校验）",
    "operation": "COMMAND_OPERATIONS 之一",
    "parameters": "命令参数对象，形状见 kernel_operations_detail[operation]",
    "reason": "必填非空：为什么执行这条命令（写进命令历史）",
    "project_id": "可选；多数命令会从引用对象反推项目",
    "session": "可选：任务会话名。带它时，AI 可以改另一个 AI 拥有的对象（Human/System 拥有的仍受保护）；不带则按 actor 严格校验",
}

#: 每条命令的参数形状（黑箱 Agent 靠 capabilities 就能一次写对，不必试错）。
#: ``required`` 的键是**规范名**，括号里是历史别名——传别名同样被接受。
COMMAND_SPECS: dict[str, dict[str, Any]] = {
    "create_goal": {
        "intent": "创建 Goal（目标）",
        "required": {"title": "string（别名 name）"},
        "optional": {"description": "string"},
        "example": {"title": "给借阅增加续借能力", "description": "支持最多两次续借并顺延应还日期"},
    },
    "update_goal": {
        "intent": "更新 Goal 的标题或描述",
        "required": {
            "goal_id": "string（别名 object_id / id）",
            "title 或 description": "至少给一个",
        },
        "optional": {},
        "example": {"goal_id": "G-000001", "description": "新的目标描述"},
    },
    "delete_goal": {
        "intent": "退休 Goal（状态置为 deprecated，不物理删除）",
        "required": {"goal_id": "string（别名 object_id / id）"},
        "optional": {},
        "example": {"goal_id": "G-000001"},
    },
    "create_module": {
        "intent": "创建 Module（模块）",
        "required": {
            "name": "string（别名 title / module_name）",
            "function": "string 模块职责（别名 description）",
            "goal_id": "string（别名 primary_goal_id）",
        },
        "optional": {},
        "example": {"name": "loan_rules", "function": "借阅规则校验", "goal_id": "G-000001"},
    },
    "update_module": {
        "intent": "更新模块名称或职责",
        "required": {
            "module_id": "string（别名 object_id / id）",
            "name 或 function": "至少给一个",
        },
        "optional": {},
        "example": {"module_id": "M-000001", "function": "借阅与续借规则校验"},
    },
    "delete_module": {
        "intent": "退休 Module",
        "required": {"module_id": "string（别名 object_id / id）"},
        "optional": {},
        "example": {"module_id": "M-000001"},
    },
    "create_implementation": {
        "intent": "为真实文件/符号创建 Implementation",
        "required": {
            "reference_type": "file 或 symbol",
            "reference_id": "文件路径或符号 ID（别名 target_id）",
        },
        "optional": {"observed_meaning": "string 观察到的含义（别名 meaning / description）"},
        "example": {"reference_type": "file", "reference_id": "app/domain/rules.py"},
    },
    "bind_implementation": {
        "intent": "把 Implementation 绑定到 Module",
        "required": {
            "module_id": "string（别名 source_id）",
            "implementation_id": "string（别名 target_id）",
        },
        "optional": {"rationale/trigger/gap/response": "string，缺省用 reason"},
        "example": {"module_id": "M-000001", "implementation_id": "I-000001"},
    },
    "create_relation": {
        "intent": "创建一条显式语义关系",
        "required": {
            "source_type": "problem / goal / module / implementation",
            "source_id": "string",
            "relation_type": "受控形状之一（implements / realized_by / depends_on / shares_data_with …）",
            "target_type": "problem / goal / module / implementation",
            "target_id": "string",
        },
        "optional": {"rationale/trigger/gap/response": "string，缺省用 reason"},
        "example": {
            "source_type": "module", "source_id": "M-000001", "relation_type": "depends_on",
            "target_type": "module", "target_id": "M-000002",
        },
    },
    "declare_module": {
        "intent": "一次原子提交：模块 + 实现绑定 + 关系",
        "required": {
            "name": "string",
            "function": "string",
            "goal_id": "string",
        },
        "optional": {
            "rationale/trigger/gap/response": "string",
            "implementations": "数组：[{reference_type, reference_id}]（reference_id 可写项目内相对路径）",
            "relations": "数组：source_id 可用 \"$module\" 指代本次新建的模块",
        },
        "example": {
            "name": "loan_rules", "function": "借阅规则校验", "goal_id": "G-000001",
            "implementations": [{"reference_type": "file", "reference_id": "app/domain/rules.py"}],
        },
    },
    "declare_modules": {
        "intent": "一次声明多个模块（每个模块的形状同 declare_module）",
        "required": {"goal_id": "string", "modules": "数组，至少一个"},
        "optional": {},
        "example": {
            "goal_id": "G-000001",
            "modules": [
                {"name": "a", "function": "…", "implementations": [{"reference_type": "file", "reference_id": "a.py"}]},
                {"name": "b", "function": "…", "implementations": [{"reference_type": "file", "reference_id": "b.py"}]},
            ],
        },
    },
    "derive_module_relations": {
        "intent": "从代码导入图确定性派生模块间 depends_on（幂等：重复调用不会新增重复边）",
        "required": {},
        "optional": {"retire_stale": "bool，默认 true：自动退休代码已不支持的派生边"},
        "example": {},
    },
    "change_ownership": {
        "intent": "移交单个语义对象的所有权",
        "required": {
            "object_type": "problem / goal / module / implementation",
            "object_id": "string（别名 id）",
            "new_owner": "string（别名 owner / target_owner）",
        },
        "optional": {"new_owner_kind": "human 或 agent"},
        "example": {"object_type": "module", "object_id": "M-000001", "new_owner": "agent-b"},
    },
    "transfer_project_ownership": {
        "intent": "一次移交项目内全部语义对象的所有权",
        "required": {"new_owner": "string"},
        "optional": {},
        "example": {"new_owner": "agent-b"},
    },
    "record_file_change": {
        "intent": "登记单个文件变化并增量刷新索引",
        "required": {"path": "项目内相对路径（别名 relative_path / file）"},
        "optional": {},
        "example": {"path": "app/domain/rules.py"},
    },
    "record_file_changes": {
        "intent": "批量登记文件变化（一次调用替代逐文件登记）",
        "required": {"paths": "数组，项目内相对路径"},
        "optional": {},
        "example": {"paths": ["app/domain/rules.py", "tests/test_rules.py"]},
    },
    "sync_after_commit": {
        "intent": "提交后一步同步：登记改动文件 + 刷新索引 + 派生模块依赖（幂等，可由 commit 钩子零步触发）",
        "required": {"paths": "数组，本次提交改动的项目内相对路径"},
        "optional": {"retire_stale": "bool，默认 true；传给 derive_module_relations"},
        "example": {"paths": ["app/domain/rules.py", "tests/test_rules.py"]},
    },
}


@dataclass(frozen=True)
class Command:
    """One Workspace Kernel command attempt, accepted or rejected."""

    command_id: str
    actor: str
    operation: str
    parameters: dict[str, Any]
    reason: str
    project_id: str | None = None
    target_type: str | None = None
    target_id: str | None = None
    status: str = "accepted"
    error: str | None = None
    created_at: str = ""

    def to_row(self) -> tuple[Any, ...]:
        import json

        return (
            self.command_id,
            self.project_id,
            self.actor,
            self.operation,
            self.target_type,
            self.target_id,
            json.dumps(self.parameters, ensure_ascii=False, default=str),
            self.reason,
            self.status,
            self.error,
            self.created_at,
        )
