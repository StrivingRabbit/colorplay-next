#!/usr/bin/env python3
"""Validate an exact, reviewed source candidate. Never fetch/merge/bump or change main/alpha."""
import os
from pathlib import Path
import re
import subprocess


def validate_candidate(root, ref, expected_commit):
    root = Path(root)
    values = dict(line.strip().split("=", 1) for line in (root / "version.properties").read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith("#"))
    version = values["versionName"].strip()
    match = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-alpha\.([1-9][0-9]*)", version)
    if not match or ref != "refs/heads/alpha-candidate/" + version:
        raise ValueError("候选分支必须与 Alpha 版本严格对应，不能发布 main/alpha 或正式版")
    major, minor, patch, serial = map(int, match.groups())
    code = int(values["versionCode"])
    if code != major * 10000 + minor * 100 + patch - serial or code < 1:
        raise ValueError("Alpha 安装编号必须低于同核心版本正式版并符合版本号归一公式")
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise ValueError("必须固定精确的候选提交")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    if git("rev-parse", "HEAD") != expected_commit:
        raise ValueError("候选提交发生变化，停止发布")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("候选源码不是干净的精确提交")
    source = (root / "app/src/main/java/io/github/hypercar/UpstreamBase.kt").read_text()
    upstream_match = re.search(r'const val COMMIT = "([0-9a-f]{40})"', source)
    if not upstream_match:
        raise ValueError("缺少有效底座提交")
    upstream = upstream_match.group(1)
    result = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", upstream, expected_commit])
    if result.returncode != 0:
        raise ValueError("底座记录不是候选提交的真实祖先，禁止仅改版本冒充合并")
    return {"changed": "true", "version": version, "code": str(code), "upstream": upstream}


def main():
    if os.environ.get("GITHUB_REPOSITORY") != "StrivingRabbit/colorplay-next":
        raise ValueError("只允许本项目发布")
    values = validate_candidate(os.environ["ALPHA_REPO_DIR"], os.environ["GITHUB_REF"], os.environ["GITHUB_SHA"])
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write("".join(f"{key}={value}\n" for key, value in values.items()))
    print("固定 Alpha 候选：", values["version"], "code=" + values["code"], "upstream=" + values["upstream"])


if __name__ == "__main__":
    main()
