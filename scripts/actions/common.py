"""Small shared conventions for local runs and Actions runners."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from scripts.resolve import digest, unique_fields

ROOT = Path(__file__).resolve().parents[2]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique_fields)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((encode(value) + "\n").encode())
    return digest(path)


def commit():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(sha == os.environ.get("GITHUB_SHA", sha), "checkout differs from workflow commit")
    return sha


def workspace():
    path = Path(os.environ["SF_WORK"]).resolve()
    require(not path.is_relative_to(ROOT), "use a workspace outside the repository")
    path.mkdir(parents=True, exist_ok=True)
    return path


def output(key, value):
    text = value if isinstance(value, str) else encode(value)
    require("\n" not in text and "\r" not in text, "invalid multiline output")
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as stream:
            print(f"{key}={text}", file=stream)
    else:
        print(f"{key}={text}")


def summary(text):
    print(text)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            print(text, file=stream)


def reference(artifact_id, sha):
    ref = f"{os.environ['GITHUB_RUN_ID']}/{artifact_id}/{sha}"
    parse_ref(ref)
    return ref


def parse_ref(ref):
    require(re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*/[a-f0-9]{64}", ref), "expected run_id/artifact_id/sha256")
    return ref.split("/")
