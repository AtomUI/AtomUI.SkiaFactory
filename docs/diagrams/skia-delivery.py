"""用 atomui-architecture-diagram 生成同目录下的二进制交付图。"""

import os
import sys
from pathlib import Path

SKILL = Path(os.environ.get("ATOMUI_DIAGRAM_SKILL", Path.home() / ".agents/skills/atomui-architecture-diagram"))
sys.path.insert(0, str(SKILL / "scripts"))
from archdiagram import Diagram, measure


TITLE = "AtomUI.SkiaFactory 二进制交付"
QUESTION = "平台开发包和 vcpkg 依赖缓存如何从冻结输入交付到消费工程？"
ROWS = [
    ("平台开发包 · 13 个 RID 覆盖 18 个目标", "blue", ("锁定输入", "提交归档", "按平台下载"), [
        ("doc", "purple", "发行维护者", "确定源码修订与工具链", "平台配方"),
        ("gear", "blue", "编译静态库", "用 GN 和 Ninja 构建", "GitHub Actions"),
        ("box", "green", "平台归档", "按 RID 汇入版本草稿", "头文件与静态库"),
        ("code", "purple", "应用开发者", "按清单选择目标平台", "逐目标验证"),
    ]),
    ("vcpkg 依赖缓存 · 5 种配置分别验收", "purple", ("指定提交", "提交缓存", "批准后同步"), [
        ("doc", "purple", "消费方", "维护依赖清单与补丁", "缓存配方"),
        ("gear", "blue", "构建依赖", "用 vcpkg 生成原生包", "完整依赖闭包"),
        ("shield", "green", "缓存归档", "按配置汇入同一草稿", "原生 ZIP 与清单"),
        ("terminal", "purple", "开发机", "从本地只读缓存安装", "缺包即停止"),
    ]),
]


def draw():
    # 两行共享列宽。图标、文字、卡片内边距和箭头标签各有独立空间。
    card_width = max(124 + max(measure(t, 28, True), measure(s, 19))
                     for _, _, _, cards in ROWS for _, _, t, s, _ in cards)
    channel = max(measure(label, 20) for _, _, labels, _ in ROWS for label in labels) + 78
    margin, inset, card_height = 68, 30, 158
    lane_width = 2 * inset + 4 * card_width + 3 * channel
    lane_height = 84 + card_height + inset
    footer = 176 + len(ROWS) * (lane_height + 34)
    d = Diagram(TITLE, QUESTION, width=round(lane_width + 2 * margin), height=footer + 266)
    d.header(TITLE, [("按版本锁定", "purple"), ("独立验证", "blue"), ("只读消费", "green")])
    for row, (name, color, labels, cards) in enumerate(ROWS):
        y = 176 + row * (lane_height + 34)
        lane = d.container(margin, y, lane_width, lane_height, color, dashed=False, r=28)
        d.label(margin + inset, y + 48, name, 28, color, owner=lane)
        nodes = []
        for i, (icon, hue, title, subtitle, fact) in enumerate(cards):
            x = margin + inset + i * (card_width + channel)
            nodes.append(d.node(x, y + 84, card_width, card_height, icon, hue,
                                title, [(fact, hue)], subtitle, title_size=28, owner=lane))
        for a, b, label in zip(nodes, nodes[1:], labels):
            d.connect(a, b, color, "solid", label=label)
    d.toolbar(margin, footer, lane_width, [
        ("lock", "purple", "输入锁定", "源码、配方与工具链"),
        ("check", "green", "内容校验", "逐文件核对摘要"),
        ("cloud", "blue", "GitHub Release", "18 个包与两份公共文件"),
        ("undo", "purple", "回退", "重选已验证的旧版本"),
    ])
    d.note(margin, footer + 186, "两类归档共享 Skia m148 基线。GitHub Actions 支持单项补包，齐全后统一公开下载。")
    d.save(Path(__file__).with_suffix(".svg"))


if __name__ == "__main__":
    draw()
