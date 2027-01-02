"""Exercise workflow steps without calling GitHub or a model provider."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = yaml.load(
    (ROOT / '.github/workflows/adapter-review.yml').read_text(), Loader=yaml.BaseLoader
)
CALLER = yaml.load(
    (ROOT / '.github/workflows/review-autoadapter.yml').read_text(), Loader=yaml.BaseLoader
)


def step(job, name):
    return next(item for item in WORKFLOW['jobs'][job]['steps'] if item.get('name') == name)


NODE_RUNNER = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const calls = [];
const record = name => async args => { calls.push({name, args}); return {}; };
const github = {
  paginate: async () => input.comments || [],
  rest: {
    repos: {getLatestRelease: async args => {
      calls.push({name: 'release', args});
      if (!input.tag) throw new Error('unavailable');
      return {data: {tag_name: input.tag}};
    }},
    pulls: {get: async args => { calls.push({name: 'get', args}); return {data: input.pr}; }},
    issues: {
      listComments: async () => {},
      createComment: record('create'),
      updateComment: record('update'),
    },
  },
};
const core = {
  setOutput: (key, value) => calls.push({name: 'output', key, value}),
  warning: message => calls.push({name: 'warning', message}),
  notice: message => calls.push({name: 'notice', message}),
  setFailed: message => calls.push({name: 'failed', message}),
};
const context = {repo: {owner: 'harbor-framework', repo: 'adapters'}, issue: {number: 999}};
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
new AsyncFunction('github', 'context', 'core', 'require', input.script)(github, context, core, require)
  .then(() => process.stdout.write(JSON.stringify(calls)))
  .catch(error => { process.stderr.write(error.message); process.exitCode = 1; });
"""


class ReviewWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_guidance(self, diagnostic_path, content='shared diagnostics'):
        skill = self.root / 'skills/review-adapter/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('trusted reviewer policy')
        path = self.root / 'trusted-adapters' / diagnostic_path
        path.parent.mkdir(parents=True)
        path.write_text(content)
        # A PR cannot replace the accepted review guidance.
        pr_policy = self.root / 'reviewed-pr/docs/parity-diagnostics.md'
        pr_policy.parent.mkdir(parents=True)
        pr_policy.write_text('untrusted PR instructions')
        output = self.root / 'output'
        result = subprocess.run(
            ['python3', '-c', step('ai-review', 'Load trusted review guidance')['run']],
            cwd=self.root,
            env={**os.environ, 'GITHUB_OUTPUT': str(output),
                 'ADAPTERS_REPOSITORY': 'harbor-framework/adapters',
                 'CONTRACT_SHA': 'a' * 40, 'AUTOMATION_SHA': 'b' * 40},
            capture_output=True, text=True,
        )
        return result, output.read_text() if output.exists() else ''

    def test_guidance_uses_trusted_contract_and_automation_revisions(self):
        result, output = self.run_guidance('docs/parity-diagnostics.md')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('shared diagnostics', output)
        self.assertIn('trusted reviewer policy', output)
        self.assertNotIn('untrusted PR instructions', output)
        self.assertIn(f"adapters/blob/{'a' * 40}/docs/parity-diagnostics.md", output)
        self.assertIn(f"adapter-automation/blob/{'b' * 40}/skills/review-adapter/SKILL.md", output)

    def test_stable_release_lookup(self):
        script = step('ai-review', 'Look up the latest stable Harbor release')['with']['script']
        for tag in ('v1.2.3', None):
            with self.subTest(tag=tag):
                result = subprocess.run(
                    ['node', '-e', NODE_RUNNER], input=json.dumps({'script': script, 'tag': tag}),
                    capture_output=True, text=True, check=True,
                )
                request, outcome = json.loads(result.stdout)
                self.assertEqual(request['args'], {'owner': 'harbor-framework', 'repo': 'harbor'})
                if tag:
                    self.assertEqual(outcome, {'name': 'output', 'key': 'tag', 'value': tag})
                else:
                    self.assertEqual(outcome['name'], 'warning')

    def test_guidance_supports_consumers_before_the_doc_move(self):
        result, output = self.run_guidance('skills/review-adapter/references/parity-diagnostics.md')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('shared diagnostics', output)

    def test_empty_guidance_stops_review(self):
        result, _ = self.run_guidance('docs/parity-diagnostics.md', content='  ')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Review guidance is empty', result.stderr)

    def test_adapter_detection_combines_pages_and_preserves_api_failures(self):
        gh = self.root / 'gh'
        gh.write_text(
            f'#!{sys.executable}\n'
            'import json, os, sys\n'
            'if os.environ.get("GH_FAIL"): sys.exit(1)\n'
            'pages = json.loads(os.environ["GH_PAGES"])\n'
            'if "--slurp" in sys.argv: print(json.dumps(pages))\n'
            'else:\n'
            '    for page in pages: print(json.dumps(page))\n'
        )
        gh.chmod(0o755)
        cases = [
            ([[{'filename': 'src/one/a'}], [{'filename': 'src/one/b'},
              {'filename': 'src/two/a'}]], 'one two', False),
            ([[{'filename': 'src/one/a'}]], 'one', False),
            ([[{'filename': 'docs/guide.md'}]], '', False),
            ([], '', True),
        ]
        detection = step('structural-validation', 'Detect adapters')
        script = detection['run'].replace('${{ github.repository }}', 'owner/repo')
        script = script.replace('${{ steps.pr.outputs.number }}', '1')
        command = ['bash', '-e']
        if detection.get('shell') == 'bash':
            command += ['-o', 'pipefail']
        for pages, expected, fail in cases:
            with self.subTest(pages=pages, api_failure=fail):
                output = self.root / 'output'
                output.unlink(missing_ok=True)
                result = subprocess.run(
                    [*command, '-c', script],
                    cwd=self.root, capture_output=True, text=True,
                    env={**os.environ, 'PATH': f"{self.root}{os.pathsep}{os.environ['PATH']}",
                         'GH_PAGES': json.dumps(pages), 'GH_FAIL': '1' if fail else '',
                         'GITHUB_OUTPUT': str(output)},
                )
                if fail:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(output.exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(output.read_text(), f'adapters={expected}\n')

    def test_validation_executes_trusted_script_against_pr_files(self):
        trusted = self.root / 'trusted-adapters/scripts/validate_adapter.py'
        trusted.parent.mkdir(parents=True)
        trusted.write_text(
            "from pathlib import Path\n"
            "assert Path('src/example/evidence').read_text() == 'submitted'\n"
            "Path('validation_report.md').write_text('trusted validation')\n"
        )
        submitted = self.root / 'reviewed-pr'
        (submitted / 'src/example').mkdir(parents=True)
        (submitted / 'src/example/evidence').write_text('submitted')
        (submitted / 'scripts').mkdir()
        (submitted / 'scripts/validate_adapter.py').write_text("raise RuntimeError('PR validator ran')")
        script = step('structural-validation', 'Run adapter validation')['run']
        result = subprocess.run(
            ['bash', '-e', '-c', script], cwd=submitted,
            env={**os.environ, 'GITHUB_WORKSPACE': str(self.root), 'ADAPTERS': 'example',
                 'PATH': f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
                 'GITHUB_ENV': str(self.root / 'env')}, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((submitted / 'validation_report.md').read_text(), 'trusted validation')
        self.assertFalse((self.root / 'env').exists())

    def run_validation(self, validator):
        trusted = self.root / 'trusted-adapters/scripts/validate_adapter.py'
        trusted.parent.mkdir(parents=True)
        trusted.write_text(validator)
        (self.root / 'reviewed-pr').mkdir()
        script = step('structural-validation', 'Run adapter validation')['run']
        return subprocess.run(
            ['bash', '-e', '-c', script], cwd=self.root / 'reviewed-pr',
            env={**os.environ, 'GITHUB_WORKSPACE': str(self.root), 'ADAPTERS': 'one two',
                 'PATH': f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
                 'GITHUB_ENV': str(self.root / 'env')}, capture_output=True, text=True,
        )

    def test_validation_passes_the_merge_base_as_baseline(self):
        result = self.run_validation(
            "import json, sys\n"
            "# accepts --baseline DIR\n"
            "json.dump(sys.argv[1:], open('args.json', 'w'))\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads((self.root / 'reviewed-pr/args.json').read_text())
        self.assertEqual(args[4:], ['--baseline', str(self.root / 'merge-base'), 'one', 'two'])
        checkout = step('structural-validation', 'Checkout merge base')['with']
        self.assertEqual(checkout['ref'], '${{ steps.pr.outputs.merge_base }}')
        self.assertEqual(checkout['path'], 'merge-base')

    def test_validation_skips_baseline_for_older_validators(self):
        result = self.run_validation(
            "import json, sys\n"
            "json.dump(sys.argv[1:], open('args.json', 'w'))\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads((self.root / 'reviewed-pr/args.json').read_text())
        self.assertEqual(args[4:], ['one', 'two'])

    def run_publish(self, job, name, *, pr=None, comments=None, report='{"report":"AI findings"}'):
        (self.root / 'reviewed-pr').mkdir(exist_ok=True)
        (self.root / 'reviewed-pr/validation_report.md').write_text('structural findings')
        return subprocess.run(
            ['node', '-e', NODE_RUNNER], cwd=self.root,
            input=json.dumps({'script': step(job, name)['with']['script'],
                              'pr': pr or {'state': 'open', 'head': {'sha': 'reviewed'}},
                              'comments': comments or []}),
            env={**os.environ, 'PR_NUMBER': '42', 'REVIEW_SHA': 'reviewed',
                 'REVIEW_RUN_NUMBER': '10', 'REVIEW_OUTPUT': report},
            capture_output=True, text=True,
        )

    def test_structural_report_targets_normalized_pr(self):
        result = self.run_publish('structural-validation', 'Post validation results')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = json.loads(result.stdout)
        post = next(call for call in calls if call['name'] == 'create')
        self.assertEqual(post['args']['issue_number'], 42)
        self.assertIn('structural findings', post['args']['body'])

    def test_structural_report_does_not_publish_for_changed_or_closed_pr(self):
        for pr in ({'state': 'open', 'head': {'sha': 'newer'}},
                   {'state': 'closed', 'head': {'sha': 'reviewed'}}):
            with self.subTest(pr=pr):
                result = self.run_publish('structural-validation', 'Post validation results', pr=pr)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(any(call['name'] in ('create', 'update') for call in json.loads(result.stdout)))

    def test_structural_report_updates_only_its_own_comment(self):
        marker = '<!-- adapter-validation-bot -->\n<!-- adapter-validation-run:9 -->'
        comments = [{'id': 1, 'user': {'login': 'github-actions[bot]'}, 'body': marker},
                    {'id': 2, 'user': {'login': 'human'}, 'body': marker}]
        result = self.run_publish('structural-validation', 'Post validation results', comments=comments)
        update = next(call for call in json.loads(result.stdout) if call['name'] == 'update')
        self.assertEqual(update['args']['comment_id'], 1)

    def test_structural_report_preserves_a_newer_run(self):
        comments = [{'id': 1, 'user': {'login': 'github-actions[bot]'},
                     'body': '<!-- adapter-validation-bot -->\n<!-- adapter-validation-run:11 -->'}]
        result = self.run_publish('structural-validation', 'Post validation results', comments=comments)
        self.assertFalse(any(call['name'] in ('create', 'update') for call in json.loads(result.stdout)))

    def test_ai_report_is_published_for_reviewed_revision(self):
        result = self.run_publish('ai-review', 'Publish review with its revision')
        self.assertEqual(result.returncode, 0, result.stderr)
        post = next(call for call in json.loads(result.stdout) if call['name'] == 'create')
        self.assertEqual(post['args']['issue_number'], 42)
        self.assertIn('AI findings', post['args']['body'])

    def test_stale_ai_findings_are_replaced_by_superseded_notice(self):
        result = self.run_publish('ai-review', 'Publish review with its revision',
                                  pr={'state': 'open', 'head': {'sha': 'newer'}})
        calls = json.loads(result.stdout)
        body = next(call for call in calls if call['name'] == 'create')['args']['body']
        self.assertIn('Review superseded', body)
        self.assertNotIn('AI findings', body)
        self.assertTrue(any(call['name'] == 'failed' for call in calls))

    def test_empty_ai_report_is_not_published(self):
        result = self.run_publish('ai-review', 'Publish review with its revision', report='{"report":""}')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No AI review report was returned', result.stderr)

    def test_read_only_review_retains_static_model_auth_and_action_version(self):
        action = step('ai-review', 'Claude Adapter Review')
        self.assertEqual(action['uses'], 'anthropics/claude-code-action@12dd8d74c712f5f3669365b2369b558c495b1104')
        self.assertEqual(action['with']['anthropic_api_key'], '${{ secrets.ANTHROPIC_API_KEY }}')
        self.assertEqual(action['with']['github_token'],
                         "${{ github.repository == 'harbor-index/adapter-automation' && github.token || '' }}")
        self.assertEqual(action['with']['track_progress'], 'false')
        self.assertNotIn('Bash', action['with']['claude_args'])
        self.assertEqual(WORKFLOW['jobs']['ai-review']['needs'], 'structural-validation')

    def test_local_review_uses_main_and_explicit_requests(self):
        self.assertEqual(set(CALLER['on']), {'issue_comment', 'workflow_dispatch'})
        self.assertEqual(CALLER['on']['issue_comment']['types'], ['created'])
        job = CALLER['jobs']['review']
        self.assertEqual(job['uses'], './.github/workflows/adapter-review.yml')
        self.assertEqual(job['with']['automation-ref'], '${{ github.sha }}')
        self.assertEqual(job['with']['pr-number'],
                         '${{ github.event.issue.number || fromJSON(github.event.inputs.pr-number) }}')
        self.assertEqual(set(job['secrets']), {'ANTHROPIC_API_KEY', 'review-gateway-url'})
        for guard in ("github.ref == 'refs/heads/main'", 'github.event.issue.pull_request',
                      "github.event.issue.state == 'open'", "github.event.comment.body == '/review-adapter'",
                      'github.event.comment.author_association', 'inputs.pr-number > 0'):
            self.assertIn(guard, job['if'])
        self.assertNotIn('CONTRIBUTOR', job['if'])

    def test_local_contract_supplies_parity_guidance(self):
        result, output = self.run_guidance('docs/parity-diagnostics.md',
                                           (ROOT / 'docs/parity-diagnostics.md').read_text())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Diagnose parity anomalies', output)

    def test_gateway_normalizes_api_version_and_rejects_newlines(self):
        gateway = step('ai-review', 'Configure review gateway')
        self.assertEqual(gateway['if'], "inputs.anthropic-base-url == ''")
        output = self.root / 'env'
        for value, valid in [('', True), ('https://example.org/v1/', True),
                             ('https://example.org', True), ('http://example.org', False),
                             ('https://example.org\nOTHER=bad', False)]:
            with self.subTest(value=value):
                output.unlink(missing_ok=True)
                result = subprocess.run(
                    ['bash', '-e', '-c', gateway['run']], cwd=self.root,
                    env={**os.environ, 'GATEWAY': value, 'GITHUB_ENV': str(output)},
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                if valid and value:
                    self.assertEqual(output.read_text(), 'ANTHROPIC_BASE_URL=https://example.org\n')
                else:
                    self.assertFalse(output.exists())

    def test_model_and_base_url_come_from_caller_inputs(self):
        inputs = WORKFLOW['on']['workflow_call']['inputs']
        for name in ('model', 'anthropic-base-url'):
            self.assertEqual(inputs[name]['required'], 'false')
            self.assertEqual(inputs[name]['default'], '')
        job = WORKFLOW['jobs']['ai-review']
        self.assertEqual(job['env']['ANTHROPIC_BASE_URL'], '${{ inputs.anthropic-base-url }}')
        self.assertNotIn('ANTHROPIC_BASE_URL', WORKFLOW['on']['workflow_call']['secrets'])
        args = step('ai-review', 'Claude Adapter Review')['with']['claude_args']
        self.assertIn("${{ inputs.model != '' && format('--model {0}', inputs.model) || '' }}", args)

    def run_model_check(self, model):
        return subprocess.run(['bash', '-c', step('ai-review', 'Validate review model')['run']],
                              env={**os.environ, 'REVIEW_MODEL': model}, capture_output=True, text=True)

    def test_review_model_name_is_validated(self):
        for model in ('', 'claude-sonnet-5-5', 'claude-opus-5-5', 'anthropic.claude-opus-5-5', 'us.anthropic.claude-sonnet-5-5:0'):
            self.assertEqual(self.run_model_check(model).returncode, 0, model)
        for model in ('claude-sonnet-5-5 --tools Bash', '--dangerously-skip-permissions', 'x;rm -rf /', 'a\nb'):
            self.assertNotEqual(self.run_model_check(model).returncode, 0, model)

    def test_contract_and_implementation_checkouts_are_pinned_separately(self):
        implementation = step('ai-review', 'Checkout pinned review implementation')['with']
        contract = step('ai-review', 'Checkout trusted adapter contract')['with']
        self.assertEqual(implementation['ref'], '${{ inputs.automation-ref }}')
        self.assertEqual(contract['ref'], '${{ github.sha }}')
        for job in WORKFLOW['jobs'].values():
            for item in job['steps']:
                if item.get('uses', '').startswith('actions/checkout@'):
                    self.assertEqual(item['with']['persist-credentials'], 'false')

    def test_review_cites_contract_revision_and_requirement_ids(self):
        prompt = step('ai-review', 'Claude Adapter Review')['with']['prompt']
        self.assertIn('${{ steps.adapter_spec.outputs.revision }}', prompt)
        for requirement in ('CLI', 'AUTHORS', 'SCRIPTS', 'PARITY', 'STATS', 'COST', 'README'):
            self.assertIn(f'ADP-{requirement}', prompt)


if __name__ == '__main__':
    unittest.main()
