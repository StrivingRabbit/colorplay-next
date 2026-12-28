import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load("prepare_candidate", "prepare-alpha-candidate.py")
publish = load("publish_candidate", "publish-alpha-candidate.py")


class PrepareCandidateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Candidate Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.root / "seed").write_text("base")
        self.git("add", "seed")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        self.source = self.root / "app/src/main/java/io/github/hypercar/UpstreamBase.kt"
        self.source.parent.mkdir(parents=True)
        self.source.write_text(f'const val COMMIT = "{self.base}"\n')
        (self.root / "version.properties").write_text("versionName=0.3.7-alpha.1\nversionCode=307\n")
        self.commit()
        self.ref = "refs/heads/alpha-candidate/0.3.7-alpha.1"

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "candidate")
        self.head = self.git("rev-parse", "HEAD")

    def test_exact_source_and_normalized_alpha_code_are_accepted(self):
        result = prepare.validate_candidate(self.root, self.ref, self.head)
        self.assertEqual({"changed": "true", "version": "0.3.7-alpha.1", "code": "307", "upstream": self.base}, result)
        self.assertEqual(self.head, self.git("rev-parse", "HEAD"))

    def test_main_and_alpha_are_never_candidate_targets(self):
        for ref in ("refs/heads/main", "refs/heads/alpha", "refs/heads/alpha-candidate/0.3.6-alpha.1"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                prepare.validate_candidate(self.root, ref, self.head)

    def test_code_must_match_normalized_core_version(self):
        (self.root / "version.properties").write_text("versionName=0.3.7-alpha.1\nversionCode=306\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "安装编号"):
            prepare.validate_candidate(self.root, self.ref, self.head)

    def test_non_alpha_cannot_be_published(self):
        (self.root / "version.properties").write_text("versionName=0.3.7\nversionCode=307\n")
        self.commit()
        with self.assertRaises(ValueError):
            prepare.validate_candidate(self.root, self.ref, self.head)

    def test_changed_head_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "提交发生变化"):
            prepare.validate_candidate(self.root, self.ref, self.base)

    def test_dirty_source_is_rejected(self):
        (self.root / "seed").write_text("uncommitted")
        with self.assertRaisesRegex(ValueError, "干净"):
            prepare.validate_candidate(self.root, self.ref, self.head)

    def test_faking_upstream_record_without_ancestry_is_rejected(self):
        self.source.write_text('const val COMMIT = "' + "0" * 40 + '"\n')
        self.commit()
        with self.assertRaisesRegex(ValueError, "真实祖先"):
            prepare.validate_candidate(self.root, self.ref, self.head)


class PublishCandidateTest(unittest.TestCase):
    def test_package_version_and_code_must_all_match(self):
        text = "package: name='com.emxxme.colorplaynext.alpha' versionCode='307' versionName='0.3.7-alpha.1'"
        publish.validate_badging(text, "0.3.7-alpha.1", 307)
        for bad in (text.replace("307", "306"), text.replace("0.3.7-alpha.1", "0.3.6-alpha.1"),
                    text.replace("com.emxxme.colorplaynext.alpha", "com.emxxme.colorplaynext"),
                    text.replace("com.emxxme.colorplaynext.alpha", "io.github.hypercar")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                publish.validate_badging(bad, "0.3.7-alpha.1", 307)

    def test_only_public_prerelease_at_exact_commit_is_accepted(self):
        release = dict(tag_name="v0.3.7-alpha.1", prerelease=True, draft=False,
                       published_at="2026-12-08", target_commitish="a" * 40)
        publish.validate_release(release, "0.3.7-alpha.1", "a" * 40)
        for change in (dict(prerelease=False), dict(draft=True), dict(target_commitish="b" * 40)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                publish.validate_release(dict(release, **change), "0.3.7-alpha.1", "a" * 40)

    def test_uploaded_attachment_must_match_digest_and_be_unique(self):
        import hashlib
        asset = dict(name="app.apk", state="uploaded", digest="sha256:" + hashlib.sha256(b"apk").hexdigest())
        self.assertEqual(asset, publish.asset_digest(dict(assets=[asset]), "app.apk", b"apk"))
        for assets in ([], [asset, asset], [dict(asset, state="new")], [dict(asset, digest="sha256:bad")]):
            with self.subTest(assets=assets), self.assertRaises(ValueError):
                publish.asset_digest(dict(assets=assets), "app.apk", b"apk")

    def test_candidate_workflow_cannot_dispatch_auto_upstream_or_formal_publish(self):
        workflow = (ROOT.parent / ".github/workflows/alpha-candidate.yml").read_text()
        self.assertIn("branches: ['alpha-candidate/**']", workflow)
        self.assertIn("[alpha-release]", workflow)
        self.assertNotIn("schedule:", workflow)
        reusable = (ROOT.parent / ".github/workflows/alpha-upstream.yml").read_text()
        self.assertIn("python3 tools/prepare-alpha-candidate.py", reusable)
        self.assertIn("python3 tools/publish-alpha-candidate.py", reusable)
        self.assertIn("!startsWith(github.ref, 'refs/heads/alpha-candidate/')", reusable)
        self.assertIn('"--prerelease", "--latest=false"', (ROOT / "publish-alpha-candidate.py").read_text())


if __name__ == "__main__":
    unittest.main()
