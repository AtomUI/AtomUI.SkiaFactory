"""Compare synchronized locks and validate externally reviewed upgrade evidence."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from scripts.actions.common import digest, fingerprint, require
from scripts.atomvm_sync import _changes, _load_pair, _require_replay

UPGRADE = {
    "patch-application", "source-behavior-review", "manifest-expansion", "patch-behavior",
    "prototype-3.2.1", "prototype-3.2.3", "prototype-upgrade-matrix",
    "sksl1-corpus", "sksl1-pixels", "geometry-robustness-regression-corpus",
    "geometry-robustness-generated-corpus", "geometry-reference-digest-review",
}
REFUSAL = {"interface", "miss", "compiling", "reason", "failed-snap-id", "recovery"}


def checked_consumer(root, commit):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=root).strip()
    require(head == commit and not subprocess.check_output(
        ["git","status","--porcelain","--untracked-files=all"], cwd=root), "untrusted consumer checker")


def verify_upgrade(previous, proposed, records, logs, checker):
    """Validate the 12 records and bytes before handing them to the pinned consumer checker."""
    require(previous != proposed and re.fullmatch("[a-f0-9]{40}",proposed), "expected a new Skia revision")
    seen = set()
    for row in records:
        key = row["check"]
        require(key in UPGRADE and key not in seen, "duplicate or unknown upgrade check")
        seen.add(key)
        command = row["command"]
        log = Path(logs) / (key + ".log")
        require(row["revision"] == proposed and row["status"] == "passed"
                and type(row["exit_code"]) is int and row["exit_code"] == 0
                and type(row["executed"]) is int and row["executed"] > 0
                and isinstance(command,list) and command and all(isinstance(v,str) and v.strip() for v in command)
                and len(set(row["log_sha256"])) >= 4 and not log.is_symlink() and log.is_file()
                and log.stat().st_size > 0 and digest(log) == row["log_sha256"], f"invalid upgrade evidence: {key}")
    require(seen == UPGRADE, f"missing checks {sorted(UPGRADE-seen)}")
    checker(previous,proposed,records)


def consumer_checker(root, commit):
    def check(previous, proposed, records):
        checked_consumer(root,commit)
        entry = ("import json,sys; from tools.dependencies.lock import check_skia_upgrade; "
                 "p,n,r=json.load(sys.stdin); check_skia_upgrade(p,n,records=r)")
        proc = subprocess.run([sys.executable,"-B","-c",entry],cwd=root,env={"PATH":os.environ["PATH"]},
                              input=json.dumps([previous,proposed,records]),text=True,capture_output=True,timeout=60)
        require(proc.returncode == 0, "consumer upgrade checker rejected evidence")
    return check


def compare(old, new, *, replay):
    if replay:
        _require_replay(old)
        require(old == new, "replay differs from approved lock")
    delta = _changes(old,new)
    def entries(lock):
        return {x["path"]:x for patches in lock["patches"].values() for x in patches}
    a,b = entries(old),entries(new)
    for p in a.keys() - b.keys():
        require("recipe/"+p not in new["files"] and not any(p in group for group in new["selections"].values()),
                f"stale patch reference {p}")
    changed = {p: {"old":a.get(p),"new":b.get(p)} for p in sorted(a.keys()|b.keys()) if a.get(p)!=b.get(p)}
    upgraded = new["skia_source"]["commit"] != old["skia_source"]["commit"]
    affected = bool(changed or upgraded or delta["files"] or old["registry"] != new["registry"])
    if upgraded:
        for p in a.keys() & b.keys():
            changed.setdefault(p,{"old":a[p],"new":b[p]})
    return dict(mode="replay" if replay else "upgrade" if upgraded else "recipe",
                changes=changed, delta=delta, profiles=sorted(new["profiles"]) if affected else [],
                consumer_commit=new["commit"], skia=new["skia_source"]["commit"],
                dawn=new["skia_source"]["dawn_commit"], selection_sha256=fingerprint(new["selections"]))


def authorize_build(change, decisions):
    require(set(decisions)==set(change["changes"]), "missing or unrelated patch decisions")
    for path, action in change["changes"].items():
        decision = decisions[path]
        require(all(decision.get(f) for f in ("owner","reason","origin","regression","reproducer")),
                f"patch lacks review or regression basis: {path}")
        status = decision["upstream"]
        if not action["new"]:
            require(status in ("absorbed","withdrawn"), "unresolved patch may not be removed")
            if status=="withdrawn":
                require(decision.get("callers_removed") is True,"consumer requirement still active")
            if "016-" in path and status=="absorbed":
                require(REFUSAL <= set(decision["equivalence"]),"incomplete recorder equivalence")
            if "002-" in path:
                require(decision.get("016_context") and decision["gn_selection"]==change["selection_sha256"],
                        "recheck 016 context and GN selection")
        else:
            require(status in ("retained","new","partial","conflict"),"invalid decision for applied patch")
            if status in ("partial","conflict"):
                require(action["old"] and action["old"]["sha256"] != action["new"]["sha256"],
                        "unresolved patch conflict")
    return {"candidate": fingerprint(change), "decisions":fingerprint(decisions)}


def authorize_adoption(change, review, approvals, *, upgrade=None):
    require(review["candidate"]==fingerprint(change),"review does not match candidate")
    if change["mode"]=="upgrade":
        require(upgrade is not None and upgrade["proposed"]==change["skia"], "missing upgrade evidence")
        verify_upgrade(**upgrade)
    require(approvals and set(approvals)==set(change["profiles"]), "missing independent consumer observations")
    for key, item in approvals.items():
        require(item["candidate"]==review["candidate"] and item["reviewer"]!=item["builder"]
                and item["reviewer"] and item["builder"] and item["status"]=="passed"
                and item["executed"]>0 and item["regression"] and item["consumer"]
                and item["old_abi"]!=item["abi"] and item["old_input"]!=item["input_digest"]
                and item["rebuilt"] and item["toolchain"] and item["gn_defaults"], f"insufficient adoption evidence {key}")
    return fingerprint(approvals)


def inspect(previous, proposed, replay=False):
    _,old = _load_pair(Path(previous))
    _,new = _load_pair(Path(proposed))
    return compare(old,new,replay=replay)
