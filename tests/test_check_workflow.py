import datetime as dt
from pathlib import Path

import pytest
from packaging.version import Version
from pytest_mock import MockerFixture

from check_workflow.gh_api import Release
from check_workflow.workflow import (
    JobDependency,
    OutdatedDep,
    UsesSpec,
    _is_supported_uses,
    _resolve_workflow_dir,
    extract_workflow_dependencies,
    fetch_local,
    report_outdated,
)

SUPPORTED_USES_TEST_CASES = (
    ("actions/checkout@v4", True),
    ("actions/checkout@v6.0.0", True),
    ("actions/checkout@8f4b7f84864484a7bf31766abe9204da3cbe65b3", True),
    ("  actions/checkout@v4  ", True),
    ("", False),
    ("./.github/actions/local", False),
    ("../.other/actions/local", False),
    ("docker://alpine:3.8", False),
    ("docker://ghcr.io/owner/image@sha256:abc123", False),
    ("$/.github/actions/build", False),
    ("actions/cache/save@v4", False),
    ("octo/wf/.github/workflows/ci.yml@v1", False),
    ("${{ matrix.action }}", False),
    ("owner/${{ matrix.repo }}@v1", False),
    ("owner/repo", False),
    ("owner/repo@", False),
    ("owner/repo@v1@v2", False),
    ("/repo@v1", False),
    ("owner/@v1", False),
)


@pytest.mark.parametrize(("uses", "truth_out"), SUPPORTED_USES_TEST_CASES)
def test_is_supported_uses(uses: str, truth_out: bool) -> None:
    assert _is_supported_uses(uses) == truth_out


SPEC_FROM_RAW_TEST_CASES = (
    (
        "actions/setup-python@v6",
        UsesSpec(owner="actions", repo="setup-python", spec=Version("6"), sha=None),
    ),
    (
        "deadsnakes/action@v3.2.0",
        UsesSpec(owner="deadsnakes", repo="action", spec=Version("3.2.0"), sha=None),
    ),
    (
        "actions/checkout@8f4b7f84864484a7bf31766abe9204da3cbe65b3",
        UsesSpec(
            owner="actions",
            repo="checkout",
            spec=None,
            sha="8f4b7f84864484a7bf31766abe9204da3cbe65b3",
        ),
    ),
)


@pytest.mark.parametrize(("raw_spec", "truth_out"), SPEC_FROM_RAW_TEST_CASES)
def test_spec_from_raw(raw_spec: str, truth_out: UsesSpec) -> None:
    spec = UsesSpec.from_raw(raw_spec)
    assert spec == truth_out


SAMPLE_WORKFLOW = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v4

    - name: Set up Python
      uses: actions/setup-python@v6

    - name: Install dependencies
      run: uv sync --all-extras --dev

    - name: Step with SHA
      uses: ooga/booga@8f4b7f84864484a7bf31766abe9204da3cbe65b3

  test:
    steps:
    - name: Set up deadsnakes
      uses: deadsnakes/action@v3.2.0
"""

TRUTH_DEPENDENCIES = [
    JobDependency(job="lint", step_name=None, uses=UsesSpec.from_raw("actions/checkout@v4")),
    JobDependency(
        job="lint", step_name="Set up Python", uses=UsesSpec.from_raw("actions/setup-python@v6")
    ),
    JobDependency(
        job="lint",
        step_name="Step with SHA",
        uses=UsesSpec.from_raw("ooga/booga@8f4b7f84864484a7bf31766abe9204da3cbe65b3"),
    ),
    JobDependency(
        job="test",
        step_name="Set up deadsnakes",
        uses=UsesSpec.from_raw("deadsnakes/action@v3.2.0"),
    ),
]


def test_extract_dependencies() -> None:
    extracted = extract_workflow_dependencies(SAMPLE_WORKFLOW)
    assert extracted == TRUTH_DEPENDENCIES


SAMPLE_WORKFLOW_USES_RELATIVE = """\
jobs:
  jobby_job:
    steps:
      - name: Use local
        uses: ./.github/actions/local
      - name: Use parent local
        uses: ../.other/actions/local
"""


def test_extract_dependencies_skip_relative() -> None:
    extracted = extract_workflow_dependencies(SAMPLE_WORKFLOW_USES_RELATIVE)
    assert not extracted


SAMPLE_WORKFLOW_USES_DOCKER = """\
jobs:
  jobby_job:
    steps:
      - name: Docker step
        uses: docker://alpine:3.8
"""


def test_extract_dependencies_skip_docker() -> None:
    extracted = extract_workflow_dependencies(SAMPLE_WORKFLOW_USES_DOCKER)
    assert not extracted


SAMPLE_WORKFLOW_MIXED_USES = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v4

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


def test_extract_dependencies_skip_unsupported() -> None:
    TRUTH_DEPENDENCIES = [
        JobDependency(job="lint", step_name=None, uses=UsesSpec.from_raw("actions/checkout@v4")),
    ]

    extracted = extract_workflow_dependencies(SAMPLE_WORKFLOW_MIXED_USES)
    assert extracted == TRUTH_DEPENDENCIES


@pytest.mark.asyncio
async def test_report_outdated_by_version(mocker: MockerFixture) -> None:
    # Latest release for each dependency, in order.
    # For this test only actions/checkout is outdated
    LATEST_RELEASES = (
        [Release(ver=Version("5.0"), published=dt.datetime.now(), url="", tag_hash="")],  # outdated
        [Release(ver=Version("6.0"), published=dt.datetime.now(), url="", tag_hash="")],
        [
            Release(
                ver=Version("1.0"),
                published=dt.datetime.now(),
                url="",
                tag_hash="8f4b7f84864484a7bf31766abe9204da3cbe65b3",
            )
        ],
        [Release(ver=Version("3.2.0"), published=dt.datetime.now(), url="", tag_hash="")],
    )
    WORKFLOWS = {"wf.yml": SAMPLE_WORKFLOW}
    TRUTH_OUTDATED = {
        "wf.yml": [OutdatedDep(spec=TRUTH_DEPENDENCIES[0], latest=LATEST_RELEASES[0][0])]
    }

    mock_session = mocker.AsyncMock()
    mocker.patch(
        "check_workflow.workflow.fetch_releases",
        new_callable=mocker.AsyncMock,
        side_effect=LATEST_RELEASES,
    )

    outdated = await report_outdated(session=mock_session, raw_workflows=WORKFLOWS, cooldown=None)
    assert outdated == TRUTH_OUTDATED


WORKFLOW_FULL_VER = """\
jobs:
    lint:
        steps:
        - uses: actions/checkout@v7.0.0
"""


@pytest.mark.asyncio
async def test_report_outdated_full_spec(mocker: MockerFixture) -> None:
    DEPENDENCY = JobDependency(
        job="lint", step_name=None, uses=UsesSpec.from_raw("actions/checkout@v7.0.0")
    )
    LATEST_RELEASE = [
        [Release(ver=Version("7.0.1"), published=dt.datetime.now(), url="", tag_hash="")]
    ]
    WORKFLOW = {"wf.yml": WORKFLOW_FULL_VER}
    TRUTH_OUTDATED = {"wf.yml": [OutdatedDep(spec=DEPENDENCY, latest=LATEST_RELEASE[0][0])]}

    mock_session = mocker.AsyncMock()
    mocker.patch(
        "check_workflow.workflow.fetch_releases",
        new_callable=mocker.AsyncMock,
        side_effect=LATEST_RELEASE,
    )

    outdated = await report_outdated(session=mock_session, raw_workflows=WORKFLOW, cooldown=None)
    assert outdated == TRUTH_OUTDATED


@pytest.mark.asyncio
async def test_report_outdated_by_sha(mocker: MockerFixture) -> None:
    # Latest release for each dependency, in order.
    # For this test only ooga/booga is outdated
    LATEST_RELEASES = (
        [Release(ver=Version("4.0"), published=dt.datetime.now(), url="", tag_hash="")],
        [Release(ver=Version("6.0"), published=dt.datetime.now(), url="", tag_hash="")],
        [Release(ver=Version("1.0"), published=dt.datetime.now(), url="", tag_hash="abc123")],
        [Release(ver=Version("3.2.0"), published=dt.datetime.now(), url="", tag_hash="")],
    )
    WORKFLOWS = {"wf.yml": SAMPLE_WORKFLOW}
    TRUTH_OUTDATED = {
        "wf.yml": [OutdatedDep(spec=TRUTH_DEPENDENCIES[2], latest=LATEST_RELEASES[2][0])]
    }

    mock_session = mocker.AsyncMock()
    mocker.patch(
        "check_workflow.workflow.fetch_releases",
        new_callable=mocker.AsyncMock,
        side_effect=LATEST_RELEASES,
    )

    outdated = await report_outdated(session=mock_session, raw_workflows=WORKFLOWS, cooldown=None)
    assert outdated == TRUTH_OUTDATED


SAMPLE_WORKFLOW_REPEAT_DEP = """\
jobs:
  lint:
    steps:
    - uses: actions/checkout@v4

  test:
    steps:
    - uses: actions/checkout@v4
"""


@pytest.mark.asyncio
async def test_report_outdated_caches(mocker: MockerFixture) -> None:
    WORKFLOWS = {"wf.yml": SAMPLE_WORKFLOW_REPEAT_DEP}
    LATEST = [Release(ver=Version("5.0"), published=dt.datetime.now(), url="", tag_hash="")]

    mock_session = mocker.AsyncMock()
    patched = mocker.patch(
        "check_workflow.workflow.fetch_releases", new_callable=mocker.AsyncMock, return_value=LATEST
    )

    _ = await report_outdated(session=mock_session, raw_workflows=WORKFLOWS, cooldown=None)
    patched.assert_awaited_once()


def test_fetch_local(tmp_path: Path) -> None:
    WF_DIR = tmp_path / ".github/workflows"
    WF_DIR.mkdir(parents=True)
    YML_NAMES = {"abcd.yml", "another.yml"}
    for fn in YML_NAMES:
        (WF_DIR / fn).touch()

    workflows = fetch_local(WF_DIR)
    assert workflows.keys() == YML_NAMES


def test_resolve_workflow_dir(tmp_path: Path) -> None:
    WF_DIR = tmp_path / ".github/workflows"
    WF_DIR.mkdir(parents=True)
    YML_NAMES = {"abcd.yml", "another.yml"}
    for fn in YML_NAMES:
        (WF_DIR / fn).touch()

    resolved = _resolve_workflow_dir(WF_DIR)
    workflows = fetch_local(resolved)
    assert workflows.keys() == YML_NAMES

    resolved = _resolve_workflow_dir(tmp_path)
    workflows = fetch_local(resolved)
    assert workflows.keys() == YML_NAMES
