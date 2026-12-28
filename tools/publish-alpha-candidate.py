#!/usr/bin/env python3
"""Publish a tested source candidate as prerelease only; never move main/alpha/existing tags."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

EXPECTED_CERT = "e367837a3305e5fceff996028355d3b2c3fff26260af5572d287d732d1472d66"
REPO = "StrivingRabbit/colorplay-next"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_badging(text, version, code):
    match = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)' versionName='([^']+)'", text, re.M)
    require(match is not None and match.groups() == ("com.emxxme.colorplaynext.alpha", str(code), version),
            "Alpha 包名、显示版本或安装编号不匹配")


def validate_release(release, version, commit):
    require(release["tag_name"] == "v" + version, "Release tag 不匹配")
    require(release["prerelease"] and not release["draft"] and release.get("published_at"), "必须是真实公开的 Alpha 预发布")
    require(release.get("target_commitish") == commit, "Release 不是本次精确候选提交")


def asset_digest(release, name, data):
    assets = [asset for asset in release["assets"] if asset["name"] == name]
    require(len(assets) == 1 and assets[0]["state"] == "uploaded", "发布附件缺失、重复或未上传完成")
    expected = hashlib.sha256(data).hexdigest()
    require(assets[0].get("digest") == "sha256:" + expected, "GitHub 附件摘要与当前构建不一致，禁止覆盖")
    return assets[0]


def main():
    require(os.environ["GITHUB_REPOSITORY"] == REPO, "只允许本项目发布")
    version, code, commit, name = (os.environ[key] for key in ("VERSION", "CODE", "GITHUB_SHA", "NAME"))
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-alpha\.[1-9][0-9]*", version), "仅允许 Alpha 版本")
    require(os.environ["GITHUB_REF"] == "refs/heads/alpha-candidate/" + version, "发布分支与版本不匹配")
    require(name == "colorplay-next-" + version + "-release.apk", "附件名称不匹配")
    def run(*args):
        return subprocess.check_output(args, text=True).strip()
    def api(path):
        return json.loads(run("gh", "api", path))
    require(run("git", "rev-parse", "HEAD") == commit, "候选 HEAD 已变化")
    remote = run("git", "ls-remote", "origin", os.environ["GITHUB_REF"]).split()
    require(len(remote) == 2 and remote[0] == commit, "远程候选分支发生并发变化")
    sdk = Path(os.environ.get("ANDROID_HOME") or os.environ["ANDROID_SDK_ROOT"])
    aapt = sorted((sdk / "build-tools").glob("*/aapt2"))[-1]
    validate_badging(run(str(aapt), "dump", "badging", name), version, code)
    certs = (Path(os.environ["RUNNER_TEMP"]) / "alpha-certs.txt").read_text()
    fingerprints = re.findall(r"(?:Signer #\d+ certificate|V2 Signer: certificate) SHA-256 digest:\s*([0-9a-fA-F]{64})", certs)
    require([fp.lower() for fp in fingerprints] == [EXPECTED_CERT] and "CN=Android Debug" not in certs, "原证书校验失败")
    with zipfile.ZipFile(name) as archive:
        require("lib/arm64-v8a/libhypercar_core.so" in archive.namelist(), "缺少当前源码编译的原生核心")
    apk = Path(name).read_bytes()
    checksum = Path(name + ".sha256").read_bytes()
    require(checksum.decode() == hashlib.sha256(apk).hexdigest() + "  " + name + "\n", "校验附件不匹配")
    latest_before = api("repos/" + REPO + "/releases/latest")["tag_name"]
    releases = []
    page = 1
    while True:
        batch = api(f"repos/{REPO}/releases?per_page=100&page={page}")
        releases.extend(batch)
        if len(batch) < 100:
            break
        page += 1
        require(page <= 100, "Release 分页异常")
    tag = "v" + version
    existing = [release for release in releases if release["tag_name"] == tag]
    require(len(existing) <= 1, "同名 Release 不唯一")
    for release in releases:
        if release["draft"] or release["tag_name"] == tag:
            continue
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-alpha\.[1-9][0-9]*)?", release["tag_name"]):
            continue
        properties = run("git", "show", release["tag_name"] + ":version.properties")
        published_code = re.search(r"^versionCode=([0-9]+)\s*$", properties, re.M)
        require(published_code is not None and int(code) > int(published_code.group(1)), "安装编号不高于已发布正式/Alpha版本")
    if not existing:
        require(not run("git", "ls-remote", "origin", "refs/tags/" + tag), "同名标签已存在，禁止覆盖")
        notes = Path(os.environ["RUNNER_TEMP"]) / "alpha-notes.md"
        notes.write_text(notes.read_text() + "\n### 本次提交\n\n" + run("git", "log", "-1", "--format=%B") + "\n")
        subprocess.run(["gh", "release", "create", tag, name, name + ".sha256", "--repo", REPO,
                        "--target", commit, "--title", "ColorPlay Next " + version, "--notes-file", str(notes),
                        "--prerelease", "--latest=false"], check=True)
    release = api("repos/" + REPO + "/releases/tags/" + tag)
    validate_release(release, version, commit)
    refs = run("git", "ls-remote", "origin", "refs/tags/" + tag, "refs/tags/" + tag + "^{}").splitlines()
    peeled = [line.split()[0] for line in refs if line.endswith("^{}")]
    require((peeled or [line.split()[0] for line in refs]) == [commit], "发布标签不是候选提交")
    for asset_name, data in ((name, apk), (name + ".sha256", checksum)):
        asset = asset_digest(release, asset_name, data)
        downloaded = subprocess.check_output(["gh", "api", "-H", "Accept: application/octet-stream",
                                              f"repos/{REPO}/releases/assets/{asset['id']}"])
        require(hashlib.sha256(downloaded).digest() == hashlib.sha256(data).digest(), "真实下载附件摘要不匹配")
    require(api("repos/" + REPO + "/releases/latest")["tag_name"] == latest_before, "正式版 latest 意外变化，停止后续操作")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        summary.write("\n### 已发布 Alpha（未更新 main/alpha/latest）\n" + release["html_url"] + "\n")
    print(release["html_url"])


if __name__ == "__main__":
    main()
