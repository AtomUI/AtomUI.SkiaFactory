"""用 atomui-architecture-diagram 生成同目录下的二进制交付图。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".agents/skills/atomui-architecture-diagram/scripts"))
from archdiagram import Diagram, measure


TITLE = "AtomUI.SkiaFactory 二进制交付"
QUESTION = "平台开发包和 vcpkg 依赖缓存分别如何构建、验证并交给使用者？"
ROWS = [
    ("平台开发包 · 整版发布", "blue", ("锁定输入", "提交归档", "按平台下载"), [
        ("doc", "purple", "发行维护者", "确定源码修订与工具链", "平台配方"),
        ("gear", "blue", "编译静态库", "用 GN 和 Ninja 构建", "18 个构建目标"),
        ("box", "green", "核验整版", "逐目标链接包外样例", "13 个平台归档"),
        ("code", "purple", "应用开发者", "按清单选择目标平台", "头文件与静态库"),
    ]),
    ("vcpkg 依赖缓存 · 按配置独立发布", "purple", ("指定提交", "提交缓存", "批准后同步"), [
        ("doc", "purple", "配方维护者", "提供依赖清单与补丁", "缓存配方"),
        ("gear", "blue", "构建依赖", "用 vcpkg 生成原生包", "完整依赖闭包"),
        ("shield", "green", "验证恢复", "从空目录恢复并运行样例", "清单与安装审计"),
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
        d.pill(lane.right - 140, y + 20, "待实现", "orange", 18, True, owner=lane)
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
        ("cloud", "blue", "GitHub Releases", "按授权发布固定版本"),
        ("undo", "purple", "回退", "重选已验证的旧版本"),
    ])
    d.note(margin, footer + 186, "平台发行的完整性由 13 个归档共同决定。消费项目独立验证应用的运行能力。")
    d.save(Path(__file__).with_suffix(".svg"))


if __name__ == "__main__":
    draw()
