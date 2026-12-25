"""生成单平台候选与整版发布流程图。"""

import os
import sys
from pathlib import Path

SKILL = Path(os.environ.get("ATOMUI_DIAGRAM_SKILL", Path.home() / ".agents/skills/atomui-architecture-diagram"))
sys.path.insert(0, str(SKILL / "scripts"))
from archdiagram import Diagram, measure

TITLE = "单平台出包与整版发布"
QUESTION = "单独构建的 iOS 包如何直接下载，并在完成验证后参与整版发布？"
ROWS = [
    ("手动出包", "blue", ("一个 RID", "同一份锁", "核对摘要"), [
        ("person", "purple", "选择 iOS", "只选 ios 运行时标识", "手动触发"),
        ("lock", "purple", "冻结输入", "源码、配方与工具链", "绑定工厂提交"),
        ("layers", "blue", "组装切片", "真机与模拟器分别编译", "3 个目标"),
        ("download", "green", "下载候选", "从本次运行获取归档", "1 个开发包"),
    ]),
    ("整版发布", "purple", ("逐包复核", "齐套检查", "明确授权"), [
        ("chip", "blue", "验证目标", "按切片运行包外样例", "核对设备与读回"),
        ("check", "green", "独立签收", "复核结果与原归档摘要", "每个 RID 独立"),
        ("doc", "purple", "汇总整版", "13 个归档和 18 个目标", "只读原件"),
        ("cloud", "green", "发布与回读", "核对标签、证明和附件", "不可变发行"),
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
    diagram.header(TITLE, [("iOS 示例", "gray"), ("按需构建", "blue"), ("独立发布", "purple")])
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
    diagram.connect(lanes[0][-1], lanes[1][0], "blue", "dashed", label="按摘要取回同一归档",
                    via=top + lane_h + gap / 2)
    diagram.note(margin, bottom + 58, "单包生成后即可下载。验证任务读取原归档，整版组装不重编译、不重新压缩。")
    diagram.save(Path(__file__).with_suffix(".svg"))


if __name__ == "__main__":
    draw()
