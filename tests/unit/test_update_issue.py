# Copyright 2025 Canonical Ltd.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Test the issue comment generation."""

import http.client
import json
import pathlib
import urllib.error
from typing import cast
from unittest import mock

import pytest
import yaml

import charmhub_listing_review.evaluate as evaluate
import charmhub_listing_review.update_issue as update_issue
from charmhub_listing_review.evaluate import CheckResult, EvaluationResult


@mock.patch('random.choice')
@mock.patch('subprocess.run')
@mock.patch('yaml.safe_load')
@mock.patch('pathlib.Path.open')
def test_assign_review_multiple_reviewers(
    mock_open, mock_yaml_load, mock_subprocess_run, mock_random_choice
):
    reviewers_yaml = {
        'reviewers': {
            '@alice': {'name': 'Alice'},
            '@bob': {'name': 'Bob'},
            '@carol': {'name': 'Carol'},
        }
    }
    mock_yaml_load.return_value = reviewers_yaml
    mock_open.return_value.__enter__.return_value = mock.Mock()
    mock_subprocess_run.return_value = mock.Mock()
    mock_random_choice.return_value = '@bob'
    reviewer = update_issue.assign_review(42, pathlib.Path('reviewers.yaml'))
    assert reviewer == '@bob'
    mock_random_choice.assert_called_once_with(['@alice', '@bob', '@carol'])
    mock_subprocess_run.assert_called_once_with(
        [
            'gh',
            'issue',
            'edit',
            '42',
            '--add-assignee',
            'bob',
        ],
        check=True,
    )


@mock.patch('subprocess.run')
@mock.patch('yaml.safe_load')
@mock.patch('pathlib.Path.open')
def test_assign_review_single_reviewer(mock_open, mock_yaml_load, mock_subprocess_run):
    reviewers_yaml = {
        'reviewers': {
            '@alice': {'name': 'Alice'},
        }
    }
    mock_yaml_load.return_value = reviewers_yaml
    mock_open.return_value.__enter__.return_value = mock.Mock()
    mock_subprocess_run.return_value = mock.Mock()
    reviewer = update_issue.assign_review(99, pathlib.Path('reviewers.yaml'))
    assert reviewer == '@alice'
    mock_subprocess_run.assert_called_once_with(
        [
            'gh',
            'issue',
            'edit',
            '99',
            '--add-assignee',
            'alice',
        ],
        check=True,
    )


@mock.patch('subprocess.run')
def test_assign_to_overrides_automatic_assignment(mock_subprocess_run):
    empty_comments = json.dumps({'comments': []})
    mock_subprocess_run.return_value = mock.Mock(returncode=0, stdout=empty_comments)
    update_issue.update_gh_issue(
        issue_number=42,
        summary='Review `my-charm` for public listing on Charmhub',
        comment='test comment',
        reviewers_file=pathlib.Path('reviewers.yaml'),
        assign_to='tonyandrewmeyer',
    )
    # Should assign to the specified user, not pick randomly.
    mock_subprocess_run.assert_any_call(
        ['gh', 'issue', 'edit', '42', '--add-assignee', 'tonyandrewmeyer'],
        check=True,
    )


@mock.patch('subprocess.run')
def test_assign_to_strips_at_prefix(mock_subprocess_run):
    empty_comments = json.dumps({'comments': []})
    mock_subprocess_run.return_value = mock.Mock(returncode=0, stdout=empty_comments)
    update_issue.update_gh_issue(
        issue_number=42,
        summary='Review `my-charm` for public listing on Charmhub',
        comment='test comment',
        reviewers_file=pathlib.Path('reviewers.yaml'),
        assign_to='@tonyandrewmeyer',
    )
    mock_subprocess_run.assert_any_call(
        ['gh', 'issue', 'edit', '42', '--add-assignee', 'tonyandrewmeyer'],
        check=True,
    )


@mock.patch('subprocess.run')
def test_assign_to_dry_run_does_not_call_gh(mock_subprocess_run):
    empty_comments = json.dumps({'comments': []})
    mock_subprocess_run.return_value = mock.Mock(returncode=0, stdout=empty_comments)
    update_issue.update_gh_issue(
        issue_number=42,
        summary='Review `my-charm` for public listing on Charmhub',
        comment='test comment',
        reviewers_file=pathlib.Path('reviewers.yaml'),
        dry_run=True,
        assign_to='tonyandrewmeyer',
    )
    # In dry-run with assign_to, no gh issue edit calls should be made.
    for call in mock_subprocess_run.call_args_list:
        args = call[0][0] if call[0] else call[1].get('args', [])
        assert '--add-assignee' not in args


@mock.patch('charmhub_listing_review.update_issue.get_default_branch', return_value='main')
@mock.patch('subprocess.run')
def test_get_details_from_issue(mock_subprocess_run, mock_get_default_branch):
    issue_body = """
### Charm name
my-charm

### Demo
https://demo.example.com

### Project Repository
https://github.com/canonical/my-charm

### Charm Directory

_No response_

### CI Linting
https://ci.example.com/lint

### CI Release
https://ci.example.com/release

### CI Integration Tests
https://ci.example.com/integration

### Documentation Link
https://docs.example.com
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['name'] == 'my-charm'
    assert details['demo_url'] == 'https://demo.example.com'
    assert details['project_repo'] == 'https://github.com/canonical/my-charm'
    assert details['charm_dir'] == '.'
    assert details['ci_linting'] == 'https://ci.example.com/lint'
    assert details['ci_release_url'] == 'https://ci.example.com/release'
    assert details['ci_integration_url'] == 'https://ci.example.com/integration'
    assert details['documentation_link'] == 'https://docs.example.com'
    assert details['review_branch'] == 'main'
    assert (
        details['contribution_link']
        == 'https://github.com/canonical/my-charm/blob/main/CONTRIBUTING.md'
    )
    assert details['license_link'] == 'https://github.com/canonical/my-charm/blob/main/LICENSE'
    assert (
        details['security_link'] == 'https://github.com/canonical/my-charm/blob/main/SECURITY.md'
    )
    mock_get_default_branch.assert_called_once_with('https://github.com/canonical/my-charm')


@mock.patch('charmhub_listing_review.update_issue.get_default_branch')
@mock.patch('subprocess.run')
def test_get_details_from_issue_with_explicit_branch(mock_subprocess_run, mock_get_default_branch):
    issue_body = """
### Charm name
my-charm

### Demo
https://demo.example.com

### Project Repository
https://github.com/canonical/my-charm

### CI Linting
https://ci.example.com/lint

### CI Release
https://ci.example.com/release

### CI Integration Tests
https://ci.example.com/integration

### Documentation Link
https://docs.example.com

### Review Branch
26.04
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['review_branch'] == '26.04'
    assert (
        details['contribution_link']
        == 'https://github.com/canonical/my-charm/blob/26.04/CONTRIBUTING.md'
    )
    assert details['license_link'] == 'https://github.com/canonical/my-charm/blob/26.04/LICENSE'
    assert (
        details['security_link'] == 'https://github.com/canonical/my-charm/blob/26.04/SECURITY.md'
    )
    mock_get_default_branch.assert_not_called()


@mock.patch('charmhub_listing_review.update_issue.get_default_branch')
@mock.patch('subprocess.run')
def test_get_details_from_issue_with_old_branch_heading(
    mock_subprocess_run, mock_get_default_branch
):
    issue_body = """
### Charm name
my-charm

### Project Repository
https://github.com/canonical/my-charm

### Default Branch

26.04
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['review_branch'] == '26.04'
    mock_get_default_branch.assert_not_called()


@mock.patch('subprocess.run')
def test_get_details_from_issue_with_charm_dir(mock_subprocess_run):
    issue_body = """
### Charm name
my-charm

### Demo
https://demo.example.com

### Project Repository
https://github.com/canonical/my-charm-operators

### Charm Directory
charms/my-charm

### CI Linting
https://ci.example.com/lint

### CI Release
https://ci.example.com/release

### CI Integration Tests
https://ci.example.com/integration

### Documentation Link
https://docs.example.com
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['charm_dir'] == 'charms/my-charm'


@mock.patch('charmhub_listing_review.update_issue.get_default_branch', return_value='main')
@mock.patch('subprocess.run')
def test_get_details_from_issue_extracts_urls_from_link_fields(
    mock_subprocess_run, mock_get_default_branch
):
    issue_body = """
### Charm name
my-charm

### Demo
Deployment Tutorial: https://demo.example.com/tutorial/

### Project Repository
Source: https://github.com/canonical/my-charm (main branch)

### Charm Directory

_No response_

### CI Linting
Lint job https://ci.example.com/lint

### CI Release
See https://ci.example.com/release for releases

### CI Integration Tests
Integration: https://ci.example.com/integration and https://ci.example.com/other

### Documentation Link
Docs - https://docs.example.com
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['name'] == 'my-charm'
    assert details['demo_url'] == 'https://demo.example.com/tutorial/'
    assert details['project_repo'] == 'https://github.com/canonical/my-charm'
    assert details['ci_linting'] == 'https://ci.example.com/lint'
    assert details['ci_release_url'] == 'https://ci.example.com/release'
    assert details['ci_integration_url'] == 'https://ci.example.com/integration'
    assert details['documentation_link'] == 'https://docs.example.com'
    assert (
        details['contribution_link']
        == 'https://github.com/canonical/my-charm/blob/main/CONTRIBUTING.md'
    )
    mock_get_default_branch.assert_called_once_with('https://github.com/canonical/my-charm')


@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        (
            'Source: https://github.com/canonical/my-charm.',
            'https://github.com/canonical/my-charm',
        ),
        (
            '[my-charm](https://github.com/canonical/my-charm)',
            'https://github.com/canonical/my-charm',
        ),
        ('See <https://github.com/canonical/my-charm>', 'https://github.com/canonical/my-charm'),
        (
            'https://github.com/canonical/my-charm, main branch',
            'https://github.com/canonical/my-charm',
        ),
        ('(https://github.com/canonical/my-charm).', 'https://github.com/canonical/my-charm'),
        (
            'https://en.wikipedia.org/wiki/Juju_(software)',
            'https://en.wikipedia.org/wiki/Juju_(software)',
        ),
        ('https://demo.example.com/tutorial/', 'https://demo.example.com/tutorial/'),
        ('Repo: HTTPS://github.com/canonical/my-charm', 'HTTPS://github.com/canonical/my-charm'),
        ('See the README', 'See the README'),
    ],
)
def test_extract_url_drops_surrounding_punctuation(value: str, expected: str):
    assert update_issue._extract_url(value) == expected


@mock.patch('charmhub_listing_review.update_issue.get_default_branch', return_value='main')
@mock.patch('subprocess.run')
def test_get_details_from_issue_keeps_link_fields_without_a_url(
    mock_subprocess_run, mock_get_default_branch
):
    issue_body = """
### Charm name
my-charm

### Demo
See the README

### Project Repository
https://github.com/canonical/my-charm

### CI Linting
_No response_

### CI Release
https://ci.example.com/release

### CI Integration Tests
https://ci.example.com/integration

### Documentation Link
docs.example.com
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['demo_url'] == 'See the README'
    assert details['ci_linting'] is None
    assert details['documentation_link'] == 'docs.example.com'


@mock.patch('charmhub_listing_review.update_issue.get_default_branch', return_value='main')
@mock.patch('subprocess.run')
def test_get_details_from_issue_with_blank_branch(mock_subprocess_run, mock_get_default_branch):
    issue_body = """
### Project Repository

https://github.com/canonical/my-charm

### Review Branch

_No response_
"""
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    details = update_issue.get_details_from_issue(123)
    assert details['review_branch'] == 'main'
    assert details['license_link'] == 'https://github.com/canonical/my-charm/blob/main/LICENSE'
    mock_get_default_branch.assert_called_once_with('https://github.com/canonical/my-charm')


@mock.patch('charmhub_listing_review.update_issue.get_default_branch')
@mock.patch('subprocess.run')
def test_get_details_from_issue_reads_every_template_field(
    mock_subprocess_run, mock_get_default_branch
):
    template_path = (
        pathlib.Path(__file__).parents[2] / '.github' / 'ISSUE_TEMPLATE' / 'listing-request.yml'
    )
    template = yaml.safe_load(template_path.read_text())
    # Markdown blocks are only shown on the form, and don't appear in the issue.
    inputs = {
        item['id']: item['attributes']['label']
        for item in template['body']
        if item['type'] != 'markdown'
    }
    # Render the issue the way that GitHub does, with a distinct value for each field.
    issue_body = '\n\n'.join(f'### {label}\n\nvalue-{id_}' for id_, label in inputs.items())
    mock_subprocess_run.return_value = mock.Mock(stdout=json.dumps({'body': issue_body}))
    # A plain dict, so that it can be indexed with the non-literal keys below.
    details = dict(update_issue.get_details_from_issue(123))
    # This deliberately repeats the mapping in get_details_from_issue, so that a heading read
    # into the wrong key fails here.
    expected_keys = {
        'Name': 'name',
        'Demo': 'demo_url',
        'Repository-Link': 'project_repo',
        'Charm-Directory': 'charm_dir',
        'CI-Linting': 'ci_linting',
        'CI-Release': 'ci_release_url',
        'CI-Integration': 'ci_integration_url',
        'Documentation-Link': 'documentation_link',
        'Review-Branch': 'review_branch',
    }
    assert inputs.keys() == expected_keys.keys()
    for id_, key in expected_keys.items():
        assert details[key] == f'value-{id_}'
    mock_get_default_branch.assert_not_called()


def test_issue_summary():
    name = 'my-charm'
    summary = update_issue.issue_summary(name)
    assert summary == 'Review `my-charm` for public listing on Charmhub'


def _make_issue_data(**overrides):
    defaults = {
        'name': 'my-charm',
        'demo_url': 'https://demo.example.com',
        'project_repo': 'https://github.com/canonical/my-charm',
        'ci_linting': 'https://ci.example.com/lint',
        'ci_release_url': 'https://ci.example.com/release',
        'ci_integration_url': 'https://ci.example.com/integration',
        'documentation_link': 'https://docs.example.com',
        'contribution_link': 'https://github.com/canonical/my-charm/blob/main/CONTRIBUTING.md',
        'license_link': 'https://github.com/canonical/my-charm/blob/main/LICENSE',
        'security_link': 'https://github.com/canonical/my-charm/blob/main/SECURITY.md',
        'review_branch': 'main',
        'charm_dir': '.',
    }
    defaults.update(overrides)
    return defaults


def _make_evaluation(checks):
    """Create a mock EvaluationResult with the given checks."""
    return EvaluationResult(checks=checks)


def test_apply_automated_checks_ticks_passed():
    """A passing check with a matching checklist_id flips '[ ]' to '[x]'."""
    result = CheckResult(
        name='charm_has_icon',
        passed=True,
        description='ignored — matching is now by ID, not description text',
        context={},
        checklist_id='charm-has-icon',
    )
    comment = '* [ ] The charm has an icon. <!-- id: charm-has-icon -->'
    with mock.patch(
        'charmhub_listing_review.update_issue.evaluate',
        return_value=_make_evaluation([result]),
    ):
        output = update_issue.apply_automated_checks(_make_issue_data(), comment)
    assert output == '* [x] The charm has an icon. <!-- id: charm-has-icon -->'


def test_apply_automated_checks_leaves_failed_unticked():
    """A failed check leaves the checkbox empty for the reviewer."""
    result = CheckResult(
        name='charm_has_icon',
        passed=False,
        description='...',
        context={},
        checklist_id='charm-has-icon',
    )
    comment = '* [ ] The charm has an icon. <!-- id: charm-has-icon -->'
    with mock.patch(
        'charmhub_listing_review.update_issue.evaluate',
        return_value=_make_evaluation([result]),
    ):
        output = update_issue.apply_automated_checks(_make_issue_data(), comment)
    assert output == '* [ ] The charm has an icon. <!-- id: charm-has-icon -->'


def test_apply_automated_checks_ignores_unknown_id():
    """A check whose id isn't in the comment leaves the comment unchanged."""
    result = CheckResult(
        name='charm_has_icon',
        passed=True,
        description='...',
        context={},
        checklist_id='something-else-entirely',
    )
    comment = '* [ ] The charm has an icon. <!-- id: charm-has-icon -->'
    with mock.patch(
        'charmhub_listing_review.update_issue.evaluate',
        return_value=_make_evaluation([result]),
    ):
        output = update_issue.apply_automated_checks(_make_issue_data(), comment)
    assert output == comment


def test_apply_automated_checks_skips_checks_without_checklist_id():
    """Checks with checklist_id=None never tick anything."""
    result = CheckResult(
        name='check_charm_name',
        passed=True,
        description='...',
        context={},
        checklist_id=None,
    )
    # A line that happens to share a description prefix would have been
    # ticked by the old string-matching code; it must NOT be ticked now.
    comment = (
        '* [ ] The charm name should be slug-oriented. <!-- id: best-practice-charm-name-slug -->'
    )
    with mock.patch(
        'charmhub_listing_review.update_issue.evaluate',
        return_value=_make_evaluation([result]),
    ):
        output = update_issue.apply_automated_checks(_make_issue_data(), comment)
    assert output == comment


def test_apply_automated_checks_multiline_comment():
    """Items with IDs on different lines are ticked independently."""
    results = [
        CheckResult(
            name='repository_name',
            passed=True,
            description='...',
            context={},
            checklist_id='best-practice-repository-naming',
        ),
        CheckResult(
            name='charm_has_icon',
            passed=False,
            description='...',
            context={},
            checklist_id='charm-has-icon',
        ),
    ]
    comment = (
        '* [ ] The charm has an icon. <!-- id: charm-has-icon -->\n'
        '* [ ] Name the repository... <!-- id: best-practice-repository-naming -->\n'
        '* [ ] Some manual item, no id.\n'
    )
    with mock.patch(
        'charmhub_listing_review.update_issue.evaluate',
        return_value=_make_evaluation(results),
    ):
        output = update_issue.apply_automated_checks(_make_issue_data(), comment)
    assert '* [ ] The charm has an icon. <!-- id: charm-has-icon -->' in output
    assert '* [x] Name the repository... <!-- id: best-practice-repository-naming -->' in output
    assert '* [ ] Some manual item, no id.' in output


@mock.patch('charmhub_listing_review.evaluate._fetch_url', return_value=None)
@mock.patch('charmhub_listing_review.evaluate._url_ok', return_value=True)
@mock.patch('charmhub_listing_review.evaluate._clone_repo')
def test_apply_automated_checks_reports_missing_charm_dir(
    mock_clone, mock_url_ok, mock_fetch_url, tmp_path
):
    """A typo in the Charm Directory field is reported, and the URL-only checks still tick."""
    mock_clone.return_value = tmp_path
    comment = (
        '* [ ] CI is automated. <!-- id: best-practice-automated-ci -->\n'
        '* [ ] The charm has an icon. <!-- id: charm-has-icon -->'
    )
    output = update_issue.apply_automated_checks(
        cast('update_issue._IssueData', _make_issue_data(charm_dir='bingo/charm')),
        comment,
    )
    first_line, _, rest = output.partition('\n\n')
    assert '`bingo/charm`' in first_line
    assert 'not found in the repository on branch `main`' in first_line
    assert rest == (
        '* [x] CI is automated. <!-- id: best-practice-automated-ci -->\n'
        '* [ ] The charm has an icon. <!-- id: charm-has-icon -->'
    )


@mock.patch('charmhub_listing_review.evaluate._clone_repo')
def test_apply_automated_checks_still_rejects_unsafe_charm_dir(mock_clone):
    with pytest.raises(ValueError, match='relative path'):
        update_issue.apply_automated_checks(
            cast('update_issue._IssueData', _make_issue_data(charm_dir='/etc')), ''
        )
    mock_clone.assert_not_called()


@pytest.mark.parametrize(
    'error', [http.client.IncompleteRead(b'partial'), urllib.error.URLError('no network')]
)
def test_issue_comment_without_best_practices(error):
    """A failed fetch of the best practices leaves them out rather than crashing."""
    with mock.patch('urllib.request.urlopen') as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.read.side_effect = error
        comment = update_issue.issue_comment(
            'my-charm', 'https://demo.example.com', '', '', 'https://docs.example.com'
        )
    assert '<!-- id: charm-has-icon -->' in comment
    # Every best-practice-* ID comes from the fetched best practices, none from
    # the template, so their absence means the fetched section was left out.
    assert 'best-practice-' not in comment


def test_issue_comment_with_undecodable_best_practices():
    """A stray non-UTF-8 byte in the best practices doesn't crash the comment."""
    with mock.patch('urllib.request.urlopen') as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b'caf\xe9\n'
        comment = update_issue.issue_comment(
            'my-charm', 'https://demo.example.com', '', '', 'https://docs.example.com'
        )
    assert '<!-- id: charm-has-icon -->' in comment


def test_issue_comment_includes_orphaned_check_bullets():
    comment = update_issue.issue_comment(
        'my-charm', 'https://demo.example.com', '', '', 'https://docs.example.com'
    )
    assert '* [ ] The charm provides contribution guidelines.' in comment
    assert '* [ ] The charm provides a license statement.' in comment
    assert '* [ ] The charm provides a security statement.' in comment


@mock.patch('charmhub_listing_review.update_issue.evaluate')
def test_apply_automated_checks_ticks_orphaned_checks(mock_evaluate):
    """The three doc checks wired in #160 tick via their checklist_id, not text-matching."""
    mock_evaluate.return_value = _make_evaluation([
        CheckResult(
            name='contribution_guidelines',
            passed=True,
            description='...',
            context={},
            checklist_id='doc-contribution-guidelines',
        ),
        CheckResult(
            name='license_statement',
            passed=True,
            description='...',
            context={},
            checklist_id='doc-license-statement',
        ),
        CheckResult(
            name='security_doc',
            passed=True,
            description='...',
            context={},
            checklist_id='doc-security-statement',
        ),
    ])
    comment = (
        '* [ ] The charm provides contribution guidelines.'
        ' <!-- id: doc-contribution-guidelines -->\n'
        '* [ ] The charm provides a license statement. <!-- id: doc-license-statement -->\n'
        '* [ ] The charm provides a security statement. <!-- id: doc-security-statement -->\n'
    )
    issue_data = {
        'name': 'my-charm',
        'project_repo': 'https://github.com/org/my-charm',
        'ci_linting': '',
        'contribution_link': 'https://github.com/org/my-charm/blob/main/CONTRIBUTING.md',
        'license_link': 'https://github.com/org/my-charm/blob/main/LICENSE',
        'security_link': 'https://github.com/org/my-charm/blob/main/SECURITY.md',
        'review_branch': 'main',
        'charm_dir': '.',
    }
    result = update_issue.apply_automated_checks(
        cast('update_issue._IssueData', issue_data), comment
    )
    assert '* [x] The charm provides contribution guidelines.' in result
    assert '* [x] The charm provides a license statement.' in result
    assert '* [x] The charm provides a security statement.' in result


@mock.patch('urllib.request.urlopen')
def test_metadata_links_description_matches_comment(mock_urlopen, tmp_path):
    """The metadata_links text must match an item in the issue comment.

    apply_automated_checks ticks an item by substring matching the check's
    result against the comment, so the two must stay identical.
    """
    # The best practices are fetched over the network, and are not needed here.
    mock_urlopen.side_effect = urllib.error.URLError('no network')
    comment = update_issue.issue_comment(
        'my-charm',
        'https://demo.example.com',
        'https://release.example.com',
        'https://integration.example.com',
        'https://docs.example.com',
    )
    # With no charmcraft.yaml, the check returns its description unticked.
    assert evaluate.metadata_links(tmp_path).description in comment


@mock.patch('urllib.request.urlopen')
def test_best_practices_skips_the_generated_comment_header(mock_urlopen):
    """The closing `-->` of the source file's header is not a best practice.

    best-practices.txt is generated with a leading HTML comment block
    explaining how it is produced. Its closing `-->` starts with a hyphen, so
    testing only for a leading `-` picked it up as a bullet and rendered an
    empty checklist item.
    """
    content = (
        '<!--\nThis file is auto-generated.\nDo not edit this file directly.\n-->\n'
        '\n'
        '**[How to initialise your project](https://example.com/)**\n'
        '- Name the repository `<charm name>-operator`. '
        '<!-- id: best-practice-repository-naming -->\n'
    )
    mock_urlopen.return_value.__enter__.return_value.read.return_value = content.encode()
    comment = update_issue.issue_comment(
        'my-charm',
        'https://demo.example.com',
        'https://release.example.com',
        'https://integration.example.com',
        'https://docs.example.com',
    )
    assert '* [ ] -->' not in comment
    assert '* [ ] Name the repository' in comment


# Checks with no checklist item to tick yet, because their best-practice
# admonitions in canonical/charmcraft don't have a `:name:`. Remove each one
# from here when it gets a checklist_id.
_CHECKS_AWAITING_CHARMCRAFT_NAME = {
    'action_names',
    'option_names',
    'relations_includes_optional',
}

# Checks that never have a checklist item. `charm_lib_docs` builds the
# library documentation items in its description, but nothing currently
# shows that description to the reviewer (see #209).
_CHECKS_WITHOUT_ITEM_BY_DESIGN = {
    'charm_lib_docs',
}


@mock.patch('urllib.request.urlopen')
def test_every_check_has_a_checklist_item(mock_urlopen, tmp_path):
    """Each automated check's ID must appear in the posted checklist.

    A check whose ID has no matching `<!-- id: ... -->` line never ticks
    anything. Best-practice IDs come from the best practices fetched from
    canonical/operator, so only the IDs this repository owns are checked
    against the comment here. The Spread tests fetch the best practices file
    and assert that every best-practice check ticks.
    """
    mock_urlopen.side_effect = urllib.error.URLError('no network')
    with (
        mock.patch.object(evaluate, '_clone_repo', return_value=tmp_path),
        mock.patch.object(evaluate, '_url_ok', return_value=False),
        mock.patch.object(evaluate, '_fetch_url', return_value=None),
    ):
        evaluation = evaluate.evaluate(
            'my-charm',
            'https://github.com/org/my-charm-operator',
            'https://ci.example.com/lint',
            'https://example.com/CONTRIBUTING.md',
            'https://example.com/LICENSE',
            'https://example.com/SECURITY.md',
            'main',
        )
    comment = update_issue.issue_comment(
        'my-charm',
        'https://demo.example.com',
        'https://release.example.com',
        'https://integration.example.com',
        'https://docs.example.com',
    )
    without_id = {r.name for r in evaluation.checks if r.checklist_id is None}
    expected = _CHECKS_AWAITING_CHARMCRAFT_NAME | _CHECKS_WITHOUT_ITEM_BY_DESIGN
    assert without_id == expected, (
        f'unexpected checks without a checklist_id (give them one, or add them to a set'
        f' above): {sorted(without_id - expected)}; listed checks that now have one, or no'
        f' longer exist (remove them from the sets above): {sorted(expected - without_id)}'
    )
    for result in evaluation.checks:
        if result.checklist_id and not result.checklist_id.startswith('best-practice-'):
            assert f'<!-- id: {result.checklist_id} -->' in comment, result.name
