"""生成云端构建和下载流程图。"""

import os
import sys
from pathlib import Path

SKILL = Path(os.environ.get("ATOMUI_DIAGRAM_SKILL", Path.home() / ".agents/skills/atomui-architecture-diagram"))
sys.path.insert(0, str(SKILL / "scripts"))
from archdiagram import Diagram, measure

TITLE = "GitHub Actions 编译与发布"
QUESTION = "GitHub Actions 如何把选定的目标编译成 GitHub Release 下载包？"
ROWS = [
    ("云端构建", "blue", ("选择范围", "锁定输入", "独立组包"), [
        ("person", "purple", "手动启动", "使用默认分支", "Run workflow"),
        ("layers", "blue", "展开目标", "全部平台、平台组或单包", "按需调度"),
        ("gear", "blue", "并行编译", "固定源码、工具链和配方", "GitHub Actions"),
        ("box", "green", "生成下载包", "记录文件名、大小和摘要", "保留原件"),
    ]),
    ("自动发布", "purple", ("所选包齐全", "上传原件", "公开下载"), [
        ("check", "green", "核对本批", "检查提交、数量和摘要", "失败即停止"),
        ("cloud", "purple", "创建 Release", "标签指向构建提交", "独立写权限"),
        ("doc", "blue", "核对附件", "逐件比对远端字节摘要", "不覆盖旧版本"),
        ("download", "green", "下载使用", "在 Release 页面选包", "Assets"),
    ]),
]


def draw():
    margin, pad, top, height, gap = 68, 30, 176, 158, 108
    width = max(124 + max(measure(title, 28, True), measure(sub, 19))
                for _, _, _, cards in ROWS for _, _, title, sub, _ in cards)
    channel = max(156, max(measure(label, 20, True) for _, _, labels, _ in ROWS for label in labels) + 78)
    lane_w = 2 * pad + 4 * width + 3 * channel
    lane_h = 84 + height + pad
    bottom = top + 2 * lane_h + gap
    diagram = Diagram(TITLE, QUESTION, width=round(lane_w + 2 * margin), height=bottom + 136)
    diagram.header(TITLE, [("默认全平台", "gray"), ("按需构建", "blue"), ("自动发布", "purple")])
    lanes = []
    for index, (name, color, labels, items) in enumerate(ROWS):
        y = top + index * (lane_h + gap)
        zone = diagram.container(margin, y, lane_w, lane_h, color, dashed=False, r=28)
        diagram.label(margin + pad, y + 48, name, 28, color, owner=zone)
        nodes = []
        for i, (icon, hue, title, sub, tag) in enumerate(items):
            x = margin + pad + i * (width + channel)
            nodes.append(diagram.node(x, y + 84, width, height, icon, hue, title,
                                      [(tag, hue)], sub, title_size=28, owner=zone))
        for a, b, label in zip(nodes, nodes[1:], labels):
            diagram.connect(a, b, color, label=label)
        lanes.append(nodes)
    diagram.connect(lanes[0][-1], lanes[1][0], "blue", "dashed", label="同一运行交接原件",
                    via=top + lane_h + gap / 2)
    diagram.note(margin, bottom + 58, "任一选定目标失败时不公开残缺的 Release。产品采用和设备实测单独记录。")
    diagram.save(Path(__file__).with_suffix(".svg"))


if __name__ == "__main__":
    draw()
