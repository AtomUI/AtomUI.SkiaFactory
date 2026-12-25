"""用 atomui-architecture-diagram 生成总体架构图和补丁同步图。"""

import os
import sys
from pathlib import Path

SKILL = Path(os.environ.get("ATOMUI_DIAGRAM_SKILL", Path.home() / ".agents/skills/atomui-architecture-diagram"))
sys.path.insert(0, str(SKILL / "scripts"))
from archdiagram import Diagram, measure

OUT = Path(__file__).parent
MARGIN = 68


def overview():
    title = "系统边界与职责"
    question = "消费方与 SkiaFactory 如何分工，两类产物分别在哪里验证？"
    # 左栏给出输入所有者。中栏按交付形式分别组织构建，右栏给出验收者。
    rows = [
        (("code", "purple", "消费方", "维护端口和补丁原件", "固定配方提交"),
         ("database", "blue", "构建依赖缓存", "用 vcpkg 构建并核验 ZIP", "按包核对 ABI"),
         ("terminal", "green", "消费方工程", "从空安装树只读恢复", "5 种配置分别验证"),
         "单向同步", "清单与 ZIP"),
        (("doc", "purple", "平台维护者", "选择平台配方与目标", "独立锁定输入"),
         ("box", "blue", "组装开发包", "用 GN 和 Ninja 编译静态库", "13 个平台归档"),
         ("window", "green", "包外样例", "按目标链接并绘制", "18 个目标逐项验证"),
         "目标配方", "平台归档"),
    ]
    widths = [max(124 + max(measure(row[i][2], 28, True), measure(row[i][3], 19))
                  for row in rows) for i in range(3)]
    gap = max(168, max(measure(s, 20, True) for r in rows for s in r[3:]) + 78)
    pad, height, space = 30, 158, 24
    x1 = MARGIN + widths[0] + gap
    x2 = x1 + widths[1] + 2 * pad + gap
    zone_top = 172
    zone_height = 84 + 2 * height + space + pad
    width = round(x2 + widths[2] + MARGIN)
    note_y = zone_top + zone_height + 58
    d = Diagram(title, question, width=width, height=note_y + 78)
    d.header(title, [("单向同步", "purple"), ("隔离构建", "blue"), ("分别验收", "green")])
    zone = d.container(x1, zone_top, widths[1] + 2 * pad, zone_height, "red")
    for x, label, color, owner in [(MARGIN, "构建输入", "purple", None),
                                   (x1 + pad, "AtomUI.SkiaFactory", "red", zone),
                                   (x2, "消费验证", "green", None)]:
        d.label(x, zone_top + 51, label, 30, color, owner=owner)
    for i, row in enumerate(rows):
        y = zone_top + 84 + i * (height + space)
        cards = []
        for j, x in enumerate((MARGIN, x1 + pad, x2)):
            glyph, color, name, detail, tag = row[j]
            cards.append(d.node(x, y, widths[j], height, glyph, color, name, [(tag, color)], detail,
                                title_size=28, owner=zone if j == 1 else None))
        d.connect(cards[0], cards[1], "purple", "dashed", label=row[3])
        d.connect(cards[1], cards[2], "blue", "solid", label=row[4])
    d.note(MARGIN, note_y, "SkiaFactory 只读同步补丁。消费方核对安装的依赖和实际渲染行为，决定是否采用该版本。")
    d.save(OUT / "skia-system.svg")


def sync():
    title = "补丁版本切换"
    question = "维护者如何引入新提交，同时让正在运行的构建继续使用原来的补丁？"
    steps = [
        ("refresh", "purple", "生成候选", "从完整提交读取原件", "--update", "只读访问来源"),
        ("search", "blue", "核对并评审", "核对来源、顺序与摘要", "--check --input", "维护者审定输入"),
        ("lock", "green", "按锁准备", "读取已审定的只读快照", "--locked --offline", "零网络请求"),
    ]
    labels = ("候选与差异", "提交声明与锁")
    gap = max(168, max(measure(s, 20, True) for s in labels) + 78)
    card_width = max(312, max(measure(row[3], 20, True) for row in steps) + 64)
    width = round(MARGIN * 2 + len(steps) * card_width + 2 * gap)
    top, height = 184, 326
    recovery_y = top + height + 104
    d = Diagram(title, question, width=width, height=recovery_y + 188)
    d.header(title, [("显式更新", "purple"), ("只读快照", "blue"), ("按锁重试", "green")])
    cards = []
    for i, (glyph, hue, name, detail, flag, tag) in enumerate(steps):
        cards.append(d.step(MARGIN + i * (card_width + gap), top, card_width, height,
                            i + 1, glyph, hue, name, line=detail, code=[flag],
                            pills=[(tag, hue)], pill_size=18))
    for a, b, label in zip(cards, cards[1:], labels):
        d.connect(a, b, "blue", "solid", label=label)
    reject = d.module(cards[1].x, recovery_y, card_width, 116, "undo", "red",
                      "保留原版本", "拒绝切换并核对差异")
    d.connect(cards[1], reject, "red", "dashed", label="基线已变")
    d.module(cards[0].x, recovery_y, card_width, 116, "code", "purple",
             "补丁归属", "由消费方统一维护")
    d.module(cards[2].x, recovery_y, card_width, 116, "clock", "blue",
             "已有构建", "沿用原提交和原锁")
    d.save(OUT / "skia-sync.svg")


if __name__ == "__main__":
    overview()
    sync()
