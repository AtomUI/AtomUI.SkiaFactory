"""从 v1 的 Markdown 台账与验收结果读取进度，只使用 Python 标准库。"""

import argparse
import hashlib
import json
import math
import re
import sys
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "developments" / "v1"
STATES = {"待开始", "进行中", "阻塞", "待复核", "完成"}
VERDICTS = {"通过", "失败", "跳过", "未运行", "待核实", "不适用"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, f"重复字段或编号 {key}")
        data[key] = value
    return data


def rows(text, prefix):
    for line in text.splitlines():
        if line.startswith("| " + prefix):
            yield [part.strip() for part in line.strip("|").split("|")]


def valid_observation(value):
    def number(v):
        return type(v) is int or type(v) is float and math.isfinite(v)

    if isinstance(value, str):
        return bool(value.strip()) and len(value.splitlines()) == 1
    if isinstance(value, list):
        return len(value) == 2 and all(map(number, value)) and value[0] <= value[1]
    return isinstance(value, bool) or number(value)


def read_checks(path, plan, target, points):
    if not path.exists():
        return {}
    doc = json.loads(path.read_text("utf-8"), object_pairs_hook=unique)
    require(isinstance(doc, dict) and set(doc) == {"plan", "target", "checks"}, f"{path} 结果字段错误")
    require(doc["plan"] == plan and target != "—" and doc["target"] == target, f"{plan} 定义或候选不匹配")
    checks = doc["checks"]
    require(isinstance(checks, dict) and checks and checks.keys() <= points.keys(), f"{plan} 空结果或未知验收点")
    for key, item in checks.items():
        require(isinstance(item, dict) and item.keys() <= {"status", "observed", "reason"}, f"{key} 字段错误")
        status = item.get("status")
        require(status in VERDICTS, f"{key} 未知结论")
        if status == "通过":
            require("reason" not in item, f"{key} 通过项不写原因")
        else:
            require(isinstance(item.get("reason"), str) and item["reason"].strip(), f"{key} 缺原因")
        if status in {"通过", "失败"}:
            require("observed" in item, f"{key} 缺实际观察")
        if "observed" in item:
            require(valid_observation(item["observed"]) and status in {"通过", "失败", "待核实"},
                    f"{key} 实际观察不合法")
    return {key: item["status"] for key, item in checks.items()}


def load(root):
    def read(name):
        return (root / name).read_text("utf-8")

    spec = (root.parents[1] / "architecture.md").read_bytes()
    req = read("requirements.md")
    require(hashlib.sha256(spec).hexdigest() in req, "架构基线变化，请先复核覆盖范围")
    claims = unique((r[0][2:], r) for r in rows(req, "R-"))
    tasks = {}
    for link, name, stage, role, state, owner, target, reviewer, block in rows(read("progress.md"), "["):
        ident = link.partition("]")[0][1:]
        require(re.fullmatch(r"[A-Z]+-[A-Z0-9]+", ident) and ident not in tasks, f"任务编号错误 {ident}")
        require(link == f"[{ident}](tasks/{ident}.md)", f"{ident} 卡片链接错误")
        card = read(f"tasks/{ident}.md")
        require(card.startswith(f"# {ident} · {name}\n"), f"{ident} 标题不一致")
        plan = next(rows(card, "定义版本"))[1]
        require(re.fullmatch(ident + r"@[1-9]\d*", plan), f"{ident} 缺定义版本")
        deps = re.findall(r"^- \[([A-Z0-9-]+)\]\(", card, re.M)
        require(len(deps) == card.split("## 直接前置\n")[1].split("## 实施顺序")[0].count("- ["),
                f"{ident} 前置链接格式错误")
        points = unique(rows(card, ident + "."))
        claim = claims[ident]
        require(points and claim[3] == link and claim[4].split("、") == list(points), f"{ident} 验收归属不一致")
        require(state in STATES and all((owner, target, reviewer, block)), f"{ident} 状态字段错误")
        require(state in {"待开始", "阻塞"} or owner != "—", f"{ident} 缺执行人")
        require(state != "待开始" or (owner, target, reviewer, block) == ("—",) * 4, f"{ident} 待开始行已有执行数据")
        require(state != "阻塞" or block != "—", f"{ident} 缺解除条件")
        if target != "—" and (ident.startswith(("PKG-", "VC-")) or ident == "REL-04"):
            require(re.fullmatch("[0-9a-f]{64}", target), f"{ident} 候选必须是完整 SHA-256")
        results = read_checks(root / "results" / f"{ident}.json", plan, target, points)
        passed = {p for p, outcome in results.items() if outcome == "通过"}
        if state in {"待复核", "完成"}:
            require(passed == points.keys(), f"{ident} 缺少合格的验收点")
        if state == "完成":
            require(reviewer not in {owner, "—"} and block == "—", f"{ident} 复核或阻塞信息异常")
        tasks[ident] = dict(name=name, stage=stage, role=role, state=state, deps=deps, scope=next(rows(card, "范围"))[1],
                            owner=owner, block=block, points=points, results=results, passed=passed)

    ids = tasks.keys()
    require(set(t["stage"] for t in tasks.values()) == {f"M{i}" for i in range(6)}, "里程碑缺失或未定义")
    require(ids == claims.keys() == {p.stem for p in (root / "tasks").glob("*.md")}, "任务与需求集合不一致")
    require({p.stem for p in (root / "results").glob("*.json")} <= ids, "发现无归属结果")
    for key, t in tasks.items():
        deps = t["deps"]
        require(set(deps) <= ids and len(deps) == len(set(deps)), f"{key} 前置缺失或重复")
        t["waiting"] = [i for i in deps if tasks[i]["state"] != "完成"]
        require(t["state"] != "完成" or not t["waiting"], f"{key} 前置尚未签收")
    TopologicalSorter({i: t["deps"] for i, t in tasks.items()}).prepare()
    verify_targets(spec.decode(), read("deliverables.md"), tasks)
    return tasks


def verify_targets(spec, delivery, tasks):
    # 一份归档可能对应多份设备和模拟器结果，不能用包数代替目标数。
    expected = unique((rid, (file, int(count))) for rid, file, _, count, _ in
                      rows(spec.split("## 3. 平台矩阵")[1].split("### 3.1")[0], "`"))
    packages = {i for i in tasks if i.startswith("PKG-")}
    require({i for i in tasks if i.startswith("VC-")} ==
            {"VC-LNX64", "VC-TSAN", "VC-MCA64", "VC-MCX64", "VC-WNX64"}, "缓存配置不完整")
    require(packages == {i for i in tasks["REL-04"]["deps"] if i.startswith("PKG-")}, "整版候选漏包")
    require(len(expected) == len(packages) == 13, "要求 13 个平台包")
    seen = set()
    for rid, file, link, entries in rows(delivery, "`"):
        name, count = expected.pop(rid)
        ident = link.partition("]")[0][1:]
        packages.remove(ident)
        task = tasks[ident]
        require(file == name and task["scope"] == rid.strip("`"), f"{rid} 归档映射错误")
        pairs = re.findall(r"`([^`]+)` \[([\w.-]+)\]", entries)
        require(len(pairs) == count, f"{rid} 目标数错误")
        for target, point in pairs:
            require(target not in seen and task["points"][point].startswith(f"`{target}` "), f"{rid} 目标归属错误")
            seen.add(target)
        task["targets"] = dict(pairs)
    require(not expected and not packages and len(seen) == 18, "要求 18 个唯一目标")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="只校验台账")
    mode.add_argument("--task", help="查看单卡及其验收点")
    args = parser.parse_args()
    tasks = load(ROOT)
    done = {i for i, t in tasks.items() if t["state"] == "完成"}
    packages = {i for i in tasks if i.startswith("PKG-")}
    caches = {i for i in tasks if i.startswith("VC-")}
    tests = sum(len(t["points"]) for t in tasks.values())
    targets = sum(len(set(t.get("targets", {}).values()) & t["passed"]) for t in tasks.values())
    print(f"台账校验通过 · {len(tasks)} 项任务 · {tests} 个验收点")
    print(f"已签收 {len(done)}/{len(tasks)} · 平台包 {len(packages & done)}/13 · "
          f"目标消费通过 {targets}/18 · 缓存配置 {len(caches & done)}/{len(caches)}")
    if args.check:
        return
    if not args.task:
        for stage in sorted({t["stage"] for t in tasks.values()}):
            ids = {i for i, t in tasks.items() if t["stage"] == stage}
            print(f"{stage} 完成 {len(ids & done)}/{len(ids)}")
    if args.task:
        require(args.task in tasks, f"未知任务 {args.task}")
    for ident, t in tasks.items():
        if args.task and args.task != ident:
            continue
        wait = "、".join(t["waiting"]) or "无未完成前置"
        print(f"{t['stage']} {ident} {t['name']} | {t['state']} | {t['role']} / {t['owner']} | "
              f"{len(t['passed'])}/{len(t['points'])} | {wait}")
        if t["state"] == "阻塞":
            print("  阻塞", t["block"])
        if args.task:
            for point, criterion in t["points"].items():
                print(" ", point, t["results"].get(point, "未登记"), criterion)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, IndexError, StopIteration) as error:
        print("台账读取失败", error, file=sys.stderr)
        sys.exit(1)
