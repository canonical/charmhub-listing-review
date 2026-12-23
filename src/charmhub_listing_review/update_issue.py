#! /usr/bin/env python3

# /// script
# dependencies = [
#   "pyyaml",
# ]
# ///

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

"""Update a GitHub issue for a charm listing review with the current checklist.

Issues for listing review requests are created by the usual GitHub issue
creation process, with the help of the issue template. This script updates the
created issue to be user-friendly, and to include the current checklist.
"""

import argparse
import http.client
import json
import pathlib
import random
import re
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import urllib.request
from typing import TypedDict, cast

import yaml

from .evaluate import CharmDirNotFoundError, evaluate, get_default_branch
from .sphinx_refs import convert_sphinx_refs

BEST_PRACTICE_SOURCE = 'https://raw.githubusercontent.com/canonical/operator/refs/heads/main/docs/reuse/best-practices.txt'


def issue_summary(name: str) -> str:
    """Provide a suitable issue title."""
    return f'Review `{name}` for public listing on Charmhub'


def issue_comment(
    name: str,
    demo_url: str,
    ci_release_url: str,
    ci_integration_url: str,
    documentation_link: str,
) -> str:
    """Provide a suitable issue comment.

    The comment outlines what is required by the reviewer. It will pre-tick any
    of the items that can be automatically checked, as they are at the time of
    the initial comment.
    """
    # fmt: off
    description = [
        f"""
Reviewer: Please review the charm, **within three working days** by checking each of the items in the following checklist. If blocking issues are found, please help the author work through those, and respond to any follow-up posts within *one working day*.

If you find other improvements or fixes that could be made to the charm, feel free to suggest those, but **they do not block listing**. If you find something that's missing from the review checklist or best practices, please separately suggest that (see [CONTRIBUTING.md](../CONTRIBUTING.md)) so that we can keep the review process consistent.

See the [README](../README.md) for more information about the charm listing review process.

When reviewing test coverage of the charm, note that:

* Unit tests are recommended, but *not* required.
* A minimal set of integration tests is required, as outlined in the checklist.
* There is no minimum for test coverage. We suggest that tests cover at least all configuration options and actions, as well as the observed Juju events, but this is not a requirement for listing.
* Some charms may have additional tests in an external location, particularly if the charm has specific resource requirements (such as specific hardware).

<details>
<summary>Reviewer: copy this list of requirements to a separate comment, so you can check things off</summary>

```
## Listing requirements

* [ ] The charm does what it is meant to do, per the [demo or tutorial]({demo_url}). <!-- id: charm-demo -->
* [ ] The [charm's page on Charmhub](https://charmhub.io/{name}) provides a quality impression. The overall appearance looks good and the [documentation]({documentation_link}) looks reasonable. <!-- id: charmhub-quality-impression -->
* [ ] The charm's name follows the pattern `<workload name>[-<function>][-k8s]` and contains only ASCII lowercase letters, numbers, and hyphens. It doesn't include `operator` or `charm` as a prefix or suffix, or an organisation or publisher name. See [Decide your charm's name](https://canonical.com/juju/docs/ops/latest/howto/initialise-your-project/#decide-your-charm-s-name). <!-- id: charm-name -->
* [ ] The charm has an icon (recommended). <!-- id: charm-has-icon -->
* [ ] [Automated releasing]({ci_release_url}) to unstable channels exists <!-- id: ci-automated-releasing -->
* [ ] [Integration tests]({ci_integration_url}) exist, are run on every change to the default branch, and are passing. At minimum, the tests verify that the charm can be deployed and ends up in a success state, and that the charm can be integrated with at least one example for each 'provides' and 'requires' specified (including optional, excluding tracing) ending up in a success state. The tests should be run with `charmcraft test`. <!-- id: ci-integration-tests -->
""".strip()  # ruff: ignore[line-too-long]
    ]
    description.append('\n\n')
    description.append(
        """
### Documentation

A charm's documentation should focus on the charm itself. For workload-specific or Juju-related content, link to the appropriate upstream documentation. A smaller charm can have single-page documentation for its description. A bigger charm should include a full Diátaxis navigation tree. Check that the charm has documentation that covers:
* [ ] How to use the charm, including configuration, limitations, and deviations in behaviour from the “non-charmed” version of the application. <!-- id: doc-how-to-use -->
* [ ] How to work with the charm's supported relations, including optional ones. For example, how to integrate with a charm that provides a required database, or how to integrate with a charm that provides optional observability. <!-- id: doc-relations -->
* [ ] Where to find developer documentation, for authors who are creating a charm that would integrate with this one. <!-- id: doc-developer-docs -->
* [ ] How to contribute to the development of the charm. For example, how to set up a development environment, build the charm, run its tests, and propose changes. <!-- id: doc-how-to-contribute -->
* [ ] A concise summary of the charm in the `charmcraft.yaml` 'summary' field, and a more detailed description in the `charmcraft.yaml` 'description' field. <!-- id: charmcraft-summary-description -->
* [ ] The charm provides contribution guidelines. <!-- id: doc-contribution-guidelines -->
* [ ] The charm provides a license statement. <!-- id: doc-license-statement -->
* [ ] The charm provides a security statement. <!-- id: doc-security-statement -->
""".strip(),  # ruff: ignore[line-too-long]
    )

    # fmt: on
    try:
        with urllib.request.urlopen(BEST_PRACTICE_SOURCE) as response:
            best_practices_content = response.read().decode('utf-8', errors='replace')
    except (OSError, http.client.HTTPException):
        best_practices = []
    else:
        best_practices_content = convert_sphinx_refs(best_practices_content)
        best_practices = best_practices_content.splitlines()
    # Remove the headings, empty lines, and the generated file's leading HTML
    # comment block, whose closing `-->` is otherwise indistinguishable from a
    # bullet if only the leading `-` is tested for.
    best_practices = [line for line in best_practices if line.startswith('- ')]
    if best_practices:
        description.append('\n\n')
        description.append(
            f"""
### Best practices

The following best practices are recommended for all charms, and are also
required for listing.

{'\n'.join(('* [ ] ' + p.removeprefix('- ')) for p in best_practices)}
""".strip()
        )

    description.append('\n```\n</details>\n')

    return ''.join(description)


class _IssueData(TypedDict):
    """Typed dictionary for issue data."""

    name: str
    demo_url: str
    project_repo: str
    charm_dir: str
    ci_linting: str
    ci_release_url: str
    ci_integration_url: str
    documentation_link: str
    review_branch: str
    contribution_link: str
    license_link: str
    security_link: str


# Stop at whitespace and at the angle brackets of an autolink like <https://...>.
_URL_RE = re.compile(r'https?://[^\s<>]+', re.IGNORECASE)
# Punctuation that ends a sentence or a Markdown link rather than the URL.
_URL_TRAILING = '.,;:!?)]'

# Fields where the template asks for a single URL. Authors sometimes add a
# label or other prose around it, so we pull the URL out rather than assume
# the whole line is one.
_URL_FIELDS = frozenset({
    'demo_url',
    'project_repo',
    'ci_linting',
    'ci_release_url',
    'ci_integration_url',
    'documentation_link',
})


def _extract_url(value: str) -> str:
    """Return the first URL in ``value``, or ``value`` itself if there isn't one."""
    match = _URL_RE.search(value)
    if not match:
        return value
    url = match.group(0)
    while url and url[-1] in _URL_TRAILING:
        # Keep a closing parenthesis that pairs with one in the URL, as in
        # https://en.wikipedia.org/wiki/Juju_(software).
        if url[-1] == ')' and url.count('(') >= url.count(')'):
            break
        url = url[:-1]
    return url


def get_details_from_issue(issue_number: int, repo: str | None = None) -> _IssueData:
    """Fetch details from the issue number using the GitHub CLI.

    Requires `gh` CLI to be installed and authenticated.
    """
    cmd = ['gh', 'issue', 'view', str(issue_number), '--json', 'body']
    if repo:
        cmd.extend(['--repo', repo])
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
    )
    body = json.loads(result.stdout)['body']

    # Define the fields to extract and their headings. Where a field has more than one heading,
    # the first one found is used.
    fields: dict[str, tuple[str, ...]] = {
        'name': ('### Charm name',),
        'demo_url': ('### Demo',),
        'project_repo': ('### Project Repository',),
        'charm_dir': ('### Charm Directory',),
        'ci_linting': ('### CI Linting',),
        'ci_release_url': ('### CI Release',),
        'ci_integration_url': ('### CI Integration Tests',),
        'documentation_link': ('### Documentation Link',),
        # The field was renamed from "Default Branch" in #201; keep it for older requests.
        'review_branch': ('### Review Branch', '### Default Branch'),
    }

    # Extract values for each field.
    issue_data: dict[str, str | None] = {}
    for key, headings in fields.items():
        issue_data[key] = None
        for heading in headings:
            pattern = rf'{re.escape(heading)}\s*\n([^\n]*)'
            match = re.search(pattern, body)
            if match:
                value = match.group(1).strip()
                # GitHub fills in optional fields that are left blank with this placeholder.
                if value == '_No response_':
                    issue_data[key] = None
                elif key in _URL_FIELDS:
                    issue_data[key] = _extract_url(value)
                else:
                    issue_data[key] = value
                break

    # Default charm_dir to '.' if not provided or empty.
    if not issue_data.get('charm_dir'):
        issue_data['charm_dir'] = '.'

    # These have expected filenames, so we use those rather than require the author provide them.
    # This is quite specific to GitHub, but we can add support for other platforms if required,
    # and if they aren't found then the reviewer just has to locate them themselves.
    project_repo = issue_data['project_repo']
    if not project_repo:
        raise ValueError('Issue body is missing the "Project Repository" field.')
    review_branch = issue_data.get('review_branch') or get_default_branch(str(project_repo))
    issue_data['review_branch'] = review_branch
    issue_data['contribution_link'] = (
        f'{issue_data["project_repo"]}/blob/{review_branch}/CONTRIBUTING.md'
    )
    issue_data['license_link'] = f'{issue_data["project_repo"]}/blob/{review_branch}/LICENSE'
    issue_data['security_link'] = f'{issue_data["project_repo"]}/blob/{review_branch}/SECURITY.md'

    return cast('_IssueData', issue_data)


def assign_review(
    issue_number: int,
    reviewers_file: pathlib.Path,
    dry_run: bool = False,
    repo: str | None = None,
) -> str:
    """Assign the issue to a manager.

    We assign the issue to a single person (generally the manager) from the
    reviewers list. The expectation is that they will then delegate the actual
    review to a member of their team. The manager has overall responsibility for
    ensuring that the review is completed on time (with Charm Tech responsible
    for keeping the manager accountable).

    The manager can't assign the issue directly to a reviewer (without having
    every possible reviewer added as a collaborator on the repository), so they
    are expected to simply ping them in a comment. Once they have submitted
    their review, the author can interact with them in the usual way.
    """
    with reviewers_file.open('r') as f:
        reviewers_data = yaml.safe_load(f)
    reviewers = reviewers_data['reviewers']
    reviewer = random.choice(list(reviewers))  # ruff: ignore[suspicious-non-cryptographic-random-usage]

    if not dry_run:
        cmd = ['gh', 'issue', 'edit', str(issue_number), '--add-assignee', reviewer[1:]]
        if repo:
            cmd.extend(['--repo', repo])
        subprocess.run(cmd, check=True)
    return reviewer


def update_gh_issue(
    issue_number: int,
    summary: str,
    comment: str,
    reviewers_file: pathlib.Path | None = None,
    dry_run: bool = False,
    assign_to: str | None = None,
    repo: str | None = None,
) -> None:
    """Update the specified GitHub issue with the latest generated comment."""
    # Update the issue title.
    if dry_run:
        print(summary)
        print()
    else:
        cmd = ['gh', 'issue', 'edit', str(issue_number), '--title', summary]
        if repo:
            cmd.extend(['--repo', repo])
        subprocess.run(cmd, check=True)

    # Assign the issue to the specified reviewer, or pick one automatically.
    if assign_to:
        username = assign_to.removeprefix('@')
        if not dry_run:
            cmd = ['gh', 'issue', 'edit', str(issue_number), '--add-assignee', username]
            if repo:
                cmd.extend(['--repo', repo])
            subprocess.run(cmd, check=True)
        manager = f'@{username}'
    else:
        assert reviewers_file is not None  # Enforced by argument parser.
        cmd = ['gh', 'issue', 'view', str(issue_number), '--json', 'assignees']
        if repo:
            cmd.extend(['--repo', repo])
        gh = subprocess.run(cmd, capture_output=True, text=True)
        assignees = json.loads(gh.stdout.strip()).get('assignees', [])
        manager = (
            assignees[0]['login']
            if assignees
            else assign_review(issue_number, reviewers_file, dry_run, repo)
        )
    request_review = re.sub(
        r'\s',
        ' ',
        f"""\
{manager} - please assign this review to someone in your team, and mention
their name in a comment (for example, "Hi @canonical-person, please review this
charm"). Please choose someone that will have time to complete the initial
review within the next three working days.
""",
    )
    comment = f'{request_review}\n\n{comment}'

    cmd = ['gh', 'issue', 'view', str(issue_number), '--json', 'comments']
    if repo:
        cmd.extend(['--repo', repo])
    existing_comments = subprocess.run(cmd, capture_output=True, text=True, check=True)
    existing_comments = json.loads(existing_comments.stdout.strip()).get('comments', [])
    if not existing_comments:
        # Create a new comment.
        if dry_run:
            print(comment)
        else:
            cmd = ['gh', 'issue', 'comment', str(issue_number), '--body', comment]
            if repo:
                cmd.extend(['--repo', repo])
            subprocess.run(cmd, check=True)
        return

    # Update the first comment with the new content.
    if dry_run:
        print(comment)
    else:
        cmd = [
            'gh',
            'issue',
            'comment',
            str(issue_number),
            '--edit-last',  # comment of the current user
            '--body',
            comment,
        ]
        if repo:
            cmd.extend(['--repo', repo])
        subprocess.run(cmd, check=True)


_ID_MARKER_RE = re.compile(r'<!--\s*id:\s*(\S+)\s*-->')


def apply_automated_checks(issue_data: _IssueData, comment: str) -> str:
    """Tick checklist items based on automated check results.

    Each checklist line carries a `<!-- id: <slug> -->` HTML comment that
    identifies it. We match those IDs against ``CheckResult.checklist_id`` and
    flip ``* [ ]`` to ``* [x]`` for any check that passed. Lines without a
    matching automated check (or whose check did not pass) are left untouched
    for the reviewer to handle manually.

    If the Charm Directory field doesn't name a directory in the repository,
    only the checks that don't need it are ticked, and the comment says so,
    rather than leaving the reviewer with an unexplained, mostly unticked
    checklist.
    """
    try:
        evaluation = evaluate(
            issue_data['name'],
            issue_data['project_repo'],
            issue_data['ci_linting'],
            issue_data['contribution_link'],
            issue_data['license_link'],
            issue_data['security_link'],
            issue_data['review_branch'],
            charm_dir=issue_data.get('charm_dir', '.'),
        )
    except CharmDirNotFoundError as e:
        note = (
            f'**Note:** the Charm Directory `{e.charm_dir}` was not found in the'
            f' repository on branch `{issue_data["review_branch"]}`, so the automated'
            ' checks that need it did not run, and their items below have not been'
            ' ticked. Please check the Charm Directory field in the request, and the'
            ' branch, in case the directory is on another one.'
        )
        checks = e.checks
    else:
        note = None
        checks = evaluation.checks
    passed_ids = {r.checklist_id for r in checks if r.checklist_id and r.passed is True}
    new_lines: list[str] = []
    for line in comment.splitlines():
        match = _ID_MARKER_RE.search(line)
        if match and match.group(1) in passed_ids:
            line = line.replace('* [ ]', '* [x]', 1)
        new_lines.append(line)
    if note is not None:
        new_lines[:0] = [note, '']
    return '\n'.join(new_lines)


def main() -> None:
    """Extract information from the issue and post/update a review comment."""
    parser = argparse.ArgumentParser(
        description='Update a GitHub issue for a charm listing review.'
    )
    parser.add_argument(
        '--issue-number', type=int, help='The issue number to update', required=True
    )
    reviewer_group = parser.add_mutually_exclusive_group(required=True)
    reviewer_group.add_argument(
        '--reviewers-file',
        type=pathlib.Path,
        help='Path to the reviewers YAML file',
    )
    reviewer_group.add_argument(
        '--assign-to',
        type=str,
        help='Override automatic reviewer assignment with this GitHub username',
    )
    parser.add_argument(
        '--dry-run', action='store_true', help='Do not update the issue, just print the output'
    )
    parser.add_argument(
        '--repo',
        type=str,
        help='GitHub repository in OWNER/REPO format (e.g. canonical/charmhub-listing-review)',
    )
    args = parser.parse_args()

    issue_data = get_details_from_issue(args.issue_number, repo=args.repo)

    summary = issue_summary(issue_data['name'])
    comment = issue_comment(
        issue_data['name'],
        issue_data['demo_url'],
        issue_data['ci_release_url'],
        issue_data['ci_integration_url'],
        issue_data['documentation_link'],
    )
    comment = apply_automated_checks(issue_data, comment)

    update_gh_issue(
        args.issue_number,
        summary,
        comment,
        reviewers_file=args.reviewers_file,
        dry_run=args.dry_run,
        assign_to=args.assign_to,
        repo=args.repo,
    )


if __name__ == '__main__':
    main()
