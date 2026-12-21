import importlib.util
import hashlib
import json
import os
import re
import shutil
import textwrap
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

spec = importlib.util.spec_from_file_location('official', Path(__file__).with_name('prepare-official-release.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def release(rid, tag=None, **values):
    return dict(id=rid, tag_name=tag or f'v1.0.{rid}', draft=False, prerelease=False,
                published_at=f'2026-11-{rid:02}T00:00:00Z', **values)


class SelectionTest(unittest.TestCase):
    def test_baseline_and_completed_are_not_republished(self):
        state = {'ignored': [1], 'completed': [2]}
        self.assertIsNone(module.choose([release(1), release(2)], state))

    def test_oldest_new_formal_release_first(self):
        draft = release(3)
        draft['draft'] = True
        alpha = release(4)
        alpha['prerelease'] = True
        self.assertEqual(2, module.choose([release(5), release(2), draft, alpha], {'ignored': [], 'completed': []})['id'])

    def test_manual_backfill_requires_explicit_permission(self):
        state = {'ignored': [1], 'completed': []}
        with self.assertRaises(ValueError):
            module.choose([release(1)], state, 'v1.0.1')
        self.assertEqual(1, module.choose([release(1)], state, 'v1.0.1', True)['id'])
        state['completed'] = [1]
        self.assertIsNone(module.choose([release(1)], state, 'v1.0.1', True))

    def test_missing_or_prerelease_tag_is_rejected(self):
        alpha = release(1)
        alpha['prerelease'] = True
        with self.assertRaises(ValueError):
            module.choose([alpha], {'ignored': [], 'completed': []}, alpha['tag_name'], True)

    def test_version_exceeds_every_stable_and_alpha(self):
        version, code = module.next_version({'versionName': '0.2.12', 'versionCode': '212'}, [
            {'versionName': '0.2.9', 'versionCode': '209'},
            {'versionName': '0.4.0-alpha.7', 'versionCode': '999'},
            {'versionName': '0.3.8', 'versionCode': '600'}])
        self.assertEqual(('0.4.0', 1000), (version, code))

    def test_release_pagination_does_not_drop_second_page(self):
        with patch.object(module, 'api', return_value=[[release(1)], [release(2)]]):
            self.assertEqual([1, 2], [r['id'] for r in module.releases(module.UPSTREAM)])

    def test_annotated_tag_uses_peeled_commit_and_detects_retag(self):
        state = {'observed': {}}
        tag_object = '1' * 40
        commit = '2' * 40
        refs = f'{tag_object}\trefs/tags/v1.0.1\n{commit}\trefs/tags/v1.0.1^{{}}'
        with patch.object(module, 'git', return_value=refs):
            module.observe_tags([release(1)], state)
        self.assertEqual(commit, state['observed']['1']['commit'])
        with patch.object(module, 'git', return_value=f'{tag_object}\trefs/tags/v1.0.1'):
            with self.assertRaisesRegex(RuntimeError, '移动或删除'):
                module.observe_tags([release(1)], state)

    def test_legacy_four_part_version_keeps_install_number_floor(self):
        self.assertEqual(('0.2.13', 10733), module.next_version(
            {'versionName': '0.2.12', 'versionCode': '212'},
            [{'versionName': '0.1.0.636', 'versionCode': '10732'}]))

    def test_pending_wins_over_ignored_backfill_and_new_earlier_release(self):
        state = {'ignored': [1, 2], 'completed': []}
        record = {'release_id': 2, 'tag': 'v1.0.2'}
        earlier = release(3)
        earlier['published_at'] = '2020-01-01T00:00:00Z'
        self.assertEqual(2, module.select_pending([release(1), release(2), earlier], state, record)['id'])
        with self.assertRaisesRegex(RuntimeError, '先恢复'):
            module.select_pending([release(1), release(2), earlier], state, record, 'v1.0.3', True)

    def test_overflow_and_malformed_version_fail_closed(self):
        with self.assertRaises(ValueError):
            module.next_version({'versionName': '0.2.12', 'versionCode': '2100000000'}, [])
        with self.assertRaises(ValueError):
            module.next_version({'versionName': '0.2.12-alpha.1', 'versionCode': '1'}, [])


class RepositoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        self.origin = Path(self.temp.name) / 'origin.git'
        self.root.mkdir()
        subprocess.run(['git', 'init', '--bare', str(self.origin)], check=True, capture_output=True)
        self.git('init', '-b', 'main')
        self.git('config', 'user.name', 'Official Test')
        self.git('config', 'user.email', 'official@example.test')
        for folder in ('.github', 'tools', str(Path(module.META).parent)):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        for file in ('.github/trusted', 'tools/trusted', 'AGENTS.md'):
            (self.root / file).write_text('fork owned')
        for name in ('prepare-official-release.py', 'publish-official-release.py'):
            (self.root / 'tools' / name).write_bytes(Path(__file__).with_name(name).read_bytes())
        (self.root / '.gitignore').write_text('__pycache__/\n')
        (self.root / 'business.txt').write_text('base\n')
        (self.root / 'version.properties').write_text('versionName=0.1.0\nversionCode=100\n')
        (self.root / module.META).write_text('const val VERSION = "0.1.0"\nconst val CODE = 100\nconst val COMMIT = "' + '0' * 40 + '"\n')
        self.commit('base')
        self.base = self.git('rev-parse', 'HEAD')
        self.git('checkout', '-b', 'upstream-source')
        (self.root / 'business.txt').write_text('official release\n')
        (self.root / '.github/trusted').write_text('untrusted upstream automation')
        (self.root / 'version.properties').write_text('versionName=0.1.1\nversionCode=101\n')
        self.commit('upstream release')
        self.target = self.git('rev-parse', 'HEAD')
        self.git('tag', 'v1.0.2')
        self.git('checkout', 'main')
        path = self.root / module.META
        path.write_text(path.read_text().replace('0' * 40, self.base))
        (self.root / 'version.properties').write_text('versionName=0.2.12\nversionCode=212\n')
        self.commit('fork metadata')
        self.original = self.git('rev-parse', 'HEAD')
        self.git('remote', 'add', 'origin', str(self.origin))
        self.git('remote', 'add', 'upstream', 'https://github.com/fw867/hypercar.git')
        self.git('push', 'origin', 'main', 'main:alpha')
        self.git('update-ref', 'refs/remotes/origin/alpha', 'HEAD')
        self.real_git = module.git
        self.patch_root = patch.object(module, 'ROOT', self.root)
        self.patch_root.start()
        self.addCleanup(self.patch_root.stop)
        self.output = self.root / '.git/output'
        self.env = patch.dict(os.environ, {'GITHUB_OUTPUT': str(self.output), 'OFFICIAL_REPO_DIR': str(self.root)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], text=True, stderr=subprocess.PIPE).strip()

    def commit(self, subject):
        self.git('add', '.')
        self.git('commit', '-m', subject)

    def invoke(self, upstream, own=None, args=None):
        def wrapped_git(*values, **kwargs):
            if values == ('ls-remote', 'upstream', 'refs/tags/*'):
                return '\n'.join(f'{self.base if r["id"] == 1 else self.target}\trefs/tags/{r["tag_name"]}' for r in upstream)
            if values[:3] == ('fetch', '--no-tags', 'upstream'):
                return self.git('update-ref', 'refs/upstream-official/selected', self.target)
            return self.real_git(*values, **kwargs)
        with patch.object(module, 'releases', side_effect=lambda repo: upstream if repo == module.UPSTREAM else (own or [])), \
                patch.object(module, 'git', side_effect=wrapped_git), patch.object(sys, 'argv', ['prepare', *(args or [])]):
            module.main()

    def initialize(self):
        self.invoke([release(1)])
        self.assertEqual(self.original, self.git('rev-parse', 'HEAD'))
        self.assertIn('changed=false', self.output.read_text())
        self.output.write_text('')

    def test_first_run_only_initializes_and_next_release_merges_exact_commit(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        self.assertIn('changed=true', self.output.read_text())
        self.assertEqual('official release\n', (self.root / 'business.txt').read_text())
        self.assertEqual('fork owned', (self.root / '.github/trusted').read_text())
        self.assertIn(self.target, (self.root / module.META).read_text())
        self.assertEqual({'versionName': '0.2.13', 'versionCode': '213'}, module.properties((self.root / 'version.properties').read_text()))
        self.git('merge-base', '--is-ancestor', self.target, 'HEAD')
        self.assertEqual(self.original, self.git('ls-remote', 'origin', 'refs/heads/main').split()[0])
        self.assertEqual(self.original, self.git('ls-remote', 'origin', 'refs/heads/alpha').split()[0])
        self.assertEqual('', self.git('status', '--porcelain'))

    def test_business_conflicts_abort_without_touching_main(self):
        self.initialize()
        (self.root / 'business.txt').write_text('fork conflicting edit\n')
        self.commit('fork business change')
        original = self.git('rev-parse', 'HEAD')
        self.git('update-ref', 'refs/remotes/origin/main', original)
        with self.assertRaisesRegex(RuntimeError, '源码冲突'):
            self.invoke([release(1), release(2)])
        self.assertEqual(original, self.git('rev-parse', 'HEAD'))
        self.assertEqual('', self.git('status', '--porcelain'))

    def test_unpublished_retry_reuses_same_commit_and_version(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        candidate = self.git('rev-parse', 'HEAD')
        # 模拟上次失败运行的发布步骤已推送 tag；重试以 tag 指向的候选为准。
        self.git('tag', 'v0.2.13', candidate)
        self.git('push', 'origin', 'main')
        self.output.write_text('')
        self.invoke([release(1), release(2)])
        self.assertEqual(candidate, self.git('rev-parse', 'HEAD'))
        self.assertIn('version=0.2.13', self.output.read_text())
        (self.root / 'later.txt').write_text('later main')
        self.commit('later main')
        self.git('push', 'origin', 'main')
        with self.assertRaisesRegex(RuntimeError, '源码或版本变化'):
            self.invoke([release(1), release(2)])

    def complete_release(self, draft=False):
        record = json.loads((self.root / module.PROVENANCE).read_text())
        candidate = self.git('rev-parse', 'refs/tags/v0.2.13^{commit}')
        checksum = ('a' * 64 + '  colorplay-next-0.2.13-release.apk\n').encode()
        value = release(10, 'v0.2.13')
        value.update(draft=draft, body='\n'.join((
            '### ColorPlay Next 0.2.13（正式版）', '- versionCode：213',
            '- 上游官方 Release 精确提交：fw867/hypercar @ ' + record['upstream'],
            '- 本仓库候选提交：' + candidate, '- APK SHA-256：' + 'a' * 64,
            '- 正式签名证书 SHA-256：e367837a3305e5fceff996028355d3b2c3fff26260af5572d287d732d1472d66')),
            assets=[{'name': 'colorplay-next-0.2.13-release.apk', 'size': 123, 'state': 'uploaded', 'digest': 'sha256:' + 'a' * 64},
                    {'name': 'colorplay-next-0.2.13-release.apk.sha256', 'size': len(checksum), 'state': 'uploaded',
                     'digest': 'sha256:' + hashlib.sha256(checksum).hexdigest()}])
        return value

    def test_pending_provenance_change_is_not_metadata(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        self.git('tag', 'v0.2.13')
        record = json.loads((self.root / module.PROVENANCE).read_text())
        record['subject'] = 'changed release identity'
        (self.root / module.PROVENANCE).write_text(json.dumps(record))
        self.commit('alter provenance')
        self.git('push', 'origin', 'main')
        with self.assertRaisesRegex(RuntimeError, '源码或版本变化'):
            self.invoke([release(1), release(2)])
        state_sha = self.git('ls-remote', 'origin', module.STATE_REF).split()[0]
        self.assertEqual([], json.loads(self.git('show', state_sha + ':state.json'))['completed'])

    def test_published_retry_only_advances_cursor_and_is_idempotent(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        self.git('push', 'origin', 'main')
        self.git('tag', 'v0.2.13')
        self.git('push', 'origin', 'v0.2.13')
        own = [self.complete_release()]
        saved = own[0].pop('assets')
        with self.assertRaisesRegex(RuntimeError, '附件缺失'):
            self.invoke([release(1), release(2)], own)
        own[0]['assets'] = saved
        self.output.write_text('')
        self.invoke([release(1), release(2)], own)
        self.assertIn('changed=false', self.output.read_text())
        self.invoke([release(1), release(2)], own)
        state_sha = self.git('ls-remote', 'origin', module.STATE_REF).split()[0]
        state = json.loads(self.git('show', state_sha + ':state.json'))
        self.assertEqual([2], state['completed'])

    def test_manual_backfill_pending_survives_scheduled_retry_with_earlier_new_event(self):
        self.invoke([release(1), release(2)])
        self.invoke([release(1), release(2)], args=['--tag', 'v1.0.2', '--allow-backfill'])
        candidate = self.git('rev-parse', 'HEAD')
        self.git('tag', 'v0.2.13', candidate)
        self.git('push', 'origin', 'main')
        earlier = release(3)
        earlier['published_at'] = '2020-01-01T00:00:00Z'
        self.invoke([release(1), release(2), earlier])
        self.assertEqual(candidate, self.git('rev-parse', 'HEAD'))
        record = json.loads((self.root / module.PROVENANCE).read_text())
        self.assertEqual(2, record['release_id'])

    def test_workflow_shell_preflight_prepare_resume_and_finalize(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        candidate = self.git('rev-parse', 'HEAD')
        self.git('tag', 'v0.2.13')
        self.git('push', 'origin', 'main', 'v0.2.13')
        (self.root / 'tools/trusted').write_text('metadata repair')
        self.commit('metadata repair')
        self.git('push', 'origin', 'main')
        helper = module.publisher_module()
        fixture = Path(self.temp.name) / 'api.json'
        value = self.complete_release(draft=True)
        run = {'id': 123, 'path': helper.WORKFLOW, 'head_sha': self.original,
               'event': 'schedule', 'head_branch': 'main', 'status': 'completed',
               'repository': {'full_name': module.REPO}, 'head_repository': {'full_name': module.REPO}}
        job = {'name': 'official', 'status': 'completed',
               'steps': [{'name': name, 'conclusion': 'success'} for name in helper.REQUIRED_STEPS]}
        fixture.write_text(json.dumps({'release': value, 'run': run, 'job': job,
                                       'upstream': [release(1), release(2)]}))
        bindir = Path(self.temp.name) / 'bin'
        bindir.mkdir()
        real_git = shutil.which('git')
        fake_git = bindir / 'git'
        fake_git.write_text('#!' + sys.executable + '\n' + textwrap.dedent('''\
            import os, subprocess, sys
            args = sys.argv[1:]
            offset = 2 if args[:1] == ['-C'] else 0
            command = args[offset:]
            if command[:2] == ['ls-remote', 'upstream']:
                print(os.environ['TEST_UPSTREAM_REFS'])
                sys.exit(0)
            if command[:3] == ['fetch', '--no-tags', 'upstream']:
                args[offset + 2] = os.environ['TEST_ROOT']
            os.execv(os.environ['TEST_REAL_GIT'], [os.environ['TEST_REAL_GIT'], *args])
            '''))
        fake_git.chmod(0o755)
        fake_gh = bindir / 'gh'
        fake_gh.write_text('#!' + sys.executable + '\n' + textwrap.dedent('''\
            import json, os, sys
            from pathlib import Path
            file = Path(os.environ['TEST_API'])
            data = json.loads(file.read_text())
            args = sys.argv[1:]
            if args[0] != 'api':
                raise SystemExit('禁止创建、上传或通过 tag 读取草稿')
            path = next(a for a in args[1:] if a.startswith('repos/'))
            with open(os.environ['TEST_CALLS'], 'a') as calls:
                calls.write(path + '\\n')
            if '/releases/tags/' in path:
                raise SystemExit('禁止 tags API')
            if path.endswith('/releases/10') and '--method' in args:
                payload = json.load(sys.stdin)
                assert payload == {'draft': False, 'prerelease': False, 'make_latest': 'true'}
                data['release']['draft'] = False
                file.write_text(json.dumps(data))
                answer = data['release']
            elif path.startswith('repos/fw867/hypercar/releases?'):
                answer = [data['upstream']]
            elif '/releases?' in path:
                answer = [[data['release']]]
            elif '/actions/workflows/' in path:
                answer = [{'workflow_runs': [data['run']]}]
            elif path.endswith('/actions/runs/123'):
                answer = data['run']
            elif '/actions/runs/123/jobs?' in path:
                answer = [{'jobs': [data['job']]}]
            else:
                raise SystemExit('未允许的 API：' + path)
            print(json.dumps(answer))
            '''))
        fake_gh.chmod(0o755)
        workflow = Path(__file__).resolve().parents[1] / '.github/workflows/official-upstream-release.yml'
        source = workflow.read_text()
        def shell_step(name):
            block = source.split('      - name: ' + name + '\n', 1)[1].split('\n      - name:', 1)[0]
            return textwrap.dedent(block.split('        run: |\n', 1)[1])
        preflight = shell_step('准备正式候选或初始化游标')
        # 本测试运行在被测测试文件内，跳过仅负责启动同一套测试的两行，保留完整生产预检与命令链。
        preflight = preflight.replace('python3 tools/test_publish_official_release.py', ':').replace('python3 tools/test_prepare_official_release.py', ':')
        resume = shell_step('恢复既有候选的完整正式草稿')
        self.git('remote', 'remove', 'upstream')
        self.output.write_text('')
        calls = Path(self.temp.name) / 'calls'
        runner = Path(self.temp.name) / 'runner'
        runner.mkdir()
        env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ['PATH'],
                   TEST_ROOT=str(self.root), TEST_REAL_GIT=real_git, TEST_API=str(fixture), TEST_CALLS=str(calls),
                   TEST_UPSTREAM_REFS=f'{self.base}\\trefs/tags/v1.0.1\n{self.target}\\trefs/tags/v1.0.2'.replace('\\t', '\t'),
                   REQUESTED_TAG='', ALLOW_BACKFILL='false', RUNNER_TEMP=str(runner),
                   GITHUB_STEP_SUMMARY=str(runner / 'summary'))
        original_fixture = fixture.read_text()
        for fault in ('missing_asset', 'digest', 'gate', 'run_source'):
            data = json.loads(original_fixture)
            if fault == 'missing_asset':
                data['release']['assets'].pop()
            elif fault == 'digest':
                data['release']['assets'][0]['digest'] = 'sha256:' + 'f' * 64
            elif fault == 'gate':
                data['job']['steps'][1]['conclusion'] = 'skipped'
            else:
                data['run']['head_sha'] = 'f' * 40
            fixture.write_text(json.dumps(data))
            with self.subTest(fault=fault):
                result = subprocess.run(['bash', '-c', preflight], cwd=self.root, env=env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(json.loads(fixture.read_text())['release']['draft'])
                self.assertNotIn('resume=true', self.output.read_text())
                state_sha = self.git('ls-remote', 'origin', module.STATE_REF).split()[0]
                self.assertEqual([], json.loads(self.git('show', state_sha + ':state.json'))['completed'])
            self.git('remote', 'remove', 'upstream')
        fixture.write_text(original_fixture)
        result = subprocess.run(['bash', '-c', preflight], cwd=self.root, env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        outputs = dict(line.split('=', 1) for line in self.output.read_text().splitlines())
        self.assertEqual(outputs['changed'], 'false')
        self.assertEqual(outputs['resume'], 'true')
        self.assertEqual(outputs['candidate'], candidate)
        state_sha = self.git('ls-remote', 'origin', module.STATE_REF).split()[0]
        self.assertEqual([], json.loads(self.git('show', state_sha + ':state.json'))['completed'])
        env.update(VERSION=outputs['version'], CANDIDATE=outputs['candidate'], VALIDATED_RUN=outputs['validated_run'])
        result = subprocess.run(['bash', '-c', resume], cwd=self.root, env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(json.loads(fixture.read_text())['release']['draft'])
        state_sha = self.git('ls-remote', 'origin', module.STATE_REF).split()[0]
        self.assertEqual([2], json.loads(self.git('show', state_sha + ':state.json'))['completed'])
        self.assertEqual(candidate, self.git('ls-remote', 'origin', 'refs/tags/v0.2.13').split()[0])
        self.assertNotIn('/releases/tags/', calls.read_text())

    def test_observed_tag_move_fails_before_any_candidate(self):
        self.invoke([release(1), release(2)])
        self.target = self.base
        with self.assertRaisesRegex(RuntimeError, '移动或删除'):
            self.invoke([release(1), release(2)])
        self.assertEqual(self.original, self.git('rev-parse', 'HEAD'))

    def missing_release_after_metadata_fixture(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        candidate = self.git('rev-parse', 'HEAD')
        self.git('tag', 'v0.2.13')
        self.git('push', '--atomic', 'origin', 'main', 'refs/tags/v0.2.13')
        (self.root / 'tools/trusted').write_text('trusted metadata-only repair')
        self.commit('repair notes generation only')
        self.git('push', 'origin', 'main')
        self.output.write_text('')
        return candidate

    def test_missing_release_metadata_rebuild_requires_exact_permission(self):
        candidate = self.missing_release_after_metadata_fixture()
        for permitted in ('', 'f' * 40):
            with self.subTest(permitted=permitted), patch.dict(os.environ, {
                    'OFFICIAL_REBUILD_CANDIDATE': permitted, 'OFFICIAL_REBUILD_RUN': '123'}):
                with self.assertRaisesRegex(RuntimeError, '显式授权'):
                    self.invoke([release(1), release(2)])
                self.assertNotIn('changed=true', self.output.read_text())
        self.assertEqual(candidate, self.git('ls-remote', 'origin', 'refs/tags/v0.2.13').split()[0])

    def test_explicit_missing_release_rebuild_revalidates_source_tag_and_original_gates(self):
        candidate = self.missing_release_after_metadata_fixture()
        helper = Mock()
        head = self.git('rev-parse', 'HEAD')
        with patch.dict(os.environ, {'OFFICIAL_REBUILD_CANDIDATE': candidate, 'OFFICIAL_REBUILD_RUN': '123'}), \
                patch.object(module, 'publisher_module', return_value=helper):
            self.invoke([release(1), release(2)])
        helper.validate_git_context.assert_called_once_with('v0.2.13', candidate)
        helper.validate_remote_tag.assert_called_once_with('v0.2.13', candidate)
        helper.validate_prior_run.assert_called_once_with('123', candidate)
        self.assertIn('changed=true', self.output.read_text())
        self.assertIn('rebuild=true', self.output.read_text())
        self.assertEqual(head, self.git('rev-parse', 'HEAD'))
        self.assertEqual(candidate, self.git('ls-remote', 'origin', 'refs/tags/v0.2.13').split()[0])

    def test_missing_release_rebuild_rejects_failed_original_gates(self):
        candidate = self.missing_release_after_metadata_fixture()
        helper = Mock()
        helper.validate_prior_run.side_effect = RuntimeError('original gates failed')
        with patch.dict(os.environ, {'OFFICIAL_REBUILD_CANDIDATE': candidate, 'OFFICIAL_REBUILD_RUN': '123'}), \
                patch.object(module, 'publisher_module', return_value=helper):
            with self.assertRaisesRegex(RuntimeError, 'original gates failed'):
                self.invoke([release(1), release(2)])
        self.assertNotIn('changed=true', self.output.read_text())

    def test_missing_release_permission_never_allows_runtime_source_changes(self):
        candidate = self.missing_release_after_metadata_fixture()
        (self.root / 'business.txt').write_text('different runtime source')
        self.commit('not metadata')
        self.git('push', 'origin', 'main')
        with patch.dict(os.environ, {'OFFICIAL_REBUILD_CANDIDATE': candidate, 'OFFICIAL_REBUILD_RUN': '123'}):
            with self.assertRaisesRegex(RuntimeError, '源码或版本变化'):
                self.invoke([release(1), release(2)])
        self.assertNotIn('changed=true', self.output.read_text())

    def test_real_notes_sha_line_falls_back_cleanly_before_tag_exists(self):
        source = (Path(__file__).resolve().parents[1] / '.github/workflows/official-upstream-release.yml').read_text()
        line = next(line.strip() for line in source.splitlines() if 'echo "- 本仓库候选提交：' in line)
        result = subprocess.run(['bash', '-euc', line], cwd=self.root,
            env={**os.environ, 'VERSION': '0.2.13'}, capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('- 本仓库候选提交：' + self.original + '\n', result.stdout)
        self.git('tag', 'v0.2.13', self.base)
        result = subprocess.run(['bash', '-euc', line], cwd=self.root,
            env={**os.environ, 'VERSION': '0.2.13'}, capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('- 本仓库候选提交：' + self.base + '\n', result.stdout)

    def candidate_for_cas_test(self):
        self.initialize()
        self.invoke([release(1), release(2)])
        return self.git('rev-parse', 'HEAD')

    def advance_remote_for_cas_test(self, parent):
        candidate = self.git('rev-parse', 'HEAD')
        self.git('checkout', '--detach', parent)
        (self.root / 'manual.txt').write_text('new manual source change')
        self.commit('manual main advance')
        advanced = self.git('rev-parse', 'HEAD')
        self.git('push', 'origin', 'HEAD:refs/heads/main')
        self.git('checkout', '--detach', candidate)
        return advanced

    def run_cas_shell(self, base=None, before_publish_only=False):
        source = (Path(__file__).resolve().parents[1] / '.github/workflows/official-upstream-release.yml').read_text()
        block = source.split('      - name: 所有验证通过后 CAS 更新 main 与正式 tag 并发布\n', 1)[1].split('\n      - name:', 1)[0]
        shell = textwrap.dedent(block.split('        run: |\n', 1)[1])
        if before_publish_only:
            shell = shell.split('# 仅新建时上传', 1)[0]
        summary = self.root / '.git/cas-summary'
        result = subprocess.run(['bash', '-c', shell], cwd=self.root, env={**os.environ,
            'BASE': base or self.original, 'VERSION': '0.2.13', 'NAME': 'must-not-upload.apk',
            'GITHUB_STEP_SUMMARY': str(summary)}, capture_output=True, text=True)
        return result, summary

    def test_cas_stale_unpublished_candidate_skips_without_tag_or_cursor_write(self):
        self.candidate_for_cas_test()
        state = self.git('ls-remote', 'origin', module.STATE_REF)
        advanced = self.advance_remote_for_cas_test(self.original)
        result, summary = self.run_cas_shell()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn('旧候选安全跳过', summary.read_text())
        self.assertEqual(advanced, self.git('ls-remote', 'origin', 'refs/heads/main').split()[0])
        self.assertEqual('', self.git('tag', '--list', 'v0.2.13'))
        self.assertEqual('', self.git('ls-remote', 'origin', 'refs/tags/v0.2.13'))
        self.assertEqual(state, self.git('ls-remote', 'origin', module.STATE_REF))

    def test_cas_stale_candidate_does_not_overwrite_manually_published_same_version(self):
        self.candidate_for_cas_test()
        advanced = self.advance_remote_for_cas_test(self.original)
        self.git('push', 'origin', advanced + ':refs/tags/v0.2.13')
        result, _ = self.run_cas_shell()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(advanced, self.git('ls-remote', 'origin', 'refs/tags/v0.2.13').split()[0])
        self.assertEqual('', self.git('tag', '--list', 'v0.2.13'))

    def test_cas_stale_already_pushed_candidate_is_not_silently_skipped(self):
        candidate = self.candidate_for_cas_test()
        self.git('push', 'origin', 'HEAD:refs/tags/v0.2.13')
        self.advance_remote_for_cas_test(self.original)
        result, summary = self.run_cas_shell()
        self.assertNotEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn('候选标签已推送', result.stdout)
        self.assertFalse(summary.exists())
        self.assertEqual(candidate, self.git('ls-remote', 'origin', 'refs/tags/v0.2.13').split()[0])

    def test_cas_candidate_present_in_remote_main_requires_recovery(self):
        candidate = self.candidate_for_cas_test()
        self.git('push', 'origin', 'HEAD:refs/heads/main')
        self.advance_remote_for_cas_test(candidate)
        result, summary = self.run_cas_shell()
        self.assertNotEqual(0, result.returncode)
        self.assertIn('候选已进入远端主线', result.stdout)
        self.assertFalse(summary.exists())

    def test_cas_remote_rewind_is_not_normal_supersession(self):
        self.candidate_for_cas_test()
        subprocess.run(['git', '--git-dir', str(self.origin), 'update-ref', 'refs/heads/main', self.base], check=True)
        result, summary = self.run_cas_shell()
        self.assertNotEqual(0, result.returncode)
        self.assertFalse(summary.exists())
        self.assertEqual('', self.git('tag', '--list', 'v0.2.13'))

    def test_cas_remote_query_error_remains_fatal(self):
        self.candidate_for_cas_test()
        self.git('remote', 'set-url', 'origin', str(Path(self.temp.name) / 'missing.git'))
        result, summary = self.run_cas_shell()
        self.assertNotEqual(0, result.returncode)
        self.assertNotIn('::notice::', result.stdout)
        self.assertFalse(summary.exists())

    def test_cas_unchanged_base_still_pushes_candidate_and_tag_atomically(self):
        candidate = self.candidate_for_cas_test()
        result, summary = self.run_cas_shell(before_publish_only=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertFalse(summary.exists())
        self.assertEqual(candidate, self.git('ls-remote', 'origin', 'refs/heads/main').split()[0])
        self.assertEqual(candidate, self.git('ls-remote', 'origin', 'refs/tags/v0.2.13').split()[0])

    def test_state_compare_and_swap_rejects_stale_writer(self):
        self.initialize()
        old = self.git('ls-remote', 'origin', module.STATE_REF).split()[0]
        state = {'ignored': [1], 'completed': [2]}
        module.save_state(state, old)
        with self.assertRaises(subprocess.CalledProcessError):
            module.save_state({'ignored': [1], 'completed': [3]}, old)


if __name__ == '__main__':
    unittest.main()
