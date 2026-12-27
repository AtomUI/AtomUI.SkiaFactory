"""生成云端构建和下载流程图。"""

import os
import sys
from pathlib import Path

SKILL = Path(os.environ.get("ATOMUI_DIAGRAM_SKILL", Path.home() / ".agents/skills/atomui-architecture-diagram"))
sys.path.insert(0, str(SKILL / "scripts"))
from archdiagram import Diagram, measure

TITLE = "GitHub Actions 编译与发布"
QUESTION = "GitHub Actions 如何将多次构建的原件汇入同一版本并补齐缺件？"
ROWS = [
    ("云端构建", "blue", ("确定版本", "核对草稿", "按缺件调度"), [
        ("person", "purple", "选择范围", "默认全部，可单选平台或配置", "Run workflow"),
        ("lock", "blue", "锁定输入", "固定源码、配方与工厂提交", "Skia m148"),
        ("layers", "blue", "筛选缺件", "跳过草稿中已有的包", "按版本排队"),
        ("gear", "green", "编译与组包", "各目标独立保留成功原件", "GitHub Actions"),
    ]),
    ("版本发布", "purple", ("归档齐备", "逐件回读", "核对后公开"), [
        ("cloud", "purple", "归入草稿", "同一版本只追加缺失附件", "跨运行补包"),
        ("check", "green", "核对归档", "13 个 SDK 和 5 个缓存包", "18 个平台目标"),
        ("doc", "blue", "生成清单", "总清单与 SHA256SUMS", "19 条校验值"),
        ("download", "green", "公开下载", "一个版本一个 Release", "20 个附件"),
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
    diagram.connect(lanes[0][-1], lanes[1][0], "blue", "dashed", label="按索引交接成功原件",
                    via=top + lane_h + gap / 2)
    diagram.note(margin, bottom + 58, "缺件时保留草稿。已发布版本保持原样，修正内容使用新修订号。")
    diagram.save(Path(__file__).with_suffix(".svg"))


if __name__ == "__main__":
    draw()
