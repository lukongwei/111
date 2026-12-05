# 实验工具包

跑一轮 "Agent 有没有 Workspace" 对照实验所需的全部工具。夹具代码已删除，这些脚本与 `TASKS/EXPERIMENT_PROMPTS/` 配合可重建实验。

## 一、度量（成本）

| 脚本 | 干什么 |
|---|---|
| `measure.py` | 从 DSH 会话存储读**用量与成本**：步数、缓存命中/未命中输入、输出、每步前缀、模型耗时、工具耗时，按 deepseek-flash 价格折算 ¥（高峰自动翻倍）。已用已知数据校准过（ON ¥2.471 / OFF ¥1.900 精确对上）。 |

## 二、过程归因（知道 Agent 到底干了什么）

DSH 的会话轨迹在 `~/.dsh/sessions/<工作区>/<会话id>/session.v4.jsonl.zstd`。
**那个文件是逐条追加写的多帧 zstd**，一次解不开，必须逐帧解；而且一帧里可能有多条记录。

| 脚本 | 干什么 |
|---|---|
| `tools/zstd_extract.js` | 用 Node(≥22.15) 自带的 `zlib.zstdDecompressSync` 逐帧解压成 jsonl。需要 DSH 自带 node：`~/.dsh/dsh-runtimes/.../node/node.exe` |
| `tools/analyze_trace.py` | 把 jsonl 变成"每一步在干什么"：按工具统计、shell 分类、Workspace 读/写次数、探索与写文件次数、工具耗时、reasoning 覆盖率、工具失败数 |
| `tools/trace_report.py` | **一条命令出全部指标**（解压 + 归因 + 固定指标集），默认报告 5 个已知会话 |

```bash
python tools/trace_report.py --out report.json
python tools/trace_report.py --arm my-arm=<session-id> --out report.json
```

## 三、环境快照 / 一键重置（做重复实验的前提）

只把代码 reset 回同一个 commit 是不够的：Workspace 的语义层、事件表、索引哈希会继续累积，第二次的起点已经不同，"重复"就不是重复。

```bash
python tools/envctl.py snapshot --arm <夹具目录> --out <快照目录>
python tools/envctl.py verify   --arm <夹具目录> --from <快照目录>
python tools/envctl.py reset    --arm <夹具目录> --from <快照目录> --force   # 破坏性，默认 dry-run
```

冻结的是**代码 + 整个 Workspace 数据库**。数据库用**逻辑指纹**（`iterdump()` 哈希）比较，不能比字节——SQLite 的 backup 副本与 WAL 活动文件在页布局上天然不同（这个是踩过的坑：比字节会误报不一致，而两边都为空时会**假通过**）。

## 四、评分（不信任 Agent 自述）

| 脚本 | 评什么 |
|---|---|
| `grade_build.py` | 构建阶段两臂是否**起点可比**：目录结构、pytest、文档边界、按规格规定死的 CLI 跑全流程冒烟、规模指标 |
| `grade_fix.py` | 维护阶段功能正确性：9 项独立探针（续借上限、逾期拒绝、按等级顺延、可续借过滤、统计、导出导入往返、无 TODO…）+ **治疗完成度判定**（Workspace 臂没同步就判该格作废，而不是算 OFF 赢） |
| `grade_semantics.py` | 语义层与代码对拍：登记新鲜度、未被绑定的文件、描述是否跟上、依赖边与 AST 导入图是否一致 |
| `measure_impact_truth.py` | `impact` 的**精度/召回**对拍。注意方向：impact 答的是"**谁依赖我**"（反向依赖闭包），拿正向导入闭包当 ground truth 会得出完全错误的结论（我们踩过，把 90% 精度说成了"噪声"） |
| `audit_impact.py` | impact 的区分度：不同模块返回的候选集是不是几乎一样 |
| `review_pack.py` | 为**独立评审**准备物料包：完整 diff + 改动规模 + 我方探针结果，**刻意不含作者自述** |

## 五、装 Workspace（只给 ON 臂）

| 脚本 | 干什么 |
|---|---|
| `register_on_project.py` | 把 ON 臂目录注册成 Workspace 项目并建索引，**语义层保持为空**（语义必须由 Agent 自己写出来——预建理想语义层会污染实验） |
| `warmup_workspace.py` | 反例参考：早期版本是我预先灌好语义层的，那一轮测的不是"Agent 维护的 Workspace"，**不要再用它当 ON 臂起点** |
| `prepare_next_round.py` | 造下一轮夹具：两臂树哈希相同 + **文档漂移**（文档回退到上一版，读文档不再是捷径）+ 用批量命令把语义层一次装好 |

## 六、已知的坑（都踩过）

1. **读错文件**：`~/.dsh/storages/session_projcache/*.json` 只有 30 KB，是**投影缓存**，没有工具调用明细。完整轨迹在上面那个 `session.v4.jsonl.zstd` 里（几百 KB ~ 4.7 MB）。因为读错地方，我们一度断言"拿不到工具调用明细"。
2. **时区**：`workspace_commands.created_at` 是 **UTC**。拿本地时间去过滤会得出"维护阶段 0 条命令"这种错结论。
3. **度量方向**：见 `measure_impact_truth.py` 那条。
4. **评分器别把"没按我的命名"当失败**：日期字段可能是 `date` 也可能是带时间的 ISO 串，实现者起的字段名也可能不同——评分器要么按规格规定死的接口，要么先探测字段名。
5. **造数据别污染后续检查**：我为了造"逾期"把 `due_at` 改到 2000 年，结果后面的"导出导入往返"因为记录自相矛盾而正确失败，我误判成实现 bug。
