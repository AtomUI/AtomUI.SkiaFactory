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
    ("平台开发包 · 按选择范围发布", "blue", ("锁定输入", "提交归档", "按平台下载"), [
        ("doc", "purple", "发行维护者", "确定源码修订与工具链", "平台配方"),
        ("gear", "blue", "编译静态库", "用 GN 和 Ninja 构建", "GitHub Actions"),
        ("box", "green", "创建 Release", "附上本批平台下载包", "全量或按需"),
        ("code", "purple", "应用开发者", "按清单选择目标平台", "头文件与静态库"),
    ]),
    ("vcpkg 依赖缓存 · 按配置独立发布", "purple", ("指定提交", "提交缓存", "批准后同步"), [
        ("doc", "purple", "消费方", "维护依赖清单与补丁", "缓存配方"),
        ("gear", "blue", "构建依赖", "用 vcpkg 生成原生包", "完整依赖闭包"),
        ("shield", "green", "创建 Release", "按配置附上二进制包", "原生 ZIP 与清单"),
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
        ("cloud", "blue", "GitHub Releases", "自动发布所选下载包"),
        ("undo", "purple", "回退", "重选已验证的旧版本"),
    ])
    d.note(margin, footer + 186, "GitHub Actions 负责全部编译与上传。全量平台包覆盖 13 个 RID、18 个构建目标。")
    d.save(Path(__file__).with_suffix(".svg"))


if __name__ == "__main__":
    draw()
