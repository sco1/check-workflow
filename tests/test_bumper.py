import datetime as dt
from pathlib import Path

import pytest
from packaging.version import Version

from check_workflow.dep_bumper import bump_workflows
from check_workflow.gh_api import Release
from check_workflow.workflow import JobDependency, OutdatedDep, UsesSpec

SAMPLE_WORKFLOW = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v4

    - name: Set up Python
      uses: actions/setup-python@v6
"""


# While bump_workflows won't be called unless there are outdated dependencies in at least one
# workflow, it might not need to touch all workflows so should check that an up-to-date workflow
# passes through
def test_bump_workflows_no_change(tmp_path: Path) -> None:
    WF_NAME = "sample.yml"
    SAMPLE_WF = tmp_path / WF_NAME
    SAMPLE_WF.write_text(SAMPLE_WORKFLOW)

    OUTDATED: dict[str, list[OutdatedDep]] = {WF_NAME: []}
    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=False, dry_run=False)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW
    assert not changed

    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=True, dry_run=False)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW
    assert not changed


SAMPLE_WORKFLOW_SINGLE_BUMP_TRUTH = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v6.0.0

    - name: Set up Python
      uses: actions/setup-python@v6
"""

SAMPLE_WORKFLOW_SINGLE_BUMP_TRUTH_SHA = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@abc123  # 6.0.0

    - name: Set up Python
      uses: actions/setup-python@v6
"""

SINGLE_BUMP_OUTDATED_VER = [
    OutdatedDep(
        spec=JobDependency(
            job="lint",
            step_name=None,
            uses=UsesSpec.from_raw("actions/checkout@v4"),
        ),
        latest=Release(
            ver=Version("6.0.0"), published=dt.datetime.now(), url="a.b.c", tag_hash="abc123"
        ),
    )
]


def test_single_bump_ver(tmp_path: Path) -> None:
    WF_NAME = "sample.yml"
    SAMPLE_WF = tmp_path / WF_NAME
    SAMPLE_WF.write_text(SAMPLE_WORKFLOW)

    OUTDATED = {WF_NAME: SINGLE_BUMP_OUTDATED_VER}

    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=False, dry_run=False)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW_SINGLE_BUMP_TRUTH
    assert changed


def test_single_bump_sha(tmp_path: Path) -> None:
    WF_NAME = "sample.yml"
    SAMPLE_WF = tmp_path / WF_NAME
    SAMPLE_WF.write_text(SAMPLE_WORKFLOW)

    OUTDATED = {WF_NAME: SINGLE_BUMP_OUTDATED_VER}

    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=True, dry_run=False)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW_SINGLE_BUMP_TRUTH_SHA
    assert changed


TRUTH_SINGLE_DIFF = """\
Bumping dependencies in sample.yml...
--- sample.yml
+++
@@ -4 +4 @@
-    - uses: actions/checkout@v4
+    - uses: actions/checkout@abc123  # 6.0.0
"""


def test_single_bump_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    WF_NAME = "sample.yml"
    SAMPLE_WF = tmp_path / WF_NAME
    SAMPLE_WF.write_text(SAMPLE_WORKFLOW)

    OUTDATED = {WF_NAME: SINGLE_BUMP_OUTDATED_VER}

    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=True, dry_run=True)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW
    assert changed  # Dry runs report what would change

    captured = capsys.readouterr()
    assert captured.out == TRUTH_SINGLE_DIFF


SAMPLE_WORKFLOW_WITH_COMMENT = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v4  # Retain comment

    - name: Set up Python
      uses: actions/setup-python@v6
"""

SAMPLE_WORKFLOW_BUMPED_WITH_COMMENT = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v6.0.0  # Retain comment

    - name: Set up Python
      uses: actions/setup-python@v6
"""


def test_bump_retain_comment(tmp_path: Path) -> None:
    WF_NAME = "sample.yml"
    SAMPLE_WF = tmp_path / WF_NAME
    SAMPLE_WF.write_text(SAMPLE_WORKFLOW_WITH_COMMENT)

    OUTDATED = {WF_NAME: SINGLE_BUMP_OUTDATED_VER}

    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=False, dry_run=False)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW_BUMPED_WITH_COMMENT
    assert changed


SAMPLE_WORKFLOW_MIXED_USES = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v4

    - name: Install dependencies
      run: uv sync --all-extras --dev

    - name: Use local
      uses: ./.github/actions/local

    - name: Docker step
      uses: docker://alpine:3.8

    - name: Use same repo
      uses: $/.github/actions/build

    - name: Use sub-action
      uses: actions/cache/save@v4

    - name: Use expression
      uses: "${{ matrix.action }}"

  reusable:
    uses: octo/wf/.github/workflows/ci.yml@v1
"""

SAMPLE_WORKFLOW_MIXED_USES_BUMPED = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v6.0.0

    - name: Install dependencies
      run: uv sync --all-extras --dev

    - name: Use local
      uses: ./.github/actions/local

    - name: Docker step
      uses: docker://alpine:3.8

    - name: Use same repo
      uses: $/.github/actions/build

    - name: Use sub-action
      uses: actions/cache/save@v4

    - name: Use expression
      uses: "${{ matrix.action }}"

  reusable:
    uses: octo/wf/.github/workflows/ci.yml@v1
"""


def test_bump_skip_unsupported(tmp_path: Path) -> None:
    WF_NAME = "sample.yml"
    SAMPLE_WF = tmp_path / WF_NAME
    SAMPLE_WF.write_text(SAMPLE_WORKFLOW_MIXED_USES)

    OUTDATED = {WF_NAME: SINGLE_BUMP_OUTDATED_VER}

    changed = bump_workflows(base_dir=tmp_path, outdated=OUTDATED, use_sha=False, dry_run=False)
    assert SAMPLE_WF.read_text() == SAMPLE_WORKFLOW_MIXED_USES_BUMPED
    assert changed
