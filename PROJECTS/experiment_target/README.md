# experiment_target

实验夹具项目（不是产品代码）。

用途：为 `CORE/experiments/` 的 Runner → Trace → Cache → Analyzer → GUI 全链路
提供一个体积小、结果确定、可重复验证的软件工程任务目标。

它故意包含一个缺陷：

```text
src/pricing/pricing.py
    discount_rate() 忽略 DISCOUNT_TIERS，对所有数量都返回 0.0
    → 批量折扣从不生效 → tests/ 下的验收测试失败
```

实验运行时不会直接修改本目录：Runner 会把本目录冻结成 pristine 快照，并在
`PROJECTS/_experiment_sandbox/<experiment_id>/<task_id>/work` 中运行 Agent。

验收命令（在项目根目录执行）：

```powershell
python -m unittest discover -s tests -v
```
