"""把「AI 与 Workspace」当前流程画成 SVG（不依赖任何第三方库或 CDN）。

为什么自己画：仓库规定控制台/前端不用外部 CDN，流程图也不想引依赖；
这里用固定网格布局 + 手写 SVG，保证双击就能在任何看图器里打开。

用法：

    python scripts/render_flow_svg.py --out LOGS/AI_WORKSPACE_FLOW.svg
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FONT = "Microsoft YaHei, Segoe UI, PingFang SC, sans-serif"
BOX_W = 250
BOX_H = 96
GAP_X = 90
GAP_Y = 34
PAD_X = 30
PAD_Y = 60


@dataclass
class Node:
    key: str
    lines: list[str]
    layer: int
    row: int
    mark: str = ""          # ★ 表示这一轮新增/改动
    planned: bool = False   # ◇ 表示还没做
    height: int = BOX_H


@dataclass
class Edge:
    src: str
    dst: str
    label: str = ""
    dashed: bool = False


NODES = [
    # 第 0 列：入口
    Node("task", ["任务卡 / 运行说明", "（固定 Prompt）"], 0, 1),
    # 第 1 列：Agent 侧
    Node("read", ["1. 读运行说明", "（1 步）"], 1, 0),
    Node("map", ["2. POST /api/agent/map", "一次定位：文件 + 符号行号", "≤3KB，1 步"], 1, 1, mark="★"),
    Node("readfile", ["3. 读正文", "本地整文件读（保完整性）", "或 op=read 的 windows/targets"], 1, 2, mark="★"),
    Node("edit", ["4. 编辑 + 跑测试", "（循环，直到全绿）"], 1, 3),
    Node("sync", ["5. 同步", "批量登记 + 语义写回", "+ derive_module_relations"], 1, 4),
    Node("check", ["6. events 自查 + 提交"], 1, 5),
    # 第 2 列：Workspace
    Node("shape", ["端点整形层", "context/impact/uml/events/map", "实测 259,930 → 16,210 字符"], 2, 0, mark="★"),
    Node("gateway", ["Gateway", "预算 / 审计 / 敏感路径 / 项目隔离"], 2, 1),
    Node("index", ["Index", "文件 / 符号 / 关系 / 增量刷新"], 2, 2),
    Node("semantic", ["Semantic（append-only）", "P → G → M → I + 关系 + 历史"], 2, 3),
    Node("kernel", ["Kernel", "命令 / 所有权 / 事件 / impact"], 2, 4),
    # 第 3 列：人
    Node("pgmi", ["PGMI 协作页 #/pgmi", "归属 / 证据 / 待审漂移"], 3, 1, mark="★"),
    Node("review", ["人类确认 / 打回", "（页面按钮：待做）"], 3, 2, planned=True),
    # 第 4 列：实验闭环
    Node("run", ["运行（独立副本）"], 4, 0),
    Node("measure", ["measure.py", "token / 时间 / 成本"], 4, 1),
    Node("trace", ["e1_trace.py", "决策过程 + 读取量"], 4, 2, mark="★"),
    Node("grade", ["grade_fix.py", "14 项功能探针"], 4, 3),
    Node("ledger", ["runs.jsonl 台账", "run_seq 单调 + 校验"], 4, 4, mark="★"),
    Node("stats", ["stats_e1.py", "配对 Bootstrap"], 4, 5, mark="★"),
]

EDGES = [
    Edge("task", "read"),
    Edge("read", "map"),
    Edge("map", "readfile", "路径 + 行号"),
    Edge("readfile", "edit", "按需再取"),
    Edge("edit", "sync"),
    Edge("sync", "check"),
    Edge("map", "shape", "HTTP"),
    Edge("readfile", "gateway", "HTTP"),
    Edge("shape", "gateway"),
    Edge("gateway", "index"),
    Edge("sync", "kernel", "命令"),
    Edge("kernel", "semantic"),
    Edge("semantic", "pgmi", "只读"),
    Edge("pgmi", "review"),
    Edge("check", "run", "产物"),
    Edge("run", "measure"),
    Edge("measure", "trace"),
    Edge("trace", "grade"),
    Edge("grade", "ledger"),
    Edge("ledger", "stats"),
]


def wrap(text: str, width: int = 224) -> list[str]:
    """按像素宽度粗切（中文 ~13px/字，ASCII ~7px/字），保证不溢出方框。"""

    lines: list[str] = []
    current = ""
    current_width = 0
    for char in text:
        char_width = 13 if ord(char) > 127 else 7
        if current_width + char_width > width and current:
            lines.append(current)
            current, current_width = char, char_width
        else:
            current += char
            current_width += char_width
    if current:
        lines.append(current)
    return lines


def render_png(out: Path, width: int, height: int,
               positions: dict[str, tuple[int, int]]) -> None:
    """同一份布局再画一张 PNG（便于直接预览，也便于贴到文档里）。"""

    from PIL import Image, ImageDraw, ImageFont

    font_path = Path("C:/Windows/Fonts/msyh.ttc")
    title_font = ImageFont.truetype(str(font_path), 20) if font_path.is_file() else ImageFont.load_default()
    label_font = ImageFont.truetype(str(font_path), 13) if font_path.is_file() else ImageFont.load_default()
    tiny_font = ImageFont.truetype(str(font_path), 11) if font_path.is_file() else ImageFont.load_default()

    image = Image.new("RGB", (width, height), "#0f141b")
    draw = ImageDraw.Draw(image)
    draw.text((PAD_X, 12), "AI 与 Workspace 当前流程（★ 本轮新增/改动，◇ 尚未实现）",
              fill="#e6edf7", font=title_font)

    for column, title in enumerate(["触发", "Agent", "Workspace", "人类", "实验闭环"]):
        draw.text((PAD_X + column * (BOX_W + GAP_X), PAD_Y - 26), title, fill="#7c8ba1", font=tiny_font)

    for edge in EDGES:
        if edge.src not in positions or edge.dst not in positions:
            continue
        sx, sy = positions[edge.src]
        dx, dy = positions[edge.dst]
        x1, y1 = sx + BOX_W, sy + BOX_H // 2
        x2, y2 = dx, dy + BOX_H // 2
        if dx <= sx:
            x1, x2 = sx + BOX_W // 2, dx + BOX_W // 2
            y1, y2 = sy + BOX_H, dy
        mid = (x1 + x2) / 2
        points = [(x1, y1), (mid, y1), (mid, y2), (x2, y2)]
        draw.line(points, fill="#7c8ba1", width=2)
        # 箭头
        draw.polygon([(x2, y2), (x2 - 8, y2 - 4), (x2 - 8, y2 + 4)], fill="#7c8ba1")
        if edge.label:
            draw.text((mid + 6, (y1 + y2) / 2 - 16), edge.label, fill="#9aa7ba", font=tiny_font)

    for node in NODES:
        x, y = positions[node.key]
        if node.planned:
            outline = "#8a6d3b"
        elif node.mark:
            outline = "#5aa9ff"
        else:
            outline = "#2c3644"
        draw.rounded_rectangle([x, y, x + BOX_W, y + node.height], radius=10,
                               fill="#16233a" if node.mark else "#151a23",
                               outline=outline, width=2)
        lines = []
        for line in node.lines:
            lines.extend(wrap(line, 224))
        for index, line in enumerate(lines[:4]):
            draw.text((x + 14, y + 12 + index * 18), line,
                      fill="#e6edf7" if index == 0 else "#9aa7ba", font=label_font)
        if node.mark or node.planned:
            draw.text((x + BOX_W - 22, y + 6), "◇" if node.planned else node.mark,
                      fill="#8a6d3b" if node.planned else "#5aa9ff", font=label_font)

    draw.text((PAD_X, height - 26),
              "蓝框 ★ = 本轮新增/改动；虚线 ◇ = 尚未实现。每一条跨列连线都是一次模型往返"
              "（一步 = 重发整段前缀）。", fill="#7c8ba1", font=tiny_font)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="渲染 AI 与 Workspace 流程图")
    parser.add_argument("--out", default="LOGS/AI_WORKSPACE_FLOW.svg")
    parser.add_argument("--png", default=None, help="同时输出 PNG（需要 Pillow）")
    args = parser.parse_args(argv[1:])

    positions: dict[str, tuple[int, int]] = {}
    for node in NODES:
        x = PAD_X + node.layer * (BOX_W + GAP_X)
        y = PAD_Y + node.row * (BOX_H + GAP_Y)
        positions[node.key] = (x, y)

    max_x = max(x for x, _ in positions.values()) + BOX_W + PAD_X
    max_y = max(y for _, y in positions.values()) + BOX_H + PAD_Y
    width = max_x + 40
    height = max_y + 90

    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="{FONT}">'
    )
    parts.append(
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="#7c8ba1"/></marker></defs>'
    )
    parts.append('<rect width="100%" height="100%" fill="#0f141b"/>')
    parts.append(
        f'<text x="{PAD_X}" y="34" fill="#e6edf7" font-size="20" font-weight="600">'
        "AI 与 Workspace 当前流程（★ 本轮新增/改动，◇ 尚未实现）</text>"
    )

    for column, title in enumerate(
        ["触发", "Agent", "Workspace", "人类", "实验闭环"]
    ):
        x = PAD_X + column * (BOX_W + GAP_X)
        parts.append(
            f'<text x="{x}" y="{PAD_Y - 14}" fill="#7c8ba1" font-size="13">{title}</text>'
        )

    # 先画连线，后画方块，避免线压在文字上
    for edge in EDGES:
        if edge.src not in positions or edge.dst not in positions:
            continue
        sx, sy = positions[edge.src]
        dx, dy = positions[edge.dst]
        x1 = sx + BOX_W
        y1 = sy + BOX_H // 2
        x2 = dx
        y2 = dy + BOX_H // 2
        if dx <= sx:
            x1, x2 = sx + BOX_W // 2, dx + BOX_W // 2
            y1 = sy + BOX_H
            y2 = dy
        mid_x = (x1 + x2) / 2
        dash = ' stroke-dasharray="6 5"' if edge.dashed else ""
        parts.append(
            f'<path d="M {x1} {y1} L {mid_x} {y1} L {mid_x} {y2} L {x2} {y2}" '
            f'fill="none" stroke="#7c8ba1" stroke-width="1.4"{dash} marker-end="url(#arrow)"/>'
        )
        if edge.label:
            parts.append(
                f'<text x="{mid_x + 4}" y="{(y1 + y2) / 2 - 4}" fill="#9aa7ba" '
                f'font-size="11">{edge.label}</text>'
            )

    for node in NODES:
        x, y = positions[node.key]
        if node.planned:
            fill, stroke, dash = "#1a1f2b", "#8a6d3b", ' stroke-dasharray="5 4"'
        elif node.mark:
            fill, stroke, dash = "#16233a", "#5aa9ff", ""
        else:
            fill, stroke, dash = "#151a23", "#2c3644", ""
        parts.append(
            f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{node.height}" rx="10" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.4"{dash}/>'
        )
        lines = []
        for line in node.lines:
            lines.extend(wrap(line, 224))
        start_y = y + 24 if len(lines) <= 3 else y + 20
        for index, line in enumerate(lines[:4]):
            colour = "#e6edf7" if index == 0 else "#9aa7ba"
            weight = "600" if index == 0 else "400"
            parts.append(
                f'<text x="{x + 14}" y="{start_y + index * 18}" fill="{colour}" '
                f'font-size="13" font-weight="{weight}">{escape(line)}</text>'
            )
        if node.mark or node.planned:
            parts.append(
                f'<text x="{x + BOX_W - 22}" y="{y + 22}" fill="'
                + ("#8a6d3b" if node.planned else "#5aa9ff")
                + f'" font-size="14">{"◇" if node.planned else node.mark}</text>'
            )

    parts.append(
        f'<text x="{PAD_X}" y="{height - 26}" fill="#7c8ba1" font-size="12">'
        "方形 = 已有能力；蓝框 ★ = 本轮新增/改动；虚线 ◇ = 尚未实现。"
        "每一条跨列连线都是一次模型往返（一步 = 重发整段前缀）。</text>"
    )
    parts.append("</svg>")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"已生成 {out}（{width}x{height}）")

    if args.png:
        png_path = Path(args.png)
        render_png(png_path, width, height, positions)
        print(f"已生成 {png_path}")
    return 0


def escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
